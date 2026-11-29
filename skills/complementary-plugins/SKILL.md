---
name: complementary-plugins
description: List and install plugins that complement transcription-pipeline: text-transformations (275 reshape prompts), audio-production, audio-voice-id, text-corpus-analysis, voicenotes.
---

# Complementary plugins

Plugins that split a job with `transcription-pipeline` or hand work to and from it.

| Plugin | Marketplace | What it adds | Repo |
|--------|-------------|--------------|------|
| `text-transformations` | `danielrosehill` | 275 text-transformation prompts (email, minutes, SOP, JSON/CSV/.ics, tone shifts, Hebrew); `reshape-transcript` reads its library | https://github.com/danielrosehill/Text-Transformations |
| `audio-production` | `danielrosehill` | Audio production — normalize, VAD, transcribe, diarize, podcast assembly, with engineering/podcast/transcript variants | https://github.com/danielrosehill/Claude-Audio-Production-Plugin |
| `audio-voice-id` | `danielrosehill` | Speaker diarization, voice enrollment, and identification for audio files — builds a local voiceprint library with optional cloud replication | https://github.com/danielrosehill/audio-voice-id-plugin |
| `text-corpus-analysis` | `danielrosehill` | Skills for analyzing large text corpora — topic modeling (BERTopic with temporal evolution), NER, categorization into fixed taxonomies, bottom-up… | https://github.com/danielrosehill/Claude-Text-Corpus-Analysis-Plugin |
| `voicenotes` | `danielrosehill` | Voicenotes.com: search, read, create | https://github.com/danielrosehill/Voicenotes-Plugin |

## Procedure

1. Show the table above. Mark any plugin already installed (`claude plugins list`).
2. For each one the user wants, install it:
   ```bash
   claude plugins marketplace add danielrosehill/Claude-Code-Plugins   # once per machine
   claude plugins install text-transformations@danielrosehill
   claude plugins install audio-production@danielrosehill
   claude plugins install audio-voice-id@danielrosehill
   claude plugins install text-corpus-analysis@danielrosehill
   claude plugins install voicenotes@danielrosehill
   ```
3. If the user's setup discovers skills on demand instead of installing plugins (a skills catalogue or
   gateway), say so and don't install: search the catalogue for the plugin name instead.

## How they fit

- transcription-pipeline produces the clean transcript, text-transformations supplies the prompts `reshape-transcript` turns it into an email, minutes, a plan or structured data.
- audio-production cleans and assembles the audio, transcription-pipeline transcribes it.
- audio-voice-id enrols voiceprints, transcription-pipeline uses them to label speakers.
- voicenotes exports recordings from Voicenotes.com, transcription-pipeline transcribes and reshapes them.
- transcription-pipeline produces clean text, text-corpus-analysis runs topic modelling on the corpus.
