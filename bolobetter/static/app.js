const form = document.getElementById("analyze-form");
const scriptInput = document.getElementById("script-input");
const scriptWordCount = document.getElementById("script-word-count");
const pdfInput = document.getElementById("pdf-input");
const pdfMeta = document.getElementById("pdf-meta");
const pdfConsent = document.getElementById("pdf-consent");
const importPdfBtn = document.getElementById("import-pdf-btn");
const pdfImportStatus = document.getElementById("pdf-import-status");
const pdfPreviewPanel = document.getElementById("pdf-preview-panel");
const pdfPreviewInput = document.getElementById("pdf-preview-input");
const pdfPreviewMeta = document.getElementById("pdf-preview-meta");
const applyPdfPreviewBtn = document.getElementById("apply-pdf-preview-btn");
const discardPdfPreviewBtn = document.getElementById("discard-pdf-preview-btn");
let lastParsedPdfInfo = null;
const dictateAudioInput = document.getElementById("dictate-audio-input");
const dictateAudioMeta = document.getElementById("dictate-audio-meta");
const dictateAudioPreview = document.getElementById("dictate-audio-preview");
const dictateLangMode = document.getElementById("dictate-lang-mode");
const dictatePreset = document.getElementById("dictate-preset");
const dictateVocabInput = document.getElementById("dictate-vocab-input");
const dictateConsent = document.getElementById("dictate-consent");
const dictateSubmitBtn = document.getElementById("dictate-submit-btn");
const dictateStatus = document.getElementById("dictate-status");
const dictatePreviewPanel = document.getElementById("dictate-preview-panel");
const dictateResultMeta = document.getElementById("dictate-result-meta");
const dictateWarningBanner = document.getElementById("dictate-warning-banner");
const dictateRawTranscript = document.getElementById("dictate-raw-transcript");
const dictatePreviewInput = document.getElementById("dictate-preview-input");
const dictatePreviewMeta = document.getElementById("dictate-preview-meta");
const applyDictateDraftBtn = document.getElementById("apply-dictate-draft-btn");
const useRawDictateBtn = document.getElementById("use-raw-dictate-btn");
const discardDictateBtn = document.getElementById("discard-dictate-btn");
let localDictateUrl = null;
let clientDetectedDictateDuration = null;
let dictatingDraft = false;
let lastDictateDraftInfo = null;
const uploadPreview = document.getElementById("upload-preview");
const consent = document.getElementById("upload-consent");
const uploadHelp = document.getElementById("upload-help");
let uploadReady = false;
let uploading = false;
let importingPdf = false;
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
let currentActiveView = "home";

const VALID_VIEWS = new Set(["home", "upload", "script-review", "voice-lab", "captions", "report", "dubbing", "assistants"]);
const navTabs = document.querySelectorAll(".nav-tab[data-view]");
const appViews = document.querySelectorAll("main > .app-view[data-view]");
const navBrandLink = document.querySelectorAll(".brand-link[data-view-target], .footer-brand[data-view-target]");
const srEmptyState = document.getElementById("sr-empty-state");
const srLoadDemoBtn = document.getElementById("sr-load-demo-btn");
const srNextCaptionsBtn = document.getElementById("sr-next-captions-btn");
const homeResumeBtn = document.getElementById("home-resume-btn");

function setActiveView(viewName, options = {}) {
  const { updateHash = true } = options;
  const target = VALID_VIEWS.has(viewName) ? viewName : "home";
  if (typeof guide !== "undefined") {
    guide.closeDrawer();
    guide.clearNext();
    if (currentActiveView === "home") guide.leave(target);
    else if (target === "home" && currentActiveView !== "home") document.body.dataset.scene = "home";
  } else if (target !== "home") {
    document.body.dataset.scene = target;
  }
  if (currentActiveView === "script-review" && target !== "script-review") {
    ++activeSeekToken;
    stopSegmentMonitor();
    if (audioPlayer && !audioPlayer.paused) {
      audioPlayer.pause();
    }
  }
  if (currentActiveView === "voice-lab" && target !== "voice-lab") {
    stopAbPlayback();
  }
  if (target !== "upload") uploadPreview.pause();
  const wasDubbing = currentActiveView === "dubbing";
  currentActiveView = target;
  if (target !== "home") document.body.dataset.scene = target;
  navTabs.forEach((tab) => {
    const active = tab.dataset.view === target;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-current", String(active));
  });
  appViews.forEach((section) => {
    section.hidden = section.dataset.view !== target;
  });
  if (target === "dubbing" || wasDubbing) {
    document.getElementById("view-dubbing").dispatchEvent(new Event("studiochange"));
  }
  if (updateHash && window.location.hash !== `#${target}`) {
    history.replaceState(null, "", `#${target}`);
  }
  window.scrollTo({ top: 0, behavior: "auto" });
}

navTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    setActiveView(tab.dataset.view || "home");
  });
});

navBrandLink.forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    setActiveView("home");
  });
});

homeResumeBtn?.addEventListener("click", () => setActiveView("script-review"));
srNextCaptionsBtn?.addEventListener("click", () => setActiveView("captions"));

window.addEventListener("hashchange", () => {
  const hashView = window.location.hash.replace(/^#/, "");
  if (VALID_VIEWS.has(hashView)) {
    setActiveView(hashView, { updateHash: false });
  }
});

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
  reviewErrorEl.scrollIntoView({ block: "nearest" });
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

function seekAudioExact(audioEl, targetSeconds, options = {}) {
  const { timeoutMs = 4000, onSeekFlag = null } = options;
  const setFlag = (v) => {
    if (audioEl === audioPlayer) {
      isProgrammaticSeek = v;
    }
    if (typeof onSeekFlag === "function") {
      onSeekFlag(v);
    }
  };
  const duration = Number.isFinite(audioEl.duration) ? audioEl.duration : targetSeconds;
  const clamped = Math.max(0, Math.min(Number(targetSeconds), duration));
  if (!audioEl.seeking && Math.abs(audioEl.currentTime - clamped) <= 0.005) {
    setFlag(true);
    audioEl.currentTime = clamped;
    setFlag(false);
    return Promise.resolve(audioEl.currentTime);
  }
  return new Promise((resolve) => {
    let settled = false;
    const cleanup = () => {
      if (settled) {
        return;
      }
      settled = true;
      setFlag(false);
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
    setFlag(true);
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
  nowPlayingWord.textContent = "Played " + formatSecMs(bounds.start) + "–" + formatSecMs(bounds.end);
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
        updateReviewPlayback(audioPlayer);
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
  const correctedText = currentCorrectedSrt;

  tabObservedSrtBtn.classList.toggle("active", activeSrtTab === "observed");
  tabObservedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "observed"));
  tabCorrectedSrtBtn.classList.toggle("active", activeSrtTab === "corrected");
  tabCorrectedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "corrected"));

  const text = activeSrtTab === "corrected" ? correctedText : observedText;
  srtOutputEl.value = text;
  downloadSrtBtn.disabled = copySrtBtn.disabled = !text;
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) {
      throw new Error("Health endpoint failed");
    }
    const data = await res.json();
    if (data.api_key_configured) {
      uploadReady = true;
      document.getElementById("own-clip").hidden = false;
      healthPill.textContent = "Key configured";
      uploadHelp.textContent = "Up to 3,000 characters. An analysis replaces the current review.";
      syncUploadButton();
      syncImportPdfButton();
      syncDictateButton();
      healthPill.classList.add("ready");
    } else {
      healthPill.textContent = "Key missing";
      uploadHelp.textContent = "Live analysis needs a local API key. Try the recorded example above.";
      healthPill.classList.add("warn");
    }
  } catch {
    healthPill.textContent = "Backend unreachable";
    uploadHelp.textContent = "Local server unavailable. Check the server and reload.";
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
    currentCorrectedSrt = srtMeta.srt_text ?? currentAnalysis.srt_text;
    appliedCountBadgeEl.textContent = String(srtMeta.applied_count || 0);

    if ((srtMeta.applied_count || 0) > 0) {
      activeSrtTab = "corrected";
      srtStatusEl.textContent = `${srtMeta.applied_count} edit(s) applied with original word timings`;
    } else {
      srtStatusEl.textContent = "Preserves verified Saaras v4 word timestamps";
    }
    if (srtMeta.skipped_untimed_issues && srtMeta.skipped_untimed_issues.length > 0) {
      srtStatusEl.textContent += " (untimed missing words excluded from timed SRT)";
    }

    renderIssuesList(currentAnalysis.alignment.potential_issues);
    updateSrtView();
    if (payload.caption_studio) {
      renderCaptionStudioState(payload.caption_studio);
    }
  } catch (err) {
    showReviewError(err instanceof Error ? err.message : "Failed to save decision.");
  }
}

function renderIssuesList(issues) {
  const canRequest = issues.length > 0 && !currentIsRecordedDemo && !currentReview;
  reviewBtn.classList.toggle("hidden", !canRequest);
  reviewBtn.disabled = !canRequest;
  reviewStatusEl.textContent = currentReview ? "Saaras v4 · Sarvam 105B" :
    canRequest ? "Optional AI review sends your script and transcript to Sarvam." : "Saaras v4";
  renderCaptionReview({
    analysis: currentAnalysis, review: currentReview, decisions: currentDecisions,
    manualChoices: true,
    srt: currentCorrectedSrt, play: seekAndPlay, decide: submitDecision, recorded: currentIsRecordedDemo,
    readAudio: () => fetch(audioPlayer.src).then((r) => r.arrayBuffer()),
    download: (edited) => {
      activeSrtTab = edited ? "corrected" : "observed";
      updateSrtView();
      downloadSrtBtn.click();
    },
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

  demoBanner.classList.toggle("hidden", !currentIsRecordedDemo);
  // Keep optional paid analysis out of the way of the free word choices.
  const info = reviewBtn.closest(".review-info");
  const work = info.closest(".review-work");
  if (currentIsRecordedDemo) work.prepend(info);
  else work.querySelector(".review-links").after(info);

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
  renderIssuesList(alignment.potential_issues);
  updateSrtView();
  srEmptyState?.classList.add("hidden");
  resultsSection.classList.remove("hidden");
  srNextCaptionsBtn?.classList.remove("hidden");
  homeResumeBtn?.classList.remove("hidden");
  clearSessionBtn.classList.remove("hidden");
}

function syncUploadButton() {
  const file = audioInput.files[0];
  analyzeBtn.disabled = uploading || importingPdf || dictatingDraft || loadDemoBtn.disabled || !uploadReady || !consent.checked ||
    !/[\p{L}\p{N}]/u.test(scriptInput.value) || !file?.size || file.size > 25 * 1024 * 1024 ||
    clientDetectedDuration > 30;
}

function isPdfSelectionValid() {
  const file = pdfInput?.files?.[0];
  if (!file || !file.size || file.size > 20 * 1024 * 1024) return false;
  return file.name.toLowerCase().endsWith(".pdf");
}

function syncImportPdfButton() {
  if (!importPdfBtn) return;
  importPdfBtn.disabled =
    importingPdf ||
    uploading ||
    dictatingDraft ||
    loadDemoBtn.disabled ||
    !uploadReady ||
    !pdfConsent?.checked ||
    !isPdfSelectionValid();
}

function syncApplyPdfPreviewButton() {
  if (!applyPdfPreviewBtn || !pdfPreviewInput) return;
  applyPdfPreviewBtn.disabled = !/[\p{L}\p{N}]/u.test(pdfPreviewInput.value);
}

function updatePdfPreviewMeta(extraSuffix = "") {
  if (!pdfPreviewMeta || !pdfPreviewInput) return;
  const charCount = pdfPreviewInput.value.length;
  const words = pdfPreviewInput.value.trim() ? pdfPreviewInput.value.trim().split(/\s+/).length : 0;
  const parts = [`${words} words`, `${charCount} chars`];
  if (lastParsedPdfInfo?.latencyMs != null) {
    parts.push(`${Math.round(lastParsedPdfInfo.latencyMs)} ms`);
  }
  if (extraSuffix) parts.push(extraSuffix);
  pdfPreviewMeta.textContent = parts.join(" · ");
}

function clearPdfPreview() {
  lastParsedPdfInfo = null;
  if (pdfPreviewInput) pdfPreviewInput.value = "";
  if (pdfPreviewMeta) pdfPreviewMeta.textContent = "";
  if (pdfPreviewPanel) pdfPreviewPanel.hidden = true;
  syncApplyPdfPreviewButton();
}

function resetPdfImport() {
  if (pdfInput) pdfInput.value = "";
  if (pdfConsent) pdfConsent.checked = false;
  if (pdfMeta) {
    pdfMeta.classList.remove("over-limit");
    pdfMeta.textContent = "No PDF selected";
  }
  if (pdfImportStatus) pdfImportStatus.textContent = "";
  clearPdfPreview();
  syncImportPdfButton();
}

pdfInput?.addEventListener("change", () => {
  clearError();
  if (pdfConsent) pdfConsent.checked = false;
  if (pdfImportStatus) pdfImportStatus.textContent = "";
  clearPdfPreview();
  const file = pdfInput.files[0];
  if (!file) {
    resetPdfImport();
    return;
  }
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    pdfMeta.textContent = "Unsupported format. Choose a 1-page .pdf file.";
    pdfMeta.classList.add("over-limit");
    syncImportPdfButton();
    return;
  }
  if (!file.size || file.size > 20 * 1024 * 1024) {
    pdfMeta.textContent = "Choose a non-empty PDF up to 20 MiB.";
    pdfMeta.classList.add("over-limit");
    syncImportPdfButton();
    return;
  }
  const sizeKb = Math.max(1, Math.round(file.size / 1024));
  pdfMeta.textContent = `${sizeKb} KB · Check consent to parse (1-page max)`;
  pdfMeta.classList.remove("over-limit");
  syncImportPdfButton();
});

pdfConsent?.addEventListener("change", syncImportPdfButton);

pdfPreviewInput?.addEventListener("input", () => {
  updatePdfPreviewMeta("Edited");
  syncApplyPdfPreviewButton();
});

applyPdfPreviewBtn?.addEventListener("click", () => {
  if (!pdfPreviewInput || applyPdfPreviewBtn.disabled) return;
  clearError();
  const editedText = pdfPreviewInput.value.trim().slice(0, 3000);
  if (!/[\p{L}\p{N}]/u.test(editedText)) return;
  scriptInput.value = editedText;
  updateScriptWordCount();
  syncUploadButton();
  const words = editedText.split(/\s+/).length;
  const sourceLabel = lastParsedPdfInfo?.filename ? ` from ${lastParsedPdfInfo.filename}` : "";
  if (pdfImportStatus) {
    pdfImportStatus.textContent = `Applied ${words} words (${editedText.length} chars)${sourceLabel} to your script.`;
  }
  clearPdfPreview();
});

discardPdfPreviewBtn?.addEventListener("click", () => {
  clearPdfPreview();
  if (pdfImportStatus) {
    pdfImportStatus.textContent = "Discarded PDF preview. Your main script was not changed.";
  }
});

importPdfBtn?.addEventListener("click", async () => {
  clearError();
  if (importingPdf || importPdfBtn.disabled || !pdfConsent?.checked || !isPdfSelectionValid()) return;
  const file = pdfInput.files[0];
  const formData = new FormData();
  formData.append("pdf_file", file);
  formData.append("language_code", languageSelect.value || "hi-IN");

  importingPdf = true;
  clearPdfPreview();
  if (pdfConsent) pdfConsent.checked = false;
  importPdfBtn.textContent = "Parsing PDF with Document AI…";
  if (pdfImportStatus) pdfImportStatus.textContent = "Validating 1-page PDF and waiting for Document AI Parse…";
  syncImportPdfButton();
  syncUploadButton();

  try {
    const response = await fetch("/api/script/import-pdf", {
      method: "POST",
      body: formData,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "PDF script import failed.");
    }
    lastParsedPdfInfo = {
      filename: payload.filename || file.name,
      latencyMs: payload.latency_ms,
      pagesProcessed: payload.pages_processed || payload.input_page_count || 1,
      status: payload.status || "completed",
    };
    if (pdfPreviewInput) pdfPreviewInput.value = payload.imported_text || "";
    if (pdfPreviewPanel) pdfPreviewPanel.hidden = false;
    updatePdfPreviewMeta(lastParsedPdfInfo.status);
    syncApplyPdfPreviewButton();
    const pagesLabel = `${lastParsedPdfInfo.pagesProcessed} page${lastParsedPdfInfo.pagesProcessed === 1 ? "" : "s"}`;
    const warnSuffix = payload.warnings && payload.warnings.length ? ` · ${payload.warnings.join(" ")}` : "";
    if (pdfImportStatus) {
      pdfImportStatus.textContent = `Preview ready (${pagesLabel}, ${Math.round(payload.latency_ms)} ms) from ${lastParsedPdfInfo.filename}. Review or edit below, then click Apply to script.${warnSuffix}`;
    }
  } catch (err) {
    if (pdfImportStatus) pdfImportStatus.textContent = "";
    showError((err instanceof Error ? err.message : "PDF import failed.") + " No automatic retry.");
    errorBanner.scrollIntoView({ block: "nearest" });
  } finally {
    importingPdf = false;
    importPdfBtn.textContent = "Parse 1-page PDF";
    syncImportPdfButton();
    syncUploadButton();
    syncDictateButton();
  }
});

function isDictateSelectionValid() {
  const file = dictateAudioInput?.files?.[0];
  if (!file || !file.size || file.size > 25 * 1024 * 1024) return false;
  if (clientDetectedDictateDuration !== null && clientDetectedDictateDuration > 30) return false;
  return true;
}

function syncDictateButton() {
  if (!dictateSubmitBtn) return;
  dictateSubmitBtn.disabled =
    dictatingDraft ||
    uploading ||
    importingPdf ||
    loadDemoBtn.disabled ||
    !uploadReady ||
    !dictateConsent?.checked ||
    !isDictateSelectionValid();
}

function syncApplyDictateButton() {
  if (!applyDictateDraftBtn || !dictatePreviewInput) return;
  applyDictateDraftBtn.disabled = !/[\p{L}\p{N}]/u.test(dictatePreviewInput.value);
}

function updateDictatePreviewMeta(extraSuffix = "") {
  if (!dictatePreviewMeta || !dictatePreviewInput) return;
  const charCount = dictatePreviewInput.value.length;
  const words = dictatePreviewInput.value.trim() ? dictatePreviewInput.value.trim().split(/\s+/).length : 0;
  const parts = [`${words} words`, `${charCount} chars`];
  if (extraSuffix) parts.push(extraSuffix);
  dictatePreviewMeta.textContent = parts.join(" · ");
}

function clearDictatePreview() {
  lastDictateDraftInfo = null;
  if (dictateResultMeta) dictateResultMeta.textContent = "";
  if (dictateWarningBanner) {
    dictateWarningBanner.textContent = "";
    dictateWarningBanner.hidden = true;
  }
  if (dictateRawTranscript) dictateRawTranscript.value = "";
  if (dictatePreviewInput) dictatePreviewInput.value = "";
  if (dictatePreviewMeta) dictatePreviewMeta.textContent = "";
  if (dictatePreviewPanel) dictatePreviewPanel.hidden = true;
  if (useRawDictateBtn) useRawDictateBtn.disabled = true;
  syncApplyDictateButton();
}

function resetDictateAudioPreview() {
  if (dictateAudioPreview) {
    dictateAudioPreview.pause();
    dictateAudioPreview.removeAttribute("src");
    dictateAudioPreview.load();
    dictateAudioPreview.hidden = true;
  }
  if (localDictateUrl) URL.revokeObjectURL(localDictateUrl);
  localDictateUrl = null;
  clientDetectedDictateDuration = null;
  if (dictateConsent) dictateConsent.checked = false;
  if (dictateAudioMeta) {
    dictateAudioMeta.classList.remove("over-limit");
    dictateAudioMeta.textContent = "No audio selected";
  }
  syncDictateButton();
}

function resetDictateDraft() {
  if (dictateAudioInput) dictateAudioInput.value = "";
  if (dictateVocabInput) dictateVocabInput.value = "";
  if (dictateStatus) dictateStatus.textContent = "";
  resetDictateAudioPreview();
  clearDictatePreview();
}

dictateAudioInput?.addEventListener("change", () => {
  clearError();
  resetDictateAudioPreview();
  clearDictatePreview();
  if (dictateStatus) dictateStatus.textContent = "";
  const file = dictateAudioInput.files[0];
  if (!file) return;
  if (!file.size || file.size > 25 * 1024 * 1024) {
    dictateAudioMeta.textContent = "Choose a non-empty audio file up to 25 MiB.";
    dictateAudioMeta.classList.add("over-limit");
    syncDictateButton();
    return;
  }
  localDictateUrl = URL.createObjectURL(file);
  if (dictateAudioPreview) {
    dictateAudioPreview.src = localDictateUrl;
    dictateAudioPreview.hidden = false;
  }
  dictateAudioMeta.textContent = "Checking duration…";
  syncDictateButton();
});

dictateAudioPreview?.addEventListener("loadedmetadata", () => {
  if (!localDictateUrl || !Number.isFinite(dictateAudioPreview.duration)) return;
  clientDetectedDictateDuration = dictateAudioPreview.duration;
  if (clientDetectedDictateDuration > 30) {
    dictateAudioMeta.textContent = `${clientDetectedDictateDuration.toFixed(2)} s · Trim to 30 s or less.`;
    dictateAudioMeta.classList.add("over-limit");
  } else {
    const estCost = ((clientDetectedDictateDuration / 60) * 0.5).toFixed(2);
    dictateAudioMeta.textContent = `${clientDetectedDictateDuration.toFixed(2)} s · Est. ₹${estCost} excl. GST`;
    dictateAudioMeta.classList.remove("over-limit");
  }
  syncDictateButton();
});

dictateAudioPreview?.addEventListener("error", () => {
  if (localDictateUrl) {
    dictateAudioMeta.textContent = "No browser preview. Server checks ≤30 s limit first.";
    syncDictateButton();
  }
});

dictateConsent?.addEventListener("change", syncDictateButton);

dictatePreviewInput?.addEventListener("input", () => {
  updateDictatePreviewMeta("Edited");
  syncApplyDictateButton();
});

useRawDictateBtn?.addEventListener("click", () => {
  if (!dictateRawTranscript || !dictatePreviewInput || !dictateRawTranscript.value) return;
  dictatePreviewInput.value = dictateRawTranscript.value;
  updateDictatePreviewMeta("Copied original transcript");
  syncApplyDictateButton();
});

applyDictateDraftBtn?.addEventListener("click", () => {
  if (!dictatePreviewInput || applyDictateDraftBtn.disabled) return;
  clearError();
  const editedDraft = dictatePreviewInput.value.trim().slice(0, 3000);
  if (!/[\p{L}\p{N}]/u.test(editedDraft)) return;
  scriptInput.value = editedDraft;
  updateScriptWordCount();
  syncUploadButton();
  const words = editedDraft.split(/\s+/).length;
  const sourceLabel = lastDictateDraftInfo?.filename ? ` from ${lastDictateDraftInfo.filename}` : "";
  if (dictateStatus) {
    dictateStatus.textContent = `Applied drafted script (${words} words, ${editedDraft.length} chars)${sourceLabel}. Remember: run Saaras v4 below if you want timestamped subtitle alignment.`;
  }
  clearDictatePreview();
});

discardDictateBtn?.addEventListener("click", () => {
  clearDictatePreview();
  if (dictateStatus) {
    dictateStatus.textContent = "Discarded Dictate draft. Your main script was not changed.";
  }
});

dictateSubmitBtn?.addEventListener("click", async () => {
  clearError();
  if (dictatingDraft || dictateSubmitBtn.disabled || !dictateConsent?.checked || !isDictateSelectionValid()) return;
  const file = dictateAudioInput.files[0];
  const [langCode, mode] = String(dictateLangMode?.value || "hi-IN|codemix").split("|");
  const formData = new FormData();
  formData.append("audio_file", file);
  formData.append("language_code", langCode || "hi-IN");
  formData.append("mode", mode || "codemix");
  formData.append("preset", dictatePreset?.value || "clean");
  formData.append("vocabulary", dictateVocabInput?.value || "");

  dictatingDraft = true;
  clearDictatePreview();
  if (dictateConsent) dictateConsent.checked = false;
  dictateSubmitBtn.textContent = "Drafting script with Dictate…";
  if (dictateStatus) dictateStatus.textContent = "Validating audio and running Sarvam Dictate (max_retries=0)…";
  syncDictateButton();
  syncImportPdfButton();
  syncUploadButton();

  try {
    const response = await fetch("/api/script/dictate", {
      method: "POST",
      body: formData,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Voice drafting with Dictate failed.");
    }
    lastDictateDraftInfo = {
      filename: payload.filename || file.name,
      latencyMs: payload.latency_ms,
      degraded: Boolean(payload.degraded),
      isEmpty: Boolean(payload.is_empty),
    };
    if (dictateRawTranscript) dictateRawTranscript.value = payload.raw_transcript || "";
    if (dictatePreviewInput) dictatePreviewInput.value = payload.draft_text || "";
    if (useRawDictateBtn) useRawDictateBtn.disabled = !payload.raw_transcript;

    const metaParts = [
      `${Number(payload.audio_duration_seconds || 0).toFixed(2)} s`,
      `${payload.language_code || langCode} · ${payload.mode || mode}`,
      `preset=${payload.preset || "clean"}`,
      `${Math.round(payload.latency_ms || 0)} ms`,
      payload.degraded ? "Est. ₹0.00 (degraded)" : `Est. ₹${Number(payload.estimated_cost_inr || 0).toFixed(4)} excl. GST`,
    ];
    if (dictateResultMeta) dictateResultMeta.textContent = metaParts.join(" · ");

    const bannerNotes = [...(payload.warnings || [])];
    if (payload.corrections && payload.corrections.length) {
      const termList = payload.corrections
        .map((c) => `${c.heard || "?"} → ${c.wrote || "?"}${c.source ? ` (${c.source})` : ""}`)
        .join(", ");
      bannerNotes.push(`Vocabulary/reference substitutions (text only, not pronunciation checks): ${termList}.`);
    }
    if (dictateWarningBanner) {
      if (bannerNotes.length) {
        dictateWarningBanner.textContent = bannerNotes.join(" ");
        dictateWarningBanner.hidden = false;
      } else {
        dictateWarningBanner.textContent = "";
        dictateWarningBanner.hidden = true;
      }
    }

    if (dictatePreviewPanel) dictatePreviewPanel.hidden = false;
    updateDictatePreviewMeta(
      payload.is_empty
        ? "Empty clip"
        : payload.degraded
          ? `Degraded (${payload.degraded_reason || "fallback"})`
          : "Cleaned draft"
    );
    syncApplyDictateButton();
    if (dictateStatus) {
      dictateStatus.textContent = payload.is_empty
        ? "Dictate returned an empty transcript. Your main script was not changed."
        : payload.degraded
          ? "Dictate clean finishing degraded; review raw transcript below before applying."
          : `Draft ready (${Math.round(payload.latency_ms || 0)} ms) from ${lastDictateDraftInfo.filename}. Compare original vs cleaned text below before clicking Apply.`;
    }
  } catch (err) {
    if (dictateStatus) dictateStatus.textContent = "";
    showError((err instanceof Error ? err.message : "Dictate draft failed.") + " No automatic retry.");
    errorBanner.scrollIntoView({ block: "nearest" });
  } finally {
    dictatingDraft = false;
    dictateSubmitBtn.textContent = "Draft script from voice";
    syncDictateButton();
    syncImportPdfButton();
    syncUploadButton();
  }
});

function resetPreview() {
  uploadPreview.pause();
  uploadPreview.removeAttribute("src");
  uploadPreview.load();
  uploadPreview.hidden = true;
  if (localAudioUrl) URL.revokeObjectURL(localAudioUrl);
  localAudioUrl = null;
  clientDetectedDuration = null;
  consent.checked = false;
  audioMeta.classList.remove("over-limit");
  audioMeta.textContent = "No file selected";
  syncUploadButton();
}

scriptInput.addEventListener("input", () => {
  updateScriptWordCount();
  syncUploadButton();
});
consent.addEventListener("change", syncUploadButton);

audioInput.addEventListener("change", () => {
  clearError();
  resetPreview();
  const file = audioInput.files[0];
  if (!file) return;
  if (!file.size || file.size > 25 * 1024 * 1024) {
    audioMeta.textContent = "Choose a non-empty file up to 25 MiB.";
    audioMeta.classList.add("over-limit");
    return;
  }
  localAudioUrl = URL.createObjectURL(file);
  uploadPreview.src = localAudioUrl;
  uploadPreview.hidden = false;
  audioMeta.textContent = "Checking duration…";
});

uploadPreview.addEventListener("loadedmetadata", () => {
  if (!localAudioUrl || !Number.isFinite(uploadPreview.duration)) return;
  clientDetectedDuration = uploadPreview.duration;
  audioMeta.textContent = clientDetectedDuration.toFixed(2) + " s" +
    (clientDetectedDuration > 30 ? " · Trim to 30 s or less." : " · Local preview");
  audioMeta.classList.toggle("over-limit", clientDetectedDuration > 30);
  syncUploadButton();
});
uploadPreview.addEventListener("error", () => {
  if (localAudioUrl) audioMeta.textContent = "No browser preview. Local server will check duration first.";
});

audioPlayer.addEventListener("timeupdate", () => {
  updateActiveWordHighlight();
  updateReviewPlayback(audioPlayer);
});
audioPlayer.addEventListener("pause", () => updateReviewPlayback(audioPlayer));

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

  if (uploading || analyzeBtn.disabled || !consent.checked || !uploadReady) return;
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
      `Audio duration is ${clientDetectedDuration.toFixed(2)}s, exceeding the 30.0s limit.`
    );
    return;
  }

  const formData = new FormData();
  formData.append("intended_script", script);
  formData.append("audio_file", file);
  formData.append("mode", modeSelect.value);
  formData.append("language_code", languageSelect.value);

  uploading = true;
  consent.checked = false;
  uploadPreview.pause();
  loadDemoBtn.disabled = srLoadDemoBtn.disabled = true;
  clearSessionBtn.disabled = true;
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
    vlAudioA.removeAttribute("src");
    audioPlayer.src = "/api/session/audio";
    nowPlayingWord.textContent = "";
    renderResults(payload);
    await refreshVoiceLabState({ syncScriptIfBlank: true });
    await refreshCaptionStudioState();
    setActiveView("script-review");
  } catch (err) {
    showError((err instanceof Error ? err.message : "Analysis failed.") +
      " No automatic retry. Check credits before submitting again or try the recorded example.");
    errorBanner.scrollIntoView({ block: "nearest" });
  } finally {
    uploading = false;
    loadDemoBtn.disabled = srLoadDemoBtn.disabled = false;
    clearSessionBtn.disabled = false;
    syncUploadButton();
    analyzeBtn.textContent = "Transcribe & compare";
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
    currentCorrectedSrt = srtMeta.srt_text ?? currentAnalysis.srt_text;
    appliedCountBadgeEl.textContent = String(srtMeta.applied_count || 0);
    renderIssuesList(currentAnalysis.alignment.potential_issues);
    updateSrtView();
    if (currentActiveView === "script-review") {
      document.getElementById("issues-list").scrollIntoView({ block: "nearest" });
    }
    await refreshCaptionStudioState();
  } catch (err) {
    showReviewError(err instanceof Error ? err.message : "Failed to review mismatches.");
    reviewBtn.disabled = false;
  } finally {
    reviewBtn.textContent = "Ask Sarvam 105B · uses credits";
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
  guide.afterExport("hindi", !currentIsRecordedDemo);
});

clearSessionBtn.addEventListener("click", async () => {
  ++activeSeekToken;
  stopSegmentMonitor();
  if (typeof guide !== "undefined") guide.closeDrawer();
  try {
    const res = await fetch("/api/session", { method: "DELETE" });
    if (!res.ok) throw new Error();
  } catch {
    showError("Could not confirm session deletion. Check the local server and try again.");
    return;
  }
  clearError();
  clearReviewError();
  form.reset();
  vlScriptInput.value = "";
  updateVlCharCounter();
  updateScriptWordCount();
  resetPreview();
  resetPdfImport();
  resetDictateDraft();
  document.getElementById("review-summary").textContent = "Load a clip to start reviewing.";
  srtOutputEl.value = "";
  intendedTokensEl.replaceChildren();
  observedTokensEl.replaceChildren();
  document.getElementById("issues-list").replaceChildren();
  document.getElementById("cue-text").textContent = "";
  document.getElementById("quick-download").onclick = null;
  observedChipEntries = [];
  currentAnalysis = null;
  currentReview = null;
  currentDecisions = {};
  currentCorrectedSrt = "";
  currentIsRecordedDemo = false;
  demoBanner.classList.add("hidden");
  resultsSection.classList.add("hidden");
  srEmptyState?.classList.remove("hidden");
  srNextCaptionsBtn?.classList.add("hidden");
  homeResumeBtn?.classList.add("hidden");
  clearSessionBtn.classList.add("hidden");
  audioPlayer.removeAttribute("src");
  audioPlayer.load();
  audioMeta.textContent = "No file selected";
  nowPlayingWord.textContent = "Session cleared. Select an audio file to preview playback.";
  resetVoiceLabSessionView();
  resetCaptionStudioSessionView();
  dubAudioInput.value = "";
  chooseDubAudio();
  dubOrigSrtPreview.value = "";
  setActiveView("home");
});

function applySessionPayload(payload) {
  const data = payload.analysis;
  audioInput.value = "";
  resetPreview();
  scriptInput.value = data.intended_script || "";
  updateScriptWordCount();
  if (data.mode) {
    modeSelect.value = data.mode;
  }
  if (data.requested_language_code) {
    languageSelect.value = data.requested_language_code;
  }
  vlAudioA.removeAttribute("src");
  audioPlayer.src = "/api/session/audio";
  nowPlayingWord.textContent = "";
  renderResults(data, {
    isRecordedDemo: payload.is_recorded_demo,
    review: payload.review,
    decisions: payload.decisions,
    correctedSrt: payload.corrected_srt,
  });
  if (payload.voice_lab) {
    renderVoiceLabState(payload.voice_lab, { syncScriptIfBlank: true });
  } else {
    syncTrackAudioFromSession();
  }
  renderBlindChallengeState(payload.blind_challenge || null);
  secondOpinionsByIssue = new Map();
  if (payload.second_opinions && typeof payload.second_opinions === "object") {
    for (const [k, v] of Object.entries(payload.second_opinions)) {
      const idx = Number(k);
      if (Number.isInteger(idx) && idx >= 0 && v) {
        secondOpinionsByIssue.set(idx, v);
      }
    }
  }
  renderSecondOpinionForIndex(getCurrentIssueIndex());
  if (typeof secondOpinionBtn !== "undefined" && secondOpinionBtn) {
    secondOpinionBtn.classList.toggle("hidden", !payload.token_factory_enabled);
  }
  renderDubbingState(payload.dubbing || null, payload.dubbing_enabled, payload.corrected_srt);

  renderPhase11AssistantsState(payload.managed_agent_enabled, payload.voice_agent_enabled);
  renderCaptionStudioState(payload.caption_studio || null);
}

async function loadRecordedDemo({ guided = false } = {}) {
  clearError();
  clearReviewError();
  if (uploading || loadDemoBtn.disabled) return;
  if (((currentAnalysis && !currentIsRecordedDemo) || audioInput.files.length ||
      (!currentIsRecordedDemo && scriptInput.value.trim())) &&
      !window.confirm("Replace the current recording and review with the example? Export any work you need first.")) return;
  loadDemoBtn.disabled = srLoadDemoBtn.disabled = true;
  syncUploadButton();
  loadDemoBtn.textContent = "Loading Demo…";
  try {
    const res = await fetch("/api/demo/meghalaya", { method: "POST" });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Could not load recorded demo.");
    }
    applySessionPayload(payload);
    const hashView = window.location.hash.replace(/^#/, "");
    if (!guided && (!VALID_VIEWS.has(hashView) || hashView === "home" || hashView === "upload")) {
      setActiveView("script-review");
    }
    return true;
  } catch (err) {
    showError(err instanceof Error ? err.message : "Failed to load recorded demo.");
  } finally {
    loadDemoBtn.disabled = srLoadDemoBtn.disabled = false;
    syncUploadButton();
    loadDemoBtn.textContent = "Try recorded example";
  }
}

loadDemoBtn.addEventListener("click", loadRecordedDemo);
srLoadDemoBtn?.addEventListener("click", loadRecordedDemo);

async function loadSessionState() {
  const params = new URLSearchParams(window.location.search);
  const demoParam = params.get("demo");
  if (demoParam === "meghalaya" || demoParam === "recorded") {
    await loadRecordedDemo();
    params.delete("demo");
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? "?" + query : "") + location.hash);
    return;
  }
  try {
    const res = await fetch("/api/session/state");
    if (res.ok) {
      const payload = await res.json();
      applySessionPayload(payload);
      return;
    }
  } catch {
    // Ignore when no Phase 1 analysis exists.
  }
  await refreshVoiceLabState({ syncScriptIfBlank: true });
}

// ---------- Phase 3: Voice Quality Lab ----------
const vlSuiteButtonsEl = document.getElementById("vl-suite-buttons");
const vlCaseNotesEl = document.getElementById("vl-case-notes");
const vlSyncScriptBtn = document.getElementById("vl-sync-script-btn");
const vlTtsForm = document.getElementById("vl-tts-form");
const vlScriptInput = document.getElementById("vl-script-input");
const vlCharCounter = document.getElementById("vl-char-counter");
const vlSpeakerSelect = document.getElementById("vl-speaker-select");
const vlLanguageSelect = document.getElementById("vl-language-select");
const vlPaceInput = document.getElementById("vl-pace-input");
const vlPitchInput = document.getElementById("vl-pitch-input");
const vlLoudnessInput = document.getElementById("vl-loudness-input");
const vlSamplerateSelect = document.getElementById("vl-samplerate-select");
const vlGenerateBtn = document.getElementById("vl-generate-btn");
const vlVerifyTtsBtn = document.getElementById("vl-verify-tts-btn");
const vlErrorBanner = document.getElementById("vl-error-banner");
const vlWarningsBanner = document.getElementById("vl-warnings-banner");
const vlExportBtn = document.getElementById("vl-export-btn");

const vlDurAEl = document.getElementById("vl-dur-a");
const vlMetaAEl = document.getElementById("vl-meta-a");
const vlDurBEl = document.getElementById("vl-dur-b");
const vlDurDeltaEl = document.getElementById("vl-dur-delta");
const vlLatencyBEl = document.getElementById("vl-latency-b");
const vlLatencySubEl = document.getElementById("vl-latency-sub");
const vlWerAbEl = document.getElementById("vl-wer-ab");
const vlWerSubEl = document.getElementById("vl-wer-sub");

const vlAudioA = document.getElementById("vl-audio-a");
const vlAudioB = document.getElementById("vl-audio-b");
const vlPaneA = document.getElementById("vl-pane-a");
const vlPaneB = document.getElementById("vl-pane-b");
const vlTrackANote = document.getElementById("vl-track-a-note");
const vlTrackBNote = document.getElementById("vl-track-b-note");
const vlPlayABtn = document.getElementById("vl-play-a-btn");
const vlPlayBBtn = document.getElementById("vl-play-b-btn");
const vlSwitchAbBtn = document.getElementById("vl-switch-ab-btn");
const vlSeqAbBtn = document.getElementById("vl-seq-ab-btn");
const vlStopAbBtn = document.getElementById("vl-stop-ab-btn");
const vlActiveTrackPill = document.getElementById("vl-active-track-pill");
const vlSyncScrubber = document.getElementById("vl-sync-scrubber");
const vlSyncStatus = document.getElementById("vl-sync-status");

const vlTranscriptPanel = document.getElementById("vl-transcript-comparison");
const vlTtsTranscriptBox = document.getElementById("vl-tts-transcript-box");
const vlWordMatrixWrap = document.getElementById("vl-word-matrix-wrap");
const vlWordMatrixBody = document.getElementById("vl-word-matrix-body");

const vlSaveRatingsBtn = document.getElementById("vl-save-ratings-btn");
const vlRatingSavedMeta = document.getElementById("vl-rating-saved-meta");
const vlPreferredSelect = document.getElementById("vl-preferred-select");
const vlDiagnosisSelect = document.getElementById("vl-diagnosis-select");
const vlNotesInput = document.getElementById("vl-notes-input");

let vlSuiteData = null;
let currentVoiceLab = null;
let vlActiveTrack = "idle";
let vlSeqMode = false;
let vlSyncSeekToken = 0;

let vlRatingState = {
  track_a_narration: { naturalness: null, clarity: null, pronunciation: null },
  track_b_tts: { naturalness: null, clarity: null, pronunciation: null },
};

function updateVlCharCounter() {
  const len = vlScriptInput.value.trim().length;
  const chunks = len === 0 ? 0 : Math.ceil(len / 500);
  vlCharCounter.textContent =
    len > 500 ? `${len} chars (auto-splits into ~${chunks} chunks ≤ 500)` : `${len} / 500 chars`;
  vlCharCounter.classList.toggle("over-limit", len > 500);
}

function showVlError(msg) {
  vlErrorBanner.textContent = msg;
  vlErrorBanner.classList.remove("hidden");
}

function clearVlError() {
  vlErrorBanner.textContent = "";
  vlErrorBanner.classList.add("hidden");
}

function syncTrackAudioFromSession() {
  if (currentAnalysis) {
    if (!vlAudioA.src || !vlAudioA.src.includes("/api/session/audio")) {
      vlAudioA.src = `/api/session/audio?v=${Date.now()}`;
    }
    vlDurAEl.textContent = `${Number(currentAnalysis.audio_duration_seconds).toFixed(2)}s`;
    vlMetaAEl.textContent = `${currentAnalysis.audio_filename} · WER ${currentAnalysis.alignment.metrics.wer_percent}%`;
    vlTrackANote.textContent = `Existing narration (${currentAnalysis.audio_filename}) synced as Track A.`;
    if (!vlScriptInput.value.trim() && currentAnalysis.intended_script) {
      vlScriptInput.value = currentAnalysis.intended_script;
      updateVlCharCounter();
    }
  } else {
    vlAudioA.removeAttribute("src");
    vlAudioA.load();
    vlDurAEl.textContent = "—";
    vlMetaAEl.textContent = "No narration loaded";
    vlTrackANote.textContent = "Upload audio above or load Recorded Demo to pair Track A.";
  }
  updateAbControlAvailability();
}

function setActiveAbIndicator(track) {
  vlActiveTrack = track;
  vlPaneA.classList.toggle("track-active", track === "a");
  vlPaneB.classList.toggle("track-active", track === "b");
  vlActiveTrackPill.textContent =
    track === "a" ? "TRACK A · NARRATION" : track === "b" ? "TRACK B · TTS" : "IDLE";
}

function stopAbPlayback() {
  ++vlSyncSeekToken;
  vlSeqMode = false;
  vlAudioA.pause();
  vlAudioB.pause();
  setActiveAbIndicator("idle");
}

async function playVoiceLabTrack(track, seekSeconds = null) {
  const targetEl = track === "a" ? vlAudioA : vlAudioB;
  const otherEl = track === "a" ? vlAudioB : vlAudioA;
  if (!targetEl.src) {
    return;
  }
  const token = ++vlSyncSeekToken;
  otherEl.pause();
  try {
    await waitForAudioMetadata(targetEl);
    if (token !== vlSyncSeekToken) {
      return;
    }
    if (seekSeconds !== null && Number.isFinite(seekSeconds)) {
      await seekAudioExact(targetEl, seekSeconds);
      if (token !== vlSyncSeekToken) {
        return;
      }
    }
    setActiveAbIndicator(track);
    await targetEl.play();
  } catch (err) {
    if (token === vlSyncSeekToken) {
      vlSyncStatus.textContent =
        err instanceof Error ? `A/B playback error: ${err.message}` : "A/B playback failed.";
    }
  }
}

function updateAbControlAvailability() {
  const hasA = Boolean(vlAudioA.getAttribute("src"));
  const hasB = Boolean(vlAudioB.getAttribute("src"));
  vlPlayABtn.disabled = !hasA;
  vlPlayBBtn.disabled = !hasB;
  vlSwitchAbBtn.disabled = !(hasA && hasB);
  vlSeqAbBtn.disabled = !(hasA && hasB);
  vlStopAbBtn.disabled = !(hasA || hasB);
  vlSyncScrubber.disabled = !(hasA || hasB);
}

function updateAbScrubberDisplay(sourceEl, label) {
  if (!Number.isFinite(sourceEl.duration) || sourceEl.duration <= 0) {
    return;
  }
  const ratio = Math.min(1, Math.max(0, sourceEl.currentTime / sourceEl.duration));
  vlSyncScrubber.value = String(Math.round(ratio * 1000));
  vlSyncStatus.textContent = `${label} · ${formatSec(sourceEl.currentTime)} / ${formatSec(sourceEl.duration)}`;
}

function buildRatingStars() {
  document.querySelectorAll(".vl-stars").forEach((container) => {
    const row = container.closest(".vl-score-row");
    const trackKey = row.dataset.track === "a" ? "track_a_narration" : "track_b_tts";
    const dim = row.dataset.dim;
    container.innerHTML = "";
    for (let score = 1; score <= 5; score += 1) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vl-star-btn";
      btn.textContent = String(score);
      btn.classList.toggle("active", vlRatingState[trackKey][dim] === score);
      btn.addEventListener("click", () => {
        vlRatingState[trackKey][dim] = vlRatingState[trackKey][dim] === score ? null : score;
        buildRatingStars();
      });
      container.appendChild(btn);
    }
  });
}

function applyRatingsToUi(ratings) {
  if (!ratings) {
    return;
  }
  vlRatingState = {
    track_a_narration: {
      naturalness: ratings.track_a_narration?.naturalness ?? null,
      clarity: ratings.track_a_narration?.clarity ?? null,
      pronunciation: ratings.track_a_narration?.pronunciation ?? null,
    },
    track_b_tts: {
      naturalness: ratings.track_b_tts?.naturalness ?? null,
      clarity: ratings.track_b_tts?.clarity ?? null,
      pronunciation: ratings.track_b_tts?.pronunciation ?? null,
    },
  };
  buildRatingStars();
  vlPreferredSelect.value = ratings.preferred_output || "";
  vlDiagnosisSelect.value = ratings.mismatch_diagnosis || "";
  vlNotesInput.value = ratings.pronunciation_notes || "";
  if (ratings.rated_at_iso) {
    vlRatingSavedMeta.textContent = `Human evaluation saved (${ratings.rated_at_iso}).`;
  } else {
    vlRatingSavedMeta.textContent =
      "Unrated — listen to A/B clips and record genuine human scores (1–5).";
  }
}

function renderVoiceLabWordComparison(payload) {
  const { tts_analysis: ttsAnalysis, comparison } = payload;
  if (!ttsAnalysis && !(comparison && comparison.word_rows && comparison.word_rows.length)) {
    vlTranscriptPanel.classList.add("hidden");
    return;
  }
  vlTranscriptPanel.classList.remove("hidden");

  if (ttsAnalysis) {
    vlTtsTranscriptBox.innerHTML = "";
    const title = document.createElement("div");
    title.className = "pane-title";
    title.textContent = `Track B (Latest TTS) Saaras v4 Transcript — WER ${ttsAnalysis.alignment.metrics.wer_percent}% (${ttsAnalysis.alignment.metrics.matches}/${ttsAnalysis.alignment.metrics.reference_words} matched)`;
    vlTtsTranscriptBox.appendChild(title);

    const stream = document.createElement("div");
    stream.className = "token-stream";
    ttsAnalysis.alignment.items.forEach((item) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = `token-chip ${item.status}`;
      const wordText = item.observed ?? `[missing: ${item.intended}]`;
      const lbl = document.createElement("span");
      lbl.textContent = wordText;
      chip.appendChild(lbl);

      const tVal = item.start !== null ? item.start : item.nearest_spoken_anchor;
      const tSpan = document.createElement("span");
      tSpan.className = "token-time";
      tSpan.textContent = tVal !== null ? `${item.start !== null ? "" : "~"}${formatSec(tVal)}` : "untimed";
      chip.appendChild(tSpan);

      if (tVal !== null) {
        chip.addEventListener("click", () => {
          vlSeqMode = false;
          playVoiceLabTrack("b", tVal);
        });
      } else {
        chip.classList.add("no-seek");
      }
      stream.appendChild(chip);
    });
    vlTtsTranscriptBox.appendChild(stream);
  }

  const rows = comparison?.word_rows || [];
  if (rows.length > 0) {
    vlWordMatrixWrap.classList.remove("hidden");
    vlWordMatrixBody.innerHTML = "";
    rows.forEach((row) => {
      const tr = document.createElement("tr");

      const tdIdx = document.createElement("td");
      tdIdx.textContent = String(row.ref_index + 1);

      const tdIntended = document.createElement("td");
      tdIntended.textContent = row.intended || "—";

      const makeTrackCell = (sideObj, trackKey) => {
        const td = document.createElement("td");
        const pill = document.createElement("span");
        pill.className = `token-chip ${sideObj.status}`;
        pill.textContent = `${sideObj.observed ?? "—"} (${sideObj.start !== null ? formatSec(sideObj.start) : "untimed"})`;
        const jumpTarget = sideObj.start !== null ? sideObj.start : sideObj.nearest_spoken_anchor;
        if (jumpTarget !== null) {
          pill.addEventListener("click", () => {
            vlSeqMode = false;
            playVoiceLabTrack(trackKey, jumpTarget);
          });
        } else {
          pill.classList.add("no-seek");
        }
        td.appendChild(pill);
        return td;
      };

      const tdDiff = document.createElement("td");
      tdDiff.textContent = row.differs_between_tracks
        ? "Track difference (verify audio)"
        : "Aligned";

      tr.append(
        tdIdx,
        tdIntended,
        makeTrackCell(row.narration, "a"),
        makeTrackCell(row.tts, "b"),
        tdDiff
      );
      vlWordMatrixBody.appendChild(tr);
    });
  } else {
    vlWordMatrixWrap.classList.add("hidden");
  }
}

function renderVoiceLabState(payload, options = {}) {
  currentVoiceLab = payload;
  vlExportBtn.disabled = false;
  const { narration, tts, tts_analysis: ttsAnalysis, comparison, ratings } = payload;

  if (narration && narration.available) {
    if (!vlAudioA.src || !vlAudioA.src.includes("/api/session/audio")) {
      vlAudioA.src = `${narration.audio_url}?v=${Date.now()}`;
    }
    vlDurAEl.textContent = `${Number(narration.duration_seconds).toFixed(2)}s`;
    vlMetaAEl.textContent = `${narration.filename} · WER ${narration.wer_percent}%`;
    vlTrackANote.textContent = `Existing narration (${narration.filename}) · ${narration.mismatch_count} potential mismatch(es).`;
  } else {
    vlAudioA.removeAttribute("src");
    vlAudioA.load();
    vlDurAEl.textContent = "—";
    vlMetaAEl.textContent = "No narration loaded";
    vlTrackANote.textContent = "Upload audio above or load Recorded Demo to pair Track A.";
  }

  if (tts) {
    vlAudioB.src = `${tts.audio_url}?v=${Date.now()}`;
    vlDurBEl.textContent = `${Number(tts.duration_seconds).toFixed(2)}s`;
    const delta = comparison?.duration_delta_seconds;
    const deltaTxt =
      delta !== null && delta !== undefined
        ? `Δ vs A: ${delta >= 0 ? "+" : ""}${Number(delta).toFixed(2)}s`
        : `${tts.speaker} · ${tts.speech_sample_rate} Hz`;
    vlDurDeltaEl.textContent = deltaTxt;

    if (tts.latency_measured && tts.latency_ms !== null) {
      vlLatencyBEl.textContent = `${Math.round(tts.latency_ms)} ms`;
      vlLatencySubEl.textContent = `Measured across ${tts.chunk_count} request(s)`;
    } else {
      vlLatencyBEl.textContent = "Not measured";
      vlLatencySubEl.textContent = "Latency reported only when measured live";
    }

    vlTrackBNote.textContent = `${tts.model_label} · ${tts.speaker} · ${tts.char_count} chars`;
    vlVerifyTtsBtn.disabled = false;

    if (tts.warnings && tts.warnings.length > 0) {
      vlWarningsBanner.textContent = `TTS API warnings: ${tts.warnings.join(" | ")}`;
      vlWarningsBanner.classList.remove("hidden");
    } else {
      vlWarningsBanner.textContent = "";
      vlWarningsBanner.classList.add("hidden");
    }

    if (options.syncScriptIfBlank && !vlScriptInput.value.trim()) {
      vlScriptInput.value = tts.script_text;
      updateVlCharCounter();
    }
  } else {
    vlAudioB.removeAttribute("src");
    vlAudioB.load();
    vlDurBEl.textContent = "—";
    vlDurDeltaEl.textContent = "Generate TTS to compare";
    vlLatencyBEl.textContent = "—";
    vlLatencySubEl.textContent = "Actual wall-clock when measured";
    vlTrackBNote.textContent = "Not synthesized yet. Configure SARVAM_TTS_MODEL in .env before live synthesis.";
    vlVerifyTtsBtn.disabled = true;
    vlWarningsBanner.classList.add("hidden");
  }

  if (narration && ttsAnalysis) {
    vlWerAbEl.textContent = `${narration.wer_percent}% vs ${ttsAnalysis.alignment.metrics.wer_percent}%`;
    vlWerSubEl.textContent =
      comparison?.same_script_comparison === false
        ? "Note: Track A & Track B scripts differ"
        : "Same script: A vs B ASR match";
  } else if (ttsAnalysis) {
    vlWerAbEl.textContent = `TTS ${ttsAnalysis.alignment.metrics.wer_percent}%`;
    vlWerSubEl.textContent = `${ttsAnalysis.alignment.metrics.matches}/${ttsAnalysis.alignment.metrics.reference_words} matched`;
  } else if (narration) {
    vlWerAbEl.textContent = `A: ${narration.wer_percent}%`;
    vlWerSubEl.textContent = "Run Check TTS Transcript after synthesis for Track B WER";
  } else {
    vlWerAbEl.textContent = "—";
    vlWerSubEl.textContent = "ASR transcript match vs script";
  }

  if (options.syncScriptIfBlank && !vlScriptInput.value.trim() && narration?.intended_script) {
    vlScriptInput.value = narration.intended_script;
    updateVlCharCounter();
  }

  renderVoiceLabWordComparison(payload);
  applyRatingsToUi(ratings);
  updateAbControlAvailability();
}

function resetVoiceLabSessionView() {
  stopAbPlayback();
  currentVoiceLab = null;
  vlAudioA.removeAttribute("src");
  vlAudioA.load();
  vlAudioB.removeAttribute("src");
  vlAudioB.load();
  vlDurAEl.textContent = "—";
  vlMetaAEl.textContent = "No narration loaded";
  vlDurBEl.textContent = "—";
  vlDurDeltaEl.textContent = "Generate TTS to compare";
  vlLatencyBEl.textContent = "—";
  vlLatencySubEl.textContent = "Actual wall-clock when measured";
  vlWerAbEl.textContent = "—";
  vlWerSubEl.textContent = "ASR transcript match vs script";
  vlTrackANote.textContent = "Upload audio above or load Recorded Demo to pair Track A.";
  vlTrackBNote.textContent = "Not synthesized yet. Configure SARVAM_TTS_MODEL in .env before live synthesis.";
  vlVerifyTtsBtn.disabled = true;
  vlExportBtn.disabled = true;
  vlTranscriptPanel.classList.add("hidden");
  vlWarningsBanner.classList.add("hidden");
  clearVlError();
  applyRatingsToUi({
    track_a_narration: { naturalness: null, clarity: null, pronunciation: null },
    track_b_tts: { naturalness: null, clarity: null, pronunciation: null },
    preferred_output: null,
    mismatch_diagnosis: null,
    pronunciation_notes: "",
    rated_at_iso: null,
  });
  updateAbControlAvailability();
}

async function refreshVoiceLabState(options = {}) {
  try {
    const res = await fetch("/api/voice-lab/state");
    if (!res.ok) {
      syncTrackAudioFromSession();
      return;
    }
    const payload = await res.json();
    renderVoiceLabState(payload, options);
  } catch {
    syncTrackAudioFromSession();
  }
}

async function loadVoiceLabSuite() {
  buildRatingStars();
  updateVlCharCounter();
  try {
    const res = await fetch("/api/voice-lab/suite");
    if (!res.ok) {
      return;
    }
    vlSuiteData = await res.json();
    vlSpeakerSelect.innerHTML = "";
    (vlSuiteData.speakers || []).forEach((sp) => {
      const opt = document.createElement("option");
      opt.value = sp.id;
      opt.textContent = sp.label;
      if (sp.id === vlSuiteData.default_speaker) {
        opt.selected = true;
      }
      vlSpeakerSelect.appendChild(opt);
    });

    vlSuiteButtonsEl.innerHTML = "";
    (vlSuiteData.cases || []).forEach((testCase) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vl-suite-btn";
      btn.textContent = testCase.title;
      btn.addEventListener("click", () => {
        document.querySelectorAll(".vl-suite-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        vlScriptInput.value = testCase.script_text;
        vlLanguageSelect.value = testCase.language_code;
        if (testCase.recommended_speaker) {
          vlSpeakerSelect.value = testCase.recommended_speaker;
        }
        updateVlCharCounter();
        vlCaseNotesEl.innerHTML = "";
        (testCase.focus_points || []).forEach((pt) => {
          const li = document.createElement("li");
          li.textContent = pt;
          vlCaseNotesEl.appendChild(li);
        });
        vlCaseNotesEl.classList.remove("hidden");
      });
      vlSuiteButtonsEl.appendChild(btn);
    });
  } catch {
    // Non-fatal if suite metadata fails on offline static view
  }
}

vlScriptInput.addEventListener("input", updateVlCharCounter);

vlSyncScriptBtn.addEventListener("click", () => {
  if (!scriptInput.value.trim()) {
    showVlError("Phase 1 Intended Script is empty.");
    return;
  }
  clearVlError();
  vlScriptInput.value = scriptInput.value.trim();
  updateVlCharCounter();
});

vlTtsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearVlError();
  const text = vlScriptInput.value.trim();
  if (!text) {
    showVlError("Enter a script or pick a test suite prompt before synthesizing TTS.");
    return;
  }

  vlGenerateBtn.disabled = true;
  vlGenerateBtn.textContent = "Synthesizing with Latest TTS…";
  try {
    const res = await fetch("/api/voice-lab/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        script_text: text,
        language_code: vlLanguageSelect.value,
        speaker: vlSpeakerSelect.value,
        pace: Number(vlPaceInput.value || 1.0),
        pitch: Number(vlPitchInput.value || 0.0),
        loudness: Number(vlLoudnessInput.value || 1.0),
        speech_sample_rate: Number(vlSamplerateSelect.value || 22050),
        output_audio_codec: "wav",
      }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "TTS synthesis failed.");
    }
    renderVoiceLabState(payload);
    renderBlindChallengeState(null);
    clearSessionBtn.classList.remove("hidden");
  } catch (err) {
    showVlError(err instanceof Error ? err.message : "Failed to generate TTS output.");
  } finally {
    vlGenerateBtn.disabled = false;
    vlGenerateBtn.textContent = "Synthesize TTS Output";
  }
});

vlVerifyTtsBtn.addEventListener("click", async () => {
  clearVlError();
  vlVerifyTtsBtn.disabled = true;
  vlVerifyTtsBtn.textContent = "Transcribing TTS (Saaras v4)…";
  try {
    const res = await fetch("/api/voice-lab/verify-tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        intended_script: vlScriptInput.value.trim() || null,
        mode: "transcribe",
      }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "TTS transcript verification failed.");
    }
    renderVoiceLabState(payload);
  } catch (err) {
    showVlError(err instanceof Error ? err.message : "Failed to verify TTS transcript.");
    vlVerifyTtsBtn.disabled = false;
  } finally {
    vlVerifyTtsBtn.textContent = "Check TTS Transcript (Saaras v4)";
  }
});

vlPlayABtn.addEventListener("click", () => {
  vlSeqMode = false;
  playVoiceLabTrack("a");
});

vlPlayBBtn.addEventListener("click", () => {
  vlSeqMode = false;
  playVoiceLabTrack("b");
});

vlStopAbBtn.addEventListener("click", () => {
  stopAbPlayback();
  vlSyncStatus.textContent = "A/B playback stopped.";
});

vlSeqAbBtn.addEventListener("click", () => {
  if (!vlAudioA.src || !vlAudioB.src) {
    return;
  }
  vlSeqMode = true;
  playVoiceLabTrack("a", 0);
});

vlSwitchAbBtn.addEventListener("click", async () => {
  if (!vlAudioA.src || !vlAudioB.src) {
    return;
  }
  vlSeqMode = false;
  const fromTrack = vlActiveTrack === "b" ? "b" : "a";
  const toTrack = fromTrack === "a" ? "b" : "a";
  const fromEl = fromTrack === "a" ? vlAudioA : vlAudioB;
  const toEl = toTrack === "a" ? vlAudioA : vlAudioB;

  await Promise.all([waitForAudioMetadata(fromEl), waitForAudioMetadata(toEl)]);
  const ratio =
    Number.isFinite(fromEl.duration) && fromEl.duration > 0
      ? fromEl.currentTime / fromEl.duration
      : 0;
  const targetTime =
    Number.isFinite(toEl.duration) && toEl.duration > 0 ? ratio * toEl.duration : 0;
  await playVoiceLabTrack(toTrack, targetTime);
});

vlSyncScrubber.addEventListener("input", async () => {
  const ratio = Number(vlSyncScrubber.value || 0) / 1000;
  const ops = [];
  if (vlAudioA.src && Number.isFinite(vlAudioA.duration) && vlAudioA.duration > 0) {
    ops.push(seekAudioExact(vlAudioA, ratio * vlAudioA.duration));
  }
  if (vlAudioB.src && Number.isFinite(vlAudioB.duration) && vlAudioB.duration > 0) {
    ops.push(seekAudioExact(vlAudioB, ratio * vlAudioB.duration));
  }
  await Promise.all(ops);
});

vlAudioA.addEventListener("play", () => {
  if (vlActiveTrack !== "a") {
    vlAudioB.pause();
    setActiveAbIndicator("a");
  }
});

vlAudioB.addEventListener("play", () => {
  if (vlActiveTrack !== "b") {
    vlAudioA.pause();
    setActiveAbIndicator("b");
  }
});

vlAudioA.addEventListener("timeupdate", () => {
  if (vlActiveTrack === "a" || (!vlAudioA.paused && vlAudioB.paused)) {
    updateAbScrubberDisplay(vlAudioA, "Track A (Narration)");
  }
});

vlAudioB.addEventListener("timeupdate", () => {
  if (vlActiveTrack === "b" || (!vlAudioB.paused && vlAudioA.paused)) {
    updateAbScrubberDisplay(vlAudioB, "Track B (Latest TTS)");
  }
});

vlAudioA.addEventListener("ended", () => {
  if (vlSeqMode && vlAudioB.src) {
    vlSeqMode = false;
    playVoiceLabTrack("b", 0);
  }
});

document.querySelectorAll(".vl-speed-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const rate = Number(btn.dataset.rate || 1);
    vlAudioA.playbackRate = rate;
    vlAudioB.playbackRate = rate;
    document.querySelectorAll(".vl-speed-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  });
});

vlSaveRatingsBtn.addEventListener("click", async () => {
  clearVlError();
  vlSaveRatingsBtn.disabled = true;
  try {
    const res = await fetch("/api/voice-lab/ratings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        track_a_narration: vlRatingState.track_a_narration,
        track_b_tts: vlRatingState.track_b_tts,
        preferred_output: vlPreferredSelect.value || null,
        mismatch_diagnosis: vlDiagnosisSelect.value || null,
        pronunciation_notes: vlNotesInput.value.trim(),
      }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Failed to save ratings.");
    }
    renderVoiceLabState(payload);
    renderBlindChallengeState(null);
    clearSessionBtn.classList.remove("hidden");
  } catch (err) {
    showVlError(err instanceof Error ? err.message : "Failed to save human ratings.");
  } finally {
    vlSaveRatingsBtn.disabled = false;
  }
});

vlExportBtn.addEventListener("click", () => {
  if (!currentVoiceLab) {
    return;
  }
  const blob = new Blob([JSON.stringify(currentVoiceLab, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "bolobetter-voice-lab-report.json";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

// ---------- Phase 4: Multilingual Caption Studio ----------
const csCopySrtBtn = document.getElementById("cs-copy-srt-btn");
const csDownloadSrtBtn = document.getElementById("cs-download-srt-btn");
const csApprovalBanner = document.getElementById("cs-approval-banner");
const csTranslateForm = document.getElementById("cs-translate-form");
const csSourceLang = document.getElementById("cs-source-lang");
const csTargetLang = document.getElementById("cs-target-lang");
const csModelSelect = document.getElementById("cs-model-select");
const csModeSelect = document.getElementById("cs-mode-select");
const csScriptSelect = document.getElementById("cs-script-select");
const csNumeralsSelect = document.getElementById("cs-numerals-select");
const csGenderSelect = document.getElementById("cs-gender-select");
const csUnitSelect = document.getElementById("cs-unit-select");
const csCapTitle = document.getElementById("cs-cap-title");
const csCapScript = document.getElementById("cs-cap-script");
const csCapBadges = document.getElementById("cs-cap-badges");
const csCapModelNote = document.getElementById("cs-cap-model-note");
const csCapTtsNote = document.getElementById("cs-cap-tts-note");
const csSendTtsBtn = document.getElementById("cs-send-tts-btn");
const csTranslateBtn = document.getElementById("cs-translate-btn");
const csOverrideWrap = document.getElementById("cs-override-wrap");
const csAllowUnapproved = document.getElementById("cs-allow-unapproved");
const csMetaStatus = document.getElementById("cs-meta-status");
const csErrorBanner = document.getElementById("cs-error-banner");

const csWorkspace = document.getElementById("cs-workspace");
const csMetricModel = document.getElementById("cs-metric-model");
const csMetricLangPair = document.getElementById("cs-metric-lang-pair");
const csMetricChars = document.getElementById("cs-metric-chars");
const csMetricCalls = document.getElementById("cs-metric-calls");
const csMetricLatency = document.getElementById("cs-metric-latency");
const csMetricReqid = document.getElementById("cs-metric-reqid");
const csMetricTts = document.getElementById("cs-metric-tts");
const csMetricTtsVoice = document.getElementById("cs-metric-tts-voice");
const csEditStatus = document.getElementById("cs-edit-status");
const csReviewStatusPill = document.getElementById("cs-review-status-pill");
const csSaveEditsBtn = document.getElementById("cs-save-edits-btn");
const csCuesList = document.getElementById("cs-cues-list");
const csOrigSrt = document.getElementById("cs-orig-srt");
const csTransSrt = document.getElementById("cs-trans-srt");
const csMatrixBody = document.getElementById("cs-matrix-body");

const TIER_LABELS = {
  live_verified: "Live Verified",
  fixture_verified: "Fixture Verified",
  documented_untested: "Documented (Untested)",
  unsupported: "Unsupported",
};

const TIER_CSS = {
  live_verified: "tier-pill tier-live",
  fixture_verified: "tier-pill tier-fixture",
  documented_untested: "tier-pill tier-documented",
  unsupported: "tier-pill tier-unsupported",
};

let csCatalog = null;
let csLanguageMap = new Map();
let currentCaptionApproval = null;
let currentCaptionTranslation = null;
let csDraftEdits = new Map();

function createTierPill(prefix, tier) {
  const span = document.createElement("span");
  span.className = TIER_CSS[tier] || "tier-pill tier-documented";
  const label = TIER_LABELS[tier] || tier;
  span.textContent = prefix ? `${prefix}: ${label}` : label;
  return span;
}

function showCsError(msg) {
  csErrorBanner.textContent = msg;
  csErrorBanner.classList.remove("hidden");
}

function clearCsError() {
  csErrorBanner.textContent = "";
  csErrorBanner.classList.add("hidden");
}

function resolveEffectiveModelForUi(langCap) {
  const chosen = csModelSelect.value;
  if (chosen === "mayura:v1" && langCap && !langCap.mayura_supported) {
    return "sarvam-translate:v1";
  }
  if (chosen === "auto") {
    if (langCap && !langCap.mayura_supported) {
      return "sarvam-translate:v1";
    }
    if (currentCorrectedSrt && currentCorrectedSrt.length > 1000) {
      return "sarvam-translate:v1";
    }
    return "mayura:v1";
  }
  return chosen;
}

function updateCaptionCapabilityPreview() {
  const cap = csLanguageMap.get(csTargetLang.value);
  if (!cap) {
    return;
  }

  const mayuraOpt = csModelSelect.querySelector('option[value="mayura:v1"]');
  if (mayuraOpt) {
    mayuraOpt.disabled = !cap.mayura_supported;
  }
  if (!cap.mayura_supported && csModelSelect.value === "mayura:v1") {
    csModelSelect.value = "sarvam-translate:v1";
  }

  const effectiveModel = resolveEffectiveModelForUi(cap);
  const isSarvamTranslate = effectiveModel === "sarvam-translate:v1";

  Array.from(csModeSelect.options).forEach((opt) => {
    opt.disabled = isSarvamTranslate && opt.value !== "formal";
  });
  if (isSarvamTranslate && csModeSelect.value !== "formal") {
    csModeSelect.value = "formal";
  }

  csScriptSelect.disabled = isSarvamTranslate;
  if (isSarvamTranslate && csScriptSelect.value !== "") {
    csScriptSelect.value = "";
  }

  const autoSourceOpt = csSourceLang.querySelector('option[value="auto"]');
  if (autoSourceOpt) {
    autoSourceOpt.disabled = isSarvamTranslate;
  }
  if (isSarvamTranslate && csSourceLang.value === "auto") {
    csSourceLang.value = "hi-IN";
  }

  document.getElementById("cs-target-tier").textContent = `· ${TIER_LABELS[cap.translate_status] || cap.translate_status}`;
  csCapTitle.textContent = `${cap.name} (${cap.native_name}) · ${cap.code}`;
  csCapScript.textContent = ` · Script: ${cap.script}`;
  csCapBadges.innerHTML = "";
  csCapBadges.append(
    createTierPill("STT", cap.stt_status),
    createTierPill("Translate", cap.translate_status),
    createTierPill("TTS", cap.tts_status)
  );

  if (cap.code === "od-IN") {
    csCapModelNote.textContent =
      "Odia uses code 'od-IN' on REST STT, Text Translation, and TTS ('or-IN' is rejected on POST /translate). " +
      (isSarvamTranslate
        ? "sarvam-translate:v1: max 2000 chars, formal mode only."
        : "mayura:v1: max 1000 chars, supports colloquial/code-mixed modes & script transliteration.");
  } else if (isSarvamTranslate) {
    csCapModelNote.textContent = cap.mayura_supported
      ? "Using sarvam-translate:v1 (max 2000 chars/call, formal mode, native output script; auto source disabled)."
      : `${cap.name} requires sarvam-translate:v1 (not in mayura:v1's 11-language set). Max 2000 chars/call, formal mode only.`;
  } else {
    csCapModelNote.textContent =
      "Using mayura:v1 (max 1000 chars/call, supports formal/colloquial/code-mixed modes & output_script options).";
  }

  if (csUnitSelect.value === "sentence") {
    csCapModelNote.textContent +=
      " Sentence-aware mode: merges adjacent split cues using original first start → last end timestamps (1 request per sentence group; original SRT unchanged).";
  } else if (!isSarvamTranslate) {
    csCapModelNote.textContent +=
      " Tip: if Mayura collapses line breaks on split cues, switch SRT Grouping Mode to Sentence-aware.";
  }

  if (cap.tts_supported) {
    const voicePreview = (cap.compatible_tts_voices || []).slice(0, 3).join(", ");
    csCapTtsNote.textContent = `${cap.tts_note} Verified compatible voices: ${voicePreview}`;
  } else {
    csCapTtsNote.textContent = cap.tts_note;
  }

  const canSendTts = Boolean(
    currentCaptionTranslation &&
      currentCaptionTranslation.target_language_code === cap.code &&
      cap.tts_supported
  );
  csSendTtsBtn.classList.toggle("hidden", !canSendTts);
  csSendTtsBtn.disabled = !canSendTts;
}

function updateCsTranslateButtonState() {
  if (!currentAnalysis) {
    csTranslateBtn.disabled = true;
    return;
  }
  const ready = Boolean(currentCaptionApproval?.ready_for_translation);
  csTranslateBtn.disabled = !(ready || csAllowUnapproved.checked);
}

function syncCueEditStatus() {
  if (csDraftEdits.size === 0) {
    csEditStatus.textContent = "All cues synced";
    csSaveEditsBtn.disabled = true;
  } else {
    csEditStatus.textContent = `${csDraftEdits.size} cue(s) have unsaved manual edits`;
    csSaveEditsBtn.disabled = false;
  }
}

function renderCaptionCuesEditor(cues, translationUnit = "cue") {
  csDraftEdits = new Map();
  csCuesList.innerHTML = "";

  (cues || []).forEach((cue) => {
    const row = createCaptionRow(cue, {
      sentence: translationUnit === "sentence",
      sourceLabel: "Original",
      sourceLang: currentCaptionTranslation.detected_source_language_code || "",
      targetLabel: currentCaptionTranslation.target_language?.name || "Translation",
      targetLang: currentCaptionTranslation.target_language_code || "",
      label: `Edited translation for cue ${cue.index}`,
      onEdit(value) {
        guide.clearNext();
        if (value.trim() !== cue.translated_text.trim()) csDraftEdits.set(cue.index, value);
        else csDraftEdits.delete(cue.index);
        syncCueEditStatus();
      },
    });
    csCuesList.appendChild(row);
  });

  syncCueEditStatus();
}

function renderCaptionStudioState(csPayload) {
  clearCsError();
  currentCaptionApproval = csPayload?.approval || null;
  currentCaptionTranslation = csPayload?.translation || null;

  if (!currentAnalysis || !currentCaptionApproval) {
    csApprovalBanner.className = "alert alert-caution";
    csApprovalBanner.textContent =
      "Analyze narration in Phase 1 and complete Phase 2 Accept/Reject review to unlock human-approved caption translation.";
    csOverrideWrap.classList.add("hidden");
    csAllowUnapproved.checked = false;
    csMetaStatus.textContent = "Waiting for analyzed captions";
  } else if (currentCaptionApproval.ready_for_translation) {
    csApprovalBanner.className = "alert alert-demo";
    csApprovalBanner.textContent = currentCaptionApproval.status_note;
    csOverrideWrap.classList.add("hidden");
    csAllowUnapproved.checked = false;
    csMetaStatus.textContent = `Ready · ${currentCaptionApproval.accepted_count} accepted / ${currentCaptionApproval.rejected_count} rejected`;
  } else {
    csApprovalBanner.className = "alert alert-caution";
    csApprovalBanner.textContent = currentCaptionApproval.status_note;
    csOverrideWrap.classList.remove("hidden");
    csMetaStatus.textContent =
      `${currentCaptionApproval.accepted_count} accepted · ${currentCaptionApproval.rejected_count} rejected · ${currentCaptionApproval.pending_count} pending`;
  }

  updateCsTranslateButtonState();

  if (currentCaptionTranslation) {
    if (csLanguageMap.has(currentCaptionTranslation.target_language_code)) {
      csTargetLang.value = currentCaptionTranslation.target_language_code;
    }
    const unitMode = currentCaptionTranslation.translation_unit || "cue";
    csUnitSelect.value = unitMode;
    const targetInfo = currentCaptionTranslation.target_language || {};
    csMetricModel.textContent = `${currentCaptionTranslation.model} · ${currentCaptionTranslation.mode}`;
    csMetricLangPair.textContent =
      `${currentCaptionTranslation.detected_source_language_code} → ${currentCaptionTranslation.target_language_code} (${unitMode})`;
    csMetricChars.textContent = `${currentCaptionTranslation.source_char_count} chars`;
    csMetricCalls.textContent =
      unitMode === "sentence"
        ? `${currentCaptionTranslation.api_call_count} sentence request(s)`
        : `${currentCaptionTranslation.api_call_count} translation call(s)`;
    csMetricLatency.textContent =
      currentCaptionTranslation.latency_measured && currentCaptionTranslation.latency_ms !== null
        ? `${Math.round(currentCaptionTranslation.latency_ms)} ms`
        : "Not measured";
    const reqIds = currentCaptionTranslation.request_ids || [];
    csMetricReqid.textContent = reqIds.length > 0 ? `Req: ${reqIds[0]}` : "No request ID returned";

    if (targetInfo.tts_supported) {
      csMetricTts.textContent = "Compatible";
      const firstVoice = (targetInfo.compatible_tts_voices || [])[0] || "Cross-lingual";
      csMetricTtsVoice.textContent = `First verified voice: ${firstVoice}`;
    } else {
      csMetricTts.textContent = "Unsupported";
      csMetricTtsVoice.textContent = "Text translation & SRT export supported; no TTS";
    }

    renderCaptionCuesEditor(
      currentCaptionTranslation.cues || [],
      currentCaptionTranslation.translation_unit || "cue"
    );
    const totalCues = (currentCaptionTranslation.cues || []).length;
    const editedCues = (currentCaptionTranslation.cues || []).filter((c) => c.is_edited).length;
    csReviewStatusPill.className = "tier-pill tier-documented";
    csReviewStatusPill.textContent =
      editedCues > 0
        ? `Human Review · ${editedCues}/${totalCues} cue(s) edited`
        : "Machine Translation · Review Required";
    csOrigSrt.value = currentCaptionTranslation.original_srt_text || "";
    csTransSrt.value = currentCaptionTranslation.translated_srt_text || "";
    csCopySrtBtn.disabled = false;
    csDownloadSrtBtn.disabled = false;
    csWorkspace.classList.remove("hidden");
  } else {
    csCuesList.innerHTML = "";
    csOrigSrt.value = "";
    csTransSrt.value = "";
    csCopySrtBtn.disabled = true;
    csDownloadSrtBtn.disabled = true;
    csWorkspace.classList.add("hidden");
  }

  updateCaptionCapabilityPreview();
}

function resetCaptionStudioSessionView() {
  renderCaptionStudioState(null);
}

async function refreshCaptionStudioState() {
  if (!currentAnalysis) {
    resetCaptionStudioSessionView();
    return;
  }
  try {
    const res = await fetch("/api/caption-studio/state");
    if (!res.ok) {
      return;
    }
    const payload = await res.json();
    renderCaptionStudioState(payload);
  } catch {
    // Keep current view if polling state fails silently.
  }
}

function renderLanguageMatrixTable(languages) {
  csMatrixBody.innerHTML = "";
  (languages || []).forEach((lang) => {
    const tr = document.createElement("tr");

    const nameTd = document.createElement("td");
    const strong = document.createElement("strong");
    strong.textContent = `${lang.code} · ${lang.name}`;
    const sub = document.createElement("div");
    sub.className = "muted-meta";
    sub.textContent = lang.native_name;
    nameTd.append(strong, sub);

    const scriptTd = document.createElement("td");
    scriptTd.textContent = lang.script;

    const sttTd = document.createElement("td");
    sttTd.appendChild(createTierPill("", lang.stt_status));

    const mayuraTd = document.createElement("td");
    mayuraTd.appendChild(
      lang.mayura_supported
        ? createTierPill("", lang.translate_status)
        : createTierPill("", "unsupported")
    );

    const sarvamTd = document.createElement("td");
    sarvamTd.appendChild(
      lang.sarvam_translate_supported
        ? createTierPill("", lang.translate_status)
        : createTierPill("", "unsupported")
    );

    const ttsTd = document.createElement("td");
    ttsTd.appendChild(createTierPill("", lang.tts_status));
    const voiceMeta = document.createElement("div");
    voiceMeta.className = "muted-meta";
    voiceMeta.textContent =
      lang.tts_supported && (lang.compatible_tts_voices || []).length > 0
        ? lang.compatible_tts_voices.slice(0, 2).join(", ")
        : "No TTS voices";
    ttsTd.appendChild(voiceMeta);

    tr.append(nameTd, scriptTd, sttTd, mayuraTd, sarvamTd, ttsTd);
    csMatrixBody.appendChild(tr);
  });
}

async function loadCaptionStudioCatalog() {
  try {
    const res = await fetch("/api/caption-studio/languages");
    if (!res.ok) {
      return;
    }
    csCatalog = await res.json();
    csLanguageMap = new Map();
    csTargetLang.innerHTML = "";
    csSourceLang.innerHTML = "";

    const autoOpt = document.createElement("option");
    autoOpt.value = "auto";
    autoOpt.textContent = "auto — Auto-detect (Mayura only)";
    csSourceLang.appendChild(autoOpt);

    const languages = csCatalog.languages || [];
    languages.forEach((lang) => {
      csLanguageMap.set(lang.code, lang);
      const tierTxt = TIER_LABELS[lang.translate_status] || lang.translate_status;
      const modelTxt = lang.mayura_supported ? "Mayura + Sarvam-Translate" : "Sarvam-Translate formal only";

      const srcOpt = document.createElement("option");
      srcOpt.value = lang.code;
      srcOpt.textContent = `${lang.code} — ${lang.name} (${lang.native_name})`;
      if (lang.code === "hi-IN") {
        srcOpt.selected = true;
      }
      csSourceLang.appendChild(srcOpt);

      const opt = document.createElement("option");
      opt.value = lang.code;
      opt.textContent = `${lang.name} (${lang.native_name})`;
      opt.title = `${lang.code} · ${tierTxt} · ${modelTxt}`;
      if (lang.code === "ta-IN") {
        opt.selected = true;
      }
      csTargetLang.appendChild(opt);
    });

    renderLanguageMatrixTable(languages);
    updateCaptionCapabilityPreview();
  } catch {
    // Non-fatal if offline without server.
  }
}

csTargetLang.addEventListener("change", updateCaptionCapabilityPreview);
csModelSelect.addEventListener("change", updateCaptionCapabilityPreview);
csSourceLang.addEventListener("change", updateCaptionCapabilityPreview);
csUnitSelect.addEventListener("change", updateCaptionCapabilityPreview);
csAllowUnapproved.addEventListener("change", updateCsTranslateButtonState);

csTranslateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearCsError();
  if (!currentAnalysis) {
    showCsError("Analyze narration in Phase 1 before translating captions.");
    return;
  }

  csTranslateBtn.disabled = true;
  const prevLabel = csTranslateBtn.textContent;
  csTranslateBtn.textContent = "Translating Captions…";

  try {
    const res = await fetch("/api/caption-studio/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_language_code: csSourceLang.value,
        target_language_code: csTargetLang.value,
        model: csModelSelect.value,
        mode: csModeSelect.value,
        output_script: csScriptSelect.value || null,
        numerals_format: csNumeralsSelect.value,
        speaker_gender: csGenderSelect.value || null,
        translation_unit: csUnitSelect.value,
        allow_unapproved: Boolean(csAllowUnapproved.checked),
      }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Caption translation failed.");
    }
    renderCaptionStudioState(payload);
  } catch (err) {
    showCsError(err instanceof Error ? err.message : "Failed to translate captions.");
  } finally {
    csTranslateBtn.textContent = prevLabel;
    updateCsTranslateButtonState();
  }
});

csSaveEditsBtn.addEventListener("click", async () => {
  clearCsError();
  if (csDraftEdits.size === 0) {
    return;
  }
  const edits = Array.from(csDraftEdits.entries()).map(([index, translated_text]) => ({
    index,
    translated_text,
  }));
  csSaveEditsBtn.disabled = true;
  try {
    const res = await fetch("/api/caption-studio/cues", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edits }),
    });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || "Failed to save translated cue edits.");
    }
    renderCaptionStudioState(payload);
    csEditStatus.textContent = "Saved cue edits (timestamps unchanged)";
  } catch (err) {
    showCsError(err instanceof Error ? err.message : "Failed to save cue edits.");
    syncCueEditStatus();
  }
});

csCopySrtBtn.addEventListener("click", async () => {
  if (!csTransSrt.value) {
    return;
  }
  try {
    await navigator.clipboard.writeText(csTransSrt.value);
    csCopySrtBtn.textContent = "Copied!";
    setTimeout(() => {
      csCopySrtBtn.textContent = "Copy Translated SRT";
    }, 1500);
  } catch {
    csTransSrt.select();
  }
});

csDownloadSrtBtn.addEventListener("click", () => {
  const text = csTransSrt.value;
  if (!text) {
    return;
  }
  const langCode = currentCaptionTranslation?.target_language_code || "translated";
  const blob = new Blob([text], { type: "application/x-subrip;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `bolobetter-captions-${langCode}.srt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  guide.afterExport("translation", !currentIsRecordedDemo);
});

csSendTtsBtn.addEventListener("click", () => {
  if (!currentCaptionTranslation) {
    return;
  }
  const target = currentCaptionTranslation.target_language || {};
  if (!target.tts_supported) {
    showCsError(`Sarvam TTS is not supported for ${target.name || currentCaptionTranslation.target_language_code}.`);
    return;
  }
  const joinedText = (currentCaptionTranslation.cues || [])
    .map((c) => (c.translated_text || "").trim())
    .filter(Boolean)
    .join(" ");
  if (!joinedText) {
    return;
  }
  vlScriptInput.value = joinedText;
  updateVlCharCounter();
  vlLanguageSelect.value = currentCaptionTranslation.target_language_code;

  const compatVoices = target.compatible_tts_voices || [];
  if (compatVoices.length > 0) {
    const preferredVoice = compatVoices[0];
    const hasOpt = Array.from(vlSpeakerSelect.options).some((o) => o.value === preferredVoice);
    if (!hasOpt) {
      const opt = document.createElement("option");
      opt.value = preferredVoice;
      opt.textContent = `${preferredVoice} (${target.code} verified)`;
      vlSpeakerSelect.appendChild(opt);
    }
    vlSpeakerSelect.value = preferredVoice;
  }
  setActiveView("voice-lab");
});

document.getElementById("own-clip").addEventListener("click", () => setActiveView("upload"));
const guide = createGuide({
  onExitToStudio: (view) => {
    setActiveView(view);
    const heading = document.querySelector("#view-" + view + " :is(h1,h2)");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
  },
  fixture: "/static/meghalaya_contrast.json",
  getAudio: async () => {
    await sessionReady;
    if (!currentIsRecordedDemo && !await loadRecordedDemo({ guided: true })) return null;
    return "/api/session/audio";
  }
});

const initialHashView = window.location.hash.replace(/^#/, "");
if (VALID_VIEWS.has(initialHashView)) {
  setActiveView(initialHashView, { updateHash: false });
} else {
  setActiveView("home", { updateHash: false });
}

updateScriptWordCount();
checkHealth();
loadVoiceLabSuite();
if (typeof attachStudioMeter === "function" && typeof decodeAudioPeakSeries === "function") {
  attachStudioMeter({ audioA: vlAudioA, audioB: vlAudioB, getPeaks: (src) => decodeAudioPeakSeries(src, 160) });
}
const sessionReady = loadCaptionStudioCatalog().then(() => loadSessionState());

// ---------- Phase 9: Blind Listening Challenge & Token Factory Second Opinion ----------
const vlBlindStartBtn = document.getElementById("vl-blind-start-btn");
const vlBlindStage = document.getElementById("vl-blind-stage");
const vlBlindStatus = document.getElementById("vl-blind-status");
const vlBlindAudio1 = document.getElementById("vl-blind-audio-1");
const vlBlindAudio2 = document.getElementById("vl-blind-audio-2");
const vlBlindBadge1 = document.getElementById("vl-blind-badge-1");
const vlBlindBadge2 = document.getElementById("vl-blind-badge-2");
const vlBlindSubmitBtn = document.getElementById("vl-blind-submit-btn");
const vlBlindReveal = document.getElementById("vl-blind-reveal");
const vlBlindReport = document.getElementById("vl-blind-report");
const secondOpinionBtn = document.getElementById("second-opinion-btn");
const secondOpinionBox = document.getElementById("second-opinion-box");

const BLIND_SELECT_IDS = [
  "vl-blind-1-nat",
  "vl-blind-1-cla",
  "vl-blind-1-pro",
  "vl-blind-1-hin",
  "vl-blind-2-nat",
  "vl-blind-2-cla",
  "vl-blind-2-pro",
  "vl-blind-2-hin",
  "vl-blind-pref",
];
let blindRoundRevealed = false;
let blindVoteInFlight = false;
let secondOpinionsByIssue = new Map();
let secondOpinionInFlight = false;

function getCurrentIssueIndex() {
  if (typeof window.getActiveReviewIssueIndex === "function") {
    const idx = Number(window.getActiveReviewIssueIndex());
    if (Number.isInteger(idx) && idx >= 0) return idx;
  }
  return 0;
}

function renderSecondOpinionForIndex(idx) {
  if (!secondOpinionBox) return;
  const op = secondOpinionsByIssue.get(idx);
  if (!op) {
    secondOpinionBox.classList.add("hidden");
    secondOpinionBox.textContent = "";
    return;
  }
  secondOpinionBox.classList.remove("hidden");
  secondOpinionBox.textContent =
    `Token Factory (${op.model}): ${op.explanation} Suggested: ${op.suggested_review} ` +
    `(${Math.round(op.confidence * 100)}%) · ${op.caution_note}`;
}

function allBlindInputsSelected() {
  return BLIND_SELECT_IDS.every((id) => {
    const el = document.getElementById(id);
    return el && String(el.value || "").trim() !== "";
  });
}

function updateBlindSubmitState() {
  if (!vlBlindSubmitBtn) return;
  vlBlindSubmitBtn.disabled = blindRoundRevealed || blindVoteInFlight || !allBlindInputsSelected();
}

function resetBlindSelections() {
  for (const id of BLIND_SELECT_IDS) {
    const el = document.getElementById(id);
    if (el) el.value = "";
  }
  updateBlindSubmitState();
}

for (const id of BLIND_SELECT_IDS) {
  document.getElementById(id)?.addEventListener("change", updateBlindSubmitState);
}

document.addEventListener("bolobetter:issue-selected", (evt) => {
  const idx = Number(evt?.detail?.index ?? getCurrentIssueIndex());
  renderSecondOpinionForIndex(Number.isInteger(idx) && idx >= 0 ? idx : 0);
});

function renderBlindChallengeState(blind) {
  if (!vlBlindStage || !vlBlindReport) return;
  const rep = blind?.report;
  if (!rep || !rep.has_scores) {
    vlBlindReport.textContent = rep?.note || "No blind listener votes recorded yet.";
  } else {
    vlBlindReport.textContent =
      `Aggregate (${rep.total_votes} vote(s)): Track A naturalness ${rep.track_a_means.naturalness}, clarity ${rep.track_a_means.clarity}, ` +
      `pronunciation ${rep.track_a_means.pronunciation}, Hinglish ${rep.track_a_means.hinglish_fluency} · ` +
      `Track B naturalness ${rep.track_b_means.naturalness}, clarity ${rep.track_b_means.clarity}, ` +
      `pronunciation ${rep.track_b_means.pronunciation}, Hinglish ${rep.track_b_means.hinglish_fluency}`;
  }
  if (!blind || !blind.started) {
    blindRoundRevealed = false;
    vlBlindStage.classList.add("hidden");
    if (vlBlindAudio1) vlBlindAudio1.removeAttribute("src");
    if (vlBlindAudio2) vlBlindAudio2.removeAttribute("src");
    if (vlBlindReveal) {
      vlBlindReveal.classList.add("hidden");
      vlBlindReveal.textContent = "";
    }
    resetBlindSelections();
    return;
  }
  blindRoundRevealed = Boolean(blind.revealed);
  vlBlindStage.classList.remove("hidden");
  if (vlBlindBadge1) vlBlindBadge1.textContent = blind.revealed ? blind.clip_1_display : "Hidden until vote";
  if (vlBlindBadge2) vlBlindBadge2.textContent = blind.revealed ? blind.clip_2_display : "Hidden until vote";
  if (vlBlindReveal) {
    if (blind.revealed) {
      vlBlindReveal.classList.remove("hidden");
      vlBlindReveal.textContent = `Revealed: Clip 1 = ${blind.clip_1_display} · Clip 2 = ${blind.clip_2_display}`;
    } else {
      vlBlindReveal.classList.add("hidden");
      vlBlindReveal.textContent = "";
    }
  }
  updateBlindSubmitState();
}

vlBlindStartBtn?.addEventListener("click", async () => {
  try {
    const resp = await fetch("/api/voice-lab/blind/start", { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Could not start blind challenge.");
    resetBlindSelections();
    const nonce = Date.now();
    if (vlBlindAudio1) vlBlindAudio1.src = `/api/voice-lab/blind/audio?side=1&t=${nonce}`;
    if (vlBlindAudio2) vlBlindAudio2.src = `/api/voice-lab/blind/audio?side=2&t=${nonce}`;
    renderBlindChallengeState(data);
  } catch (err) {
    if (vlBlindStatus) vlBlindStatus.textContent = err instanceof Error ? err.message : "Blind challenge unavailable.";
  }
});

vlBlindSubmitBtn?.addEventListener("click", async () => {
  if (blindRoundRevealed || blindVoteInFlight) return;
  if (!allBlindInputsSelected()) {
    if (vlBlindStatus) vlBlindStatus.textContent = "Please select explicit ratings (1–5) and preference for both clips before submitting.";
    updateBlindSubmitState();
    return;
  }
  const numVal = (id) => Number(document.getElementById(id)?.value);
  const body = {
    clip_1: {
      naturalness: numVal("vl-blind-1-nat"),
      clarity: numVal("vl-blind-1-cla"),
      pronunciation: numVal("vl-blind-1-pro"),
      hinglish_fluency: numVal("vl-blind-1-hin"),
    },
    clip_2: {
      naturalness: numVal("vl-blind-2-nat"),
      clarity: numVal("vl-blind-2-cla"),
      pronunciation: numVal("vl-blind-2-pro"),
      hinglish_fluency: numVal("vl-blind-2-hin"),
    },
    preferred: document.getElementById("vl-blind-pref")?.value,
    notes: "",
  };
  blindVoteInFlight = true;
  updateBlindSubmitState();
  try {
    const resp = await fetch("/api/voice-lab/blind/vote", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Could not submit blind vote.");
    renderBlindChallengeState(data);
  } catch (err) {
    if (vlBlindStatus) vlBlindStatus.textContent = err instanceof Error ? err.message : "Vote failed.";
  } finally {
    blindVoteInFlight = false;
    updateBlindSubmitState();
  }
});

secondOpinionBtn?.addEventListener("click", async () => {
  if (!secondOpinionBox || secondOpinionInFlight) return;
  const issueIndex = getCurrentIssueIndex();
  if (secondOpinionsByIssue.has(issueIndex)) {
    renderSecondOpinionForIndex(issueIndex);
    return;
  }
  secondOpinionInFlight = true;
  secondOpinionBtn.disabled = true;
  try {
    const resp = await fetch("/api/second-opinion", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ issue_index: issueIndex }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Second opinion failed.");
    secondOpinionsByIssue.set(issueIndex, data.second_opinion);
    renderSecondOpinionForIndex(issueIndex);
  } catch (err) {
    secondOpinionBox.classList.remove("hidden");
    secondOpinionBox.textContent = err instanceof Error ? err.message : "Token Factory unavailable.";
  } finally {
    secondOpinionInFlight = false;
    secondOpinionBtn.disabled = false;
  }
});

// ---------- Phase 10: Local-Only Content Studio Dubbing ----------
const dubStatusBanner = document.getElementById("dub-status-banner");
const dubForm = document.getElementById("dub-form");
const dubAudioInput = document.getElementById("dub-audio-input");
const dubDurationMeta = document.getElementById("dub-duration-meta");
const dubSourceLang = document.getElementById("dub-source-lang");
const dubTargetLang = document.getElementById("dub-target-lang");
const dubVoiceId = document.getElementById("dub-voice-id");
const dubPacePreset = document.getElementById("dub-pace-preset");
const dubEstimateBox = document.getElementById("dub-estimate-box");
const dubPermissionCheck = document.getElementById("dub-permission-check");
const dubConsentCheck = document.getElementById("dub-consent-check");
const dubRunBtn = document.getElementById("dub-run-btn");
const dubRecoverBtn = document.getElementById("dub-recover-btn");
const dubErrorBanner = document.getElementById("dub-error-banner");
const dubResultPanel = document.getElementById("dub-result-panel");
const dubAudioPlayer = document.getElementById("dub-audio-player");
const dubOrigSrtPreview = document.getElementById("dub-orig-srt-preview");
const dubNewSrtPreview = document.getElementById("dub-new-srt-preview");

let dubbingServerEnabled = false;
let dubInFlight = false;
let dubPollTimer = null;
let dubSelection = 0;
let dubEstimateReady = false;
let dubStatusKnown = false;
let dubJob = null;
let dubStatusVersion = 0;
const dubView = document.getElementById("view-dubbing");
const dubPart = suffix => document.getElementById("dub-" + suffix);
const dubPrice = value => Number.isFinite(value) ? "₹" + value.toFixed(2) : "—";
const dubBusy = () => ["starting", "in_progress"].includes(dubJob?.status);
const dubReserved = () => Boolean(dubJob?.started || dubJob?.completed);

function updateDubRunButtonState() {
  const pairOk = dubSourceLang.value && dubTargetLang.value && dubSourceLang.value !== dubTargetLang.value;
  const locked = dubInFlight || dubReserved();
  const hasFile = Boolean(dubAudioInput.files?.length);
  dubRunBtn.disabled = locked || !dubbingServerEnabled || !dubStatusKnown || !hasFile ||
    !dubEstimateReady || !pairOk || !dubVoiceId.value || !dubPermissionCheck.checked || !dubConsentCheck.checked;
  for (const field of [dubAudioInput, dubSourceLang, dubTargetLang, dubPacePreset, dubVoiceId]) {
    field.disabled = locked;
  }
  dubPermissionCheck.disabled = locked || !dubbingServerEnabled;
  dubConsentCheck.disabled = locked || !dubbingServerEnabled || !dubEstimateReady;
  dubPart("route-note").textContent = dubSourceLang.value && !pairOk && !locked
    ? "Choose a different language for the dub." : "";
  dubPart("gate").textContent = !dubbingServerEnabled
    ? "Preview settings locally. Dubbing is off, so no audio is sent."
    : !dubStatusKnown ? "Waiting for the local job status."
    : dubInFlight ? "Submitting once. Waiting for confirmation…"
    : "Actual credit use depends on your Sarvam plan.";
}

function dubError(message = "") {
  dubErrorBanner.classList.toggle("hidden", !message);
  dubErrorBanner.textContent = message;
}

async function refreshDubEstimate(durationSec, selection) {
  try {
    const resp = await fetch("/api/dubbing/estimate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ duration_seconds: durationSec, num_target_languages: 1 }),
    });
    const data = await resp.json();
    if (selection !== dubSelection) return;
    if (!resp.ok || !Number.isFinite(data.estimated_credits_inr) || !data.billed_seconds) throw new Error();
    dubPart("price").textContent = dubPrice(data.estimated_credits_inr);
    dubPart("price-note").textContent = `${data.billed_seconds} s billed at ₹${data.rate_per_minute_inr}/min`;
    dubEstimateReady = true;
  } catch {
    if (selection !== dubSelection) return;
    dubPart("price-note").textContent = "Estimate unavailable. Select your clip again.";
  }
  updateDubRunButtonState();
}

function stopDubPolling() {
  clearTimeout(dubPollTimer);
  dubPollTimer = null;
}

function scheduleDubStatusPoll() {
  stopDubPolling();
  if (!dubView.hidden && dubBusy()) dubPollTimer = setTimeout(() => checkDubStatus(), 1500);
}

async function checkDubStatus(recover = false) {
  const version = ++dubStatusVersion;
  stopDubPolling();
  dubRecoverBtn.disabled = true;
  try {
    // The status endpoint only reads the local coordinator. Recovery is always user-initiated.
    const resp = recover ? await fetch("/api/dubbing/recover", { method: "POST" })
      : await fetch("/api/dubbing/status", { cache: "no-store" });
    const data = await resp.json();
    if (version !== dubStatusVersion) return;
    if (!resp.ok || !data.dubbing) throw new Error();
    renderDubbingState(data.dubbing);
  } catch {
    if (version !== dubStatusVersion) return;
    dubStatusKnown = false;
    dubView.dataset.state = "error";
    dubStatusBanner.textContent = "Status unavailable";
    dubError("Cannot confirm job status. Check the existing job before continuing.");
    dubRecoverBtn.classList.remove("hidden");
    updateDubRunButtonState();
  } finally {
    if (version === dubStatusVersion) dubRecoverBtn.disabled = false;
  }
}

function syncDubbingLabels(changed) {
  for (const field of [dubSourceLang, dubTargetLang]) {
    dubbingDeck.language(field, changed === field);
  }
  dubPart("voice-note").textContent = dubVoiceId.selectedOptions[0]?.title.split(" — ")[1] || "";
  const degrees = { slow: -100, moderate: -50, normal: 0, fast: 100 };
  dubView.style.setProperty("--db-pace", (degrees[dubPacePreset.value] ?? 0) + "deg");
}

function renderDubbingState(dubbing, enabledFlag, origSrtText) {
  // The session's corrected SRT and the coordinator's independent dub SRT never share a field.
  if (origSrtText !== undefined) {
    dubOrigSrtPreview.value = typeof origSrtText === "string" ? origSrtText : origSrtText?.srt_text || "";
  }
  if (typeof enabledFlag === "boolean" && !enabledFlag) dubbingServerEnabled = false;
  if (!dubbing) return;
  dubJob = dubbing;
  dubStatusKnown = true;
  const complete = Boolean(dubbing.completed);
  const busy = dubBusy();
  const failed = dubReserved() && !complete && !busy;
  const previous = dubView.dataset.state;
  const state = complete ? "complete" : busy ? "processing" : failed ? "error" : dubbingServerEnabled ? "ready" : "off";
  dubView.dataset.state = state;
  dubStatusBanner.textContent = {
    complete: "Ready for review", processing: dubbing.status === "starting" ? "Starting dub" : "Dubbing in progress",
    error: "Job stopped", ready: "Local studio · Ready", off: "Local studio · Dubbing off",
  }[state];
  dubPart("settings").hidden = dubReserved();
  dubPart("job").hidden = !busy && !failed;
  dubResultPanel.classList.toggle("hidden", !complete);
  dubPart("subs").hidden = !complete;
  dubRecoverBtn.classList.toggle("hidden", !(failed && dubbing.recoverable && dubbingServerEnabled));
  dubRecoverBtn.disabled = false;
  dubError();
  if (dubReserved()) {
    for (const [field, value] of [
      [dubSourceLang, dubbing.source_language_code], [dubTargetLang, dubbing.target_language_code],
      [dubVoiceId, dubbing.voice_id], [dubPacePreset, dubbing.pace_preset],
    ]) {
      if (value) field.value = value;
    }
    syncDubbingLabels();
  }
  if (busy || failed) {
    dubPart("job-state").textContent = busy ? (dubbing.status === "starting" ? "Starting your dub" : "Making your dub")
      : dubbing.status === "timed_out" ? "The wait timed out" : "Dub unavailable";
    dubPart("job-note").textContent = busy ? "Waiting for audio and subtitles. This studio accepts one job across sessions."
      : dubbing.recoverable ? "Check the existing job for updates. No new job will be submitted."
      : "The current job cannot be restarted. No new job was submitted.";
  }
  if (complete) {
    dubPart("result-pair").textContent = [dubbing.source_language_code, dubbing.target_language_code]
      .map(code => (code || "—").split("-")[0].toUpperCase()).join(" → ");
    dubPart("voice-detail").textContent = [dubVoiceId.selectedOptions[0]?.text, dubPacePreset.selectedOptions[0]?.text].filter(Boolean).join(" · ");
    dubPart("source-length").textContent = Number.isFinite(dubbing.source_duration_seconds)
      ? dubbing.source_duration_seconds.toFixed(2) + " s" : "—";
    dubPart("total").textContent = dubPrice(dubbing.estimated_credits_inr);
    dubNewSrtPreview.value = dubbing.dub_srt_text || "";
    dubbingDeck.loadOutput();
  }
  if (previous !== state && !dubView.hidden && dubReserved() && dubInFlight) {
    dubPart(complete ? "result-title" : "job-state").focus({ preventScroll: true });
  }
  updateDubRunButtonState();
  scheduleDubStatusPoll();
}

async function loadDubbingCatalog() {
  try {
    const resp = await fetch("/api/dubbing/catalog");
    if (!resp.ok) throw new Error();
    const cat = await resp.json();
    for (const [field, items, selected] of [
      [dubSourceLang, cat.source_languages, "hi-IN"], [dubTargetLang, cat.target_languages, "en-IN"],
      [dubVoiceId, cat.preset_voices, "ishita"],
    ]) {
      field.replaceChildren();
      for (const item of items) {
        const value = item.code || item.id;
        const label = item.label.replace(/\s*\([^)]*\)$/, "").split(" — ")[0];
        const option = new Option(label, value, false, value === selected);
        option.title = item.label;
        field.add(option);
      }
    }
    syncDubbingLabels();
    dubbingServerEnabled = cat.enabled === true;
    updateDubRunButtonState();
    if (!dubView.hidden) await checkDubStatus();
  } catch {
    dubbingServerEnabled = false;
    dubStatusBanner.textContent = "Dubbing unavailable";
    dubError("The local voice catalog could not load. Reload this page to check again.");
    updateDubRunButtonState();
  }
}

function chooseDubAudio() {
  const selection = ++dubSelection;
  const file = dubAudioInput.files?.[0];
  dubEstimateReady = false;
  dubPermissionCheck.checked = dubConsentCheck.checked = false;
  dubPart("price").textContent = "—";
  dubPart("price-note").textContent = "₹40/min, rounded up to whole seconds";
  dubPart("file-label").textContent = file?.name || "Choose audio";
  dubDurationMeta.textContent = file ? "Checking duration…" : "One speaker · WAV, MP3, M4A and more";
  if (dubStatusKnown) dubError();
  updateDubRunButtonState();
  if (!file) return;
  const objUrl = URL.createObjectURL(file);
  const probe = new Audio();
  probe.preload = "metadata";
  probe.onloadedmetadata = () => {
    URL.revokeObjectURL(objUrl);
    if (selection !== dubSelection) return;
    const dur = probe.duration;
    if (!Number.isFinite(dur) || dur < 1 || dur > 10) {
      dubDurationMeta.textContent = "Choose an audio clip between 1 and 10 seconds.";
      return;
    }
    dubDurationMeta.textContent = dur.toFixed(2) + " s · One speaker";
    refreshDubEstimate(dur, selection);
  };
  probe.onerror = () => {
    URL.revokeObjectURL(objUrl);
    if (selection === dubSelection) dubDurationMeta.textContent = "Cannot read this clip. Choose another audio file.";
  };
  probe.src = objUrl;
}

dubAudioInput.addEventListener("change", chooseDubAudio);
for (const field of [dubSourceLang, dubTargetLang, dubVoiceId, dubPacePreset]) {
  field.addEventListener("change", () => {
    syncDubbingLabels(field);
    dubConsentCheck.checked = false;
    updateDubRunButtonState();
  });
}
dubPermissionCheck.addEventListener("change", updateDubRunButtonState);
dubConsentCheck.addEventListener("change", updateDubRunButtonState);

dubForm?.addEventListener("submit", async (evt) => {
  evt.preventDefault();
  if (dubInFlight || !dubRunBtn || dubRunBtn.disabled) return;
  if (dubErrorBanner) {
    dubErrorBanner.classList.add("hidden");
    dubErrorBanner.textContent = "";
  }
  const file = dubAudioInput?.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("audio_file", file);
  fd.append("source_language_code", dubSourceLang?.value || "hi-IN");
  fd.append("target_language_code", dubTargetLang?.value || "en-IN");
  fd.append("voice_id", dubVoiceId?.value || "ishita");
  fd.append("pace_preset", dubPacePreset?.value || "normal");
  fd.append("audio_permission_confirmed", String(Boolean(dubPermissionCheck?.checked)));
  fd.append("consent_confirmed", String(Boolean(dubConsentCheck?.checked)));

  dubInFlight = true;
  ++dubStatusVersion;
  dubConsentCheck.checked = false;
  updateDubRunButtonState();
  try {
    const resp = await fetch("/api/dubbing/run", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok || !data.dubbing) throw new Error();
    renderDubbingState(data.dubbing);
  } catch {
    // The remote start may have succeeded before the browser lost its response.
    // Read coordinator state, never repeat the submission or surface raw provider errors.
    await checkDubStatus();
    if (dubStatusKnown && !dubReserved()) {
      dubError("Could not start the dub. Check your file and permissions. Nothing was retried.");
    }
  } finally {
    dubInFlight = false;
    updateDubRunButtonState();
  }
});

dubRecoverBtn.addEventListener("click", () => {
  checkDubStatus(Boolean(dubStatusKnown && dubJob?.recoverable && !dubBusy() && dubbingServerEnabled));
});

dubView.addEventListener("studiochange", () => {
  if (dubView.hidden) {
    stopDubPolling();
    dubbingDeck.pause();
  } else {
    dubOrigSrtPreview.value = currentCorrectedSrt || "";
    if (!dubInFlight) {
      dubStatusKnown = false;
      updateDubRunButtonState();
      checkDubStatus();
    }
  }
});
updateDubRunButtonState();
loadDubbingCatalog();

// ---------- Phase 11: Managed Agents Release Assistant & Voice QA Coach ----------
const maStatusBanner = document.getElementById("ma-status-banner");
const maConsentCheck = document.getElementById("ma-consent-check");
const maRunBtn = document.getElementById("ma-run-btn");
const maErrorBanner = document.getElementById("ma-error-banner");
const maResultBox = document.getElementById("ma-result-box");
const maCriticalList = document.getElementById("ma-critical-list");
const maHarmlessList = document.getElementById("ma-harmless-list");
const maUntestedList = document.getElementById("ma-untested-list");
const maNextStep = document.getElementById("ma-next-step");

const vaStatusBanner = document.getElementById("va-status-banner");
const vaConsentCheck = document.getElementById("va-consent-check");
const vaMicCheck = document.getElementById("va-mic-check");
const vaStartBtn = document.getElementById("va-start-btn");
const vaStopBtn = document.getElementById("va-stop-btn");
const vaErrorBanner = document.getElementById("va-error-banner");
const vaSessionBox = document.getElementById("va-session-box");

let maEnabled = false;
let maConfigured = false;
let vaEnabled = false;
let vaConfigured = false;
let vaActive = false;
let vaStarting = false;
let vaSessionToken = null;
let vaSocket = null;
let vaMicStream = null;
let vaContext = null;
let vaInput = null;
let vaTimer = null;
let vaPlaybackEnd = 0;
let vaConnected = false;
let vaRunId = 0;
let maBusy = false;
let maUsed = false;

function updatePhase11Buttons() {
  if (maRunBtn) maRunBtn.disabled = !maEnabled || !maConfigured || maBusy || maUsed || !currentAnalysis || !Boolean(maConsentCheck?.checked);
  const vaPanel = document.getElementById("va-panel");
  if (vaPanel) vaPanel.dataset.voiceState = vaConnected ? "active" : vaStarting ? "pending" : "off";
  if (vaStartBtn) vaStartBtn.disabled = !vaEnabled || !vaConfigured || vaActive || vaStarting || !Boolean(vaConsentCheck?.checked) || !Boolean(vaMicCheck?.checked);
  if (vaStopBtn) vaStopBtn.disabled = !(vaActive || vaStarting || vaSessionToken);
}

function renderPhase11AssistantsState(managedEnabled, voiceEnabled) {
  if (typeof managedEnabled === "boolean") maEnabled = managedEnabled;
  if (typeof voiceEnabled === "boolean") vaEnabled = voiceEnabled;
  updatePhase11Buttons();
  loadManagedAgentStatus();
}

async function loadManagedAgentStatus() {
  try {
    const response = await fetch("/api/managed-agent/status",{cache:"no-store"});
    if (!response.ok) throw new Error();
    const st = await response.json();
    maEnabled = st.enabled === true;
    maConfigured = st.configured === true;
    maUsed = st.turn_reserved === true;
    if(maStatusBanner) maStatusBanner.textContent = !maEnabled ? "Creator Release Assistant is disabled by default."
      : !maConfigured ? "Configure a dedicated, pinned Managed Agent locally first."
      : maUsed ? "The one-turn local reservation has been used."
      : "Ready to request a metadata-only checklist. Provider configuration is verified before a turn.";
  } catch { maConfigured = false; if(maStatusBanner) maStatusBanner.textContent="Release Assistant status unavailable."; }
  updatePhase11Buttons();
}

async function loadVoiceAgentStatus() {
  try {
    const resp = await fetch("/api/voice-agent/status");
    if (!resp.ok) return;
    const st = await resp.json();
    vaEnabled = Boolean(st.enabled);
    vaConfigured = Boolean(st.configured);
    vaActive = Boolean(st.active) || vaConnected;
    if (Number(st.sessions_used) >= Number(st.max_sessions)) vaConfigured = false;
    if (vaStatusBanner) {
      vaStatusBanner.textContent = st.unavailable_reason
        ? st.unavailable_reason
        : `Voice QA Coach ready (${st.sessions_used}/${st.max_sessions} sessions used · max ${st.max_duration_seconds}s).`;
    }
    updatePhase11Buttons();
  } catch {
    // Keep default unavailable state
  }
}

maConsentCheck?.addEventListener("change", updatePhase11Buttons);
vaConsentCheck?.addEventListener("change", updatePhase11Buttons);
vaMicCheck?.addEventListener("change", updatePhase11Buttons);

maRunBtn?.addEventListener("click", async () => {
  if (!maRunBtn || maRunBtn.disabled) return;
  if (maErrorBanner) { maErrorBanner.classList.add("hidden"); maErrorBanner.textContent = ""; }
  maBusy = true;
  updatePhase11Buttons();
  try {
    const resp = await fetch("/api/managed-agent/checklist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ consent_confirmed: Boolean(maConsentCheck?.checked) }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Release checklist request failed.");
    maUsed = true;
    const cl = data.checklist;
    const fill = (ul, arr) => {
      if (!ul) return;
      ul.replaceChildren();
      for (const item of arr || []) {
        const li = document.createElement("li");
        li.textContent = `${item.label} — ${item.evidence} (${item.action})`;
        ul.appendChild(li);
      }
      if (!arr || arr.length === 0) {
        const li = document.createElement("li");
        li.textContent = "None";
        ul.appendChild(li);
      }
    };
    fill(maCriticalList, cl.critical_issues);
    fill(maHarmlessList, cl.harmless_variants);
    fill(maUntestedList, cl.untested_checks);
    if (maNextStep) maNextStep.textContent = `${cl.recommended_next_step} · ${cl.confidence_note}`;
    if (maResultBox) maResultBox.classList.remove("hidden");
  } catch (err) {
    if (maErrorBanner) {
      maErrorBanner.classList.remove("hidden");
      maErrorBanner.textContent = err instanceof Error ? err.message : "Release checklist unavailable.";
    }
  } finally {
    maBusy = false;
    await loadManagedAgentStatus();
    updatePhase11Buttons();
  }
});

function vaMessage(message, error = false) {
  if (vaSessionBox) {
    vaSessionBox.classList.remove("hidden");
    vaSessionBox.textContent = message;
  }
  if (vaErrorBanner) {
    vaErrorBanner.classList.toggle("hidden", !error);
    vaErrorBanner.textContent = error ? message : "";
  }
}

async function closeVoiceAgent(message = "Voice QA Coach stopped.", error = false, notify = true) {
  ++vaRunId;
  clearTimeout(vaTimer);
  vaTimer = null;
  const token = vaSessionToken;
  vaSessionToken = null;
  vaConnected = false;
  vaStarting = false;
  vaActive = false;
  if (vaInput) { try { vaInput.disconnect(); } catch {} vaInput.port.onmessage = null; vaInput = null; }
  if (vaMicStream) { for (const t of vaMicStream.getTracks()) t.stop(); vaMicStream = null; }
  if (vaSocket) { vaSocket.onclose = null; vaSocket.onerror = null; vaSocket.onmessage = null; try { vaSocket.close(); } catch {} vaSocket = null; }
  if (vaContext) { const ctx = vaContext; vaContext = null; try { await ctx.close(); } catch {} }
  vaPlaybackEnd = 0;
  if (notify && token) {
    try {
      await fetch("/api/voice-agent/stop", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({session_token:token}), keepalive:true});
    } catch {}
  }
  vaMessage(message,error);
  updatePhase11Buttons();
  loadVoiceAgentStatus();
}

function playVoiceAgentFrame(buffer) {
  const ctx = vaContext;
  if (!ctx || !vaConnected || !(buffer instanceof ArrayBuffer) || buffer.byteLength === 0 || buffer.byteLength % 2 || buffer.byteLength > 128000) return;
  const data = new DataView(buffer);
  const a = ctx.createBuffer(1, data.byteLength / 2, 16000);
  const samples = a.getChannelData(0);
  for (let i = 0; i < samples.length; i++) samples[i] = data.getInt16(i * 2, true) / 32768;
  // Bound buffered audio rather than letting an oversized stream build unbounded delay.
  if (vaPlaybackEnd > ctx.currentTime + 3) return;
  const node = ctx.createBufferSource();
  node.buffer = a;
  node.connect(ctx.destination);
  const at = Math.max(ctx.currentTime + .02, vaPlaybackEnd);
  node.start(at);
  vaPlaybackEnd = at + a.duration;
}

vaStartBtn?.addEventListener("click", async () => {
  if (!vaStartBtn || vaStartBtn.disabled || !vaConsentCheck.checked || !vaMicCheck.checked) return;
  const run = ++vaRunId;
  vaStarting = true;
  updatePhase11Buttons();
  vaMessage("Requesting microphone access for this session only…");
  try {
    if (!["127.0.0.1", "localhost", "[::1]"].includes(location.hostname) || !navigator.mediaDevices?.getUserMedia) {
      throw new Error("Voice QA Coach requires the local studio and browser microphone support.");
    }
    const ctx = new AudioContext({sampleRate:16000});
    vaContext = ctx;
    await ctx.resume();
    if (ctx.sampleRate !== 16000 || !ctx.audioWorklet) throw new Error("A 16 kHz audio worklet is required.");
    await ctx.audioWorklet.addModule("/static/voice-agent-audio-worklet.js");
    if (run !== vaRunId) return;
    const stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true},video:false});
    if (run !== vaRunId) { stream.getTracks().forEach(t => t.stop()); return; }
    vaMicStream = stream;
    const source = ctx.createMediaStreamSource(stream);
    const processor = new AudioWorkletNode(ctx,"voice-qa-input");
    vaInput = processor;
    // Worklet output is silence; never play the local microphone into the speakers.
    const mute = ctx.createGain();
    mute.gain.value = 0;
    source.connect(processor).connect(mute).connect(ctx.destination);
    processor.port.onmessage = e => {
      if (run === vaRunId && vaConnected && vaSocket?.readyState === WebSocket.OPEN && vaSocket.bufferedAmount < 128000) vaSocket.send(e.data);
    };
    const resp = await fetch("/api/voice-agent/start", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({consent_confirmed:vaConsentCheck.checked === true,mic_acknowledged:vaMicCheck.checked === true}),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Voice QA Coach unavailable.");
    const session = data.session;
    if (!session?.session_token || session.websocket_url !== "/api/voice-agent/ws" || session.sample_rate !== 16000) throw new Error("Voice session reservation is invalid.");
    if (run !== vaRunId) {
      await fetch("/api/voice-agent/stop",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({session_token:session.session_token})});
      return;
    }
    vaSessionToken = session.session_token;
    const ws = new WebSocket("ws://" + location.host + session.websocket_url);
    ws.binaryType = "arraybuffer";
    vaSocket = ws;
    vaMessage("Waiting for Voice Agents to connect; no microphone audio sent yet.");
    vaTimer = setTimeout(() => { if(run === vaRunId) closeVoiceAgent("Connection timed out. No new session will be started.",true); }, 20000);
    ws.onopen = () => { if (run === vaRunId) ws.send(JSON.stringify({type:"auth",token:vaSessionToken})); };
    ws.onmessage = event => {
      if (run !== vaRunId) return;
      if (typeof event.data !== "string") { playVoiceAgentFrame(event.data); return; }
      let msg;
      try { msg = JSON.parse(event.data); } catch { return; }
      if (msg.type === "connected") {
        clearTimeout(vaTimer);
        vaConnected = true; vaStarting = false; vaActive = true;
        vaMessage("Voice QA Coach connected. Speak only non-sensitive guidance questions.");
        updatePhase11Buttons();
        vaTimer = setTimeout(()=>{if(run === vaRunId)closeVoiceAgent("Session time limit reached.");},Math.min(120,Number(session.max_duration_seconds) || 120)*1000);
      } else if (msg.type === "ended" || msg.type === "error") {
        closeVoiceAgent(msg.type === "error" ? "Coach session unavailable." : "Coach session ended.",msg.type === "error",false);
      }
    };
    ws.onerror = () => { if(run === vaRunId) closeVoiceAgent("Voice connection failed. No automatic retries.",true); };
    ws.onclose = () => { if(run === vaRunId) closeVoiceAgent("Voice session closed.",false,false); };
  } catch (error) {
    if(run === vaRunId) await closeVoiceAgent(error instanceof Error ? error.message : "Voice QA Coach unavailable.",true);
  }
});
vaStopBtn?.addEventListener("click", () => closeVoiceAgent());
document.addEventListener("visibilitychange",()=>{if(document.hidden && (vaStarting || vaActive || vaSessionToken)) closeVoiceAgent("Stopped because the studio is no longer visible.");});
window.addEventListener("pagehide",()=>{if(vaStarting || vaActive || vaSessionToken) closeVoiceAgent();});
const vaView = document.getElementById("view-assistants");
if (vaView) new MutationObserver(()=>{if(vaView.hidden && (vaStarting || vaActive || vaSessionToken)) closeVoiceAgent("Stopped when leaving Voice QA Coach.");}).observe(vaView,{attributes:true,attributeFilter:["hidden"]});

loadVoiceAgentStatus();
loadManagedAgentStatus();
