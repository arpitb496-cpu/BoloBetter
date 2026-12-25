const form = document.getElementById("analyze-form");
const scriptInput = document.getElementById("script-input");
const scriptWordCount = document.getElementById("script-word-count");
const audioInput = document.getElementById("audio-input");
const audioMeta = document.getElementById("audio-meta");
const audioPlayer = document.getElementById("audio-player");
const nowPlayingWord = document.getElementById("now-playing-word");
const modeSelect = document.getElementById("mode-select");
const languageSelect = document.getElementById("language-select");
const analyzeBtn = document.getElementById("analyze-btn");
const errorBanner = document.getElementById("error-banner");
const healthPill = document.getElementById("health-pill");

const resultsSection = document.getElementById("results-section");
const cautionText = document.getElementById("caution-text");
const metricWer = document.getElementById("metric-wer");
const metricWerSub = document.getElementById("metric-wer-sub");
const metricMatched = document.getElementById("metric-matched");
const metricAccuracy = document.getElementById("metric-accuracy");
const metricChanged = document.getElementById("metric-changed");
const metricMissing = document.getElementById("metric-missing");
const metricExtra = document.getElementById("metric-extra");
const metricDuration = document.getElementById("metric-duration");
const metricLang = document.getElementById("metric-lang");

const intendedTokensEl = document.getElementById("intended-tokens");
const observedTokensEl = document.getElementById("observed-tokens");
const issuesCountEl = document.getElementById("issues-count");
const issuesEmptyEl = document.getElementById("issues-empty");
const issuesTableEl = document.getElementById("issues-table");
const issuesTbodyEl = document.getElementById("issues-tbody");
const srtOutputEl = document.getElementById("srt-output");
const copySrtBtn = document.getElementById("copy-srt-btn");
const downloadSrtBtn = document.getElementById("download-srt-btn");

let localAudioUrl = null;
let clientDetectedDuration = null;
let observedChipEntries = [];

function formatSec(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Untimed";
  }
  return `${Number(value).toFixed(2)}s`;
}

function showError(message) {
  errorBanner.textContent = message;
  errorBanner.classList.remove("hidden");
}

function clearError() {
  errorBanner.textContent = "";
  errorBanner.classList.add("hidden");
}

function updateScriptWordCount() {
  const words = scriptInput.value.trim().split(/\s+/).filter(Boolean);
  scriptWordCount.textContent = `${words.length} ${words.length === 1 ? "word" : "words"}`;
}

function seekAndPlay(seconds, label) {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) {
    return;
  }
  if (!audioPlayer.src) {
    return;
  }
  audioPlayer.currentTime = Math.max(0, Number(seconds));
  audioPlayer.play().catch(() => {});
  if (label) {
    nowPlayingWord.textContent = `Playing near ${formatSec(seconds)} — ${label}`;
  }
}

function updateActiveWordHighlight() {
  const currentTime = audioPlayer.currentTime;
  let activeWordText = null;

  for (const entry of observedChipEntries) {
    const isActive =
      entry.start !== null &&
      entry.end !== null &&
      currentTime >= entry.start &&
      currentTime <= entry.end + 0.05;

    entry.el.classList.toggle("active-word", isActive);
    if (isActive) {
      activeWordText = `${entry.text} (${formatSec(entry.start)}–${formatSec(entry.end)})`;
    }
  }

  if (activeWordText) {
    nowPlayingWord.textContent = `Speaking: ${activeWordText}`;
  }
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) {
      throw new Error("Health endpoint failed");
    }
    const data = await res.json();
    if (data.api_key_configured) {
      healthPill.textContent = `Ready · ${data.model} (max ${data.max_audio_seconds}s)`;
      healthPill.classList.add("ready");
    } else {
      healthPill.textContent = "SARVAM_API_KEY missing in .env";
      healthPill.classList.add("warn");
    }
  } catch {
    healthPill.textContent = "Backend unreachable";
    healthPill.classList.add("warn");
  }
}

function renderSideBySide(items) {
  intendedTokensEl.innerHTML = "";
  observedTokensEl.innerHTML = "";
  observedChipEntries = [];

  for (const item of items) {
    if (item.intended !== null) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = `token-chip ${item.status}`;
      const labelSpan = document.createElement("span");
      labelSpan.textContent = item.intended;
      chip.appendChild(labelSpan);

      const seekTarget = item.start !== null ? item.start : item.nearest_spoken_anchor;
      if (item.status === "missing") {
        const timeSpan = document.createElement("span");
        timeSpan.className = "token-time";
        timeSpan.textContent = seekTarget !== null ? `~${formatSec(seekTarget)}` : "omitted";
        chip.appendChild(timeSpan);
        chip.title =
          seekTarget !== null
            ? `Potential omission — jump near ${formatSec(seekTarget)} to verify`
            : "Potential omission (no spoken timestamp)";
      } else if (item.start !== null) {
        const timeSpan = document.createElement("span");
        timeSpan.className = "token-time";
        timeSpan.textContent = formatSec(item.start);
        chip.appendChild(timeSpan);
        chip.title =
          item.status === "changed"
            ? `Potential change (heard "${item.observed}" at ${formatSec(item.start)}–${formatSec(item.end)})`
            : `Matched at ${formatSec(item.start)}–${formatSec(item.end)}`;
      }

      if (seekTarget !== null) {
        chip.addEventListener("click", () => seekAndPlay(seekTarget, item.intended));
      } else {
        chip.classList.add("no-seek");
      }
      intendedTokensEl.appendChild(chip);
    }

    if (item.observed !== null) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = `token-chip ${item.status}`;
      const labelSpan = document.createElement("span");
      labelSpan.textContent = item.observed;
      chip.appendChild(labelSpan);

      const timeSpan = document.createElement("span");
      timeSpan.className = "token-time";
      timeSpan.textContent = item.start !== null ? formatSec(item.start) : "untimed";
      chip.appendChild(timeSpan);

      if (item.start !== null) {
        chip.title = `${item.status} · ${formatSec(item.start)}–${formatSec(item.end)} (click to play)`;
        chip.addEventListener("click", () => seekAndPlay(item.start, item.observed));
      } else {
        chip.classList.add("no-seek");
        chip.title = "Word timestamp unavailable";
      }

      observedChipEntries.push({
        el: chip,
        text: item.observed,
        start: item.start,
        end: item.end,
      });
      observedTokensEl.appendChild(chip);
    }
  }
}

function renderIssuesTable(issues) {
  issuesTbodyEl.innerHTML = "";
  issuesCountEl.textContent = String(issues.length);

  if (issues.length === 0) {
    issuesEmptyEl.classList.remove("hidden");
    issuesTableEl.classList.add("hidden");
    return;
  }

  issuesEmptyEl.classList.add("hidden");
  issuesTableEl.classList.remove("hidden");

  const labelMap = {
    changed: "Changed (potential)",
    missing: "Missing (potential)",
    extra: "Extra (potential)",
  };

  for (const issue of issues) {
    const tr = document.createElement("tr");

    const typeTd = document.createElement("td");
    const pill = document.createElement("span");
    pill.className = `type-pill ${issue.status}`;
    pill.textContent = labelMap[issue.status] || issue.status;
    typeTd.appendChild(pill);

    const intendedTd = document.createElement("td");
    intendedTd.textContent = issue.intended ?? "—";

    const observedTd = document.createElement("td");
    observedTd.textContent = issue.observed ?? "—";

    const timeTd = document.createElement("td");
    if (issue.start !== null) {
      timeTd.textContent = `${formatSec(issue.start)} – ${formatSec(issue.end)}`;
    } else if (issue.nearest_spoken_anchor !== null) {
      timeTd.textContent = `~${formatSec(issue.nearest_spoken_anchor)} (anchor)`;
    } else {
      timeTd.textContent = "Untimed";
    }

    const actionTd = document.createElement("td");
    const jumpTarget = issue.start !== null ? issue.start : issue.nearest_spoken_anchor;
    if (jumpTarget !== null) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "jump-btn";
      btn.textContent = "▶ Listen";
      btn.addEventListener("click", () =>
        seekAndPlay(jumpTarget, issue.observed || issue.intended || "")
      );
      actionTd.appendChild(btn);
    } else {
      actionTd.textContent = "—";
    }

    tr.append(typeTd, intendedTd, observedTd, timeTd, actionTd);
    issuesTbodyEl.appendChild(tr);
  }
}

function renderResults(data) {
  const { alignment } = data;
  const { metrics } = alignment;

  cautionText.textContent = alignment.caution_note;
  metricWer.textContent = `${metrics.wer_percent}%`;
  metricWerSub.textContent = `${metrics.edit_distance} edits / ${metrics.reference_words} script words`;
  metricMatched.textContent = String(metrics.matches);
  metricAccuracy.textContent = `${metrics.accuracy_percent}% word match`;
  metricChanged.textContent = String(metrics.substitutions);
  metricMissing.textContent = String(metrics.deletions);
  metricExtra.textContent = String(metrics.insertions);
  metricDuration.textContent = `${Number(data.audio_duration_seconds).toFixed(2)}s`;
  metricLang.textContent = `${data.detected_language_code || data.requested_language_code} · ${data.mode}`;

  renderSideBySide(alignment.items);
  renderIssuesTable(alignment.potential_issues);

  srtOutputEl.value = data.srt_text || "(No timed words returned for SRT export.)";
  resultsSection.classList.remove("hidden");
}

scriptInput.addEventListener("input", updateScriptWordCount);

audioInput.addEventListener("change", () => {
  clearError();
  clientDetectedDuration = null;
  audioMeta.classList.remove("over-limit");

  if (localAudioUrl) {
    URL.revokeObjectURL(localAudioUrl);
    localAudioUrl = null;
  }

  const file = audioInput.files && audioInput.files[0];
  if (!file) {
    audioPlayer.removeAttribute("src");
    audioPlayer.load();
    audioMeta.textContent = "No file selected";
    nowPlayingWord.textContent = "Select an audio file to preview playback.";
    return;
  }

  localAudioUrl = URL.createObjectURL(file);
  audioPlayer.src = localAudioUrl;
  audioMeta.textContent = `${file.name} (checking duration…)`;
  nowPlayingWord.textContent = `Loaded ${file.name} — ready for playback.`;
});

audioPlayer.addEventListener("loadedmetadata", () => {
  if (!Number.isFinite(audioPlayer.duration)) {
    return;
  }
  clientDetectedDuration = audioPlayer.duration;
  const file = audioInput.files && audioInput.files[0];
  const name = file ? file.name : "Audio";
  audioMeta.textContent = `${name} · ${clientDetectedDuration.toFixed(2)}s`;
  if (clientDetectedDuration > 30.0) {
    audioMeta.classList.add("over-limit");
    showError(
      `Selected audio is ${clientDetectedDuration.toFixed(2)}s, which exceeds the 30.0s Phase 1 limit.`
    );
  }
});

audioPlayer.addEventListener("timeupdate", updateActiveWordHighlight);

document.querySelectorAll(".speed-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const rate = Number(btn.dataset.rate || 1);
    audioPlayer.playbackRate = rate;
    document.querySelectorAll(".speed-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  const script = scriptInput.value.trim();
  const file = audioInput.files && audioInput.files[0];

  if (!script) {
    showError("Please enter your intended Hindi or Hinglish script.");
    return;
  }
  if (!file) {
    showError("Please select an audio file (up to 30 seconds).");
    return;
  }
  if (clientDetectedDuration !== null && clientDetectedDuration > 30.0) {
    showError(
      `Audio duration is ${clientDetectedDuration.toFixed(2)}s, exceeding the 30.0s Phase 1 limit.`
    );
    return;
  }

  const formData = new FormData();
  formData.append("intended_script", script);
  formData.append("audio_file", file);
  formData.append("mode", modeSelect.value);
  formData.append("language_code", languageSelect.value);

  analyzeBtn.disabled = true;
  analyzeBtn.textContent = "Transcribing with Saaras v4…";

  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      body: formData,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Transcription request failed.");
    }
    renderResults(payload);
  } catch (err) {
    showError(err instanceof Error ? err.message : "Failed to analyze narration.");
  } finally {
    analyzeBtn.disabled = false;
    analyzeBtn.textContent = "Transcribe & Compare";
  }
});

copySrtBtn.addEventListener("click", async () => {
  if (!srtOutputEl.value) {
    return;
  }
  try {
    await navigator.clipboard.writeText(srtOutputEl.value);
    copySrtBtn.textContent = "Copied!";
    setTimeout(() => {
      copySrtBtn.textContent = "Copy SRT";
    }, 1500);
  } catch {
    srtOutputEl.select();
  }
});

downloadSrtBtn.addEventListener("click", () => {
  const text = srtOutputEl.value;
  if (!text) {
    return;
  }
  const blob = new Blob([text], { type: "application/x-subrip;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "bolobetter-observed.srt";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

updateScriptWordCount();
checkHealth();
