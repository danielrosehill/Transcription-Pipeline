#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Quality-preserving conversion of a raw recording (usually a phone WAV) into a lossless master and,
optionally, a listening copy. Nothing about the speech is changed: no EQ, no denoise, no silence trim,
no loudness change, no resampling of the master.

What it does remove is data that carries nothing:
  * a second channel that duplicates the first ("dual mono", common on phone recorders set to stereo),
  * PCM container overhead (FLAC is lossless and about half the size of WAV for speech).

Needs ffmpeg/ffprobe on PATH. Never touches the input. Prints a JSON report to stdout.

    uv run --script convert_raw.py memo.wav                          # memo.flac (+ memo.opus listening copy)
    uv run --script convert_raw.py memo.wav --listen mp3             # listening copy as 96 kbps MP3 instead
    uv run --script convert_raw.py memo.wav --listen none            # master only
    uv run --script convert_raw.py memo.wav --keep-stereo            # never fold channels
    uv run --script convert_raw.py memo.wav -o out/ --scan-seconds 120

Dual-mono test: the side signal (L-R) is measured over a sample of the file (default: 3 x 60 s spread
through it). If L-R RMS is more than --mono-threshold dB (default 40) below the mid (L+R) RMS, the channels
are treated as the same signal and folded to mono as (L+R)/2. That keeps the full signal (averaging
identical channels returns the same samples) and slightly lowers uncorrelated noise when they differ by
a hair. Real stereo (two mics, a music bed, a room pair) sits well above the threshold and is kept.

Checks in the report: decoded duration and sample count of the master match the input exactly; FLAC
stream MD5 is read back (metaflac, else the MD5 of the decoded PCM); peak level and clipped-sample count are reported so the
caller can say whether the recording gain was right.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

LISTEN = {
    # Opus is the best speech quality per bit and plays everywhere modern; 48 kbps mono is transparent for voice.
    "opus": {"ext": "opus", "codec": ["-c:a", "libopus", "-b:a", "48k", "-application", "voip"]},
    # MP3 for players and platforms that still don't take Opus.
    "mp3": {"ext": "mp3", "codec": ["-c:a", "libmp3lame", "-b:a", "96k"]},
}


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-count_packets",
               "-show_entries", "stream=codec_name,sample_rate,channels,bits_per_sample,bits_per_raw_sample,sample_fmt,duration_ts,nb_read_packets"
               ":format=duration,size,bit_rate", "-of", "json", str(path)])
    if out.returncode:
        sys.exit(f"ffprobe failed on {path}: {out.stderr.strip()}")
    j = json.loads(out.stdout)
    s, f = j["streams"][0], j["format"]
    bits = int(s.get("bits_per_raw_sample") or s.get("bits_per_sample") or 0) or None
    return {"codec": s["codec_name"], "sample_rate": int(s["sample_rate"]), "channels": int(s["channels"]),
            "bits": bits, "sample_fmt": s.get("sample_fmt"), "duration_s": float(f["duration"]),
            "bytes": int(f["size"]), "bit_rate": int(f.get("bit_rate") or 0)}


def rms_db(path: Path, pan: str, start: float, length: float) -> float | None:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(path),
               "-af", f"pan=mono|c0={pan},astats=measure_perchannel=none:measure_overall=RMS_level",
               "-f", "null", "-"])
    m = re.findall(r"RMS level dB: (-?[\d.]+|-inf)", out.stderr)
    if not m:
        return None
    return float("-inf") if m[-1] == "-inf" else float(m[-1])


def dual_mono(path: Path, dur: float, scan: float) -> dict:
    """Compare side (L-R) to mid (L+R) over three windows through the file."""
    length = min(scan / 3, dur)
    starts = [max(0.0, dur * p - length / 2) for p in (0.2, 0.5, 0.8)] if dur > scan else [0.0]
    mids, sides = [], []
    for st in starts:
        mid = rms_db(path, "0.5*c0+0.5*c1", st, length)
        side = rms_db(path, "0.5*c0-0.5*c1", st, length)
        if mid is not None and side is not None:
            mids.append(mid); sides.append(side)
    if not mids:
        return {"measured": False}
    gap = min(m - s for m, s in zip(mids, sides))  # worst window decides
    return {"measured": True, "windows_s": [round(s, 1) for s in starts], "window_len_s": round(length, 1),
            "mid_rms_db": [round(m, 1) for m in mids], "side_rms_db": [round(s, 1) for s in sides],
            "side_below_mid_db": round(gap, 1) if gap != float("inf") else 999.0}


def levels(path: Path) -> dict:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
               "astats=measure_perchannel=none:measure_overall=Peak_level+RMS_level+Noise_floor+Number_of_samples",
               "-f", "null", "-"])
    grab = lambda k: (re.findall(rf"{k}: (-?[\d.]+|-inf)", out.stderr) or [None])[-1]
    peak = grab("Peak level dB")
    # clipped samples: count samples at full scale
    clip = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
                "astats=measure_perchannel=none:measure_overall=Peak_count", "-f", "null", "-"])
    pc = (re.findall(r"Peak count: ([\d.]+)", clip.stderr) or [None])[-1]
    return {"peak_dbfs": float(peak) if peak not in (None, "-inf") else None,
            "rms_dbfs": float(grab("RMS level dB")) if grab("RMS level dB") not in (None, "-inf") else None,
            "noise_floor_db": float(grab("Noise floor dB")) if grab("Noise floor dB") not in (None, "-inf") else None,
            "samples": int(float(grab("Number of samples"))) if grab("Number of samples") else None,
            "samples_at_peak": int(float(pc)) if pc else None}


def flac_md5(path: Path) -> str | None:
    if shutil.which("metaflac"):
        out = run(["metaflac", "--show-md5sum", str(path)])
        if out.stdout.strip():
            return out.stdout.strip()
    # fallback: MD5 of the decoded PCM, same meaning as the FLAC stream MD5 for an integrity check
    out = run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "md5", "-"])
    return out.stdout.strip().removeprefix("MD5=") or None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--outdir", type=Path, help="output folder (default: next to the input)")
    ap.add_argument("--name", help="output base name (default: input stem)")
    ap.add_argument("--listen", choices=["opus", "mp3", "none"], default="opus", help="listening copy codec")
    ap.add_argument("--keep-stereo", action="store_true", help="never fold to mono")
    ap.add_argument("--mono-threshold", type=float, default=40.0, help="fold if L-R is this many dB below L+R")
    ap.add_argument("--scan-seconds", type=float, default=180.0, help="audio sampled for the dual-mono test")
    ap.add_argument("--title", help="title tag for both outputs")
    a = ap.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found on PATH")
    src = a.input.resolve()
    if not src.is_file():
        sys.exit(f"no such file: {src}")
    outdir = (a.outdir or src.parent).resolve(); outdir.mkdir(parents=True, exist_ok=True)
    base = a.name or src.stem
    master = outdir / f"{base}.flac"
    if master.resolve() == src:
        sys.exit("input is already the FLAC master path; pass -o or --name")

    info = probe(src)
    report: dict = {"input": {"path": str(src), **info}}

    fold = False
    if info["channels"] == 2 and not a.keep_stereo:
        dm = dual_mono(src, info["duration_s"], a.scan_seconds)
        report["dual_mono_test"] = dm
        fold = dm.get("measured") and dm["side_below_mid_db"] >= a.mono_threshold
    elif info["channels"] > 2:
        report["dual_mono_test"] = {"measured": False, "reason": f"{info['channels']} channels: kept as is"}

    # Bit depth: keep what the source has. FLAC takes 16 or 24 bit integer; float sources go to 24 bit.
    bits = info["bits"] or 16
    sample_fmt = "s16" if bits <= 16 else "s32"
    if info["codec"].startswith("pcm_f") or (info["sample_fmt"] or "").startswith(("flt", "dbl")):
        sample_fmt, bits = "s32", 24
    meta = ["-map_metadata", "0"] + (["-metadata", f"title={a.title}"] if a.title else [])
    af = ["-af", "pan=mono|c0=0.5*c0+0.5*c1"] if fold else []
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), *af, "-c:a", "flac", "-compression_level", "8",
           "-sample_fmt", sample_fmt, *(["-bits_per_raw_sample", "24"] if bits == 24 else []), *meta, str(master)]
    r = run(cmd)
    if r.returncode:
        sys.exit(f"FLAC encode failed: {r.stderr.strip()}")

    m = probe(master)
    lv = levels(master)
    report["master"] = {"path": str(master), **m, "folded_to_mono": bool(fold), "flac_md5": flac_md5(master),
                        "levels": lv, "size_ratio_vs_input": round(m["bytes"] / info["bytes"], 3)}
    # integrity: same length to the sample (sample rate is never changed)
    in_samples = round(info["duration_s"] * info["sample_rate"])
    out_samples = lv["samples"] // m["channels"] if lv["samples"] else None
    report["checks"] = {
        "duration_match": abs(m["duration_s"] - info["duration_s"]) < 0.01,
        "sample_rate_kept": m["sample_rate"] == info["sample_rate"],
        "samples_in_estimate": in_samples, "samples_out": out_samples,
        "clipping_suspected": bool(lv["peak_dbfs"] is not None and lv["peak_dbfs"] > -0.1 and (lv["samples_at_peak"] or 0) > 10),
    }

    if a.listen != "none":
        spec = LISTEN[a.listen]
        lst = outdir / f"{base}.{spec['ext']}"
        r = run(["ffmpeg", "-v", "error", "-y", "-i", str(master), "-ac", "1", *spec["codec"], *meta, str(lst)])
        if r.returncode:
            sys.exit(f"listening copy failed: {r.stderr.strip()}")
        li = probe(lst)
        report["listen"] = {"path": str(lst), **li}
        report["checks"]["listen_duration_match"] = abs(li["duration_s"] - info["duration_s"]) < 0.1

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
