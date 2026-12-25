# BoloBetter AI

Hindi creator companion for comparing intended scripts against spoken narration and catching potential subtitle and pronunciation mismatches, built with the official Sarvam AI Python SDK (`sarvamai`).

## Phase 1 Features

- **Hindi & Hinglish Speech-to-Text (`saaras:v4`)** with `timestamp_granularity="word"` for audio files up to 30 seconds.
- **Unicode & Punctuation Normalization** (Unicode NFC, Devanagari danda/punctuation cleanup, Hinglish case-folding).
- **Word-Level Edit Distance & WER** highlighting potential `missing`, `extra`, and `changed` words with real word-level timestamps (treated as potential mismatches to review with audio, not proven pronunciation errors).
- **Observed Captions Export (SRT)** generated directly from observed spoken words and real timestamps.
- **Local Browser UI** with audio playback, click-to-seek word chips, live spoken-word highlighting, and side-by-side script comparison. `SARVAM_API_KEY` stays strictly on the Python backend.

## Setup

1. Activate the virtual environment and install dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Configure `.env` from `.env.example` with your existing Sarvam API key:

   ```bash
   cp .env.example .env
   ```

   Set `SARVAM_API_KEY` inside `.env`. Never commit `.env` or expose the key to the frontend.

## Run Fixture Tests

```bash
.venv/bin/pytest -v
```

## Run the Web UI

```bash
.venv/bin/python -m bolobetter.main
```

Then open http://127.0.0.1:8000 in your browser.
