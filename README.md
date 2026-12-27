# BoloBetter AI

**Check Hindi and Hinglish captions by ear before publishing.** Compare a script with a voiceover, hear the words that differ and choose what goes into the subtitle file.

[Open the recorded demo](https://bolobetter-omega.vercel.app/) · [Watch the walkthrough](https://youtu.be/HF_s2Sgakb8) · [Concept film](https://youtu.be/2t2DeQECoAU)

Built solo by **Arpit Bhardwaj** for the [Sarvam Year-End Hackathon](https://www.sarvam.ai/year-end-hackathon), Beta Testers track.

## Try one caption in 30 seconds

The guided version in this checkout uses a **controlled test**. The Meghalaya recording and saved Saaras transcript are real. We deliberately changed one word in a copy of the transcript to make a script draft. The existing word alignment code locates the change. No new model review was requested.

1. Choose **Try the demo**, then **Play sample**. Hear the sentence from 4.713 to 6.603 seconds while the draft caption highlights each word.
2. Choose **Review the caption**. The draft says **धीरे** (slowly). The recording says **तेज़** (fast) at 5.746–6.039 seconds. Pick the wording you want viewers to see.
3. Select **Continue** and **Download subtitles**. The SRT file contains all 11 timed captions for your video editor. Go back and try the other word to compare exports.

| Cue 3 | Subtitle | Time |
| --- | --- | --- |
| Deliberately altered draft | मेघालय में नदियां **धीरे** बहती हैं। | `00:00:04,713 --> 00:00:06,603` |
| After choosing the recording | मेघालय में नदियां **तेज़** बहती हैं। | `00:00:04,713 --> 00:00:06,603` |

![BoloBetter start page showing a single word that changes a caption’s meaning](docs/bolobetter-ui.png)

[Mobile review](docs/bolobetter-mobile.png) · [Listening study and repeatable checks](docs/evaluation.md) · [Public upload feasibility and safety](docs/public-upload.md)

**More tools** opens the original spelling review, subtitle editor and Tamil translation, voice quality lab and evaluation report. The guided example leaves those decisions untouched. The hosted build may still open the earlier recorded example. To see the new walkthrough before release, run the local app below.

The static demo accepts no uploads and makes no live inference requests. Advanced decisions, saved Tamil edits and listening notes stay in this browser until you choose **More tools → Reset demo** or clear site data. Guided choices last only until you leave the walkthrough.

## What the Meghalaya recording revealed

| Stage | Evidence | Creator decision |
| --- | --- | --- |
| Saaras v4 | 25.896 s, 72/73 words matched after normalization, 1.37% WER | Listen to the flagged word before changing the caption. |
| Sarvam 105B | One spelling variant, classified with 95% confidence | Decide on the spelling. The confidence refers to the classification. |
| Voice Lab | The original and synthesized tracks both scored 1.37% WER. One unblinded listener scored them differently. | Evaluate flow, clarity and pronunciation separately. The comparison is too small to rank models. |
| Mayura | One batch lost cue boundaries. Six sentence requests preserved the grouped timing but two meanings shifted. | Review Tamil groups 2 and 3 for invented or changed claims. Edit and save before exporting. |

The public Report includes the recorded comparison separately from the current visitor's own rating. Public Tamil captions use a fixed translation of the reviewed Hindi script. Changing the spelling in the demo does not generate a new translation. Private synthesis settings and generated audio remain local.

## Phase 8 · Review one difference at a time

Listen to the highlighted word in context, then choose **Use script** or **Keep transcript**. The subtitle preview and review receipt update after each choice. Select the same choice again to undo. The transcript is an estimate of what was said. A difference alone cannot establish a pronunciation error.

- **Recorded demo.** The static site plays the existing Meghalaya recording and uses saved data. The guided draft deliberately changes तेज़ to धीरे. The separate spelling review uses नदियाँ and नदियां. Neither flow uploads audio or calls a model.
- **Local creator review.** Once a transcript is available, local rules flag changes to amounts, dates and negation. Timed word choices work without requesting an additional AI review. Missing words have no verified timing and are never inserted automatically. Export the SRT to keep your edits beyond the local session.
- **Offline evidence.** The [16 labeled examples](tests/fixtures/phase8_meaning_testset.json) exercise deterministic rules. For example, ₹15,000 versus ₹50,000 changes the amount, while तीन versus 3 represents the same number. These are authored test cases. The count describes test coverage and gives no estimate of model accuracy.
- **Prism status.** The optional local `POST /api/meaning-review` endpoint is disabled by default. Only mocked SDK responses were tested. No live Prism result, accuracy, cost or latency was verified. When explicitly enabled and requested, it can send script and transcript excerpts for up to eight differences, one request per difference with retries disabled. The model provides advice. The rules determine the severity and the creator decides which words to export.
- **Token Factory Second Opinion (Phase 9, local app only).** The optional local `POST /api/second-opinion` endpoint (`BOLOBETTER_TOKEN_FACTORY_ENABLED=false` by default) compares a single flagged script/transcript pair via Sarvam Token Factory `/v2/chat/completions` (`glm5.3-flash`, `max_retries=0`, `max_tokens=256`).
  - **Live verification record (two attempts kept distinct):** an initial call failed authentication due to a stale `SARVAM_API_KEY` in local `.env` (no output); after refreshing the key, **1** live call succeeded in **1,293.72 ms** returning `orthographic_variant`, suggested human review `keep_transcript`, and model confidence **0.95**, with **no auto-correction** (`auto_applied=False`).
  - **Scope & limitation:** `glm5.3-flash` is a **text-only** model and **did not evaluate audio**. Deterministic numeric, currency, date, and negation rules always take precedence, and one local call does not establish general accuracy. Excluded from the static Vercel site.

Run the focused checks offline with `.venv/bin/python -m pytest -q tests/test_meaning_prism_phase8.py tests/test_creator_choices.py`.

## Phase 10 · Dubbing Room (Content Studio, local-only)

The Dubbing Room is an optional creator workspace using Sarvam's [Content Studio Dubbing API](https://docs.sarvam.ai/creative/api/dubbing/overview). Select one source and one target language, one of 15 documented preset voices, and a 1–10 second consented single-speaker audio clip. Original and dubbed SRT timings are independent; review the translation and voice delivery before publishing. The workflow is disabled by default (`BOLOBETTER_DUBBING_ENABLED=false`), has one-job reservation across sessions in the running local process, bounded status and export polling, and no automatic create/start retries. Public Vercel remains recorded-only for dubbing.

**Live verification, 27 December 2026:** one 7.00-second authorized Hindi excerpt of the public Meghalaya sample was dubbed to English using Ishita (normal pace, no cloning). The same job produced a valid 7.00-second stereo WAV (44.1 kHz, 24-bit) and two SRT cues. Measured elapsed time 16.54 s; initial start response was ambiguous but status-only recovery confirmed the queued job and retrieved both exports, without a second create or start. Human listening review is required. This is one example, not a general quality benchmark. The full output, signed links, credentials and job identifier remain gitignored.

## Day 2 Creator Benchmark (Sarvam's latest TTS model)

Tested three creator edge-case categories in `hi-IN` (`22,050 Hz` mono WAV) using one single-request call per case (`max_retries=0`, `90 s` timeout, zero chained STT/LLM/translation calls):

| Test Case | Voice Profile | Chars | Measured Latency | Audio Duration | Status / Warnings | Qualitative Human Observation |
| --- | --- | ---: | ---: | ---: | --- | --- |
| Numbers, Dates & Currency | Hindi news preset | 131 | 3,091.64 ms | 11.04 s | HTTP 200 · 0 warnings | Audio satisfactory (unblinded; no numeric score) |
| Hindi / Hinglish Mix | Hinglish conversational preset | 137 | 3,047.38 ms | 10.48 s | HTTP 200 · 0 warnings | Audio satisfactory (unblinded; no numeric score) |
| Proper Names & Places | Hindi documentary preset | 121 | 1,839.88 ms | 10.16 s | HTTP 200 · 0 warnings | Pronunciation satisfactory (unblinded; no numeric score) |
| **Total (3 calls, 0 retries)** | **Single-chunk requests** | **389** | **7,978.90 ms** | **31.68 s** | **All HTTP 200 · 0** | Raw WAVs, voice IDs, request IDs & billing kept offline |

- **Limitations:** Three short prompts evaluated qualitatively by one unblinded listener cannot establish universal voice quality, long-form stability, or a model ranking. Numeric 1–5 ratings remain blank rather than fabricated, and private identifiers, raw beta audio, request IDs, and billing usage stay offline for authorized organizer review.
- **Takeaway for creators:** Mixed Hinglish, numbers/dates/currency, and Indian proper names synthesized cleanly without splitting (`<= 500` chars) or API warnings; BoloBetter keeps text-alignment WER separate from human playback checks so orthographic/number formatting variants are never mislabeled as speech errors. See [Listening study and repeatable checks](docs/evaluation.md) and the **Evaluation Report** tab in the app.

## Document AI 1-page PDF script import (local app only)

The **local** FastAPI app adds an optional **Or import script from a 1-page PDF** drawer powered by Sarvam Document AI Parse (`max_retries=0`, bounded polling, unavailable in the static Vercel site):

- **Server-side 1-page guard & editable preview:** Before any SDK call, pure-Python structural validation checks the `%PDF-` signature, trailer/`startxref` integrity, absence of `/Encrypt`, and exact `/Pages` tree count — rejecting malformed, encrypted, or multi-page (`> 1` page) PDFs locally. Extracted text opens in an editable preview box before the creator applies it to the script field.
- **Single-page benchmark (one test PDF):** Tested once locally (`hi-IN`) on one original, non-sensitive single-page Hindi/Hinglish creator script PDF: **72/72 spoken words**, **380/380 whitespace-normalized body characters**, **4/4 body paragraphs** extracted, **header and page-number/footer chrome excluded** (2 blocks), job **completed in 8.42 seconds**.
- **Scope limitation:** These results come from **one** clean single-page test PDF only and do **not** constitute a general accuracy claim for scanned PDFs, dense tables, or handwritten documents. Job IDs, secrets, and billing records stay offline outside the repository.

## Sarvam Dictate voice-to-script drafting (local app only)

The **local** FastAPI app adds an optional **Or draft script from voice** drawer (`POST /api/script/dictate`) inside the script upload workflow, powered by Sarvam Dictate (`client.dictate.transcribe`, `max_retries=0`, excluded from the static Vercel demo):

- **Pre-call checks & separate raw-vs-cleaned workflow:** Validates audio bounds locally (`<= 30 s`, `<= 25 MiB`) alongside `language_code`, `mode`, `style.preset`, and optional custom vocabulary before any SDK request. Displays the **original spoken transcript** alongside an **editable cleaned draft preview**, never modifies the creator's main script until clicked (**Apply draft to script** / **Use original transcript** / **Discard draft**), and clearly states Dictate is for drafting text only — not timed subtitles or pronunciation checks (`Saaras v4` handles word-timestamped alignment separately).
- **Verified local creator check (public-safe summary):** **1** successful request (`hi-IN`, `codemix`, `clean` preset) on a **9.6 s** clip: **20 words** drafted in **706.33 ms** with **0 retries**, **0 warnings**, and **1 custom-vocabulary correction**.
- **Privacy & scope limitation:** Results are from **one** short creator voice clip only and do **not** constitute a general accuracy claim. The creator's voice recording, full transcript text, request ID, and billing details remain private and gitignored.

## Run the full application locally

```bash
git clone https://github.com/arpitb496-cpu/BoloBetter.git
cd BoloBetter
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
.venv/bin/python -m bolobetter.main
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) and select **Try the demo**. The example, listening controls and Hindi decisions need no API key. Keep the server on loopback.

For live use, create a local `.env` from `.env.example` only if one does not already exist. Set `SARVAM_API_KEY` privately and restart. Confirm credits and [provider retention](https://docs.sarvam.ai/api/platform/data-retention) before use. Leave optional synthesis settings unset unless authorized.

1. Select **Check my own audio** or **Studio menu → Audio upload · PDF · Dictate**. Paste up to 3,000 characters — or use **Or import script from a 1-page PDF** / **Or draft script from voice** (**live in the local app only**) — and select an audio clip up to 30 seconds and 25 MiB. Preview it locally. Hindi is the default. Select the code-mixed mode when appropriate.
2. Confirm permission and select **Transcribe & compare** to send the audio to Saaras once. The intended script is compared locally. **Ask Sarvam 105B** is a separate, optional metered action that shares the text for review. Synthesis, back-transcription and translation can each consume additional credits.
3. Use **More tools → Clear session** to remove the local server session. The server uses bounded process memory. A server restart loses it. Clearing this session cannot remove provider data or downloaded files.

## Verify offline

```bash
.venv/bin/python -m pytest -q
# 95 offline tests using local fixtures and mocked clients
```

For the optional browser checks, use Playwright for Python and an installed Chrome browser. With the local server running in another terminal, execute the following in the checkout.

```bash
.venv/bin/python -m pip install playwright
BOLO_CHECK_ENTRY=1 .venv/bin/python -m tests.browser_review
```

The browser checks serve `public/` on loopback and test multipart uploads in a separate FastAPI app with fixture clients. The optional port 8000 check permits only recorded-demo actions. The suite checks desktop and mobile widths, both guided exports, timed word highlighting, waveform playback, decisions, refresh, SRT contents, Tamil draft preservation, report downloads and clearing state. Screenshots go to the ignored `.day2-review/` folder. Omit `BOLO_CHECK_ENTRY` to skip the existing server.

## Implementation & evidence

<details>
<summary><strong>Detailed feature list (Phases 1–6)</strong></summary>

- **Sarvam Dictate Voice-to-Script Drafting (`POST /api/script/dictate`, local app only):**
  - Enforces local audio validation (`<= 30 s`, `<= 25 MiB`), option checks (`or-IN` vs `od-IN`, presets, vocabulary deduplication), and explicit consent (`max_retries=0`) before calling `client.dictate.transcribe`
  - Preserves unmodified `raw_transcript` separately from editable `cleaned_transcript` (`Apply draft to script` / `Use original transcript` / `Discard draft`), surfaces degraded/empty responses honestly without inventing text, and distinguishes text drafting from `saaras:v4` word-timestamp alignment

- **Document AI PDF Script Import (`POST /api/script/import-pdf`, local app only):**
  - Enforces a strict **1-page limit** (`MAX_LOCAL_PDF_PAGES = 1`), `%PDF-` header, cross-reference integrity, and non-encrypted status locally before any SDK call
  - Submits single-page PDFs with explicit metered consent (`max_retries=0`, bounded polling, `od-IN` language validation) and filters layout chrome (`header`, `footer`, `page-number`) in reading order
  - Displays an **editable extracted-text preview** (`Apply to script` / `Discard preview`) before touching the creator's main script input
- **Hindi & Multilingual Speech-to-Text (`saaras:v4` REST)** with `timestamp_granularity="word"` for audio clips up to 30 seconds across the 23 documented REST codes + `unknown` auto-detect (`hi-IN` and `en-IN` live-verified; regional Indic languages documented and/or fixture-verified; `or-IN` explicitly rejected in favor of `od-IN`).
- **Unicode & Punctuation Normalization + Word-Level Edit Distance (WER)** highlighting potential `missing`, `extra`, and `changed` words with real spoken timestamps.
- **Sarvam 105B Structured Mismatch Review (`sarvam-105b`)** using JSON validation to classify each mismatch as:
  - `orthographic_variant` (e.g., `नदियाँ` vs `नदियां` chandrabindu/anusvara spelling differences)
  - `possible_transcription_mistake`
  - `possible_genuinely_changed_word`
  Includes a concise Hindi explanation, optional caption correction, and confidence/uncertainty note — never claiming confirmed pronunciation errors from ASR alone.
- **Accept / Reject & Corrected SRT Export** preserving verified `saaras:v4` word timestamps without fabricating timing for omitted words.
- **Phase 3 · Voice Quality Lab** comparing existing Hindi narration (Track A) side-by-side against the privately configured synthesis model (Track B):
  - Synchronized A/B playback (Track A vs Track B switch, sequential A → B comparison, shared scrubber, HTTP `Range 206` seeking)
  - Real measured synthesis latency (`ms`), duration delta, and optional `saaras:v4` word-level transcript verification
  - Clear distinction between word/orthographic mismatches and genuine spoken pronunciation issues
  - Built-in evaluation prompts covering Hindi narration, Hindi/Hinglish code-mixing, numbers/dates/currency, and proper names
  - Human scorecard (1–5 ratings for Naturalness, Clarity, and Pronunciation + JSON report export)
- **Phase 4 · Multilingual Caption Studio** translating corrected, human-approved SRT captions into Indian languages while keeping cue timestamps verbatim:
  - Enforces official `mayura:v1` (`11` core languages + `auto`, `<= 1000` chars/call, style & `output_script` support) vs `sarvam-translate:v1` (`23` languages, `<= 2000` chars/call, `formal` mode only, explicit source language required, `output_script` unsupported)
  - Blocks unapproved pending Phase 2 mismatches by default (with explicit user opt-in if partial override is desired)
  - Supports two explicit translation modes:
    - **Cue-by-cue (`translation_unit="cue"`)**: preserves exact `1:1` SRT cue blocks and verbatim timestamps (`allow_per_cue_fallback=False` by default to avoid unexpected extra calls if `mayura:v1` flattens newlines)
    - **Sentence-aware (`translation_unit="sentence"`)**: merges adjacent split cues into complete sentences using original `first start → last end` timestamps, keeping the original cue SRT untouched while sending 1 request per sentence group
  - Keeps machine-translated cues explicitly labeled **Human Review Required** and human-editable (`PUT /api/caption-studio/cues`) while preserving `HH:MM:SS,mmm --> HH:MM:SS,mmm` cue timestamps verbatim on export
  - Displays honest verification badges per API (`Live Verified`, `Fixture Verified`, `Documented (Untested)`, `Unsupported`), verified TTS language/voice compatibility notes (marking extended Indic languages as text/SRT-only), and `od-IN` vs `or-IN` enforcement
- **Local session storage** using `HttpOnly` session cookies (`bolobetter_session`), `Cache-Control: no-store`, bounded in-memory TTL storage, and a `Clear Session` control — the user's own browser can fetch its audio and transcript with the session cookie.

</details>

<details>
<summary><strong>Live translation experiment and limitations</strong></summary>

- **Cue-by-Cue Batching Finding (`1` call, `327` input chars, `2083.28 ms`, req `20261225_5aa2fbe1-dd94-4872-bae8-28185db68cc0`)**: Sending all `11` Hindi cues joined by `\n` to `mayura:v1` (`formal`) returned `1` flattened continuous paragraph (`1` non-empty line for `11` cues). BoloBetter's strict `allow_per_cue_fallback=False` default halted cleanly (`HTTP 422`) after `1` call without silently charging 11 per-cue fallback requests.
- **Sentence-Aware Live Verification (`6` calls, `322` input chars, `8592.06 ms` total)**:
  - Merged adjacent split cues into `6` complete-sentence blocks (`[1,2]`, `[3]`, `[4,5]`, `[6,7]`, `[8,9,10]`, `[11]`; Cues 8–10 merged because Cue 9 ended mid-sentence at `पुल`) while keeping the original `11`-cue SRT unchanged (`00:00:00,074` → `00:00:25,788`).
  - Verified all `6` translated Tamil SRT cue timestamps equaled each group's exact `(first_start, last_end)` with monotonic non-overlapping timing (`start_ms <= end_ms`, `prev_end_ms <= curr_start_ms`) and downloaded a valid 6-cue `bolobetter-captions-ta-IN.srt` file (`ta-IN` `translate_status` marked `live_verified`; all untested/fixture languages remain `fixture_verified` or `documented_untested`).
- **Observed Translation Meaning Errors (Why Human Review Is Required)**:
  - Cue group `[3]` (`मेघालय में नदियाँ तेज़ बहती हैं।`) was translated as `"மேகாலயாவில் இந்தியாவிலேயே மிக வேகமாகப் பாயும் ஆறுகள் உள்ளன."` — erroneously adding `"fastest in India"`, an unstated claim not present in the source Hindi.
  - Cue group `[4, 5]` (`खासी समुदाय ने रबर के पेड़ों की जड़ों को नदी के पार बढ़ने की दिशा दी।`) was translated as `"ரப்பர் மரங்களை நடுவதில் காசி சமூகத்தினர் முன்னணியில் இருந்தனர்."` — shifting meaning to `"leading in planting rubber trees"` instead of guiding living tree roots across the river.
  - Because neural translation can alter factual meaning even when timing matches, BoloBetter keeps all translated cues human-editable and labels machine-translated SRT output as requiring human review before publishing.

</details>

<details>
<summary><strong>Sarvam API errors and safe handling</strong></summary>

BoloBetter maps Sarvam AI SDK errors (`ApiError`) to sanitized HTTP responses (never exposing request headers or `SARVAM_API_KEY`):

| HTTP Status | Sarvam Error Code | Cause & Handling |
| :--- | :--- | :--- |
| `400` | `invalid_request_error` | Invalid form fields, unsupported audio codec/duration (`> 30s`), unsupported language code (e.g., `or-IN` instead of `od-IN`), or invalid translate/TTS parameters. Fix inputs before retrying. |
| `401` / `403` | `unauthorized` / `forbidden` | Missing, expired, or invalid `SARVAM_API_KEY` in backend `.env`. Verify credentials before retrying. |
| `402` | `insufficient_quota_error` | Free/account credits exhausted (`dashboard.sarvam.ai`). Do not retry until credits are available. |
| `404` | `not_found_error` | Requested pronunciation dictionary ID (`dict_id`) or resource not found. |
| `422` | `unprocessable_entity_error` | Request violates Sarvam API validation rules or latest TTS model access is not enabled for the account. |
| `429` | `rate_limit_exceeded_error` | Rate limit or model capacity reached. Wait and retry respecting `Retry-After` if present. |
| `500` / `502` | `internal_server_error` | Upstream Sarvam server issue or invalid model structured JSON output. Confirm whether credits were consumed before another request. |
| `503` / `504` | `service_unavailable` / `gateway_timeout` | Upstream busy or synthesis timeout. Retry after `Retry-After` or split text into shorter chunks (`<= 500` chars). |

</details>

<details>
<summary><strong>Recorded Vercel demo setup</strong></summary>

For public sharing without exposing API keys, private beta models, or serverless in-memory sessions, BoloBetter ships an isolated static demo in [`public/`](public/) driven by [`vercel.json`](vercel.json) and [`.vercelignore`](.vercelignore):

- **Pure static assets only** (`framework: null`, `buildCommand: null`, `outputDirectory: "public"`) — zero Python serverless functions and zero backend session state.
- **Static recorded fixtures + audio seeking**: [`public/audio/meghalaya_sample.wav`](public/audio/meghalaya_sample.wav) is served with `Accept-Ranges: bytes` alongside pre-saved Hindi (`meghalaya_recorded_demo.json`) and Tamil sentence-aware (`meghalaya_tamil_sentence_demo.json`) fixtures.
- **Browser-local state**: Review decisions, `Corrected SRT` generation, Tamil cue edits, and `.srt` downloads run client-side in `localStorage` with `0` live Sarvam API calls.
- **Excluded from Vercel deploy**: `.vercelignore` excludes `.env`, `bolobetter/`, `tests/`, `verify_sarvam.py`, `docs/`, `README.md`, and Python configs.

#### Deploy on Vercel Hobby (Free Tier)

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

**Preview the recorded site locally**

From the project root, use the installed FastAPI static file server so the browser can seek directly to the flagged word.

```bash
.venv/bin/python -c 'import uvicorn; from fastapi.staticfiles import StaticFiles; uvicorn.run(StaticFiles(directory="public", html=True), host="127.0.0.1", port=4173)'
```

Open [the static demo](http://127.0.0.1:4173/). It serves only `public/` and supports HTTP byte ranges for audio.

</details>

---

<div align="center">

**BoloBetter AI** · Created for the Sarvam Year-End Hackathon, 2026.

[Live demo](https://bolobetter-omega.vercel.app/) · [Working walkthrough](https://youtu.be/HF_s2Sgakb8) · [Sarvam documentation](https://docs.sarvam.ai/)

</div>
