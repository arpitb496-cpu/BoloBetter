# Voice and caption evaluation

## What has been observed

The [public Hindi fixture](../public/fixtures/meghalaya_recorded_demo.json) and [public original](../public/audio/meghalaya_sample.wav) let a reviewer reproduce the caption decision without credentials. The voice comparison is a recorded observation. The synthesized audio and private settings stay local.

| One Meghalaya script | Original A | Synthesized B |
| --- | ---: | ---: |
| Duration | 25.896 s | 24.10 s |
| Synthesis latency | n/a | 2,561.4 ms |
| Back-transcription WER against script | 1.37% | 1.37% |
| Naturalness / clarity / pronunciation | 3 / 4 / 3 | 5 / 5 / 5 |

One listener knew the track identities. These scores describe this pair only. The B timing and latency are from one browser run. Equal word error rates do not establish equal pronunciation, and one listener cannot establish a model ranking.

For A, 72 of 73 reference words matched after normalization. At 5.314–5.712 s the script had **नदियाँ** and the transcript had **नदियां**. Sarvam 105B labeled the spelling difference an orthographic variant. Its 95% confidence pertains to that classification. Audio confirmation is a separate human judgment.

The [recorded Tamil run](../public/fixtures/meghalaya_tamil_sentence_demo.json) kept all six group boundaries but added an unsupported “fastest in India” claim in group 2 and shifted guiding roots across a river to planting rubber trees in group 3. Report meaning and timing separately. A bilingual reviewer must check all six before publication.

## Dec 28 protected Preview trial

In one authorized live test, Saaras v4 transcribed the first sentence of the Meghalaya recording from a 4.45 s WAV clip. The owner downloaded the Hindi and Tamil SRT files and independently verified the same cue timing in both exports.

| Subtitle | Text | SRT timing |
| --- | --- | --- |
| Hindi transcript | सोचो, एक ऐसा पुल जो बनाया नहीं गया, बल्कि उगाया गया। | `00:00:00,072 --> 00:00:04,222` |
| Tamil machine draft | கட்டப்பட்டிராத, ஆனால் வளர்ந்த ஒரு பாலத்தைக் கற்பனை செய்து பாருங்கள். | `00:00:00,072 --> 00:00:04,222` |

The ledger confirmed one transcription reservation and one translation reservation, with no retries. The observed balance fell by **0.14 existing credits** with **₹0 cash spent**. The shared timing lets an editor compare both lines against the same audio. A bilingual reviewer still needs to listen and check the meaning.

**Trial closed.** The grant was consumed and expired. The temporary key was revoked, temporary credentials were removed and both Preview flags were switched off. After the redeployment was ready at 14:59 IST, a fresh page showed the trial off with input disabled. The public six-cue Tamil demo remains a separate recorded example.

## Dec 28 Indus Cowork UI checklist

One authorized, private Indus Cowork chat used public-safe BoloBetter review facts only, without audio, scripts, files, connectors, search or external actions requested. Cowork returned a five-item advisory release checklist. It correctly distinguished the Hindi spelling variant from a confirmed pronunciation mistake, identified the controlled fast/slow change and previously observed Tamil meaning changes for human review, and recognized verification of the browser-local caption editor.

**Observed mistake:** Cowork labeled the protected Hindi-to-Tamil trial “Not tested” because it is now disabled, despite being given the completed prior test evidence. Human correction: the protected trial was tested successfully once and subsequently closed; its disabled status is not evidence that it was untested. The checklist is advisory and must be checked against the actual evidence before release.

This was one genuine Cowork UI task, not a reusable Cowork agent, Managed Agents API turn, or deployment. The experimental local Release Assistant remains disabled. No generalized accuracy claim or hackathon scoring claim follows from one checklist.

## Dec 28 Voice Agents Canvas simulation

One authorized, manually specified test scenario was run once in the provider's Voice Agents Canvas against the committed v1 configuration. The result was **1 passed, 0 failed**. The scenario asked whether a caption differing from the intended script proves a mispronunciation. The simulated answer was: “Um, actually, a transcript doesn’t prove how you pronounced a word, so you should listen to the audio and compare it with the subtitle before making any changes.”

**Observed limitation:** The simulation opened with a generic greeting (“Hi, I am Shubh calling from Sarvam…”) rather than the intended BoloBetter greeting. This mismatch needs separate investigation; it is not evidence of a successful greeting check or a fault proven to be in the test harness. No external tools were requested, and no phone call, real microphone audio, telephony, or confirmed live BoloBetter SDK session occurred. This was a Canvas simulation, not production integration or evidence of voice quality/general accuracy. The local Voice QA Coach remains disabled.

The published simulation rate was nominally ₹2 before GST; settled per-run usage was still pending immediately after the test. No payment was made. The observed immediate balance had not changed, which cannot establish that the simulation was free or the exact final billed amount.

## Same error rate, different stakes

| Comparison against the same saved words | Flagged difference | What a reviewer needs to decide |
| --- | --- | --- |
| Original intended script | नदियाँ / नदियां at 5.314–5.712 s | Which spelling fits the publication? |
| Controlled draft based on the saved transcript | धीरे / तेज़ at 5.746–6.039 s | Should a caption about fast-flowing rivers say they flow slowly? |

Both alignments have 72 of 73 normalized matches and a 1.37% word error rate. Only the second comparison reverses the meaning. This is a controlled regression test of alignment and caption editing. It supplies no evidence of a new speech recognition error, pronunciation mistake or model judgment.

Rebuild the [controlled fixture](../public/fixtures/meghalaya_contrast.json) offline with `.venv/bin/python -m bolobetter.controlled_example`. The builder starts from the saved transcript to isolate one change. It replaces the single तेज़ with धीरे in the draft, calls the production tokenizer and aligner on the original timed words, finds the containing subtitle and writes the two possible exports. The original recording, transcript, spelling case and 105B annotation stay unchanged. Check reproducibility with `.venv/bin/python -m pytest -q tests/test_public_demo_vercel.py`.

On **Try the demo**, play cue 3 and choose the recording. The downloaded subtitles should equal the original observed SRT. Go back and select the draft instead. The app should warn about the difference. Only that one word should change between the two files, with all 11 timing lines preserved.

## Repeat the original review without inference

1. Start from a fresh browser context. Select **More tools → Full transcript & review**. In a fresh local session load the recorded example there.
2. Listen in context from 4.814 to 6.212 s, then play the isolated word. Describe what you hear before expanding the model note.
3. Select **Use नदियाँ** and download the Hindi SRT. Select **Keep नदियां** and download again. Only cue 3 should change. Both files must have the same 11 timing lines. Inspect `00:00:04,713 --> 00:00:06,603`.
4. Open **More tools → Subtitle editor & translation**. Edit the two flagged Tamil groups with a fluent reviewer, save locally and compare all six export intervals with the recorded fixture. Changes to Hindi do not retranslate the recorded Tamil text.
5. Check the public Report export. A new browser rating for A belongs to the current user. The recorded A/B pair is separate. Do not pool either with synthetic fixture scores.

## Day 2 three-case creator benchmark (Sarvam's latest TTS model)

After the Meghalaya paired comparison, we ran three sequential single-request synthesis checks (`hi-IN`, `22,050 Hz` mono WAV, `max_retries=0`, `90 s` timeout, zero retries and zero chained STT/LLM/translation calls) covering creator scripts with numbers/dates/currency, Hindi-English code switching, and Indian/brand proper nouns.

| Test Case | Voice Profile | Chars | Measured Latency | Audio Duration | Status / Warnings | Qualitative Human Observation |
| --- | --- | ---: | ---: | ---: | --- | --- |
| Numbers, Dates & Currency | Hindi news preset | 131 | 3,091.64 ms | 11.04 s | HTTP 200 · 0 warnings | Audio satisfactory (unblinded; no numeric score) |
| Hindi / Hinglish Mix | Hinglish conversational preset | 137 | 3,047.38 ms | 10.48 s | HTTP 200 · 0 warnings | Audio satisfactory (unblinded; no numeric score) |
| Proper Names & Places | Hindi documentary preset | 121 | 1,839.88 ms | 10.16 s | HTTP 200 · 0 warnings | Pronunciation satisfactory (unblinded; no numeric score) |
| **Total (3 calls, 0 retries)** | **Single-chunk requests** | **389** | **7,978.90 ms** | **31.68 s** | **All HTTP 200 · 0** | Private identifiers, request IDs, WAVs & billing kept offline |

- **Methodology & evidence separation:** Automated HTTP status, warning counts, synthesis latency, and WAV duration were recorded programmatically and kept separate from human listening notes. Numeric 1–5 scores were intentionally left blank rather than invented.
- **Limitations:** These three short prompts evaluated by a single unblinded listener cannot generalize across long-form narration, noisy conditions, or unseen voices, and do not establish universal accuracy or rank models. Raw audio files, private voice/model IDs, request IDs, and account billing records remain strictly offline outside the repository for authorized organizer review.
- **Actionable feedback:** Single-chunk prompts (`<= 500` chars) handled dates, counts, currency, mixed Latin/Devanagari tokens, and proper nouns without warnings or truncation. The next evaluation step is running the blinded multi-listener protocol below paired with spoken human reference audio.

## Single-page Document AI PDF import check (local app only)

PDF script import via Sarvam Document AI Parse runs **only in the local FastAPI app** (it is excluded from the public static Vercel site). Before calling the SDK, the backend parses the PDF structure to enforce a **1-page limit** and reject malformed, encrypted, or multi-page uploads (`<= 20 MiB`, `max_retries=0`, bounded polling). Extracted text is placed into an **editable preview** so the creator can inspect or trim lines before applying them to the main script.

| Single-Page Test PDF (`hi-IN`) | Observed Result | Scope & Safeguards |
| --- | --- | --- |
| Status & end-to-end latency | `completed` in **8.42 s** (`max_retries=0`, bounded polls) | Live in **local app only** (absent from public static Vercel demo) |
| Spoken word coverage | **72 / 72** spoken words present | Computed against the known source text of one test PDF |
| Normalized body characters | **380 / 380** whitespace-normalized body characters | Soft intra-paragraph line wraps preserved cleanly in editable preview |
| Body paragraphs & chrome filter | **4 / 4** body paragraphs · **header & footer/page-number excluded** (2 blocks) | Filtered automatically by layout tag before creator preview |

- **Limitation:** This check covers **one** non-sensitive digitally rendered single-page Hindi/Hinglish PDF only and is **not** a general accuracy claim across scanned documents, complex tables, or multi-page PDFs. Job IDs, secrets, private beta assets, and billing data remain offline outside the repository.

## Voice-to-script drafting check via Sarvam Dictate (local app only)

Optional voice drafting runs **only in the local FastAPI app** via Sarvam Dictate (`POST /api/script/dictate`, excluded from the public static Vercel demo). Before any SDK call, the backend validates audio bounds (`<= 30 s`, `<= 25 MiB`), language/mode/preset options, and optional vocabulary entries (`max_retries=0`). The UI keeps the raw spoken transcript separate from the editable cleaned draft preview so the creator explicitly chooses **Apply**, **Use original**, or **Discard**, and labels drafting as text-only (no word timestamps or pronunciation verdicts).

| Creator Draft Check (`hi-IN · codemix · clean`) | Observed Result | Scope & Privacy Boundary |
| --- | --- | --- |
| Status & latency | `1` successful request in **706.33 ms** (`0` retries, `0` warnings) | Live in **local app only** (`public/` static demo isolated) |
| Clip duration & output count | **9.6 s** audio · **20 words** drafted | Drafting only; run `saaras:v4` separately for timed SRT cues |
| Custom vocabulary & preview guard | **1 custom-vocabulary correction** · raw vs. cleaned preview separated | Main script stays unchanged until creator clicks Apply |

- **Privacy & limitation:** Evidence reflects **one** local creator draft clip only and does **not** establish general dictation accuracy. The creator's voice recording, full transcript text, request ID, and billing details stay strictly private and gitignored outside the repository.

## Token Factory "Second Opinion" check (Phase 9, local app only)

The optional local `POST /api/second-opinion` endpoint is disabled by default (`BOLOBETTER_TOKEN_FACTORY_ENABLED=false`) and excluded from the public static Vercel site. It sends a bounded script/transcript excerpt (`<= 600` chars) for the currently selected mismatch to Sarvam Token Factory `/v2/chat/completions` (`glm5.3-flash`, `max_retries=0`, `max_tokens=256`), caches responses per mismatch index, and never applies automatic edits.

| Attempt | Status & Latency | Output & Decision | Scope & Limitation |
| --- | --- | --- | --- |
| Attempt 1 (stale `.env` key) | **Failed** (authentication error) | No model output | Stale `SARVAM_API_KEY` in local `.env` before key refresh |
| Attempt 2 (valid key) | **Succeeded** in **1,293.72 ms** (`0` retries) | `orthographic_variant` · `keep_transcript` · confidence **0.95** · **no auto-correction** | **Text-only comparison** (`glm5.3-flash` did **not** evaluate audio); deterministic numeric/date/negation rules take precedence |

- **Limitation:** This single local check verifies schema-validated advisory output and latency for one mismatch pair only; it does **not** evaluate spoken audio or establish general model accuracy.

## Content Studio Dubbing (Phase 10, local module)

One authorized public-demo narration excerpt was submitted to the documented Content Studio Dubbing pipeline (Hindi to English, Ishita preset, normal pace, single speaker, cloning and editor flow disabled; 7.00 seconds input). The locally invoked pipeline successfully created a job. Its start response was ambiguous; a read-only check confirmed `queued` and the status-only recovery path returned both audio and SRT exports from the **same** job. No repeated create or start occurred.

| Observation | Actual result |
| --- | --- |
| Source / returned audio duration | 7.00 s / 7.00 s |
| Output WAV | 44.1 kHz, stereo, 24-bit PCM |
| Generated subtitle cues | 2, separate dubbed timeline |
| Elapsed time | 16.54 s from initial job creation through recovery and downloads |
| Job count | 1; no duplicate creation or start |

The output text was inspected for meaning; no independent listener rating or corpus-level translation accuracy has been measured. Original and dubbed subtitle timestamps remain separate, and human review is required. Live calls used the local backend module; the browser UI was independently verified with offline/mocked states. The public static demo does not expose the live Dubbing API. The raw audio, complete transcript, job identifier, signed URLs and billing details are not committed.

## Extended listening study protocol (for blinded multi-listener follow-up)

Use the versioned scripts from [the Voice Lab suite](../bolobetter/voice_lab_suite.py). The local preset buttons load text. Generating or verifying a track consumes credits and is outside the offline check. Obtain permission, confirm available credits and agree on each call before running. Start with the existing pair if both tracks are available privately.

| Case ID | Listen for | How to distinguish a problem |
| --- | --- | --- |
| `meghalaya_hindi` | नदियाँ, गाँव, तेज़ and खासी | Keep spelling-only differences separate from missing syllables. Mark uncertainty when audio is ambiguous. |
| `hindi_hinglish_mix` | “creator workflow”, “AI pipeline”, “30 seconds” | Record abrupt pauses or wrong emphasis at switches. Transliteration alone is a text variant. |
| `numbers_dates_currency` | 15 August 2026, 9 a.m., 2,450, 30, 120 and ₹500 | Derive the spoken values before checking digits. Flag a changed amount or date as a meaning error. |
| `proper_names_places` | वाराणसी, मेघालय, चेरापूंजी, रवींद्रनाथ टैगोर and BoloBetter Studio | Agree on acceptable regional variants with a fluent reviewer in advance. Record exact syllable and time for any suspected change. |

1. Record an authorized human reading of the identical script under 30 seconds per case. Keep source files and private run configuration outside the repository. Record case ID, script revision, language, pace, sample rate, date, actual call count, measured latency and duration. Exclude truncated or unmatched pairs and log the reason.
2. Keep playback device and volume constant. Have a facilitator hide model identities, alternate A-first and B-first across listeners and prompts, and record the actual order. If the creator listens alone with labeled tracks, mark the session unblinded. Do not describe it as blind.
3. First listen without captions. Ask for independent 1–5 ratings of naturalness (flow), clarity (intelligibility) and pronunciation (target words). Use 1 for frequent problems, 3 for understandable with noticeable issues and 5 for no issue heard. Leave an unassessed dimension blank. Permit ties.
4. Reveal the intended text and replay flagged regions. Record timestamp, heard text, intended text and one of spelling/script variant, suspected ASR substitution, audible word change, pronunciation concern or uncertain. Record any evidence for the classification. Verify names and quantities separately. Resolve disagreements with a second listener where possible, otherwise retain uncertainty.
5. Only after scoring, compare raw WER = (substitutions + deletions + insertions) / reference words. Report raw counts, value errors, human ratings per dimension, sample size, number of listeners, order and missing data. Never convert WER into pronunciation accuracy. Report a median or range only across comparable runs.

### Blank observation row

| Case / revision | Listener and order | Blind? | Track | Naturalness | Clarity | Pronunciation | Time and heard text | Classification and rationale | Caption action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | |

The public report may contain only consented, anonymized observations and aggregate timing. Keep raw ratings with personal notes, identifiers, private model details and generated audio out of public assets.
