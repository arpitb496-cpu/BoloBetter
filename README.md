<div align="center">

# BoloBetter AI
### The Listening Room

**Catch the wrong word before you publish.**<br>
A Hindi and Hinglish voiceover quality and subtitle studio for Indian creators.

[Try the recorded demo](https://bolobetter-omega.vercel.app/) · [60-second judge guide](docs/judge-guide.md) · [Own captions](https://bolobetter-omega.vercel.app/#create) · [Studio evidence](https://bolobetter-omega.vercel.app/#evidence) · [Watch the walkthrough](https://youtu.be/HF_s2Sgakb8) · [Concept film](https://youtu.be/2t2DeQECoAU)

Built solo by **Arpit Bhardwaj** · [Sarvam Year-End Hackathon](https://www.sarvam.ai/year-end-hackathon) · Beta Testers track

**Browser caption editor and recorded workflows** · Desktop and mobile · Human review before publishing

</div>

[![BoloBetter Listening Room — Catch the wrong word](docs/bolobetter-ui.png)](https://bolobetter-omega.vercel.app/)

A word can change a whole story. Automated transcripts and translations can look correct while changing a number, a date, a negation or the meaning of a sentence. BoloBetter connects the written script to the actual sound so a creator can hear a flagged word, make a choice and export subtitles with verified timing.

## Check your own captions

Open [Check my own audio](https://bolobetter-omega.vercel.app/#create) for the browser editor, or serve this checkout with `python3 -m http.server 8080 --bind 127.0.0.1 --directory public` and open [the local editor](http://127.0.0.1:8080/#create).

**Open practice kit** loads the recording, matching captions and intended script in one tap. Play cue 3 and decide which spelling to keep. For manual import, [download the ZIP](public/practice/meghalaya-practice-kit.zip), unzip it and choose `meghalaya_sample.wav` and `meghalaya_original.srt`. You can also paste the text from `meghalaya_intended.txt`. The 25.896 s recording has 11 cues ending at 25.788 s. Export without editing to reproduce the original SRT exactly.

1. Choose a permissioned WAV or MP3 (0.1 seconds to 10 minutes, up to 25 MiB). For longer audio, use MP3 or mono WAV. Paste your script, import an SRT from that same recording (UTF-8, up to 64 KiB), paste a transcript, or supply both script and captions.
2. Choose recording and subtitle languages (23 documented Sarvam Translate language labels plus Other for manual text). Bring a human/external translation in the target language if the pair differs. **Review captions** compares supplied texts only for same-language review; different-language tracks do not receive word-error highlights. Listen to each cue, use the script wording, keep the original or edit freely in any language. Change times by hand or set them from the playhead.
3. Download subtitles or save a JSON summary with counts and duration. **Clear session** or reload to discard the tab’s work. Save edits before leaving. Downloads remain on your device.

**Timing and limits.** Imported SRT times retain millisecond precision unless edited. Plain text gets evenly spaced draft times, with long lines split at word boundaries. Adjust them by ear. The editor rejects out-of-order, overlapping, empty and out-of-range cues. Each track can contain 24,000 characters and 1,800 words, with up to 300 captions of 800 characters each. Use plain text without markup.

**Privacy and interpretation.** The editor uses a local media URL and holds work in memory. It sends no files or text and makes no speech, translation or generation calls. Highlights compare whitespace-separated words after Unicode normalization, including differences in case and punctuation. Suggested boundaries can be wrong, especially with repeated words or scripts without spaces. Listen to confirm. The separate gated speech check receives no editor inputs.

## 01 — Try it in 30 seconds

1. Open the [recorded demo](https://bolobetter-omega.vercel.app/) and select **Try recorded demo**.
2. Play the highlighted sentence from the Meghalaya recording. Select **Review the word** and compare the draft with the recording.
3. Choose **तेज़ (fast)** instead of **धीरे (slowly)**, preview subtitles, then download the 11-cue Hindi SRT.

| Controlled example | Subtitle | Original timing |
| --- | --- | --- |
| Deliberately altered draft | मेघालय में नदियां **धीरे** बहती हैं। | 00:00:04,713 → 00:00:06,603 |
| After choosing the recording | मेघालय में नदियां **तेज़** बहती हैं। | 00:00:04,713 → 00:00:06,603 |

![Guided listen-and-review flow with highlighted words and the recording selected](docs/listening-room-guided-review.png)

This is a **controlled alignment test**. We changed one word in a copy of the script and realigned the saved Saaras transcript locally. The original recording is unchanged. There was no new model call. Both downloads keep all 11 timing lines. The draft retains the mismatch and is labelled accordingly.

**After downloading**, choose **Open caption editor** → **Open practice kit** to compare the original script and captions. After **Download SRT**, choose **Studio evidence** to inspect the recorded results. The practice kit starts from the original captions, independent of your guided choice.

You can also go straight from the guided download to **Check the original spelling**, **Tamil captions**, **All demos** or **Listening Room**.

### Browse the recorded collection

Open [the recorded collection](https://bolobetter-omega.vercel.app/#collection) or choose **Browse demos** on the public start screen. To run only the static files offline, serve `public/` locally and use `/#collection`.

| Track | Try it | What the evidence supports |
| --- | --- | --- |
| A1 · Changed word | Listen for **तेज़** at 5.746–6.039 s, choose a word and download Hindi subtitles. | A deliberate change in the script can reverse the meaning. |
| A2 · Spelling | Replay **नदियाँ / नदियां** in context and choose a spelling. | The saved 105B review describes an orthographic difference. Transcription alone cannot establish pronunciation. |
| B1 · Tamil captions | Jump to cues 02 and 03, check the Hindi, edit and save before downloading. | Two meaning shifts need human review. All six sentence boundaries remain fixed. |
| B2 · Narration | Listen to the original and record your own rating in this browser. | The report includes one unblinded comparison. Synthesized audio stays private. |

These four tasks use **one authorized Meghalaya recording**. Session notes distinguish saved measurements from local-only and experimental tools. The public collection needs no account, client credentials or inference. The separate custom-upload gate stays disabled by default. The local app retains its own upload workflow.

### Inspect Studio Evidence

Open **Studio menu → Studio evidence · Recorded** or [the evidence ledger](https://bolobetter-omega.vercel.app/#evidence). Filter the eight session records into public recorded workflows, one-off local measurements, and offline/gated boundaries. The Control Room card distinguishes separate Cowork UI and Voice Agents Canvas observations from the unverified local adapters. Expand each record to inspect the method and limitations. The Document AI, Dictate, Token Factory and Dubbing cards expose only already-published aggregate metrics; they do not run a live request. The Dubbing Room screenshot is the actual disabled local interface, not footage of the successful job. Private recordings, transcripts, credentials and job identifiers are not included.

## 02 — Inside the studio

The Listening Room uses a vinyl-inspired interface, synchronized audio playback, highlighted words and distinct workspaces. No account or API key is required for the recorded demo.

<table>
<tr>
<td width="50%"><b>Script Review</b><br><img src="docs/listening-room-script-review.png" alt="Script Review with timed waveform, spelling choices and subtitle export"></td>
<td width="50%"><b>Voice Quality Lab</b><br><img src="docs/listening-room-voice-lab.png" alt="Voice Quality Lab with playback monitor and recorded metrics"></td>
</tr>
<tr>
<td width="50%"><b>Recorded Hindi→Tamil Caption Studio</b><br><img src="docs/listening-room-tamil-captions.png" alt="Tamil caption editor with side-by-side Hindi source and editable Tamil timing groups"></td>
<td width="50%"><b>Evaluation Report</b><br><img src="docs/listening-room-report.png" alt="Evaluation Report with 72 of 73 words matched and recorded metrics"></td>
</tr>
</table>

<table>
<tr>
<td width="70%"><b>Dubbing Room · local app only</b><br><img src="docs/listening-room-dubbing-local.png" alt="Local Dubbing Room with upload, voice and language choices and disabled default state"><br><sub>Actual local interface with dubbing disabled. No live request made in this screenshot.</sub></td>
<td width="30%"><b>Mobile review</b><br><img src="docs/bolobetter-mobile.png" alt="Script Review on a 390 pixel mobile screen"></td>
</tr>
</table>

<b>Pre-publish Control Room · local app only</b><br>
<img src="docs/listening-room-control-room-local.png" alt="Control Room with an analog proof press and a studio microphone, both assistants disabled by default"><br>
<sub>Actual local screenshot; both agent adapters are default-off and have only been verified offline with mocks.</sub>

All images above are actual browser captures of the application, not design mockups. Public screenshots use the recorded demo fixtures. The Dubbing Room and Control Room screenshots are from local, disabled-by-default workspaces.

## 03 — What is actually implemented?

Nine product integrations appear in the earlier project progress record, including Prism (mocked-only, not a live result). On Dec 28 we also observed a private Cowork checklist task and one Voice Agents Canvas simulation. These are separate platform UI observations, not live BoloBetter Control Room adapter integrations or claims of hackathon credit.

| Sarvam product | Role in BoloBetter | Availability / evidence |
| --- | --- | --- |
| **Saaras v4** | Word-timestamped transcription, script alignment, WER and subtitle export | Recorded public evidence; live local transcription |
| **Sarvam 105B** | Structured text mismatch review and explanation | Recorded classification; optional live local review |
| **Bulbul / TTS** | Voice Quality Lab synthesis and listening comparison | Public recorded metrics; audio and private synthesis settings stay local |
| **Mayura / Sarvam Translate** | Human-editable multilingual captions with preserved timing | Hindi → Tamil recorded demo; public manual language selection, bring translated SRT; automatic translation separately gated/local |
| **Document AI** | Import a one-page PDF as an editable narration script | Local, one live PDF check |
| **Dictate** | Draft a script by voice; compare raw and cleaned text | Local, one live drafting check |
| **Sarvam Prism** | Advisory meaning-change classification alongside deterministic rules | Local, default-off; mocked verification only |
| **Token Factory** | Optional second opinion for the currently flagged word pair | Local, default-off; one successful live text-only check |
| **Content Studio Dubbing** | Create a short translated audio track plus independent subtitle timing | Local, default-off; one successful authorized live job |
| **Indus Cowork** | Advisory pre-publish checklist from public-safe review facts | One private Cowork chat returned five checklist items; one verification-status mistake corrected by a human. No reusable Cowork agent or embedded integration. |
| **Managed Agents** | Experimental local Release Assistant using bounded review metadata | Default-off. A saved version has unresolved attachment references; no verified Managed Agents API turn or deployment. |
| **Voice Agents** | Experimental local Voice QA Coach; provider Canvas simulation | One manually specified scenario passed (1/1); greeting differed from intended greeting. No phone, microphone, confirmed SDK interaction, or production integration. Local adapter remains off. |

Deterministic checks distinguish harmless spelling/number formatting from critical numeric, currency, date and negation changes. Missing words without verified timing are not inserted automatically. The local Voice Lab also supports anonymous A/B listening, explicit ratings and a reveal after voting. Neither WER nor a model's text classification alone proves pronunciation quality.

## 04 — Recorded evidence and limits

| Evaluation | Measured observation | Boundary |
| --- | --- | --- |
| [Dec 28 protected Preview trial](docs/evaluation.md#dec-28-protected-preview-trial) | One live **4.45 s** Hindi → Tamil test produced two SRT files with identical cue timing. | Trial now **off**. The public app uses recorded examples and manual editing. |
| Meghalaya Saaras transcript | **72/73** normalized words matched; **1.37% WER**; **25.896 s** audio | The spelling difference नदियाँ / नदियां is not a proven pronunciation error. |
| Sarvam 105B | Orthographic variant, **0.95** classification confidence | Confidence describes the classification only. |
| Voice Lab | Both original and synthesized readings: **1.37% WER** | One unblinded human listener; no general model ranking. |
| Tamil translation | **6** sentence-group cues with original boundaries preserved | Two translated groups changed factual meaning; human review is required. |
| TTS edge cases | **3** prompts, **389** characters, **31.68 s** total audio, no warnings | One qualitative listener; not a general voice-quality benchmark. |
| Document AI | **72/72** spoken words and **380/380** normalized body characters; **8.42 s** | One clean original one-page test PDF. |
| Dictate | **20** words from a **9.6 s** clip in **706.33 ms**, one vocabulary correction | One short clip; drafting only, not a timestamp or pronunciation benchmark. |
| Token Factory | One successful text-only check in **1,293.72 ms** | Earlier authentication failure kept distinct; no audio evaluated, no auto-correction. |
| Content Studio Dubbing | One **7.00 s** Hindi → English dub, **2** exported SRT cues; **16.54 s** elapsed | Same authorized job recovered through status polling after ambiguous start; no second create/start. Human review required. |
| [Indus Cowork UI checklist](docs/evaluation.md#dec-28-indus-cowork-ui-checklist) | One private chat; **5 checklist items**, with one verification-status mistake corrected. | Public-safe facts only; no tools or external actions requested. Not a reusable agent or Managed Agents API run. |
| [Voice Agents Canvas simulation](docs/evaluation.md#dec-28-voice-agents-canvas-simulation) | One manual test scenario: **1 passed, 0 failed**. | Caption-vs-pronunciation advice was appropriate; generic greeting differed from configured wording. Simulation only, not a confirmed live SDK/microphone session. |

[Full evaluation methodology, repeatable fixtures and limitations](docs/evaluation.md) · [16 labeled deterministic meaning-change examples](tests/fixtures/phase8_meaning_testset.json)

## 05 — Public demo vs. local studio

- The recorded path in [public/](public/) runs against saved audio and fixtures; no live model call is required. Original transcript choices, Tamil edits and listener notes stay browser-local. Use **Studio menu → Reset demo** to clear demo state.
- The separate invited custom-upload route in the repository is **disabled by default**. Enabling it is not required to use the public demo. It requires server-only configuration, explicit upload consent and a durable quota boundary; do not expose credentials or enable public spending without independent verification. [Earlier upload safety analysis](docs/public-upload.md).
- The full FastAPI app is intended for **loopback/local use**. Optional live inference is metered; local review state is bounded process memory and may disappear on restart. Clearing local state does not delete provider-retained data or downloaded files.
- Private beta identifiers, raw private recordings, credentials, signed export URLs and private job IDs are excluded from the public showcase.

## Run the full application locally

```bash
git clone https://github.com/arpitb496-cpu/BoloBetter.git
cd BoloBetter
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
.venv/bin/python -m bolobetter.main
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) to use the recorded example without an API key. Keep the server on loopback.

For authorized live use only, create a local `.env` from `.env.example` if it does not already exist, configure `SARVAM_API_KEY` privately, and restart. Check credits and [provider data retention](https://docs.sarvam.ai/api/platform/data-retention) first. Do not configure optional features unless you intend to use their credits.

1. Select **Check my own audio** or the Studio menu upload workspace. Supply your own permissioned audio (up to 30 s, 25 MiB for local upload) and intended script (up to 3,000 characters). Optional PDF and Dictate drawers allow editable script drafting.
2. Confirm consent and run **Transcribe & compare**. The intended script is aligned locally. Further AI review, synthesis and translation are separate optional actions.
3. Listen to differences, review the wording and export subtitles. Use the session-clear control to remove local session state.
4. The **Dubbing Room** accepts a permissioned single-speaker clip of 1–10 seconds, one selected target language and one of 15 preset voices. Its own preflight credit estimate, consent, single-job reservation and bounded status/export checks are separate from the subtitle workflow. Dubbing stays off unless `BOLOBETTER_DUBBING_ENABLED=true` is deliberately set; no voice cloning or automatic re-creation.

## Local Control Room (optional)

Both agent adapters are experimental and disabled by default. No agent operation is available in the static collection.

- **Release Assistant** checks owner scope, a live version pin, the saved files and empty attachment lists before sending any metadata. The saved configuration still has unresolved references. No Managed Agents API checklist turn is verified. The separate private Cowork UI checklist is reported above and is not an adapter test.
- **Voice QA Coach** requires a dedicated Voice Agents workspace key, reviewed web-only app, explicit consent and microphone permission. A previous connection attempt failed before acknowledgement. The offline tests exercise the real pinned SDK with synthetic transports. They cannot verify account access, a live conversation or voice quality. The separate provider Canvas simulation is reported above; it does not establish a live SDK connection or production integration.

Leave both flags off. See [Control Room verification and setup notes](docs/control-room.md).

## Verify offline

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m tests.browser_review
.venv/bin/python -m tests.browser_creator
.venv/bin/python -m tests.browser_editor_smoke
.venv/bin/python -m tests.browser_evidence
```

Rebuild the practice kit offline with `python scripts/build_practice_kit.py`; its SRT and script are generated from the public fixture, not a new model call. The creator checks use generated test tones, synthetic captions and the exact downloaded matching test files, with MP3 coverage when FFmpeg or imageio-ffmpeg is installed. The Playwright suite uses installed Chrome and loopback servers. It checks the static collection, recorded playback, word choices, post-download navigation, custom-audio isolation, timing, Tamil edits and reports at 1440×900, 390×844 and 320×720. The FastAPI upload flow uses fixture clients. Four transport tests require the optional Voice SDK and skip on Python 3.9.

### Project map

| Path | Purpose |
| --- | --- |
| [bolobetter/](bolobetter/) | FastAPI local backend, alignment, model adapters, session guards and studio UI |
| [public/](public/) | Browser caption editor, recorded demos, public audio, fixtures and static assets |
| [api/](api/) | Separate default-off invited test endpoint, not the local app |
| [tests/](tests/) | Deterministic, fixture-based and mocked-provider regression tests |
| [docs/evaluation.md](docs/evaluation.md) | Detailed evaluation evidence and listening-study protocol |
| [docs/judge-guide.md](docs/judge-guide.md) | Reproducible judge workflow and scope of evidence |
| [docs/public-upload.md](docs/public-upload.md) | Historical design and safety considerations for invited uploads |

**Design principle:** listen first, trust evidence, and let the creator make the final decision.

---

<div align="center">

**BoloBetter AI** · Created for the Sarvam Year-End Hackathon, 2026.

[Recorded demo](https://bolobetter-omega.vercel.app/) · [Walkthrough](https://youtu.be/HF_s2Sgakb8) · [Sarvam documentation](https://docs.sarvam.ai/)

</div>
