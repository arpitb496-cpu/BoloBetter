# BoloBetter — a 60-second judge guide

**The Listening Room** helps creators hear and resolve caption differences before publishing. Follow the buttons in one tab to keep your edits. You can try the recording and edit captions in your browser without signing in, uploading audio or providing a key.

## 0–20 s · Hear the meaning change

On the [public homepage](https://bolobetter-omega.vercel.app/), select **Try recorded demo**. Listen to the line, choose **Review the word** → **तेज़ (fast)** → **Preview subtitles** → **Download subtitles**. The recording says तेज़. We deliberately changed the draft to धीरे (slowly) to test whether a creator can catch a change in meaning. Both choices preserve all 11 cue timings.

## 20–45 s · Try the actual editor

1. Under **Up next**, choose [Open caption editor](https://bolobetter-omega.vercel.app/#create) → **Open practice kit**. This opens the original recording, captions and script at cue 3.
2. Select **Play cue** and compare **नदियाँ** with **नदियां**. Both spellings represent the same word. Choose **Use script wording** to try an edit, or leave the caption as it is. Spelling alone cannot establish a pronunciation error.
3. Select cue 11 and check that it ends at `00:00:25,788`. Select **Download SRT**. A spelling edit preserves every imported timestamp. Leaving the text untouched reproduces the original SRT.

## 45–60 s · Verify the evidence

After the download starts, choose [Studio evidence](https://bolobetter-omega.vercel.app/#evidence) in the editor. Compare the Hindi and Tamil timestamps in the [closed trial](evaluation.md#dec-28-protected-preview-trial). Both exports kept `00:00:00,072 → 00:00:04,222`. The trial is off. The separate six-cue [Tamil demo](https://bolobetter-omega.vercel.app/#captions) shows two changes in meaning that need bilingual review even though the timing is correct.

**Edit your own captions** returns to the same editor session in this tab. Download your work before reloading or clearing the session.

## Optional file and timing checks

Expand **Download matching test files** in the editor for the [matching ZIP](../public/practice/meghalaya-practice-kit.zip) or individual files. Choose `meghalaya_sample.wav`, import `meghalaya_original.srt`, optionally paste `meghalaya_intended.txt`, and select **Review captions**.

The WAV is 25.896 seconds, so every cue is within the recording. For your own recording, use permissioned WAV/MP3 from 0.1 seconds to 10 minutes, at most 25 MiB; use MP3 or mono WAV for longer clips. Only import captions from that same recording. The editor preserves imported timings to the millisecond unless deliberately edited. Plain text receives rough draft timings for manual adjustment. Select recording and subtitle languages for a manual multilingual workflow (23 documented Sarvam Translate languages plus Other). Import your own target-language SRT or paste human/external translation; different-language tracks are not compared for word errors. The recorded Hindi→Tamil demo is unchanged. No automatic translation or transcription occurs here; the separate invite-only speech check stays gated and independent.

The browser checks also verified a synthetic 300-second mono WAV with caption ending at exactly five minutes, exported without retiming. A shorter 25.700-second test correctly rejected the out-of-range original cue 11 rather than silently truncating it.

## Recorded results and limits

The eight session records separate public demos, measurements from local runs and observations from the provider’s own interface.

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
