// Decode each loaded clip once, in the browser. Unsupported codecs still play
// through the native audio control. Never substitute an illustrative waveform.
const reviewAudio = new WeakMap();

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
  const left = clipStart ?? Math.max(0, start - 0.5);
  const right = clipEnd ?? Math.min(audio.duration, end + 0.5);
  const data = audio.getChannelData(0);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const columns = 110;
  const step = (right - left) / columns;
  const peaks = [];
  for (let i = 0; i < columns; i++) {
    let peak = 0;
    const from = Math.floor((left + i * step) * audio.sampleRate);
    const to = Math.floor((left + (i + 1) * step) * audio.sampleRate);
    for (let j = from; j < to; j++) peak = Math.max(peak, Math.abs(data[j]));
    peaks.push(peak);
  }
  const scale = Math.max(0.001, ...peaks);
  peaks.forEach((peak, i) => {
    const time = left + (i + 0.5) * step;
    const height = Math.max(1, peak / scale * canvas.height);
    ctx.fillStyle = time >= start && time <= end ? "#076854" : "#819c91";
    ctx.fillRect(i * 6, (canvas.height - height) / 2, 4, height);
  });
  canvas.parentElement.hidden = false;
}

function updateReviewPlayback(player) {
  const t = player.currentTime;
  for (const el of document.querySelectorAll(".issue-item[data-start]")) {
    const start = Number(el.dataset.start);
    const end = Number(el.dataset.end);
    const left = Math.max(0, start - 0.5);
    const right = Math.min(player.duration, end + 0.5);
    el.classList.toggle("speaking", !player.paused && t >= start && t < end);
    const show = !player.paused && t >= left && t <= right;
    el.classList.toggle("playing", show);
    if (show) el.style.setProperty("--elapsed", (100 * (t - left) / (right - left)) + "%");
  }
}

// Shared by the isolated demo and local app. Only renders the data passed in.
function renderCaptionReview({ analysis, review, decisions, srt, play, decide, download, recorded, readAudio }) {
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

  let pending = 0;
  let applied = 0;
  issues.forEach((issue, index) => {
    const note = reviews.get(index);
    const choice = decisions[index];
    const card = make("article", "issue-item");
    const row = make("div", "issue-top");
    const spoken = issue.observed || "Missing";
    const script = issue.intended || "Extra word";
    const words = make("div", "issue-words");
    for (const [label, word] of [["Transcript", spoken], ["Script", script]]) {
      const pair = make("div", "word-pair");
      const value = make("strong", "", word);
      value.lang = "hi";
      pair.append(make("span", "muted-meta", label), value);
      words.append(pair);
    }
    const controls = make("div", "issue-meta");
    const start = issue.start ?? issue.nearest_spoken_anchor;
    const end = issue.end;
    if (start != null) {
      const timed = issue.start != null && end != null;
      const time = timed ? start.toFixed(3) + "–" + end.toFixed(3) + " s" : "Near " + start.toFixed(3) + " s";
      controls.append(make("span", "word-time", time));
      if (timed) {
        controls.append(action("▶ Listen in context", "ts-button context-play", () =>
          play(Math.max(0, start - 0.5), { label: spoken, endSeconds: end + 0.5 })));
      }
      controls.append(action(timed ? "Word only" : "Play nearby", "jump-btn", () =>
        play(start, { label: spoken, endSeconds: timed ? end : start + 1.5 })));
    } else {
      controls.textContent = "No timing available";
    }
    row.append(words);
    if (issue.start != null && end != null && end > issue.start) {
      card.dataset.start = issue.start;
      card.dataset.end = end;
      const wave = make("div", "phrase-wave");
      wave.hidden = true;
      const canvas = make("canvas", "");
      canvas.width = 660;
      canvas.height = 92;
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", "Audio in context. Orange marks the flagged word.");
      wave.append(canvas);
      row.append(wave);
      drawPhrase(canvas, analysis, readAudio, start, end);
    }
    row.append(controls);
    card.append(row);

    if (note) {
      const box = make("div", "review-box");
      const reason = note.category === "orthographic_variant"
        ? "Same recording. Only subtitle spelling changes."
        : (CATEGORY_LABELS[note.category] || note.category) + ". Check the audio before deciding.";
      box.append(make("p", "review-explanation", reason));
      const details = make("details", "model-note");
      const explanation = make("p", "", note.hindi_explanation + " " + note.uncertainty_note);
      explanation.lang = "hi";
      details.append(make("summary", "", "Sarvam 105B review · " + Math.round(note.confidence * 100) + "% confidence"), explanation);
      box.append(details);
      if (note.can_apply_to_timed_caption) {
        if (choice === "accepted") applied++;
        else if (choice !== "rejected") pending++;
        const buttons = make("div", "decision-buttons");
        const suggested = note.suggested_caption_text;
        const rejectLabel = /^[0-9\u0966-\u096f]+$/.test(spoken) ? "Keep numeral " + spoken : "Keep " + spoken;
        for (const [state, cls, label] of [
          ["accepted", "accept", suggested ? "Write " + suggested + " in subtitles" : "Remove extra word"],
          ["rejected", "reject", rejectLabel],
        ]) {
          const selected = choice === state;
          const button = action((selected ? "✓ " : "") + label, "decision-btn " + cls + (selected ? " active" : ""), async () => {
            await decide(index, selected ? "pending" : state);
            items.children[index]?.querySelector("." + cls)?.focus({ preventScroll: true });
          });
          button.setAttribute("aria-pressed", String(selected));
          buttons.append(button);
        }
        box.append(buttons);
      } else {
        box.append(make("p", "muted-meta", "No timed edit available. Check this part manually."));
      }
      card.append(box);
    } else {
      card.append(make("div", "muted-meta", "Check this difference by ear. You can request a separate caption suggestion above."));
    }
    items.append(card);
  });

  // Display actual exported text, including punctuation. A single timed issue
  // can be located by interval even when the same word occurs multiple times.
  const blocks = srt.trim() ? srt.trim().split(/\r?\n\r?\n/).map((b) => b.split(/\r?\n/)) : [];
  const millis = (stamp) => {
    const [h, m, s, ms] = stamp.split(/[:,]/).map(Number);
    return ((h * 60 + m) * 60 + s) * 1000 + ms;
  };
  const start = issues.length === 1 ? issues[0].start : null;
  const cue = start == null ? null : blocks.find(([, time]) => {
    const [from, to] = time.split(" --> ").map(millis);
    return from <= Math.round(start * 1000) && Math.round(start * 1000) < to;
  });
  const status = pending ? (recorded ? "Choose a spelling" : "Decisions pending") : applied ? "Edits applied" :
    issues.length && !review ? "Unreviewed transcript" : "Original transcript";
  byId("cue-state").textContent = blocks.length ? status + " · " +
    (cue ? "Cue " + cue[0] + " of " + blocks.length + " · " + cue[1].split(" --> ").map((stamp) => (millis(stamp) / 1000).toFixed(3)).join(" → ") + " s" : blocks.length + " cues") : "No timed subtitles available";
  const preview = byId("cue-text");
  const line = cue ? cue.slice(2).join(" ") : "";
  preview.textContent = line;
  if (recorded && cue) {
    const word = applied ? reviews.get(0)?.suggested_caption_text : issues[0].observed;
    const offset = word ? line.indexOf(word) : -1;
    if (offset >= 0) {
      preview.replaceChildren(line.slice(0, offset), make("mark", "", word), line.slice(offset + word.length));
    }
  }
  const save = byId("quick-download");
  save.disabled = !!pending || !blocks.length;
  save.textContent = recorded ? "Download Hindi SRT" : "Download SRT";
  save.onclick = () => download(applied > 0);
}
