// Decode each loaded clip once, in the browser. Unsupported codecs still play
// through the native audio control. Never substitute an illustrative waveform.
const reviewAudio = new WeakMap();
let activeReviewAnalysis = null;
let activeReviewIssueIndex = 0;
let lastRenderArgs = null;

function svgNode(tag, attrs = {}, children = []) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  for (const child of children) {
    el.append(child);
  }
  return el;
}

function createWordScribble() {
  return svgNode(
    "svg",
    { viewBox: "0 0 220 23", preserveAspectRatio: "none", class: "lr-scrib", "aria-hidden": "true" },
    [svgNode("path", { pathLength: "1", d: "M3 14Q109 0 217 9Q71 10 26 20Q160 13 201 20" })]
  );
}

function buildListeningDeck(onTogglePlay) {
  const deck = document.createElement("div");
  deck.className = "lr-deck deck";
  deck.id = "sr-deck";

  const shadow = document.createElement("div");
  shadow.className = "plateShadow";

  const discBtn = document.createElement("button");
  discBtn.type = "button";
  discBtn.className = "vinyl";
  discBtn.id = "sr-disc";
  discBtn.setAttribute("aria-label", "Play or pause flagged word in context");
  discBtn.addEventListener("click", onTogglePlay);

  const platter = document.createElement("span");
  platter.className = "platter";
  const etch = document.createElement("span");
  etch.className = "etch";
  const turning = document.createElement("span");
  turning.className = "turning";
  turning.setAttribute("aria-hidden", "true");
  const spacer = document.createElement("span");
  spacer.className = "spacer";

  const sticker = document.createElement("span");
  sticker.className = "sticker";

  const arcPath = svgNode("path", { id: "sr-arc", d: "M 20 120 a100 100 0 1 1 200 0" });
  const underPath = svgNode("path", { id: "sr-under", d: "M 12 120 a108 108 0 0 0 216 0" });
  const defs = svgNode("defs", {}, [arcPath, underPath]);

  const tp1 = svgNode("textPath", { href: "#sr-arc", startOffset: "50%" });
  tp1.textContent = "BOLOBETTER \u2022 RECORDS";
  const t1 = svgNode("text", {}, [tp1]);
  const tp2 = svgNode("textPath", { href: "#sr-under", startOffset: "50%" });
  tp2.textContent = "HINDI + HINGLISH";
  const t2 = svgNode("text", {}, [tp2]);
  const textGroup = svgNode(
    "g",
    {
      "text-anchor": "middle",
      fill: "currentColor",
      "font-family": "monospace",
      "font-size": "10.6",
      "font-weight": "bold",
      "letter-spacing": "2.45",
    },
    [t1, t2]
  );

  const lettering = svgNode(
    "svg",
    { viewBox: "0 0 240 240", class: "lettering" },
    [
      defs,
      svgNode("circle", { cx: "120", cy: "120", r: "114", fill: "none", stroke: "currentColor", "stroke-width": "1.3" }),
      svgNode("circle", { cx: "120", cy: "120", r: "92", fill: "none", stroke: "currentColor", "stroke-width": "1" }),
      textGroup,
    ]
  );

  const word = document.createElement("span");
  word.className = "dev";
  word.lang = "hi";
  word.textContent = "बोलो";
  const sideSpan = document.createElement("span");
  sideSpan.className = "recSide";
  sideSpan.textContent = "SIDE B";
  const rpmSpan = document.createElement("span");
  rpmSpan.className = "speed";
  rpmSpan.textContent = "45 RPM";
  const sub = document.createElement("span");
  sub.className = "cutLogo";
  sub.textContent = "BoloBetter.";
  const sub2 = document.createElement("span");
  sub2.className = "cutMark";
  sub2.textContent = "STEREO";

  sticker.append(lettering, word, sideSpan, rpmSpan, sub, sub2);
  turning.append(spacer, sticker);
  const pin = document.createElement("span");
  pin.className = "pin";
  discBtn.append(platter, etch, turning, pin);

  // Reuse the Listening Room tonearm, keeping its gradient IDs unique.
  deck.append(shadow, discBtn);
  const tone = document.querySelector("#deck .tone")?.cloneNode(true);
  if (tone) {
    for (const node of tone.querySelectorAll("[id]")) node.id = "sr-" + node.id;
    for (const node of tone.querySelectorAll("[fill], [stroke]")) {
      for (const name of ["fill", "stroke"]) {
        const paint = node.getAttribute(name);
        if (paint?.startsWith("url(#")) node.setAttribute(name, paint.replace("url(#", "url(#sr-"));
      }
    }
    deck.append(tone);
  }
  return deck;
}

async function drawPhrase(canvas, analysis, readAudio, start, end, clipStart, clipEnd) {
  if (!window.OfflineAudioContext) return;
  if (!reviewAudio.has(analysis)) {
    const samples = readAudio().then((bytes) =>
      new OfflineAudioContext(1, 1, 16000).decodeAudioData(bytes)
    ).catch(() => null);
    reviewAudio.set(analysis, samples);
  }
  const audio = await reviewAudio.get(analysis);
  if (!audio || !canvas.isConnected || end <= start || start >= audio.duration) return;
  const left = Math.max(0, clipStart ?? start - 0.5);
  const right = Math.min(audio.duration, clipEnd ?? end + 0.5);
  if (right <= left) return;
  const channels = Array.from({ length: audio.numberOfChannels }, (_, n) => audio.getChannelData(n));
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const columns = 82;
  const step = (right - left) / columns;
  const peaks = [];
  for (let i = 0; i < columns; i++) {
    let peak = 0;
    const from = Math.floor((left + i * step) * audio.sampleRate);
    const to = Math.floor((left + (i + 1) * step) * audio.sampleRate);
    for (const data of channels) {
      for (let j = from; j < Math.min(to, data.length); j++) {
        peak = Math.max(peak, Math.abs(data[j]));
      }
    }
    peaks.push(peak);
  }
  // Scale the actual clip, compressing tall transients so quiet speech stays legible.
  const scale = Math.max(...peaks);
  if (scale < 1e-6) {
    const wave = canvas.parentElement;
    wave.classList.add("is-silent");
    wave.textContent = "No audio signal in this section";
    wave.hidden = false;
    return;
  }
  const pitch = canvas.width / columns;
  const barW = Math.max(3, Math.floor(pitch * 0.54));
  peaks.forEach((peak, i) => {
    const time = left + (i + 0.5) * step;
    const height = Math.max(2, Math.sqrt(peak / scale) * (canvas.height - 6));
    ctx.fillStyle = time >= start && time <= end ? "#db3911" : "#191914";
    ctx.fillRect(Math.round(i * pitch), (canvas.height - height) / 2, barW, height);
  });
  canvas.parentElement.hidden = false;
}

function updateReviewPlayback(player) {
  const t = player.currentTime;
  const deck = document.getElementById("sr-deck");
  let anyPlaying = false;
  for (const el of document.querySelectorAll(".issue-item[data-start]")) {
    const start = Number(el.dataset.start);
    const end = Number(el.dataset.end);
    const left = Math.max(0, start - 0.5);
    const right = Math.min(player.duration || end + 0.5, end + 0.5);
    el.classList.toggle("speaking", !player.paused && t >= start && t < end);
    const show = !player.paused && t >= left && t <= right;
    el.classList.toggle("playing", show);
    if (show) {
      anyPlaying = true;
      el.style.setProperty("--elapsed", (100 * (t - left) / Math.max(0.05, right - left)) + "%");
    }
  }
  if (deck) {
    const playing = anyPlaying || (!player.paused && !player.ended && deck.dataset.listening === "true");
    if (player.paused || player.ended) delete deck.dataset.listening;
    if (deck.classList.contains("is-playing") !== playing) {
      deck.classList.toggle("is-playing", playing);
      const button = document.querySelector(".lr-replay-line .context-play");
      if (button) {
        button.textContent = playing ? "Ⅱ" : "▶";
        button.setAttribute("aria-label", playing ? "Pause" : "Listen in context");
      }
    }
  }
}

function classifyMeaningFallback(issue) {
  const clean = (s) => String(s || "").trim().replace(/^[.,।॥?!;:"'()\[\]]+|[.,।॥?!;:"'()\[\]]+$/g, "");
  const a = clean(issue.intended);
  const b = clean(issue.observed);
  const neg = new Set(["नहीं", "नही", "ना", "मत", "बिना", "बगैर", "no", "not", "never", "nahi", "nahin", "mat"]);
  if (neg.has(a.toLowerCase()) !== neg.has(b.toLowerCase())) {
    return { severity: "critical", category: "negation_mismatch", reason: "Negation changed; polarity may reverse." };
  }
  const months = {
    "जनवरी": 1, january: 1, jan: 1, "फरवरी": 2, "फ़रवरी": 2, february: 2, feb: 2,
    "मार्च": 3, march: 3, mar: 3, "अप्रैल": 4, april: 4, apr: 4, "मई": 5, may: 5,
    "जून": 6, june: 6, jun: 6, "जुलाई": 7, july: 7, jul: 7, "अगस्त": 8, august: 8, aug: 8,
    "सितंबर": 9, "सितम्बर": 9, september: 9, sep: 9, "अक्टूबर": 10, "अक्तूबर": 10, october: 10, oct: 10,
    "नवंबर": 11, "नवम्बर": 11, november: 11, nov: 11, "दिसंबर": 12, "दिसम्बर": 12, december: 12, dec: 12,
  };
  const ma = months[a.toLowerCase()] || null;
  const mb = months[b.toLowerCase()] || null;
  if (ma !== null || mb !== null) {
    if (ma !== null && ma === mb) {
      return { severity: "low", category: "orthographic_variant", reason: "Same calendar month across scripts." };
    }
    return { severity: "critical", category: "date_mismatch", reason: "Date or month changed; verify recording." };
  }
  const devNum = (s) => s.replace(/[०-९]/g, (d) => String("०१२३४५६७८९".indexOf(d))).replace(/[₹,]/g, "").trim();
  const numWords = { "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "पचास": 50, "सौ": 100 };
  const parseN = (s) => {
    if (!s) return null;
    const d = devNum(s);
    if (/^\d+(?:\.\d+)?$/.test(d)) return Number(d);
    return Object.prototype.hasOwnProperty.call(numWords, s) ? numWords[s] : null;
  };
  const na = parseN(a);
  const nb = parseN(b);
  if (na !== null || nb !== null) {
    if (na !== null && nb !== null && na === nb) {
      return { severity: "low", category: "orthographic_variant", reason: "Same numeric value written differently." };
    }
    return { severity: "critical", category: "numeric_currency_mismatch", reason: "Numeric or currency value changed; verify recording." };
  }
  const normOrtho = (s) => s.normalize("NFC").toLowerCase().replace(/\u093c/g, "").replace(/\u0901/g, "\u0902");
  if (a && b && normOrtho(a) === normOrtho(b)) {
    return { severity: "low", category: "orthographic_variant", reason: "Harmless Devanagari spelling variant." };
  }
  return { severity: "warning", category: "lexical_wording_change", reason: "Wording difference; listen in context." };
}

function buildContextPhraseTokens(analysis, issue) {
  const words = analysis.observed_words || [];
  if (issue.hyp_index != null && words.length > 0) {
    const center = issue.hyp_index;
    let lo = Math.max(0, center - 3);
    let hi = Math.min(words.length, center + 4);
    for (let i = lo; i < center; i++) {
      if (/[।.!?]$/u.test(words[i].text)) lo = i + 1;
    }
    for (let i = center; i < hi; i++) {
      if (/[।.!?]$/u.test(words[i].text)) hi = i + 1;
    }
    return words.slice(lo, hi).map((w, offset) => ({
      text: w.text,
      flagged: lo + offset === center,
      missing: false,
    }));
  }
  const refTokens = String(analysis.intended_script || "").trim().split(/\s+/).filter(Boolean);
  if (issue.ref_index != null && refTokens.length > 0) {
    const center = issue.ref_index;
    const lo = Math.max(0, center - 3);
    const hi = Math.min(refTokens.length, center + 4);
    return refTokens.slice(lo, hi).map((w, offset) => ({
      text: w,
      flagged: lo + offset === center,
      missing: issue.status === "missing",
    }));
  }
  return [{ text: issue.observed || issue.intended || "", flagged: true, missing: issue.status === "missing" }];
}

document.addEventListener("keydown", (event) => {
  if (!lastRenderArgs) return;
  const view = document.getElementById("view-script-review");
  if (!view || view.hidden) return;
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  const issues = lastRenderArgs.analysis?.alignment?.potential_issues || [];
  if (issues.length <= 1) return;
  if (event.key === "ArrowRight" && activeReviewIssueIndex < issues.length - 1) {
    activeReviewIssueIndex += 1;
    renderCaptionReview(lastRenderArgs);
  } else if (event.key === "ArrowLeft" && activeReviewIssueIndex > 0) {
    activeReviewIssueIndex -= 1;
    renderCaptionReview(lastRenderArgs);
  }
});

// Shared by the isolated demo and local app. Only renders the data passed in.
function renderCaptionReview(args) {
  lastRenderArgs = args;
  const { analysis, review, decisions, srt, play, decide, download, recorded, readAudio } = args;
  const manual = Boolean(args.manualChoices && !recorded);
  const hasTiming = (issue) => issue.hyp_index != null && issue.start != null && issue.end > issue.start;
  const canUseScript = (issue) => manual && hasTiming(issue) &&
    (issue.status === "changed" || issue.status === "extra");
  if (activeReviewAnalysis !== analysis) {
    activeReviewAnalysis = analysis;
    activeReviewIssueIndex = 0;
  }

  const byId = (id) => document.getElementById(id);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    node.className = className;
    if (text != null) node.textContent = text;
    return node;
  };
  const action = (label, cls, handle) => {
    const button = make("button", cls, label);
    button.type = "button";
    button.addEventListener("click", handle);
    return button;
  };

  const items = byId("issues-list");
  const { metrics, potential_issues: issues } = analysis.alignment;
  const reviews = new Map((review?.reviews || []).map((r) => [r.issue_index, r]));
  const source = recorded ? "Meghalaya" : analysis.audio_filename;
  byId("review-summary").textContent =
    source + " · " + analysis.audio_duration_seconds.toFixed(2) + " s · " +
    metrics.matches + "/" + metrics.reference_words + " words match · " +
    issues.length + (issues.length === 1 ? " difference" : " differences");
  items.replaceChildren();
  byId("issues-empty").classList.toggle("hidden", issues.length !== 0);

  if (activeReviewIssueIndex >= issues.length) {
    activeReviewIssueIndex = Math.max(0, issues.length - 1);
  }

  let pending = 0;
  let applied = 0;
  let rejected = 0;
  let criticalCount = 0;
  let warningCount = 0;
  let harmlessCount = 0;
  const meaningItems = analysis.meaning_assessment?.items || [];
  const computedMeaning = issues.map((issue, i) => {
    const m = meaningItems[i] || classifyMeaningFallback(issue);
    const sev = m.final_severity || m.severity || "warning";
    if (sev === "critical") criticalCount++;
    else if (sev === "low") harmlessCount++;
    else warningCount++;

    const note = reviews.get(i);
    const ch = decisions[i];
    if (manual || note?.can_apply_to_timed_caption) {
      if (ch === "accepted" || ch === "script") applied++;
      else if (ch === "rejected") rejected++;
      else pending++;
    }
    return m;
  });

  window.getActiveReviewIssueIndex = () => activeReviewIssueIndex;
  document.dispatchEvent(new CustomEvent("bolobetter:issue-selected", { detail: { index: activeReviewIssueIndex } }));

  if (issues.length > 0) {
    const index = activeReviewIssueIndex;
    const issue = issues[index];
    const note = reviews.get(index);
    const choice = decisions[index];
    const meaning = computedMeaning[index];
    const sev = meaning.final_severity || meaning.severity || "warning";
    const catLabels = {
      numeric_currency_mismatch: "Number",
      date_mismatch: "Date",
      negation_mismatch: "Negation",
      orthographic_variant: "Spelling variant",
      lexical_wording_change: "Wording",
    };

    const card = make("article", "issue-item lr-issue-card");
    card.dataset.severity = sev;

    const stage = make("div", "lr-review-stage");
    const left = make("div", "lr-review-left lr-deck-enter");

    // 1. Editorial eyebrow + mistake counter + Prev/Next stepper
    const eyebrowRow = make("div", "lr-eyebrow-row");
    const eyebrowLeft = make("div", "lr-eyebrow");
    const dot = make("span", "lr-dot");
    dot.setAttribute("aria-hidden", "true");
    const counterLabel = issues.length > 1
      ? `REVIEW · ${index + 1} OF ${issues.length}`
      : "02 / REVIEW";
    eyebrowLeft.append(dot, make("span", "lr-counter", counterLabel));
    const stampText = sev === "critical"
      ? `CRITICAL · ${(catLabels[meaning.category] || "MEANING").toUpperCase()}`
      : sev === "low"
        ? "HARMLESS VARIANT"
        : "CHECK WORDING";
    eyebrowLeft.append(make("span", "severity-chip is-" + sev, stampText));
    eyebrowRow.append(eyebrowLeft);

    if (issues.length > 1) {
      const navRow = make("div", "lr-nav-row");
      const prevBtn = action("← Prev", "lr-step-btn", () => {
        activeReviewIssueIndex = Math.max(0, index - 1);
        renderCaptionReview(args);
      });
      prevBtn.disabled = index === 0;
      const nextBtn = action("Next →", "lr-step-btn", () => {
        activeReviewIssueIndex = Math.min(issues.length - 1, index + 1);
        renderCaptionReview(args);
      });
      nextBtn.disabled = index === issues.length - 1;
      navRow.append(prevBtn, nextBtn);
      eyebrowRow.append(navRow);
    }
    left.append(eyebrowRow);

    // 2. Headline + live context phrase with editorial underline
    left.append(make("h2", "lr-headline", "What did you hear?"));

    const phraseEl = make("p", "lr-phrase");
    phraseEl.lang = "hi";
    const phraseTokens = buildContextPhraseTokens(analysis, issue);
    phraseTokens.forEach((tok, tokIdx) => {
      if (tokIdx > 0) phraseEl.append(document.createTextNode(" "));
      if (tok.flagged) {
        const u = document.createElement("u");
        u.className = "lr-marked" + (tok.missing ? " is-missing" : "") + (sev === "low" ? " is-ortho" : "");
        const wordSpan = make("span", "", tok.missing ? `[${tok.text}]` : tok.text);
        u.append(wordSpan, createWordScribble());
        phraseEl.append(u);
      } else {
        phraseEl.append(document.createTextNode(tok.text));
      }
    });
    left.append(phraseEl);

    // 3. Synchronized Waveform + Play in Context (replayLine)
    const start = issue.start ?? issue.nearest_spoken_anchor;
    const end = issue.end;
    const timed = issue.start != null && end != null;
    const spoken = issue.observed || "Missing";
    const script = issue.intended || "Extra word";

    const triggerContextPlay = () => {
      const player = document.getElementById("audio-player");
      if (player && !player.paused) {
        player.pause();
        return;
      }
      if (start == null) return;
      const deck = document.getElementById("sr-deck");
      if (deck) deck.dataset.listening = "true";
      if (timed) {
        play(Math.max(0, start - 0.5), { label: spoken, endSeconds: end + 0.5 });
      } else {
        play(Math.max(0, start - 0.5), { label: script, endSeconds: start + 1.0 });
      }
    };

    const transportWrap = make("div", "lr-transport");
    if (start != null) {
      const replayLine = make("div", "replayLine lr-replay-line");
      const playBtn = action("▶", "aud context-play", triggerContextPlay);
      playBtn.setAttribute("aria-label", "Listen in context");
      replayLine.append(playBtn);

      if (timed && end > issue.start) {
        card.dataset.start = issue.start;
        card.dataset.end = end;
        const wave = make("div", "wave phrase-wave");
        wave.hidden = true;
        const canvas = document.createElement("canvas");
        canvas.width = 660;
        canvas.height = 92;
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", "Audio waveform in context. Orange marks the flagged word.");
        wave.append(canvas);
        replayLine.append(wave);
        drawPhrase(canvas, analysis, readAudio, start, end);
      } else {
        const waveStub = make("div", "wave phrase-wave is-untimed");
        const stubNote = make("span", "muted-meta", "Omission anchored near spoken context");
        waveStub.append(stubNote);
        replayLine.append(waveStub);
      }
      transportWrap.append(replayLine);

      const metaBar = make("div", "lr-transport-meta");
      const timeLabel = timed ? `${start.toFixed(3)}–${end.toFixed(3)} s` : `Near ${start.toFixed(3)} s`;
      metaBar.append(make("span", "word-time", timeLabel));
      metaBar.append(action(timed ? "Word only" : "Play nearby", "jump-btn", () =>
        play(start, { label: spoken, endSeconds: timed ? end : start + 1.5 })));
      transportWrap.append(metaBar);
    } else {
      transportWrap.append(make("span", "muted-meta", "No timing available for this segment."));
    }
    left.append(transportWrap);

    // 4. Two clear correction choices (.alts)
    const alts = make("div", "alts lr-alts");
    alts.setAttribute("role", "group");
    alts.setAttribute("aria-label", "Choose the word for subtitles");

    const useScript = canUseScript(issue) && (choice === "script" || !note?.can_apply_to_timed_caption);
    const canApply = useScript || Boolean(note?.can_apply_to_timed_caption);
    const suggested = useScript ? issue.intended : note?.suggested_caption_text;
    const removal = suggested === "" || (issue.status === "extra" && useScript);
    const acceptMain = removal ? "Remove" : suggested || issue.intended || "Remove";
    const rejectMain = issue.observed || "Omitted";

    const buildChoiceCard = (state, cls, mainWord, roleLabel) => {
      const selected = choice === state;
      const btn = make("button", "answer decision-btn " + cls + (selected ? " active" : ""));
      btn.type = "button";
      btn.setAttribute("aria-pressed", String(selected));
      const strong = document.createElement("strong");
      strong.lang = "hi";
      strong.textContent = (selected ? "✓ " : "") + mainWord;
      const small = document.createElement("small");
      small.textContent = roleLabel;
      btn.append(strong, small);
      if (canApply || (manual && state === "rejected")) {
        btn.addEventListener("click", async () => {
          const buttons = [...alts.querySelectorAll("button:enabled")];
          buttons.forEach((b) => { b.disabled = true; });
          try {
            await decide(index, selected ? "pending" : state);
          } finally {
            buttons.forEach((b) => { b.disabled = false; });
          }
          if (activeReviewIssueIndex === index) items.querySelector("." + cls)?.focus({ preventScroll: true });
        });
      } else {
        btn.disabled = true;
      }
      return btn;
    };

    alts.append(
      buildChoiceCard(useScript ? "script" : "accepted", "accept", acceptMain,
        !canApply ? "No timestamp" : removal ? "Remove word" :
          !useScript && suggested !== issue.intended ? "Use suggestion" : "Use script"),
      buildChoiceCard("rejected", "reject", rejectMain, "Keep transcript")
    );
    left.append(alts);

    const promptText = !canApply
      ? "No word timing. Listen nearby and keep the transcript or edit the subtitle manually."
      : choice && choice !== "pending" ? "Saved. Select again to undo."
      : "Listen, then choose the wording for your subtitles.";
    left.append(make("p", "lr-choose-prompt", promptText));

    // 5. Collapsible Prism + 105B technical details
    const techDetails = make("details", "prism-details");
    const techSummary = make("summary", "", "Why was this flagged?");
    const techBody = make("div", "prism-details-body");
    if (meaning.reason) {
      techBody.append(make("p", "", meaning.reason));
    }
    if (meaning.prism) {
      const p = meaning.prism;
      const probs = Object.entries(p.probabilities || {})
        .sort((x, y) => y[1] - x[1])
        .map(([k, v]) => `${k}: ${Math.round(v * 100)}%`)
        .join(" · ");
      const prismLine = make(
        "p",
        "prism-badge",
        `Sarvam Prism (${p.model}): ${p.choice} (${Math.round((p.confidence || 0) * 100)}%, urgency ${p.score}/5)` +
          (probs ? ` — ${probs}` : "") +
          (meaning.precedence_applied ? " · Deterministic rule took precedence" : "")
      );
      techBody.append(prismLine);
    }
    if (note) {
      techBody.append(make("p", "muted-meta", `Sarvam 105B · ${Math.round(note.confidence * 100)}% confidence`));
      const noteP = make("p", "", `${note.hindi_explanation} ${note.uncertainty_note}`);
      noteP.lang = "hi";
      techBody.append(noteP);
    }
    techDetails.append(techSummary, techBody);
    left.append(techDetails);

    // 6. Right column: Animated Listening Room Vinyl Turntable
    const deck = buildListeningDeck(triggerContextPlay);
    deck.querySelector(".vinyl").disabled = start == null;
    stage.append(left, deck);
    card.append(stage);
    items.append(card);
  }

  // Display actual exported text, including punctuation.
  const blocks = srt.trim() ? srt.trim().split(/\r?\n\r?\n/).map((b) => b.split(/\r?\n/)) : [];
  const millis = (stamp) => {
    const [h, m, s, ms] = stamp.split(/[:,]/).map(Number);
    return ((h * 60 + m) * 60 + s) * 1000 + ms;
  };
  const current = issues[activeReviewIssueIndex];
  const start = current?.start ?? current?.nearest_spoken_anchor;
  const cue = start == null ? null : blocks.find(([, time]) => {
    const [from, to] = time.split(" --> ").map(millis);
    return from <= Math.round(start * 1000) && Math.round(start * 1000) < to;
  });
  const status = pending ? (recorded ? "Choose a spelling" : `${pending} left to review`) :
    applied ? "Edits applied" : "Original transcript";
  byId("cue-state").textContent = blocks.length ? status + " · " +
    (cue ? "Cue " + cue[0] + " of " + blocks.length + " · " + cue[1].split(" --> ").map((stamp) => (millis(stamp) / 1000).toFixed(3)).join(" → ") + " s" : blocks.length + (blocks.length === 1 ? " cue" : " cues")) : "No timed subtitles available";
  const preview = byId("cue-text");
  const line = cue ? cue.slice(2).join(" ") : "";
  preview.textContent = line;
  if (cue && current) {
    const state = decisions[activeReviewIssueIndex];
    const word = state === "script" ? current.intended :
      state === "accepted" ? reviews.get(activeReviewIssueIndex)?.suggested_caption_text : current.observed;
    const offset = word ? line.indexOf(word) : -1;
    if (offset >= 0) {
      preview.replaceChildren(line.slice(0, offset), make("mark", "", word), line.slice(offset + word.length));
    }
  }

  const strip = byId("sr-word-strip");
  if (strip) {
    strip.hidden = true;
  }

  const save = byId("quick-download");
  const draft = manual && !review && pending > 0;
  save.disabled = (!draft && pending > 0) || !blocks.length;
  save.textContent = draft ? "Download draft SRT" : recorded ? "Download Hindi SRT" : "Download SRT";
  save.onclick = () => download(applied > 0);

  // Printed Review Receipt
  const reviewWork = items.parentElement;
  if (reviewWork) {
    let receipt = byId("review-receipt");
    if (!receipt) {
      receipt = make("div", "review-receipt print ticket lr-receipt");
      receipt.id = "review-receipt";
      receipt.setAttribute("role", "status");
      reviewWork.append(receipt);
    }
    const progress = issues.length - pending;
    const head = make("div", "lr-receipt-head");
    head.append(make("span", "lr-receipt-tag", "REVIEW RECEIPT"), make("span", "lr-receipt-meta", `${progress} of ${issues.length} reviewed`));

    const stats = make("div", "lr-receipt-grid");
    for (const [k, v] of [
      ["Critical", String(criticalCount)],
      ["Wording", String(warningCount)],
      ["Harmless", String(harmlessCount)],
      ["Applied", String(applied)],
      ["Kept", String(rejected)],
      ["Pending", String(pending)],
    ]) {
      const cell = make("div", "lr-receipt-cell");
      cell.append(make("small", "", k), make("strong", "", v));
      stats.append(cell);
    }
    const foot = make("p", "lr-receipt-foot", "Original word timings preserved. A transcript difference alone cannot prove a pronunciation error.");
    receipt.replaceChildren(head, stats, foot);
  }
}

// Drives the Voice Lab aluminum VU bars strictly from real decoded peaks while audio plays.
function attachStudioMeter({ audioA, audioB, getPeaks }) {
  const plate = document.getElementById("vl-meter-plate");
  if (!plate || !audioA) return;
  const bars = [...plate.querySelectorAll(".vu-bar")];
  const trackEl = document.getElementById("vl-vu-track");
  const labelEl = document.getElementById("vl-vu-label");
  let rafId = 0;

  const isReduced = () =>
    document.documentElement.classList.contains("still") ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const clearBars = () => {
    cancelAnimationFrame(rafId);
    rafId = 0;
    plate.classList.remove("is-live");
    bars.forEach((bar) => bar.style.removeProperty("--trim"));
  };

  const bindTrack = (el, slot, desc) => {
    if (!el) return;
    let peaks = null;
    let loadingFor = "";

    const ensurePeaks = async () => {
      const src = el.currentSrc || el.src;
      if (!src || loadingFor === src) return;
      loadingFor = src;
      peaks = await getPeaks(src);
    };

    const step = () => {
      if (el.paused || el.ended || isReduced()) {
        clearBars();
        return;
      }
      if (peaks && peaks.length && Number.isFinite(el.duration) && el.duration > 0) {
        const frac = Math.max(0, Math.min(0.999, el.currentTime / el.duration));
        const idx = Math.min(peaks.length - 1, Math.floor(frac * peaks.length));
        bars.forEach((bar, offset) => {
          const val = peaks[Math.min(peaks.length - 1, idx + offset)] ?? 0;
          bar.style.setProperty("--trim", `${Math.max(4, 100 - Math.max(8, val))}%`);
        });
      }
      rafId = requestAnimationFrame(step);
    };

    el.addEventListener("play", () => {
      clearBars();
      if (trackEl) trackEl.textContent = slot;
      if (labelEl) labelEl.textContent = desc;
      if (isReduced()) return;
      plate.classList.add("is-live");
      ensurePeaks().then(() => {
        if (!el.paused && !el.ended && !isReduced()) {
          rafId = requestAnimationFrame(step);
        }
      });
    });

    el.addEventListener("pause", clearBars);
    el.addEventListener("ended", clearBars);
  };

  bindTrack(audioA, "A", "ORIGINAL TAKE");
  bindTrack(audioB, "B", "SYNTHESIZED TTS");
}
