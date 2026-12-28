# BoloBetter — a 60-second judge guide

**The Listening Room** helps creators hear and resolve caption differences before publishing. The public app runs recorded demonstrations and a real browser-local caption editor; no login, recording upload or API key is needed.

## 0–20 s · Hear the meaning change

Open [the recorded collection](https://bolobetter-omega.vercel.app/#collection), choose **A1 — Catch a changed word**, listen and review the sentence. Choose **तेज़ (fast)** instead of **धीरे (slowly)** and export. The slower wording was deliberately introduced into a copied script as a controlled alignment test; it is not a newly measured model error. All 11 cue timings survive the export.

## 20–45 s · Try the actual editor

1. Open [Check my own audio](https://bolobetter-omega.vercel.app/#create). Choose **Open practice kit** to load the matching public recording, SRT and script in one tap.
2. Play cue 3 and choose the spelling you hear. To exercise your own file import instead, expand the editor’s download options for the [matching ZIP](../public/practice/meghalaya-practice-kit.zip) or individual files, choose `meghalaya_sample.wav`, import `meghalaya_original.srt`, optionally paste `meghalaya_intended.txt`, and select **Review captions**.
3. Choose cue 11 and verify its end at `00:00:25,788`. Download SRT without editing to reproduce the original public fixture, including all eleven cue timings. A spelling edit changes the text, not the imported timing.

The WAV is 25.896 seconds, so every cue is within the recording. For your own recording, use permissioned WAV/MP3 from 0.1 seconds to 10 minutes, at most 25 MiB; use MP3 or mono WAV for longer clips. Only import captions from that same recording. The editor preserves imported timings to the millisecond unless deliberately edited. Plain text receives rough draft timings for manual adjustment. Select recording and subtitle languages for a manual multilingual workflow (23 documented Sarvam Translate languages plus Other). Import your own target-language SRT or paste human/external translation; different-language tracks are not compared for word errors. The recorded Hindi→Tamil demo is unchanged. No automatic translation or transcription occurs here; the separate invite-only speech check stays gated and independent.

The browser checks also verified a synthetic 300-second mono WAV with caption ending at exactly five minutes, exported without retiming. A shorter 25.700-second test correctly rejected the out-of-range original cue 11 rather than silently truncating it.

## 45–60 s · Verify what is real

Open [Studio evidence](https://bolobetter-omega.vercel.app/#evidence); the eight session records distinguish recorded public demonstrations, previously measured local runs, and separate UI observations/adapter boundaries.

- Saaras: 72/73 normalized words matched, 1.37% WER, 25.896-second recording. The original spelling difference is not proof of a pronunciation mistake.
- 105B: one orthographic variant, model classification confidence 0.95.
- Voice Lab: both tracks measured 1.37% WER; one unblinded listener, not a general voice-quality benchmark.
- Mayura: six Tamil sentence cues preserve their timing groups; two measured meaning shifts need human review.
- Document AI: one clean single-page PDF, 72/72 spoken words, 380/380 normalized body characters, 8.42 s.
- Dictate: one 9.6 s clip, 20 words in 706.33 ms.
- Token Factory: one successful text-only check in 1,293.72 ms; no audio evaluated.
- Content Studio: one authorized 7.00 s Hindi-to-English dub, two exported cues, 16.54 s elapsed; status-only recovery, no second create/start.

Nine product integrations were represented in the earlier progress record, including Sarvam Prism (offline/mocked only). Separately, a private Indus Cowork chat returned five checklist items with one status mistake corrected, and a single Voice Agents Canvas scenario passed with a greeting mismatch. See the [actual UI observations](evaluation.md#dec-28-indus-cowork-ui-checklist). The local Managed Agents and Voice Agents adapters remain default-off and **unverified live**; neither UI observation verifies an API/SDK integration. All results above are single recorded experiments or controlled checks, not population-level model rankings. No raw private audio or private credentials are included.

More detail: [evaluation methodology](evaluation.md) · [Control Room boundaries](control-room.md) · [repository README](../README.md).
