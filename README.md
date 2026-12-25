# BoloBetter AI

Hindi creator companion for comparing intended scripts against spoken narration, reviewing potential mismatches with Sarvam 105B, evaluating Sarvam's latest TTS model side-by-side in the Voice Quality Lab, and translating human-approved SRT captions across Indian languages (`sarvamai`).

## Phase 1, 2, 3 & 4 Features

- **Hindi & Multilingual Speech-to-Text (`saaras:v4` REST)** with `timestamp_granularity="word"` for audio clips up to 30 seconds across the 23 documented REST codes + `unknown` auto-detect (`hi-IN` and `en-IN` live-verified; regional Indic languages documented and/or fixture-verified; `or-IN` explicitly rejected in favor of `od-IN`).
- **Unicode & Punctuation Normalization + Word-Level Edit Distance (WER)** highlighting potential `missing`, `extra`, and `changed` words with real spoken timestamps.
- **Sarvam 105B Structured Mismatch Review (`sarvam-105b`)** using JSON validation to classify each mismatch as:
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
- **Phase 4 · Multilingual Caption Studio** translating corrected, human-approved SRT captions into Indian languages while keeping cue timestamps verbatim:
  - Enforces official `mayura:v1` (`11` core languages + `auto`, `<= 1000` chars/call, style & `output_script` support) vs `sarvam-translate:v1` (`23` languages, `<= 2000` chars/call, `formal` mode only, explicit source language required, `output_script` unsupported)
  - Blocks unapproved pending Phase 2 mismatches by default (with explicit user opt-in if partial override is desired)
  - Supports two explicit translation modes:
    - **Cue-by-cue (`translation_unit="cue"`)**: preserves exact `1:1` SRT cue blocks and verbatim timestamps (`allow_per_cue_fallback=False` by default to avoid unexpected extra calls if `mayura:v1` flattens newlines)
    - **Sentence-aware (`translation_unit="sentence"`)**: merges adjacent split cues into complete sentences using original `first start → last end` timestamps, keeping the original cue SRT untouched while sending 1 request per sentence group
  - Keeps machine-translated cues explicitly labeled **Human Review Required** and human-editable (`PUT /api/caption-studio/cues`) while preserving `HH:MM:SS,mmm --> HH:MM:SS,mmm` cue timestamps verbatim on export
  - Displays honest verification badges per API (`Live Verified`, `Fixture Verified`, `Documented (Untested)`, `Unsupported`), verified TTS language/voice compatibility notes (marking extended Indic languages as text/SRT-only), and `od-IN` vs `or-IN` enforcement
- **Per-Session Privacy** using `HttpOnly` session cookies (`bolobetter_session`), `Cache-Control: no-store`, bounded in-memory TTL storage, and a `Clear Session` control — uploaded audio and transcripts are never exposed on global endpoints or leaked to the frontend.

## Phase 4 Live Test & Observed Findings (`mayura:v1`, `hi-IN` → `ta-IN`)

- **Cue-by-Cue Batching Finding (`1` call, `327` input chars, `2083.28 ms`, req `20261225_5aa2fbe1-dd94-4872-bae8-28185db68cc0`)**: Sending all `11` Hindi cues joined by `\n` to `mayura:v1` (`formal`) returned `1` flattened continuous paragraph (`1` non-empty line for `11` cues). BoloBetter's strict `allow_per_cue_fallback=False` default halted cleanly (`HTTP 422`) after `1` call without silently charging 11 per-cue fallback requests.
- **Sentence-Aware Live Verification (`6` calls, `322` input chars, `8592.06 ms` total)**:
  - Merged adjacent split cues into `6` complete-sentence blocks (`[1,2]`, `[3]`, `[4,5]`, `[6,7]`, `[8,9,10]`, `[11]`; Cues 8–10 merged because Cue 9 ended mid-sentence at `पुल`) while keeping the original `11`-cue SRT unchanged (`00:00:00,074` → `00:00:25,788`).
  - Verified all `6` translated Tamil SRT cue timestamps equaled each group's exact `(first_start, last_end)` with monotonic non-overlapping timing (`start_ms <= end_ms`, `prev_end_ms <= curr_start_ms`) and downloaded a valid 6-cue `bolobetter-captions-ta-IN.srt` file (`ta-IN` `translate_status` marked `live_verified`; all untested/fixture languages remain `fixture_verified` or `documented_untested`).
- **Observed Translation Meaning Errors (Why Human Review Is Required)**:
  - Cue group `[3]` (`मेघालय में नदियाँ तेज़ बहती हैं।`) was translated as `"மேகாலயாவில் இந்தியாவிலேயே மிக வேகமாகப் பாயும் ஆறுகள் உள்ளன."` — erroneously adding `"fastest in India"`, an unstated claim not present in the source Hindi.
  - Cue group `[4, 5]` (`खासी समुदाय ने रबर के पेड़ों की जड़ों को नदी के पार बढ़ने की दिशा दी।`) was translated as `"ரப்பர் மரங்களை நடுவதில் காசி சமூகத்தினர் முன்னணியில் இருந்தனர்."` — shifting meaning to `"leading in planting rubber trees"` instead of guiding living tree roots across the river.
  - Because neural translation can alter factual meaning even when timing matches, BoloBetter keeps all translated cues human-editable and labels machine-translated SRT output as requiring human review before publishing.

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
| `400` | `invalid_request_error` | Invalid form fields, unsupported audio codec/duration (`> 30s`), unsupported language code (e.g., `or-IN` instead of `od-IN`), or invalid translate/TTS parameters. Fix inputs before retrying. |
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

## Run the Local Full-Featured Web UI

```bash
.venv/bin/python -m bolobetter.main
```

Then open http://127.0.0.1:8000 in your browser for the full local FastAPI workflow (live `saaras:v4` uploads, Sarvam 105B mismatch review, Voice Quality Lab TTS synthesis, and live Multilingual Caption Studio).

## Public Static Demo Deployment (Vercel Free Hobby Plan)

For public sharing without exposing API keys, private beta models, or serverless in-memory sessions, BoloBetter ships an isolated static demo in [`public/`](public/) driven by [`vercel.json`](vercel.json) and [`.vercelignore`](.vercelignore):

- **Pure static assets only** (`framework: null`, `buildCommand: null`, `outputDirectory: "public"`) — zero Python serverless functions and zero backend session state.
- **Static recorded fixtures + audio seeking**: [`public/audio/meghalaya_sample.wav`](public/audio/meghalaya_sample.wav) is served with `Accept-Ranges: bytes` alongside pre-saved Hindi (`meghalaya_recorded_demo.json`) and Tamil sentence-aware (`meghalaya_tamil_sentence_demo.json`) fixtures.
- **Browser-local state**: Accept/Reject decisions, `Corrected SRT` generation, Tamil cue edits, and `.srt` downloads run client-side in `localStorage` with `0` live Sarvam API calls.
- **Excluded from Vercel deploy**: `.vercelignore` excludes `.env`, `bolobetter/`, `tests/`, `verify_sarvam.py`, and Python configs.

### Deploy on Vercel Hobby (Free Tier)

**Option A — GitHub Import in Vercel Dashboard (Recommended)**
1. Push your repository to GitHub (`main` branch).
2. In Vercel Dashboard (**Hobby** personal account), click **Add New → Project** and import your GitHub repository.
3. Verify project settings (auto-loaded from `vercel.json`):
   - **Framework Preset**: `Other`
   - **Root Directory**: `./`
   - **Build Command**: *(leave empty / override off)*
   - **Output Directory**: `public`
   - **Environment Variables**: **Do not add** `SARVAM_API_KEY`, `SARVAM_TTS_MODEL`, or any private credentials.
4. Click **Deploy**.

**Option B — Vercel CLI (Free Hobby Account)**
```bash
npx vercel login
npx vercel --prod
```
Accept default root (`./`), confirm settings from `vercel.json`, and do not configure any environment variables on Vercel.

**Local Preview of the Isolated Static Site (Optional)**
```bash
python3 -m http.server 4173 --directory public
```
*(For local `Accept-Ranges` byte-range seeking preview during testing, see `tests/` or deploy directly to Vercel CDN.)*
