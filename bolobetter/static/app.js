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
const clearSessionBtn = document.getElementById("clear-session-btn");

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
const issuesListEl = document.getElementById("issues-list");
const reviewBtn = document.getElementById("review-btn");
const reviewStatusEl = document.getElementById("review-status");
const reviewErrorEl = document.getElementById("review-error");

const tabObservedSrtBtn = document.getElementById("tab-observed-srt");
const tabCorrectedSrtBtn = document.getElementById("tab-corrected-srt");
const appliedCountBadgeEl = document.getElementById("applied-count-badge");
const srtStatusEl = document.getElementById("srt-status");
const srtOutputEl = document.getElementById("srt-output");
const copySrtBtn = document.getElementById("copy-srt-btn");
const downloadSrtBtn = document.getElementById("download-srt-btn");

let localAudioUrl = null;
let clientDetectedDuration = null;
let observedChipEntries = [];
let currentAnalysis = null;
let currentReview = null;
let currentDecisions = {};
let currentCorrectedSrt = "";
let activeSrtTab = "observed";

const CATEGORY_LABELS = {
  orthographic_variant: "Orthographic variant",
  possible_transcription_mistake: "Possible transcription mistake",
  possible_genuinely_changed_word: "Possible changed word",
};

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

function showReviewError(message) {
  reviewErrorEl.textContent = message;
  reviewErrorEl.classList.remove("hidden");
}

function clearReviewError() {
  reviewErrorEl.textContent = "";
  reviewErrorEl.classList.add("hidden");
}

function updateScriptWordCount() {
  const words = scriptInput.value.trim().split(/\s+/).filter(Boolean);
  scriptWordCount.textContent = `${words.length} ${words.length === 1 ? "word" : "words"}`;
}

function seekAndPlay(seconds, label) {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds) || !audioPlayer.src) {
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

function updateSrtView() {
  const observedText = currentAnalysis ? currentAnalysis.srt_text : "";
  const correctedText = currentCorrectedSrt || observedText;

  tabObservedSrtBtn.classList.toggle("active", activeSrtTab === "observed");
  tabObservedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "observed"));
  tabCorrectedSrtBtn.classList.toggle("active", activeSrtTab === "corrected");
  tabCorrectedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "corrected"));

  const text = activeSrtTab === "corrected" ? correctedText : observedText;
  srtOutputEl.value = text || "(No timed words returned for SRT export.)";
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) {
      throw new Error("Health endpoint failed");
    }
    const data = await res.json();
    if (data.api_key_configured) {
      healthPill.textContent = `Ready · ${data.model} + ${data.review_model} (max ${data.max_audio_seconds}s)`;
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

async function submitDecision(issueIndex, decision) {
  clearReviewError();
  try {
    const res = await fetch("/api/decisions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ issue_index: issueIndex, decision }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Failed to update suggestion decision.");
    }
    currentDecisions = payload.decisions || {};
    const srtMeta = payload.corrected_srt || {};
    currentCorrectedSrt = srtMeta.srt_text || currentAnalysis.srt_text;
    appliedCountBadgeEl.textContent = String(srtMeta.applied_count || 0);

    if ((srtMeta.applied_count || 0) > 0) {
      activeSrtTab = "corrected";
      srtStatusEl.textContent = `Applied ${srtMeta.applied_count} suggestion(s) with verified Saaras v4 timestamps preserved`;
    } else {
      srtStatusEl.textContent = "Preserves verified Saaras v4 word timestamps";
    }
    if (srtMeta.skipped_untimed_issues && srtMeta.skipped_untimed_issues.length > 0) {
      srtStatusEl.textContent += " (untimed missing words excluded from timed SRT)";
    }

    renderIssuesList(currentAnalysis.alignment.potential_issues);
    updateSrtView();
  } catch (err) {
    showReviewError(err instanceof Error ? err.message : "Failed to save decision.");
  }
}

function renderIssuesList(issues) {
  issuesListEl.innerHTML = "";
  issuesCountEl.textContent = String(issues.length);

  if (issues.length === 0) {
    issuesEmptyEl.classList.remove("hidden");
    reviewBtn.disabled = true;
    reviewStatusEl.textContent = "No mismatches detected; Sarvam 105B review not needed.";
    return;
  }

  issuesEmptyEl.classList.add("hidden");
  reviewBtn.disabled = false;

  const labelMap = {
    changed: "Changed (potential)",
    missing: "Missing (potential)",
    extra: "Extra (potential)",
  };
  const reviewsByIndex = new Map();
  if (currentReview && Array.isArray(currentReview.reviews)) {
    for (const item of currentReview.reviews) {
      reviewsByIndex.set(item.issue_index, item);
    }
  }

  issues.forEach((issue, idx) => {
    const card = document.createElement("article");
    card.className = "issue-item";

    const top = document.createElement("div");
    top.className = "issue-top";

    const wordsWrap = document.createElement("div");
    wordsWrap.className = "issue-words";

    const typePill = document.createElement("span");
    typePill.className = `type-pill ${issue.status}`;
    typePill.textContent = labelMap[issue.status] || issue.status;
    wordsWrap.appendChild(typePill);

    const diffSpan = document.createElement("span");
    diffSpan.textContent = `${issue.intended ?? "—"} → ${issue.observed ?? "—"}`;
    wordsWrap.appendChild(diffSpan);

    const metaWrap = document.createElement("div");
    metaWrap.className = "issue-meta";
    const timeText = document.createElement("span");
    if (issue.start !== null) {
      timeText.textContent = `${formatSec(issue.start)} – ${formatSec(issue.end)}`;
    } else if (issue.nearest_spoken_anchor !== null) {
      timeText.textContent = `~${formatSec(issue.nearest_spoken_anchor)} (anchor)`;
    } else {
      timeText.textContent = "Untimed";
    }
    metaWrap.appendChild(timeText);

    const jumpTarget = issue.start !== null ? issue.start : issue.nearest_spoken_anchor;
    if (jumpTarget !== null) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "jump-btn";
      btn.textContent = "▶ Listen";
      btn.addEventListener("click", () =>
        seekAndPlay(jumpTarget, issue.observed || issue.intended || "")
      );
      metaWrap.appendChild(btn);
    }

    top.append(wordsWrap, metaWrap);
    card.appendChild(top);

    const reviewItem = reviewsByIndex.get(idx);
    if (reviewItem) {
      const decision = currentDecisions[String(idx)] || "pending";
      const reviewBox = document.createElement("div");
      reviewBox.className = "review-box";

      const badgeRow = document.createElement("div");
      badgeRow.className = "review-badges";

      const catPill = document.createElement("span");
      catPill.className = `category-pill ${reviewItem.category}`;
      catPill.textContent = CATEGORY_LABELS[reviewItem.category] || reviewItem.category;
      badgeRow.appendChild(catPill);

      const confSpan = document.createElement("span");
      confSpan.className = "muted-meta";
      confSpan.textContent = `Confidence: ${Math.round(reviewItem.confidence * 100)}% (${reviewItem.confidence_label})`;
      badgeRow.appendChild(confSpan);

      const decisionPill = document.createElement("span");
      decisionPill.className = `decision-pill ${decision}`;
      decisionPill.textContent = decision.toUpperCase();
      badgeRow.appendChild(decisionPill);

      const expP = document.createElement("p");
      expP.className = "review-explanation";
      expP.textContent = reviewItem.hindi_explanation;

      const uncP = document.createElement("p");
      uncP.className = "review-uncertainty";
      uncP.textContent = reviewItem.uncertainty_note;

      const actionsRow = document.createElement("div");
      actionsRow.className = "review-actions";

      const sugSpan = document.createElement("span");
      sugSpan.className = "suggestion-chip";
      if (!reviewItem.can_apply_to_timed_caption) {
        sugSpan.textContent = "No timed caption replacement available (preserves verified timestamps)";
      } else if (reviewItem.suggested_caption_text === "") {
        sugSpan.textContent = "Suggested caption edit: remove extra word";
      } else {
        sugSpan.textContent = `Suggested caption: ${reviewItem.suggested_caption_text}`;
      }
      actionsRow.appendChild(sugSpan);

      if (reviewItem.can_apply_to_timed_caption) {
        const btnGroup = document.createElement("div");
        btnGroup.className = "decision-buttons";

        const acceptBtn = document.createElement("button");
        acceptBtn.type = "button";
        acceptBtn.className = `decision-btn accept ${decision === "accepted" ? "active" : ""}`;
        acceptBtn.textContent = decision === "accepted" ? "Accepted" : "Accept";
        acceptBtn.addEventListener("click", () =>
          submitDecision(idx, decision === "accepted" ? "pending" : "accepted")
        );

        const rejectBtn = document.createElement("button");
        rejectBtn.type = "button";
        rejectBtn.className = `decision-btn reject ${decision === "rejected" ? "active" : ""}`;
        rejectBtn.textContent = decision === "rejected" ? "Rejected" : "Reject";
        rejectBtn.addEventListener("click", () =>
          submitDecision(idx, decision === "rejected" ? "pending" : "rejected")
        );

        btnGroup.append(acceptBtn, rejectBtn);
        actionsRow.appendChild(btnGroup);
      }

      reviewBox.append(badgeRow, expP, uncP, actionsRow);
      card.appendChild(reviewBox);
    }

    issuesListEl.appendChild(card);
  });
}

function renderResults(data, options = {}) {
  currentAnalysis = data;
  currentReview = options.review || null;
  currentDecisions = options.decisions || {};
  const correctedMeta = options.correctedSrt || null;
  currentCorrectedSrt = correctedMeta ? correctedMeta.srt_text : data.srt_text;
  const appliedCount = correctedMeta ? correctedMeta.applied_count || 0 : 0;
  appliedCountBadgeEl.textContent = String(appliedCount);
  activeSrtTab = appliedCount > 0 ? "corrected" : "observed";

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

  if (currentReview) {
    reviewStatusEl.textContent =
      currentReview.skipped_reason ||
      `Reviewed by ${currentReview.model} (${currentReview.reviews.length} item(s))`;
  } else {
    reviewStatusEl.textContent =
      "Run Sarvam 105B review to classify orthographic variants vs possible transcription or spoken changes.";
  }

  renderSideBySide(alignment.items);
  renderIssuesList(alignment.potential_issues);
  updateSrtView();
  resultsSection.classList.remove("hidden");
  clearSessionBtn.classList.remove("hidden");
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
  const file = audioInput.files && audioInput.files[0];
  if (!file) {
    return;
  }
  clientDetectedDuration = audioPlayer.duration;
  audioMeta.textContent = `${file.name} · ${clientDetectedDuration.toFixed(2)}s`;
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
  clearReviewError();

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

reviewBtn.addEventListener("click", async () => {
  clearReviewError();
  reviewBtn.disabled = true;
  reviewBtn.textContent = "Reviewing with Sarvam 105B…";

  try {
    const response = await fetch("/api/review", { method: "POST" });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Sarvam 105B review failed.");
    }
    currentReview = payload.review;
    currentDecisions = payload.decisions || {};
    const srtMeta = payload.corrected_srt || {};
    currentCorrectedSrt = srtMeta.srt_text || currentAnalysis.srt_text;
    appliedCountBadgeEl.textContent = String(srtMeta.applied_count || 0);
    reviewStatusEl.textContent =
      currentReview.skipped_reason ||
      `Reviewed by ${currentReview.model} (${currentReview.reviews.length} item(s))`;
    renderIssuesList(currentAnalysis.alignment.potential_issues);
    updateSrtView();
  } catch (err) {
    showReviewError(err instanceof Error ? err.message : "Failed to review mismatches.");
    reviewBtn.disabled = false;
  } finally {
    reviewBtn.textContent = "Review Mismatches (Sarvam 105B)";
  }
});

tabObservedSrtBtn.addEventListener("click", () => {
  activeSrtTab = "observed";
  updateSrtView();
});

tabCorrectedSrtBtn.addEventListener("click", () => {
  activeSrtTab = "corrected";
  updateSrtView();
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
  link.download =
    activeSrtTab === "corrected" ? "bolobetter-corrected.srt" : "bolobetter-observed.srt";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

clearSessionBtn.addEventListener("click", async () => {
  await fetch("/api/session", { method: "DELETE" }).catch(() => {});
  currentAnalysis = null;
  currentReview = null;
  currentDecisions = {};
  currentCorrectedSrt = "";
  resultsSection.classList.add("hidden");
  clearSessionBtn.classList.add("hidden");
  audioPlayer.removeAttribute("src");
  audioPlayer.load();
  audioMeta.textContent = "No file selected";
  nowPlayingWord.textContent = "Session cleared. Select an audio file to preview playback.";
});

async function loadSessionState() {
  try {
    const res = await fetch("/api/session/state");
    if (!res.ok) {
      return;
    }
    const payload = await res.json();
    const data = payload.analysis;
    scriptInput.value = data.intended_script || "";
    updateScriptWordCount();
    if (data.mode) {
      modeSelect.value = data.mode;
    }
    if (data.requested_language_code) {
      languageSelect.value = data.requested_language_code;
    }
    audioMeta.textContent = `${data.audio_filename} · ${Number(data.audio_duration_seconds).toFixed(2)}s`;
    audioPlayer.src = "/api/session/audio";
    nowPlayingWord.textContent = `Loaded ${data.audio_filename} from your private browser session.`;
    renderResults(data, {
      review: payload.review,
      decisions: payload.decisions,
      correctedSrt: payload.corrected_srt,
    });
  } catch {
    // Ignore when no session state exists.
  }
}

updateScriptWordCount();
checkHealth();
loadSessionState();
