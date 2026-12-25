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
const loadDemoBtn = document.getElementById("load-demo-btn");
const clearSessionBtn = document.getElementById("clear-session-btn");

const resultsSection = document.getElementById("results-section");
const demoBanner = document.getElementById("demo-banner");
const demoBannerText = document.getElementById("demo-banner-text");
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
let currentIsRecordedDemo = false;
let activeSeekToken = 0;
let activeSegmentMonitor = null;
let activeSegmentBounds = null;
let isProgrammaticSeek = false;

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

function formatSecMs(value) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Untimed";
  }
  return `${Number(value).toFixed(3)}s`;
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

function stopSegmentMonitor() {
  if (activeSegmentMonitor !== null) {
    cancelAnimationFrame(activeSegmentMonitor);
    activeSegmentMonitor = null;
  }
  activeSegmentBounds = null;
}

function waitForAudioMetadata(audioEl, timeoutMs = 5000) {
  if (audioEl.readyState >= 1 && Number.isFinite(audioEl.duration)) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    let settled = false;
    const cleanup = () => {
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(timer);
      audioEl.removeEventListener("loadedmetadata", onReady);
      audioEl.removeEventListener("canplay", onReady);
      audioEl.removeEventListener("error", onError);
    };
    const timer = setTimeout(() => {
      cleanup();
      reject(new Error("Timed out waiting for audio metadata."));
    }, timeoutMs);
    const onReady = () => {
      if (audioEl.readyState >= 1) {
        cleanup();
        resolve();
      }
    };
    const onError = () => {
      cleanup();
      reject(new Error("Failed to load audio metadata."));
    };

    audioEl.addEventListener("loadedmetadata", onReady);
    audioEl.addEventListener("canplay", onReady);
    audioEl.addEventListener("error", onError);
    if (audioEl.networkState === HTMLMediaElement.NETWORK_EMPTY && audioEl.src) {
      audioEl.load();
    }
  });
}

function seekAudioExact(audioEl, targetSeconds, timeoutMs = 4000) {
  const duration = Number.isFinite(audioEl.duration) ? audioEl.duration : targetSeconds;
  const clamped = Math.max(0, Math.min(Number(targetSeconds), duration));
  if (!audioEl.seeking && Math.abs(audioEl.currentTime - clamped) <= 0.005) {
    isProgrammaticSeek = true;
    audioEl.currentTime = clamped;
    isProgrammaticSeek = false;
    return Promise.resolve(audioEl.currentTime);
  }
  return new Promise((resolve) => {
    let settled = false;
    const cleanup = () => {
      if (settled) {
        return;
      }
      settled = true;
      isProgrammaticSeek = false;
      clearTimeout(timer);
      audioEl.removeEventListener("seeked", onSeeked);
    };
    const timer = setTimeout(() => {
      cleanup();
      resolve(audioEl.currentTime);
    }, timeoutMs);
    const onSeeked = () => {
      cleanup();
      resolve(audioEl.currentTime);
    };
    audioEl.addEventListener("seeked", onSeeked);
    isProgrammaticSeek = true;
    audioEl.currentTime = clamped;
  });
}

function finishBoundedSegment(token, bounds) {
  if (token !== activeSeekToken || !bounds) {
    return;
  }
  audioPlayer.pause();
  if (Math.abs(audioPlayer.currentTime - bounds.end) > 0.02) {
    isProgrammaticSeek = true;
    audioPlayer.currentTime = bounds.end;
    isProgrammaticSeek = false;
  }
  stopSegmentMonitor();
  updateActiveWordHighlight({ preserveStatus: true });
  nowPlayingWord.textContent = `Paused at ${formatSecMs(bounds.end)} — segment ${formatSecMs(bounds.start)}–${formatSecMs(bounds.end)} finished.`;
}

async function seekAndPlay(startSeconds, options = {}) {
  const { label = "", endSeconds = null } = options;
  if (startSeconds === null || startSeconds === undefined || Number.isNaN(startSeconds) || !audioPlayer.src) {
    return;
  }

  const token = ++activeSeekToken;
  stopSegmentMonitor();
  audioPlayer.pause();

  try {
    await waitForAudioMetadata(audioPlayer);
    if (token !== activeSeekToken) {
      return;
    }

    const duration = Number.isFinite(audioPlayer.duration) ? audioPlayer.duration : Number(startSeconds);
    const targetStart = Math.max(0, Math.min(Number(startSeconds), duration));
    const targetEnd =
      endSeconds !== null && endSeconds !== undefined && !Number.isNaN(endSeconds)
        ? Math.max(0, Math.min(Number(endSeconds), duration))
        : null;

    await seekAudioExact(audioPlayer, targetStart);
    if (token !== activeSeekToken) {
      return;
    }

    updateActiveWordHighlight({ preserveStatus: true });

    if (targetEnd !== null && targetEnd > targetStart) {
      const bounds = { start: targetStart, end: targetEnd, label };
      activeSegmentBounds = bounds;
      nowPlayingWord.textContent = `Playing segment ${formatSecMs(targetStart)}–${formatSecMs(targetEnd)} — ${label}`;

      const tick = () => {
        if (token !== activeSeekToken || !activeSegmentBounds) {
          return;
        }
        if (audioPlayer.currentTime >= bounds.end) {
          finishBoundedSegment(token, bounds);
          return;
        }
        if (!audioPlayer.paused) {
          activeSegmentMonitor = requestAnimationFrame(tick);
        }
      };

      await audioPlayer.play();
      if (token !== activeSeekToken) {
        return;
      }
      activeSegmentMonitor = requestAnimationFrame(tick);
    } else {
      nowPlayingWord.textContent = label
        ? `Playing from ${formatSecMs(targetStart)} — ${label}`
        : `Playing from ${formatSecMs(targetStart)}`;
      await audioPlayer.play();
    }
  } catch (err) {
    if (token === activeSeekToken) {
      stopSegmentMonitor();
      nowPlayingWord.textContent =
        err instanceof Error ? `Playback error: ${err.message}` : "Audio playback failed.";
    }
  }
}

function updateActiveWordHighlight(options = {}) {
  const { preserveStatus = false } = options;
  const currentTime = audioPlayer.currentTime;
  let activeWordText = null;

  for (const entry of observedChipEntries) {
    const isActive =
      entry.start !== null &&
      entry.end !== null &&
      currentTime >= entry.start - 0.01 &&
      currentTime <= entry.end + 0.05;

    entry.el.classList.toggle("active-word", isActive);
    if (isActive) {
      activeWordText = `${entry.text} (${formatSecMs(entry.start)}–${formatSecMs(entry.end)})`;
    }
  }

  if (activeSegmentBounds && !audioPlayer.paused && currentTime >= activeSegmentBounds.end) {
    finishBoundedSegment(activeSeekToken, activeSegmentBounds);
    return;
  }

  if (activeWordText && !preserveStatus && !activeSegmentBounds && !audioPlayer.paused) {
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
        chip.addEventListener("click", () =>
          seekAndPlay(seekTarget, { label: item.intended || "" })
        );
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
        chip.title = `${item.status} · ${formatSecMs(item.start)}–${formatSecMs(item.end)} (click to play)`;
        chip.addEventListener("click", () =>
          seekAndPlay(item.start, { label: item.observed || "" })
        );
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
  reviewBtn.disabled = currentIsRecordedDemo;
  reviewBtn.textContent = currentIsRecordedDemo
    ? "Recorded Demo Loaded (No API Call)"
    : "Review Mismatches (Sarvam 105B)";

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
      timeText.textContent = `${formatSecMs(issue.start)} – ${formatSecMs(issue.end)}`;
    } else if (issue.nearest_spoken_anchor !== null) {
      timeText.textContent = `~${formatSecMs(issue.nearest_spoken_anchor)} (anchor)`;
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
      btn.title =
        issue.end !== null
          ? `Seek to ${formatSecMs(jumpTarget)} and play until ${formatSecMs(issue.end)}`
          : `Seek near ${formatSecMs(jumpTarget)}`;
      btn.addEventListener("click", () =>
        seekAndPlay(jumpTarget, {
          label: `${issue.intended ?? "—"} → ${issue.observed ?? "—"}`,
          endSeconds: issue.end,
        })
      );
      metaWrap.appendChild(btn);

      if (issue.end !== null) {
        const ctxBtn = document.createElement("button");
        ctxBtn.type = "button";
        ctxBtn.className = "jump-btn";
        ctxBtn.textContent = "▶ Context (±0.5s)";
        ctxBtn.title = "Play 0.5s before and after the mismatch";
        ctxBtn.addEventListener("click", () =>
          seekAndPlay(Math.max(0, jumpTarget - 0.5), {
            label: `Context around ${issue.observed || issue.intended || ""}`,
            endSeconds: issue.end + 0.5,
          })
        );
        metaWrap.appendChild(ctxBtn);
      }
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
  currentIsRecordedDemo = Boolean(options.isRecordedDemo);
  const correctedMeta = options.correctedSrt || null;
  currentCorrectedSrt = correctedMeta ? correctedMeta.srt_text : data.srt_text;
  const appliedCount = correctedMeta ? correctedMeta.applied_count || 0 : 0;
  appliedCountBadgeEl.textContent = String(appliedCount);
  activeSrtTab = appliedCount > 0 ? "corrected" : "observed";

  if (currentIsRecordedDemo) {
    demoBannerText.textContent =
      options.demoLabel ||
      "Pre-saved real Saaras v4 + Sarvam 105B outputs on public sample audio (0 new API calls).";
    demoBanner.classList.remove("hidden");
  } else {
    demoBanner.classList.add("hidden");
  }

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

audioPlayer.addEventListener("timeupdate", () => updateActiveWordHighlight());

audioPlayer.addEventListener("seeking", () => {
  if (!isProgrammaticSeek && activeSegmentBounds) {
    stopSegmentMonitor();
  }
});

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
  ++activeSeekToken;
  stopSegmentMonitor();
  await fetch("/api/session", { method: "DELETE" }).catch(() => {});
  currentAnalysis = null;
  currentReview = null;
  currentDecisions = {};
  currentCorrectedSrt = "";
  currentIsRecordedDemo = false;
  demoBanner.classList.add("hidden");
  resultsSection.classList.add("hidden");
  clearSessionBtn.classList.add("hidden");
  audioPlayer.removeAttribute("src");
  audioPlayer.load();
  audioMeta.textContent = "No file selected";
  nowPlayingWord.textContent = "Session cleared. Select an audio file to preview playback.";
});

function applySessionPayload(payload, statusMessage) {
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
  nowPlayingWord.textContent =
    statusMessage || `Loaded ${data.audio_filename} from your private browser session.`;
  renderResults(data, {
    isRecordedDemo: payload.is_recorded_demo,
    demoLabel: payload.demo_label,
    review: payload.review,
    decisions: payload.decisions,
    correctedSrt: payload.corrected_srt,
  });
}

async function loadRecordedDemo() {
  clearError();
  clearReviewError();
  loadDemoBtn.disabled = true;
  loadDemoBtn.textContent = "Loading Recorded Demo…";
  try {
    const res = await fetch("/api/demo/meghalaya", { method: "POST" });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Could not load recorded demo.");
    }
    applySessionPayload(
      payload,
      `Recorded demo loaded (${payload.analysis.audio_filename}, 0 API calls) — press play or click any word.`
    );
  } catch (err) {
    showError(err instanceof Error ? err.message : "Failed to load recorded demo.");
  } finally {
    loadDemoBtn.disabled = false;
    loadDemoBtn.textContent = "Load Recorded Demo (No API Call)";
  }
}

loadDemoBtn.addEventListener("click", loadRecordedDemo);

async function loadSessionState() {
  const params = new URLSearchParams(window.location.search);
  const demoParam = params.get("demo");
  if (demoParam === "meghalaya" || demoParam === "recorded") {
    await loadRecordedDemo();
    return;
  }
  try {
    const res = await fetch("/api/session/state");
    if (!res.ok) {
      return;
    }
    const payload = await res.json();
    applySessionPayload(payload);
  } catch {
    // Ignore when no session state exists.
  }
}

updateScriptWordCount();
checkHealth();
loadSessionState();
