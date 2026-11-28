---
name: convert-raw
description: Turn a raw recording (a phone WAV, often stereo and huge) into a lossless FLAC master that keeps every sample of the speech, plus an optional small listening copy (Opus or MP3). Folds dual-mono stereo to mono after measuring that the channels really are the same, keeps the sample rate and bit depth, verifies length and checksum, and reports peak, clipping and noise floor. No EQ, no denoise, no silence trim. Use on "convert the raw recording", "archive this WAV", "make a FLAC for the dataset", "this file is too big but keep the quality", or before publishing audio to a dataset.
---

# Convert raw

One script, `${CLAUDE_PLUGIN_ROOT}/scripts/convert_raw.py` (needs `ffmpeg`, `uv`). Writes new files, never
touches the input, prints a JSON report.

```bash
uv run --script ${CLAUDE_PLUGIN_ROOT}/scripts/convert_raw.py <input> [-o <dir>] [--name <stem>] \
  [--listen opus|mp3|none] [--keep-stereo] [--mono-threshold 40] [--title "<title>"]
```

This is the archive step, separate from `preprocess-audio`. Run it first and keep the FLAC as the source of truth.
Then preprocess or EQ copies of it for ASR or for listening. Never preprocess the master itself.

## What it does

| Step | Rule |
|---|---|
| Channels | Measures side (L-R) against mid (L+R) in three windows spread through the file. If side is 40 dB or more below mid, the stereo is dual mono, and it folds to `(L+R)/2`. Otherwise it keeps the channels. `--keep-stereo` never folds. |
| Sample rate | Kept. 44.1 or 48 kHz masters stay as they are, and you downsample only in derived copies. |
| Bit depth | Kept: 16-bit stays 16, 24-bit stays 24, and float sources go to 24-bit integer. |
| Codec | FLAC, compression level 8. Lossless, so it decodes to the same PCM as the folded input. |
| Listening copy | `opus` (default): mono 48 kbps, which is transparent for voice and about 0.35 MB/min. `mp3`: mono 96 kbps for older players. `none`: skip it. |
| Checks | Duration and sample count match the input. FLAC MD5 is reported (metaflac, else the MD5 of the decoded PCM). Peak, RMS, noise floor and samples at peak are reported, and `clipping_suspected` is set when the peak is above -0.1 dBFS with many samples there. |

Typical result for a phone voice note (16-bit, 44.1 kHz stereo dual mono): the FLAC master comes out at about
24% of the WAV, and the Opus copy at about 3%.

## Which file goes where

- **Dataset (e.g. Hugging Face audio):** the FLAC master. Add a lightly processed copy only if the dataset card
  says which file is which. ASR benchmarks need the unprocessed signal.
- **Git repo (GitHub caps files at 100 MB):** the listening copy, or an EQ'd/loudness-normalised copy from
  `preprocess-audio --preset archive`. Do not commit the master unless it is under the cap.
- **ASR upload:** a `preprocess-audio` copy (16 kHz mono). The master is wasted upload weight for a speech model.

## Recording advice to give from the report

- `folded_to_mono: true` means the recorder is set to stereo with one mic, so half the file was empty. Tell the
  user to switch the recorder to mono.
- If `peak_dbfs` is above -1 dBFS, the gain is near the top but fine for speech. If `clipping_suspected` is
  set, they should lower the input gain.
- On a phone, record mono, 44.1 or 48 kHz, 16-bit WAV for anything that may become a dataset or a benchmark.
  For everyday notes, record Opus or AAC mono at 32 to 64 kbps. 24-bit gains nothing on a phone mic.

Report: input size and format, master and copy sizes, whether it folded (and the measured dB gap), the check
results, and the recording advice from the report, if any.
