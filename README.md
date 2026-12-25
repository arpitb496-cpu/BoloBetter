# BoloBetter AI

Hindi creator companion for comparing intended scripts against spoken narration, reviewing potential mismatches with Sarvam 105B, exporting verified-timestamp SRT captions, and evaluating Sarvam&#39;s latest TTS model side-by-side in the Voice Quality Lab (`sarvamai`).

## Phase 1, 2 & 3 Features

- **Hindi & Hinglish Speech-to-Text (`saaras:v4`)** with `timestamp_granularity="word"` for audio clips up to 30 seconds.
- **Unicode & Punctuation Normalization + Word-Level Edit Distance (WER)** highlighting potential `missing`, `extra`, and `changed` words with real spoken timestamps.
- **Sarvam 105B Structured Mismatch Review (`sarvam-105b`)** using `response_format` JSON Schema validation to classify each mismatch as:
  - `orthographic_variant` (e.g., `नदियाँ` vs `नदियां` chandrabindu/anusvara spelling differences)
  - `possible_transcription_mistake`
  - `possible_genuinely_changed_word`
  Includes a concise Hindi explanation, optional caption correction, and confidence/uncertainty note — never claiming confirmed pronunciation errors from ASR alone.
- **Accept / Reject & Corrected SRT Export** preserving verified `saaras:v4` word timestamps without fabricating timing for omitted words.
- **Phase 3 · Voice Quality Lab** comparing existing Hindi narration (Track A) side-by-side against Sarvam's latest TTS model (Track B, configured privately via `.env`):
  - Synchronized A/B playback (Track A vs Track B switch, sequential A → B comparison, shared scrubber, HTTP `Range 206` seeking)
  - Real measured synthesis latency (`ms`), duration delta, and optional `saaras:v4` word-level transcript verification
  - Clear distinction between word/orthographic mismatches and genuine spoken pronunciation issues
  - Built-in evaluation prompts covering Hindi narration, Hindi/Hinglish code-mixing, numbers/dates/currency, and proper names
  - Unfabricated human scorecard (1–5 ratings for Naturalness, Clarity, and Pronunciation + JSON report export)
- **Per-Session Privacy** using `HttpOnly` session cookies (`bolobetter_session`), `Cache-Control: no-store`, bounded in-memory TTL storage, and a `Clear Session` control — uploaded audio and transcripts are never exposed on global endpoints or leaked to the frontend.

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

   Set `SARVAM_API_KEY` and `SARVAM_TTS_MODEL` (plus optional `SARVAM_TTS_SPEAKER`) inside `.env`. Never commit `.env` or expose your key or private TTS model ID in code, UI, logs, or docs.

## Sarvam API Error Reference

BoloBetter maps Sarvam AI SDK errors (`ApiError`) to sanitized HTTP responses (never exposing request headers or `SARVAM_API_KEY`):

| HTTP Status | Sarvam Error Code | Cause & Handling |
| :--- | :--- | :--- |
| `400` | `invalid_request_error` | Invalid form fields, unsupported audio codec/duration (`> 30s`), or invalid parameters. Fix inputs before retrying. |
| `401` / `403` | `unauthorized` / `forbidden` | Missing, expired, or invalid `SARVAM_API_KEY` in backend `.env`. Verify credentials before retrying. |
| `402` | `insufficient_quota_error` | Free/account credits exhausted (`dashboard.sarvam.ai`). Do not retry until credits are available. |
| `404` | `not_found_error` | Requested pronunciation dictionary ID (`dict_id`) or resource not found. |
| `422` | `unprocessable_entity_error` | Request violates Sarvam API validation rules or latest TTS model access is not enabled for the account. |
| `429` | `rate_limit_exceeded_error` | Rate limit or model capacity reached. Wait and retry respecting `Retry-After` if present. |
| `500` / `502` | `internal_server_error` | Upstream Sarvam server issue or invalid model structured JSON output. Safe to retry later. |
| `503` / `504` | `service_unavailable` / `gateway_timeout` | Upstream busy or synthesis timeout. Retry after `Retry-After` or split text into shorter chunks (`<= 500` chars). |

## Run Fixture Tests

```bash
.venv/bin/python -m pytest -v
```

## Run the Web UI

```bash
.venv/bin/python -m bolobetter.main
```

Then open http://127.0.0.1:8000 in your browser.
