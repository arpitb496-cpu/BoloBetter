/* Browser editor and recorded examples. Only the separate invited check uses the server. */

const STORAGE_KEY = "bolobetter_public_demo_v1";
const HINDI_DEMO_URL = "/fixtures/meghalaya_recorded_demo.json";
const TAMIL_DEMO_URL = "/fixtures/meghalaya_tamil_sentence_demo.json";
const AUDIO_URL = "/audio/meghalaya_sample.wav";
const CUSTOM_TEST_URL = "/api/public_custom_test";
const CUSTOM_MAX_AUDIO_BYTES = 3 * 1024 * 1024;
const CUSTOM_MAX_AUDIO_SECONDS = 30.0;
const CUSTOM_MAX_SCRIPT_CHARS = 2000;

const SENTENCE_END_CHARS = new Set([".", "।", "॥", "?", "!"]);
const TRAILING_PUNCT_CHARS = new Set([",", ".", "।", "॥", "?", "!", ";", ":"]);
const VALID_VIEWS = new Set(["home", "script-review", "voice-lab", "captions", "report", "public-custom", "collection", "create", "evidence"]);

const CATEGORY_LABELS = {
  orthographic_variant: "Orthographic variant",
  possible_transcription_mistake: "Possible transcription mistake",
  possible_genuinely_changed_word: "Possible changed word",
};

const navTabs = document.querySelectorAll(".nav-tab[data-view]");
const appViews = document.querySelectorAll("main > .app-view[data-view]");
const navBrandLink = document.querySelectorAll(".brand-link[data-view-target], .footer-brand[data-view-target]");
const srNextCaptionsBtn = document.getElementById("sr-next-captions-btn");

const scriptInput = document.getElementById("script-input");
const scriptWordCount = document.getElementById("script-word-count");
const audioMeta = document.getElementById("audio-meta");
const audioPlayer = document.getElementById("audio-player");
const nowPlayingWord = document.getElementById("now-playing-word");
const resetDemoBtn = document.getElementById("reset-demo-btn");
const errorBanner = document.getElementById("error-banner");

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
const reviewStatusEl = document.getElementById("review-status");

const tabObservedSrtBtn = document.getElementById("tab-observed-srt");
const tabCorrectedSrtBtn = document.getElementById("tab-corrected-srt");
const appliedCountBadgeEl = document.getElementById("applied-count-badge");
const srtStatusEl = document.getElementById("srt-status");
const srtOutputEl = document.getElementById("srt-output");
const copySrtBtn = document.getElementById("copy-srt-btn");
const downloadSrtBtn = document.getElementById("download-srt-btn");

const vlAudioA = document.getElementById("vl-audio-a");
const vlPublicSaveBtn = document.getElementById("vl-public-save-btn");
const vlPublicNotes = document.getElementById("vl-public-notes");
const vlPublicSavedMeta = document.getElementById("vl-public-saved-meta");

const csCopySrtBtn = document.getElementById("cs-copy-srt-btn");
const csDownloadSrtBtn = document.getElementById("cs-download-srt-btn");
const csApprovalBanner = document.getElementById("cs-approval-banner");
const csMetricModel = document.getElementById("cs-metric-model");
const csMetricLangPair = document.getElementById("cs-metric-lang-pair");
const csMetricChars = document.getElementById("cs-metric-chars");
const csMetricCalls = document.getElementById("cs-metric-calls");
const csMetricLatency = document.getElementById("cs-metric-latency");
const recordedTamilPanels = document.querySelectorAll("[data-recorded-tamil]");
const csReviewStatusPill = document.getElementById("cs-review-status-pill");
const csEditStatus = document.getElementById("cs-edit-status");
const csSaveEditsBtn = document.getElementById("cs-save-edits-btn");
const csCuesList = document.getElementById("cs-cues-list");
const csOrigSrt = document.getElementById("cs-orig-srt");
const csTransSrt = document.getElementById("cs-trans-srt");

const repDecisionStatus = document.getElementById("rep-decision-status");
const repTamilEditsStatus = document.getElementById("rep-tamil-edits-status");
const reportExportBtn = document.getElementById("report-export-btn");

const ownClipBtn = document.getElementById("own-clip");
const srSourceModeBanner = document.getElementById("sr-source-mode-banner");
const srSourceLabel = document.getElementById("sr-source-label");
const srRestoreDemoBtn = document.getElementById("sr-restore-demo-btn");
const srClearCustomBtn = document.getElementById("sr-clear-custom-btn");

const pcCreatorPanel = document.getElementById("pc-creator-panel");
const pcPublicFallback = document.getElementById("pc-public-fallback");
const pcFallbackBadge = document.getElementById("pc-fallback-badge");
const pcCassetteSlot = document.getElementById("pc-cassette-slot");
const pcFallbackTapeSlot = document.getElementById("pc-fallback-tape-slot");
const pcCassetteModel = document.getElementById("pc-cassette-model");
const bbTrackName = document.getElementById("bb-track-name");
const pcTryRecordedBtn = document.getElementById("pc-try-recorded-btn");
const pcAvailabilityBanner = document.getElementById("pc-availability-banner");
const pcErrorBanner = document.getElementById("pc-error-banner");
const pcForm = document.getElementById("pc-form");
const pcScriptInput = document.getElementById("pc-script-input");
const pcScriptCount = document.getElementById("pc-script-count");
const pcUseSampleBtn = document.getElementById("pc-use-sample-btn");
const pcDrop = document.getElementById("pc-drop");
const pcAudioInput = document.getElementById("pc-audio-input");
const pcAudioMeta = document.getElementById("pc-audio-meta");
const pcAudioPreview = document.getElementById("pc-audio-preview");
const pcLangSummary = document.getElementById("pc-lang-summary");
const pcModeSelect = document.getElementById("pc-mode-select");
const pcLanguageSelect = document.getElementById("pc-language-select");
const pcAccessWrap = document.getElementById("pc-access-wrap");
const pcAccessCode = document.getElementById("pc-access-code");
const pcConsent = document.getElementById("pc-consent");
const pcConsentText = document.getElementById("pc-consent-text");
const pcPrivacyBtn = document.getElementById("pc-privacy-btn");
const pcAnalyzeBtn = document.getElementById("pc-analyze-btn");
const pcClearBtn = document.getElementById("pc-clear-btn");
const pcCreatorPolicyNote = document.getElementById("pc-creator-policy-note");
const pcStatusMeta = document.getElementById("pc-status-meta");
const pcRetentionText = document.getElementById("pc-retention-text");
const pcSampleWords = document.getElementById("pc-sample-words");
const pcSamplePlayBtn = document.getElementById("pc-sample-play-btn");
const pcOpenReviewBtn = document.getElementById("pc-open-review-btn");
const pcSampleHint = document.getElementById("pc-sample-hint");
const pcLocalSetupBtn = document.getElementById("pc-local-setup-btn");
const pcSampleAudio = document.getElementById("pc-sample-audio");
const pcInfoDialog = document.getElementById("pc-info-dialog");
const pcInfoTitle = document.getElementById("pc-info-title");
const pcInfoExtra = document.getElementById("pc-info-extra");
const pcInfoCloseTop = document.getElementById("pc-info-close-top");
const pcInfoCloseBtn = document.getElementById("pc-info-close-btn");

let demoBundle = null;
let tamilBundle = null;
let observedChipEntries = [];
let browserState = {
  decisions: {},
  tamilEdits: {},
  trackARating: { naturalness: null, clarity: null, pronunciation: null, notes: "", savedAt: null },
};
let draftTrackAScores = { naturalness: null, clarity: null, pronunciation: null };
let csDraftEdits = new Map();
let activeSrtTab = "observed";
let currentCorrectedSrt = "";
let activeSeekToken = 0;
let activeSegmentMonitor = null;
let activeSegmentBounds = null;
let isProgrammaticSeek = false;
let currentActiveView = "home";
let activeReviewIsCustom = false;
let customState = null; // { bundle, decisions, file, objectUrl } kept in RAM only (never persisted)
let pcPolicy = null;
let pcPolicyLoading = false;
let pcPreviewUrl = null;
let pcDroppedFile = null;
let pcInFlight = false;
let pcSampleRaf = 0;
let pcSamplePlayToken = 0;
const PC_EXCERPT_FROM = 4.713;
const PC_EXCERPT_TO = 6.603;

// The waveform already downloads the public sample. Share that immutable
// recording with the players for the life of the page, including when HTTP
// caching is unavailable. Preserve native streaming if the download fails.
let sampleDownload;
let sampleUrl;
function loadPublicRecording() {
  if (!sampleDownload) {
    sampleDownload = fetch(AUDIO_URL).then(async (response) => {
      if (!response.ok) throw new Error("Recording unavailable.");
      const blob = await response.blob();
      if (!blob.size) throw new Error("Recording empty.");
      sampleUrl = URL.createObjectURL(blob);
      return blob;
    }).catch(() => {
      sampleDownload = null;
      return null;
    });
  }
  return sampleDownload;
}

function setPublicAudioSource(audioEl, src) {
  if (!audioEl || !src || audioEl.getAttribute("src") === src) return;
  audioEl.preload = "metadata";
  audioEl.src = src;
}

function bindPublicAudio(audioEl) {
  if (!audioEl) return;
  if (sampleUrl) {
    if (!audioEl.getAttribute("src") || (audioEl.readyState < 1 && audioEl.paused && !audioEl.currentTime)) {
      setPublicAudioSource(audioEl, sampleUrl);
    }
    return;
  }
  if (!audioEl.getAttribute("src")) {
    audioEl.preload = "metadata";
  }
  loadPublicRecording().then((blob) => {
    if (audioEl === audioPlayer && activeReviewIsCustom) return;
    const nextSrc = blob && sampleUrl ? sampleUrl : AUDIO_URL;
    if (!audioEl.getAttribute("src") || (blob && sampleUrl && audioEl.readyState < 1 && audioEl.paused && !audioEl.currentTime)) {
      setPublicAudioSource(audioEl, nextSrc);
    }
  });
}

// ---------- View Router (Single Visible View at Any Time) ----------

function ensurePublicAudioLoaded(targetView) {
  if (targetView === "script-review") {
    if (activeReviewIsCustom && customState?.objectUrl) {
      setPublicAudioSource(audioPlayer, customState.objectUrl);
    } else {
      bindPublicAudio(audioPlayer);
    }
  }
  if (targetView === "voice-lab") {
    bindPublicAudio(vlAudioA);
  }
  if (targetView === "public-custom") {
    bindPublicAudio(pcSampleAudio);
  }
}

// The record shelf only opens existing views. Never mix a temporary upload
// with the saved transcript, translation, or participant evidence.
const trackBar = document.getElementById("track-bar");
const trackNext = document.getElementById("track-next");
const nextTracks = new Map([
  ["script-review", ["captions", "Caption Studio →"]],
  ["captions", ["voice-lab", "Rate the narration →"]],
  ["voice-lab", ["report", "Evaluation report →"]],
  ["report", ["evidence", "Studio evidence →"]],
  ["evidence", ["home", "Listening Room →"]],
]);

function openTrack(name, custom = false) {
  const target = name === "listen" ? "home" : name;
  if (!custom && activeReviewIsCustom && ["script-review", "captions"].includes(target)) {
    if (!demoBundle) {
      showError("The recorded example is unavailable. Reload to try again.");
      return;
    }
    applyScriptReviewBundle(demoBundle);
  }
  setActiveView(target, { fromShelf: !custom });
  if (name === "listen") {
    document.getElementById("try-demo-btn").click();
  } else {
    const heading = document.querySelector("#view-" + target + " :is(h1,h2)");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
  }
}

document.querySelectorAll("[data-track]").forEach(button => {
  button.addEventListener("click", () => openTrack(button.dataset.track));
});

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
  ensurePublicAudioLoaded(target);
  if (target === "public-custom") {
    loadPublicCustomPolicy({ force: true });
  }
  if (currentActiveView === "script-review" && target !== "script-review") {
    ++activeSeekToken;
    stopSegmentMonitor();
    if (!audioPlayer.paused) {
      audioPlayer.pause();
    }
  }
  if (currentActiveView === "voice-lab" && target !== "voice-lab") {
    if (vlAudioA && !vlAudioA.paused) {
      vlAudioA.pause();
    }
  }
  if (currentActiveView === "public-custom" && target !== "public-custom") {
    stopPcSamplePlayback({ resetText: false });
    if (pcAudioPreview && !pcAudioPreview.paused) {
      pcAudioPreview.pause();
    }
    if (pcInfoDialog && pcInfoDialog.open) {
      pcInfoDialog.close();
    }
  }
  const next = options.fromShelf && nextTracks.get(target);
  trackBar.hidden = !next;
  if (next) [trackNext.dataset.track, trackNext.textContent] = next;
  const leavingEditor = currentActiveView === "create" && target !== "create";
  currentActiveView = target;
  creator.show(target === "create");
  if (leavingEditor) renderPcAvailability();
  if (target !== "home") document.body.dataset.scene = target;

  navTabs.forEach((tab) => {
    const active = tab.dataset.view === target;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-current", String(active));
  });

  appViews.forEach((section) => {
    section.hidden = section.dataset.view !== target;
  });


  if (updateHash && window.location.hash !== `#${target}`) {
    history.replaceState(null, "", `#${target}`);
  }
  window.scrollTo({ top: 0, behavior: "auto" });
}

navTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    setActiveView(tab.dataset.view || "home");
    if (tab.dataset.view === "evidence") document.getElementById("evidence-title")?.focus({ preventScroll: true });
  });
});

navBrandLink.forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    setActiveView("home");
  });
});

srNextCaptionsBtn?.addEventListener("click", () => {
  setActiveView("captions");
});

window.addEventListener("hashchange", () => {
  const hashView = window.location.hash.replace(/^#/, "");
  if (VALID_VIEWS.has(hashView)) {
    setActiveView(hashView, { updateHash: false });
  }
});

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

function readBrowserState() {
  const defaults = {
    decisions: {},
    tamilEdits: {},
    trackARating: { naturalness: null, clarity: null, pronunciation: null, notes: "", savedAt: null },
  };
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return defaults;
    }
    const parsed = JSON.parse(raw);
    return {
      decisions: parsed && typeof parsed.decisions === "object" && parsed.decisions ? parsed.decisions : {},
      tamilEdits: parsed && typeof parsed.tamilEdits === "object" && parsed.tamilEdits ? parsed.tamilEdits : {},
      trackARating:
        parsed && typeof parsed.trackARating === "object" && parsed.trackARating
          ? { ...defaults.trackARating, ...parsed.trackARating }
          : defaults.trackARating,
    };
  } catch {
    return defaults;
  }
}

function persistBrowserState() {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(browserState));
    return true;
  } catch {
    return false; // Changes remain in memory if browser storage is restricted.
  }
}

// ---------- Exact Parity Client-Side SRT Generator (No Backend Required) ----------

function formatSrtTimestamp(seconds) {
  const totalMs = Math.max(0, Math.round(seconds * 1000));
  const hours = Math.floor(totalMs / 3600000);
  let remainder = totalMs % 3600000;
  const minutes = Math.floor(remainder / 60000);
  remainder = remainder % 60000;
  const secs = Math.floor(remainder / 1000);
  const millis = remainder % 1000;
  return (
    String(hours).padStart(2, "0") +
    ":" +
    String(minutes).padStart(2, "0") +
    ":" +
    String(secs).padStart(2, "0") +
    "," +
    String(millis).padStart(3, "0")
  );
}

function groupStartTime(group) {
  for (const w of group) {
    if (w.start !== null && w.start !== undefined) return w.start;
    if (w.end !== null && w.end !== undefined) return w.end;
  }
  return null;
}

function groupEndTime(group) {
  for (let i = group.length - 1; i >= 0; i -= 1) {
    const w = group[i];
    if (w.end !== null && w.end !== undefined) return w.end;
    if (w.start !== null && w.start !== undefined) return w.start;
  }
  return null;
}

function cueHasTiming(group) {
  return group.some((w) => w.start !== null || w.end !== null);
}

function buildObservedSrt(words) {
  if (!words || words.length === 0) {
    return "";
  }
  const maxWords = 8;
  const maxChars = 42;
  const maxDuration = 4.5;
  const pauseThreshold = 0.7;

  const groups = [];
  let current = [];

  for (const word of words) {
    if (current.length === 0) {
      current.push(word);
      continue;
    }

    const prevEnd = groupEndTime(current);
    const firstStart = groupStartTime(current);
    const projectedChars =
      current.reduce((acc, w) => acc + w.text.length, 0) + current.length + word.text.length;

    const gap = word.start !== null && prevEnd !== null ? word.start - prevEnd : 0.0;
    const duration = word.end !== null && firstStart !== null ? word.end - firstStart : 0.0;
    const prevRaw = current[current.length - 1].text;
    const prevEndedSentence =
      prevRaw.length > 0 &&
      SENTENCE_END_CHARS.has(prevRaw[prevRaw.length - 1]) &&
      current.length >= 2;

    const shouldBreak =
      gap > pauseThreshold ||
      prevEndedSentence ||
      current.length >= maxWords ||
      projectedChars > maxChars ||
      duration > maxDuration;

    if (shouldBreak && cueHasTiming(current)) {
      groups.push(current);
      current = [word];
    } else {
      current.push(word);
    }
  }

  if (current.length > 0) {
    if (!cueHasTiming(current) && groups.length > 0) {
      groups[groups.length - 1].push(...current);
    } else if (cueHasTiming(current)) {
      groups.push(current);
    }
  }

  const blocks = [];
  let lastEnd = 0.0;
  let cueIdx = 1;

  for (const group of groups) {
    const starts = group.map((w) => w.start).filter((v) => v !== null && v !== undefined);
    const ends = group.map((w) => w.end).filter((v) => v !== null && v !== undefined);
    if (starts.length === 0 && ends.length === 0) {
      continue;
    }

    const rawStart = starts.length > 0 ? Math.min(...starts) : Math.min(...ends);
    const rawEnd = ends.length > 0 ? Math.max(...ends) : Math.max(...starts);
    const cueStart = Math.max(lastEnd, rawStart);
    const cueEnd = Math.max(cueStart + 0.05, rawEnd);
    lastEnd = cueEnd;

    blocks.push(
      `${cueIdx}\n${formatSrtTimestamp(cueStart)} --> ${formatSrtTimestamp(cueEnd)}\n${group
        .map((w) => w.text)
        .join(" ")}`
    );
    cueIdx += 1;
  }

  return blocks.length > 0 ? `${blocks.join("\n\n")}\n` : "";
}

function preserveTrailingPunctuation(originalRaw, suggestion) {
  if (!suggestion) {
    return suggestion;
  }
  const lastChar = suggestion[suggestion.length - 1];
  if (TRAILING_PUNCT_CHARS.has(lastChar)) {
    return suggestion;
  }
  let idx = originalRaw.length;
  while (idx > 0 && TRAILING_PUNCT_CHARS.has(originalRaw[idx - 1])) {
    idx -= 1;
  }
  return idx < originalRaw.length ? suggestion + originalRaw.slice(idx) : suggestion;
}

function getActiveReviewContext() {
  if (activeReviewIsCustom && customState?.bundle) {
    return {
      bundle: customState.bundle,
      decisions: customState.decisions,
      isCustom: true,
    };
  }
  return {
    bundle: demoBundle,
    decisions: browserState.decisions,
    isCustom: false,
  };
}

function computeCorrectedSrtClient() {
  const { bundle, decisions } = getActiveReviewContext();
  if (!bundle) {
    return { srtText: "", appliedCount: 0 };
  }
  const analysis = bundle.analysis;
  const reviews = (bundle.review && bundle.review.reviews) || [];
  const issues = analysis.alignment.potential_issues || [];
  const reviewByIdx = new Map(reviews.map((r) => [r.issue_index, r]));
  const overrides = new Map();
  let appliedCount = 0;

  for (const [key, decision] of Object.entries(decisions)) {
    if (decision !== "accepted" && decision !== "script") {
      continue;
    }
    const issueIdx = Number(key);
    const issue = issues[issueIdx];
    const review = reviewByIdx.get(issueIdx);
    if (!issue) {
      continue;
    }
    if (issue.hyp_index === null || issue.start === null || issue.end === null) {
      continue;
    }
    let suggestion = null;
    if (decision === "script") {
      suggestion = issue.status === "extra" ? "" : issue.intended;
    } else if (review && review.suggested_caption_text !== null) {
      suggestion = String(review.suggested_caption_text);
    }
    if (suggestion === null || suggestion === undefined) {
      continue;
    }
    const cleanedSuggestion = String(suggestion).trim();
    if (cleanedSuggestion === "") {
      overrides.set(issue.hyp_index, null);
    } else {
      const origRaw = analysis.observed_words[issue.hyp_index].text;
      overrides.set(issue.hyp_index, preserveTrailingPunctuation(origRaw, cleanedSuggestion));
    }
    appliedCount += 1;
  }

  const correctedWords = [];
  analysis.observed_words.forEach((word, hypIdx) => {
    if (overrides.has(hypIdx)) {
      const replacement = overrides.get(hypIdx);
      if (replacement === null) {
        return;
      }
      correctedWords.push({ ...word, text: replacement });
    } else {
      correctedWords.push(word);
    }
  });

  return {
    srtText: buildObservedSrt(correctedWords),
    appliedCount,
  };
}

// ---------- Static Audio Seeking & Segment Playback ----------

function stopSegmentMonitor() {
  if (activeSegmentMonitor !== null) {
    cancelAnimationFrame(activeSegmentMonitor);
    activeSegmentMonitor = null;
  }
  activeSegmentBounds = null;
}

function waitForAudioMetadata(audioEl, timeoutMs = 12000) {
  if (audioEl.readyState >= 1 && Number.isFinite(audioEl.duration)) {
    return Promise.resolve();
  }
  const sharedPublicEl = (audioEl === audioPlayer && !activeReviewIsCustom) || audioEl === vlAudioA;
  if (sharedPublicEl && sampleUrl && audioEl.getAttribute("src") !== sampleUrl) {
    setPublicAudioSource(audioEl, sampleUrl);
    if (audioEl.readyState >= 1 && Number.isFinite(audioEl.duration)) {
      return Promise.resolve();
    }
  }
  return new Promise((resolve, reject) => {
    let settled = false;
    const cleanup = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      audioEl.removeEventListener("loadedmetadata", onReady);
      audioEl.removeEventListener("canplay", onReady);
      audioEl.removeEventListener("error", onError);
    };
    const timer = setTimeout(() => {
      cleanup();
      reject(new Error("Timed out waiting for static audio metadata."));
    }, timeoutMs);
    const onReady = () => {
      if (audioEl.readyState >= 1) {
        cleanup();
        resolve();
      }
    };
    const onError = () => {
      if (sharedPublicEl && audioEl.getAttribute("src") !== sampleUrl) {
        loadPublicRecording().then((blob) => {
          if (settled) return;
          if (blob && sampleUrl) {
            setPublicAudioSource(audioEl, sampleUrl);
            audioEl.load();
          } else {
            cleanup();
            reject(new Error("Failed to load static audio metadata."));
          }
        });
        return;
      }
      cleanup();
      reject(new Error("Failed to load static audio metadata."));
    };
    audioEl.addEventListener("loadedmetadata", onReady);
    audioEl.addEventListener("canplay", onReady);
    audioEl.addEventListener("error", onError);
    if (sharedPublicEl && !sampleUrl) {
      loadPublicRecording().then((blob) => {
        if (settled || audioEl.readyState >= 1) return;
        if (blob && sampleUrl) {
          setPublicAudioSource(audioEl, sampleUrl);
          audioEl.load();
        } else if (!audioEl.getAttribute("src")) {
          setPublicAudioSource(audioEl, AUDIO_URL);
        }
      });
    } else if (audioEl.networkState === HTMLMediaElement.NETWORK_EMPTY && audioEl.src) {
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
      if (settled) return;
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
  nowPlayingWord.textContent = "Played " + formatSecMs(bounds.start) + "–" + formatSecMs(bounds.end);
}

async function seekAndPlay(startSeconds, options = {}) {
  const { label = "", endSeconds = null } = options;
  if (startSeconds === null || startSeconds === undefined || Number.isNaN(startSeconds)) {
    return;
  }
  const token = ++activeSeekToken;
  stopSegmentMonitor();
  audioPlayer.pause();

  try {
    await waitForAudioMetadata(audioPlayer);
    if (token !== activeSeekToken) return;

    const duration = Number.isFinite(audioPlayer.duration) ? audioPlayer.duration : Number(startSeconds);
    const targetStart = Math.max(0, Math.min(Number(startSeconds), duration));
    const targetEnd =
      endSeconds !== null && endSeconds !== undefined && !Number.isNaN(endSeconds)
        ? Math.max(0, Math.min(Number(endSeconds), duration))
        : null;

    await seekAudioExact(audioPlayer, targetStart);
    if (token !== activeSeekToken) return;

    updateActiveWordHighlight({ preserveStatus: true });

    if (targetEnd !== null && targetEnd > targetStart) {
      const bounds = { start: targetStart, end: targetEnd, label };
      activeSegmentBounds = bounds;
      nowPlayingWord.textContent = `Playing segment ${formatSecMs(targetStart)}–${formatSecMs(targetEnd)} — ${label}`;
      const tick = () => {
        if (token !== activeSeekToken || !activeSegmentBounds) return;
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
      if (token !== activeSeekToken) return;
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
      nowPlayingWord.textContent = err instanceof Error ? `Playback error: ${err.message}` : "Audio playback failed.";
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

// ---------- Render Functions ----------

function renderPublicVoiceLabStars() {
  ["naturalness", "clarity", "pronunciation"].forEach((dim) => {
    const container = document.getElementById(`vl-pub-${dim}`);
    if (!container) return;
    container.innerHTML = "";
    for (let score = 1; score <= 5; score += 1) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vl-star-btn";
      btn.textContent = String(score);
      btn.classList.toggle("active", draftTrackAScores[dim] === score);
      btn.addEventListener("click", () => {
        draftTrackAScores[dim] = draftTrackAScores[dim] === score ? null : score;
        renderPublicVoiceLabStars();
      });
      container.appendChild(btn);
    }
  });
}

function syncPublicVoiceLabRatingsUi() {
  const r = browserState.trackARating || {};
  draftTrackAScores = {
    naturalness: r.naturalness ?? null,
    clarity: r.clarity ?? null,
    pronunciation: r.pronunciation ?? null,
  };
  renderPublicVoiceLabStars();
  if (vlPublicNotes) {
    vlPublicNotes.value = r.notes || "";
  }
  if (vlPublicSavedMeta) {
    vlPublicSavedMeta.textContent = r.savedAt
      ? `Saved locally in browser (${r.savedAt}).`
      : "Listen to Track A above and record your own listening scores locally.";
  }
}

function renderSideBySide(items) {
  intendedTokensEl.innerHTML = "";
  observedTokensEl.innerHTML = "";
  observedChipEntries = [];

  for (const item of items) {
    if (item.intended !== null) {
      const span = document.createElement("span");
      span.className = `token-chip ${item.status}`;
      span.setAttribute("lang", "hi");
      span.textContent = item.intended;
      if (item.status !== "matched" && item.nearest_spoken_anchor !== null) {
        span.classList.add("token-clickable");
        span.title = `Jump near ${formatSecMs(item.nearest_spoken_anchor)}`;
        span.addEventListener("click", () =>
          seekAndPlay(item.nearest_spoken_anchor, { label: item.intended, endSeconds: item.end })
        );
      } else {
        span.classList.add("no-seek");
      }
      intendedTokensEl.appendChild(span);
    }

    if (item.observed !== null) {
      const jumpTarget = item.start !== null ? item.start : item.nearest_spoken_anchor;
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = `token-chip ${item.status}`;
      chip.setAttribute("lang", "hi");

      const wordText = document.createElement("span");
      wordText.textContent = item.observed;
      chip.appendChild(wordText);

      if (item.status !== "matched" && item.start !== null) {
        const timeEl = document.createElement("span");
        timeEl.className = "token-time";
        timeEl.textContent = `${Number(item.start).toFixed(2)}s`;
        chip.appendChild(timeEl);
      }

      if (jumpTarget !== null) {
        chip.classList.add("token-clickable");
        chip.title =
          item.start !== null
            ? `Play word ${item.observed} (${formatSecMs(item.start)} – ${formatSecMs(item.end)})`
            : `Jump near ${formatSecMs(jumpTarget)}`;
        chip.addEventListener("click", () =>
          seekAndPlay(jumpTarget, { label: item.observed, endSeconds: item.end })
        );
      } else {
        chip.classList.add("no-seek");
        chip.disabled = true;
      }

      observedTokensEl.appendChild(chip);
      if (item.start !== null) {
        observedChipEntries.push({
          el: chip,
          start: item.start,
          end: item.end ?? item.start + 0.25,
          text: item.observed,
        });
      }
    }
  }
}

function updateDecision(issueIndex, nextDecision) {
  if (activeReviewIsCustom && customState) {
    customState.decisions = {
      ...customState.decisions,
      [String(issueIndex)]: nextDecision,
    };
    renderIssuesAndSrt();
    return;
  }
  browserState.decisions = {
    ...browserState.decisions,
    [String(issueIndex)]: nextDecision,
  };
  persistBrowserState();
  renderIssuesAndSrt();
  updateApprovalBanner();
}

function renderIssuesAndSrt() {
  const { bundle, decisions, isCustom } = getActiveReviewContext();
  if (!bundle) return;
  const { srtText, appliedCount } = computeCorrectedSrtClient();
  currentCorrectedSrt = srtText;
  renderCaptionReview({
    analysis: bundle.analysis,
    review: bundle.review,
    decisions,
    manualChoices: true,
    srt: currentCorrectedSrt,
    play: seekAndPlay,
    decide: updateDecision,
    recorded: !isCustom,
    readAudio: async () => {
      if (isCustom && customState?.file) {
        return customState.file.arrayBuffer();
      }
      const blob = await loadPublicRecording();
      if (!blob) throw new Error("Waveform unavailable.");
      return blob.arrayBuffer();
    },
    download: (edited) => {
      activeSrtTab = edited ? "corrected" : "observed";
      updateSrtView();
      downloadSrtBtn.click();
    },
  });
  appliedCountBadgeEl.textContent = String(appliedCount);
  if (appliedCount > 0) {
    activeSrtTab = "corrected";
    srtStatusEl.textContent = isCustom
      ? `Applied ${appliedCount} correction(s) in browser memory with verified timestamps preserved`
      : `Applied ${appliedCount} suggestion(s) in browser state with verified timestamps preserved`;
  } else {
    srtStatusEl.textContent = isCustom
      ? "Preserves verified Saaras v4 word timestamps (ephemeral browser memory)"
      : "Preserves verified Saaras v4 word timestamps (browser-local)";
  }
  updateSrtView();

  const decision0 = browserState.decisions["0"] || "pending";
  if (repDecisionStatus) {
    repDecisionStatus.textContent = `Browser state: ${decision0}`;
  }
}

function updateSrtView() {
  const { bundle } = getActiveReviewContext();
  const observedText = bundle ? bundle.analysis.srt_text : "";
  const correctedText = currentCorrectedSrt || observedText;

  tabObservedSrtBtn.classList.toggle("active", activeSrtTab === "observed");
  tabObservedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "observed"));
  tabCorrectedSrtBtn.classList.toggle("active", activeSrtTab === "corrected");
  tabCorrectedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "corrected"));

  srtOutputEl.value = activeSrtTab === "corrected" ? correctedText : observedText;
  downloadSrtBtn.disabled = copySrtBtn.disabled = !srtOutputEl.value;
}

function applyScriptReviewBundle(bundle, { isCustom = false, audioUrl = null } = {}) {
  if (!bundle || !bundle.analysis) return;
  const data = bundle.analysis;
  guide.clearNext();
  activeReviewIsCustom = Boolean(isCustom);
  activeSrtTab = "observed";

  if (srSourceModeBanner) {
    srSourceModeBanner.classList.toggle("hidden", !activeReviewIsCustom);
  }
  if (srSourceLabel) {
    srSourceLabel.textContent = activeReviewIsCustom
      ? `Uploaded clip (${data.audio_filename}) · Ephemeral browser memory only`
      : "Recorded example · Local app for uploads";
  }

  scriptInput.value = data.intended_script;
  const words = data.intended_script.trim().split(/\s+/).filter(Boolean);
  scriptWordCount.textContent = `${words.length} words`;

  audioMeta.textContent = `${data.audio_filename} · ${Number(data.audio_duration_seconds).toFixed(2)}s`;
  nowPlayingWord.textContent = "";
  // A ready custom blob must never be reused for the recorded review (or vice versa).
  ++activeSeekToken;
  stopSegmentMonitor();
  audioPlayer.pause();
  setPublicAudioSource(audioPlayer, activeReviewIsCustom ? audioUrl : (sampleUrl || AUDIO_URL));

  const { metrics } = data.alignment;
  cautionText.textContent = data.alignment.caution_note;
  metricWer.textContent = `${metrics.wer_percent}%`;
  metricWerSub.textContent = `${metrics.edit_distance} edits / ${metrics.reference_words} script words`;
  metricMatched.textContent = String(metrics.matches);
  metricAccuracy.textContent = `${metrics.accuracy_percent}% word match`;
  metricChanged.textContent = String(metrics.substitutions);
  metricMissing.textContent = String(metrics.deletions);
  metricExtra.textContent = String(metrics.insertions);
  metricDuration.textContent = `${Number(data.audio_duration_seconds).toFixed(2)}s`;
  metricLang.textContent = `${data.detected_language_code || data.requested_language_code} · ${data.mode}`;
  reviewStatusEl.textContent = activeReviewIsCustom
    ? "Saaras v4 · Ephemeral upload (not saved)"
    : "Saaras v4 · Decisions saved in this browser";

  renderSideBySide(data.alignment.items);
  renderIssuesAndSrt();
  renderTamilFixtureSection();
}

function clearCustomUpload({ restoreDemo = true } = {}) {
  ++activeSeekToken;
  stopSegmentMonitor();
  stopPcSamplePlayback({ resetText: true });
  if (!audioPlayer.paused) audioPlayer.pause();
  if (pcAudioPreview && !pcAudioPreview.paused) pcAudioPreview.pause();
  if (customState?.objectUrl) {
    URL.revokeObjectURL(customState.objectUrl);
  }
  if (pcPreviewUrl) {
    URL.revokeObjectURL(pcPreviewUrl);
    pcPreviewUrl = null;
  }
  customState = null;
  pcDroppedFile = null;
  activeReviewIsCustom = false;
  if (pcForm) pcForm.reset();
  if (pcConsent) pcConsent.checked = false;
  if (pcScriptCount) pcScriptCount.textContent = `0 / ${CUSTOM_MAX_SCRIPT_CHARS.toLocaleString()}`;
  if (pcAudioMeta) pcAudioMeta.textContent = "PCM WAV · 30 s max · 3 MB max";
  if (pcLangSummary) pcLangSummary.textContent = "hi-IN · transcribe";
  if (pcAudioPreview) {
    pcAudioPreview.removeAttribute("src");
    pcAudioPreview.hidden = true;
  }
  setCassettePlaying(false);
  updateCassetteTrackLabel();
  if (pcClearBtn) pcClearBtn.classList.add("hidden");
  if (pcErrorBanner) {
    pcErrorBanner.textContent = "";
    pcErrorBanner.classList.add("hidden");
  }
  if (pcStatusMeta) pcStatusMeta.textContent = "";
  if (restoreDemo && demoBundle) {
    applyScriptReviewBundle(demoBundle, { isCustom: false });
  }
}

function syncCueEditStatus() {
  csDownloadSrtBtn.disabled = csCopySrtBtn.disabled = csDraftEdits.size > 0;
  if (csDraftEdits.size === 0) {
    csEditStatus.textContent = "Save edits here to keep them in this browser.";
    csSaveEditsBtn.disabled = true;
  } else {
    csEditStatus.textContent = `${csDraftEdits.size} unsaved ${csDraftEdits.size === 1 ? "edit" : "edits"}`;
    csSaveEditsBtn.disabled = false;
  }
}

function updateApprovalBanner() {
  if (activeReviewIsCustom) {
    csApprovalBanner.className = "notice-bar is-caution";
    csApprovalBanner.textContent = "Uploaded custom audio is active — recorded Meghalaya Tamil cues are isolated and disabled to prevent mixing clips.";
    return;
  }
  csApprovalBanner.className = "";
  const totalIssues = demoBundle.analysis.alignment.potential_issues.length;
  let accepted = 0;
  let rejected = 0;
  for (let i = 0; i < totalIssues; i += 1) {
    const dec = browserState.decisions[String(i)];
    if (dec === "accepted" || dec === "script") accepted += 1;
    else if (dec === "rejected") rejected += 1;
  }
  const pending = totalIssues - accepted - rejected;
  csApprovalBanner.textContent = pending
    ? "Choose a spelling in Review to finish the Hindi subtitles. The recorded Tamil draft is separate."
    : "Hindi spelling saved. This choice does not change the recorded Tamil draft.";
}

// These notes describe the saved Meghalaya translation, never a user's own translation.
const tamilSourceNotes = {
  2: "Mayura added “fastest in India”. The Hindi only says the rivers flow fast.",
  3: "Mayura wrote “leading in planting rubber trees”. The Hindi describes guiding roots across a river.",
};
document.querySelectorAll("[data-jump-cue]").forEach(button => {
  button.addEventListener("click", () => {
    const field = document.getElementById("cs-translation-" + button.dataset.jumpCue);
    if (!field) return;
    const row = field.closest(".cs-cue-row");
    const bounds = row.getBoundingClientRect();
    const still = document.documentElement.classList.contains("still") ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Leave room for the sticky Save bar when the first edit is made.
    const clearance = parseFloat(getComputedStyle(row).scrollMarginBlockEnd) || 0;
    const safeBottom = window.innerHeight - clearance;
    field.focus({ preventScroll: true });
    if (bounds.top < 8 || bounds.bottom > safeBottom) {
      const target = bounds.height > safeBottom - 8 ? field : row;
      target.scrollIntoView({ block: "center", behavior: still ? "instant" : "smooth" });
    }
  });
});

function renderTamilFixtureSection() {
  // Keep the recorded editor, reference, exports and notes together when changing sources.
  recordedTamilPanels.forEach(panel => panel.classList.toggle("hidden", activeReviewIsCustom));
  srNextCaptionsBtn.textContent = activeReviewIsCustom ? "Full SRT →" : "Full SRT & Tamil →";
  if (activeReviewIsCustom) {
    updateApprovalBanner();
    csDraftEdits = new Map();
    csCuesList.innerHTML = "";
    csOrigSrt.value = "";
    csTransSrt.value = "";
    csCopySrtBtn.disabled = true;
    csDownloadSrtBtn.disabled = true;
    csSaveEditsBtn.disabled = true;
    csReviewStatusPill.textContent = "Custom upload active (Tamil demo hidden)";
    csEditStatus.textContent = "Switch back to recorded demo to inspect Tamil cues.";
    return;
  }
  if (!tamilBundle || !demoBundle) return;
  const tr = tamilBundle.translation;
  updateApprovalBanner();

  csMetricModel.textContent = `${tr.model} · ${tr.mode}`;
  csMetricLangPair.textContent = `${tr.detected_source_language_code} → ${tr.target_language_code} (${tr.translation_unit})`;
  csMetricChars.textContent = `${tr.source_char_count} chars`;
  csMetricCalls.textContent = `${tr.api_call_count} recorded sentence request(s)`;
  csMetricLatency.textContent = `${Math.round(tr.latency_ms)} ms`;

  csDraftEdits = new Map();
  csCuesList.innerHTML = "";
  let editedCount = 0;

  const renderedCues = tr.cues.map((cue) => {
    const override = browserState.tamilEdits[String(cue.index)];
    const isEdited = typeof override === "string" && override.trim() !== "" && override.trim() !== cue.translated_text.trim();
    if (isEdited) editedCount += 1;
    return {
      ...cue,
      translated_text: isEdited ? override.trim() : cue.translated_text,
      is_edited: isEdited,
    };
  });

  renderedCues.forEach((cue) => {
    const row = createCaptionRow(cue, {
      sentence: true,
      sourceLabel: "Hindi",
      sourceLang: "hi",
      targetLabel: "Tamil",
      targetLang: "ta",
      label: `Edited Tamil translation for sentence ${cue.index}`,
      note: tamilSourceNotes[cue.index],
      onEdit(value) {
        guide.clearNext();
        if (value.trim() !== cue.translated_text.trim()) csDraftEdits.set(cue.index, value);
        else csDraftEdits.delete(cue.index);
        syncCueEditStatus();
      },
    });
    csCuesList.appendChild(row);
  });

  csReviewStatusPill.textContent = `${renderedCues.length} cues` + (editedCount ? ` · ${editedCount} edited` : "");

  if (repTamilEditsStatus) {
    repTamilEditsStatus.textContent = `${editedCount} cue(s) edited locally`;
  }

  csOrigSrt.value = tr.original_srt_text;
  csTransSrt.value =
    renderedCues
      .map((c) => `${c.index}\n${c.start_srt} --> ${c.end_srt}\n${c.translated_text}`)
      .join("\n\n") + "\n";

  csCopySrtBtn.disabled = false;
  csDownloadSrtBtn.disabled = false;
  syncCueEditStatus();
}

function renderInteractiveState() {
  renderIssuesAndSrt();
  renderTamilFixtureSection();
  syncPublicVoiceLabRatingsUi();
}

function downloadFile(filename, text, mimeType) {
  const blob = new Blob([text], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

// ---------- Event Listeners ----------

tabObservedSrtBtn.addEventListener("click", () => {
  activeSrtTab = "observed";
  updateSrtView();
});

tabCorrectedSrtBtn.addEventListener("click", () => {
  activeSrtTab = "corrected";
  updateSrtView();
});

copySrtBtn.addEventListener("click", async () => {
  if (!srtOutputEl.value) return;
  try {
    await navigator.clipboard.writeText(srtOutputEl.value);
    copySrtBtn.textContent = "Copied!";
    setTimeout(() => {
      copySrtBtn.textContent = "Copy";
    }, 1500);
  } catch {
    srtOutputEl.select();
  }
});

downloadSrtBtn.addEventListener("click", () => {
  if (!srtOutputEl.value) return;
  const prefix = activeReviewIsCustom ? "bolobetter-custom" : "bolobetter";
  downloadFile(
    activeSrtTab === "corrected" ? `${prefix}-corrected.srt` : `${prefix}-observed.srt`,
    srtOutputEl.value,
    "application/x-subrip;charset=utf-8"
  );
  guide.afterExport("hindi", activeReviewIsCustom);
});

csSaveEditsBtn.addEventListener("click", () => {
  if (csDraftEdits.size === 0 || !tamilBundle) return;
  const nextEdits = { ...browserState.tamilEdits };
  const baseMap = new Map(tamilBundle.translation.cues.map((c) => [c.index, c.translated_text]));
  for (const [idx, val] of csDraftEdits.entries()) {
    const cleaned = val.trim();
    if (!cleaned) {
      showError(`Sentence #${idx} translated text cannot be empty.`);
      return;
    }
    if (cleaned === (baseMap.get(idx) || "").trim()) {
      delete nextEdits[String(idx)];
    } else {
      nextEdits[String(idx)] = cleaned;
    }
  }
  errorBanner.classList.add("hidden");
  browserState.tamilEdits = nextEdits;
  const saved = persistBrowserState();
  renderInteractiveState();
  csEditStatus.textContent = saved
    ? "Saved in this browser. Timing unchanged."
    : "Browser storage is blocked. Download your edits before leaving this page.";
});

csCopySrtBtn.addEventListener("click", async () => {
  if (!csTransSrt.value) return;
  try {
    await navigator.clipboard.writeText(csTransSrt.value);
    csCopySrtBtn.textContent = "Copied!";
    setTimeout(() => {
      csCopySrtBtn.textContent = "Copy Tamil SRT";
    }, 1500);
  } catch {
    csTransSrt.select();
  }
});

csDownloadSrtBtn.addEventListener("click", () => {
  if (!csTransSrt.value) return;
  downloadFile(
    "bolobetter-captions-ta-IN.srt",
    csTransSrt.value,
    "application/x-subrip;charset=utf-8"
  );
  guide.afterExport("translation", activeReviewIsCustom);
});

vlPublicSaveBtn?.addEventListener("click", () => {
  browserState.trackARating = {
    naturalness: draftTrackAScores.naturalness,
    clarity: draftTrackAScores.clarity,
    pronunciation: draftTrackAScores.pronunciation,
    notes: vlPublicNotes ? vlPublicNotes.value.trim() : "",
    savedAt: new Date().toISOString(),
  };
  persistBrowserState();
  syncPublicVoiceLabRatingsUi();
});

reportExportBtn?.addEventListener("click", () => {
  if (!demoBundle || !tamilBundle) return;
  const payload = {
    mode: "recorded_public_demo",
    exported_at_iso: new Date().toISOString(),
    hindi_metrics: demoBundle.analysis.alignment.metrics,
    hindi_decisions: browserState.decisions,
    recorded_comparison: {
      sample: "Meghalaya", listeners: 1, blinded: false,
      dimensions: ["naturalness", "clarity", "pronunciation"], scale: "1–5",
      original: { seconds: 25.896, wer_percent: 1.37, scores: [3, 4, 3] },
      synthesized: { seconds: 24.10, latency_ms: 2561.4, wer_percent: 1.37, scores: [5, 5, 5] },
      limitation: "One unblinded comparison. WER alone cannot diagnose pronunciation.",
    },
    day2_tts_benchmark: {
      model_label: "Sarvam's latest TTS model",
      calls: 3,
      retries: 0,
      total_chars: 389,
      total_latency_ms: 7978.9,
      total_duration_seconds: 31.68,
      all_http_200: true,
      warnings_count: 0,
      blinded: false,
      listeners: 1,
      numeric_scores_recorded: false,
      cases: [
        { category: "numbers_dates_currency", style: "Hindi news preset", chars: 131, latency_ms: 3091.64, duration_seconds: 11.04, qualitative_observation: "Audio satisfactory" },
        { category: "hindi_hinglish_mix", style: "Hinglish conversational preset", chars: 137, latency_ms: 3047.38, duration_seconds: 10.48, qualitative_observation: "Audio satisfactory" },
        { category: "proper_names_places", style: "Hindi documentary preset", chars: 121, latency_ms: 1839.88, duration_seconds: 10.16, qualitative_observation: "Pronunciation satisfactory" },
      ],
      limitation: "Three unblinded short prompts checked by one listener cannot establish universal voice quality or model ranking.",
    },
    tamil_translation_summary: {
      meaning_shifts_in_recorded_cues: [2, 3],
      model: tamilBundle.translation.model,
      translation_unit: tamilBundle.translation.translation_unit,
      source_char_count: tamilBundle.translation.source_char_count,
      api_call_count: tamilBundle.translation.api_call_count,
      latency_ms: tamilBundle.translation.latency_ms,
      edited_cues: Object.keys(browserState.tamilEdits).map(Number),
    },
    document_ai_script_import: {
      availability: "local_app_only",
      model_label: "Sarvam Document AI Parse",
      test_pdf_count: 1,
      page_limit_enforced_server_side: 1,
      editable_preview_required: true,
      status: "completed",
      latency_seconds: 8.42,
      spoken_words_matched: "72/72",
      normalized_body_chars_matched: "380/380",
      body_paragraphs_matched: "4/4",
      header_footer_excluded: true,
      excluded_chrome_blocks: 2,
      limitation: "One 1-page Hindi/Hinglish test PDF only; not a general accuracy claim. Live PDF import runs in the local app only and is unavailable in the static public demo.",
    },
    dictate_script_drafting: {
      availability: "local_app_only",
      model_label: "Sarvam Dictate",
      language_code: "hi-IN",
      mode: "codemix",
      preset: "clean",
      requests: 1,
      retries: 0,
      warnings_count: 0,
      audio_duration_seconds: 9.6,
      words_count: 20,
      latency_ms: 706.33,
      custom_vocabulary_corrections: 1,
      raw_and_cleaned_separated: true,
      explicit_apply_discard_required: true,
      subtitle_timing_available: false,
      limitation: "One local creator test clip only; not a general accuracy claim. Creator voice recording, full transcript, request ID, and billing details stay private offline. Live Dictate drafting runs in the local app only and is excluded from the static public demo.",
    },
    track_a_human_rating: browserState.trackARating,
  };
  downloadFile(
    "bolobetter-recorded-evaluation.json",
    JSON.stringify(payload, null, 2),
    "application/json;charset=utf-8"
  );
});

resetDemoBtn.addEventListener("click", () => {
  if (typeof guide !== "undefined") {
    guide.closeDrawer();
    if (currentActiveView === "home") guide.leave("home");
  }
  ++activeSeekToken;
  stopSegmentMonitor();
  audioPlayer.pause();
  if (vlAudioA && !vlAudioA.paused) {
    vlAudioA.pause();
  }
  browserState = {
    decisions: {},
    tamilEdits: {},
    trackARating: { naturalness: null, clarity: null, pronunciation: null, notes: "", savedAt: null },
  };
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage removal errors.
  }
  activeSrtTab = "observed";
  clearCustomUpload({ restoreDemo: true });
  if (demoBundle) renderInteractiveState();
  nowPlayingWord.textContent = "Browser state reset to initial recorded fixtures.";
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

function showPcError(message) {
  if (!pcErrorBanner) return;
  pcErrorBanner.textContent = message;
  pcErrorBanner.classList.remove("hidden");
}

function setCassettePlaying(isPlaying) {
  if (currentActiveView === "create") return;
  const svg = document.querySelector("#pc-cassette-model .bb-cassette");
  if (svg) {
    svg.dataset.playing = isPlaying ? "true" : "false";
  }
}

function getSelectedPcFile() {
  return (pcAudioInput?.files && pcAudioInput.files[0]) || pcDroppedFile || null;
}

function isCreatorModeEnabled() {
  return Boolean(pcPolicy && pcPolicy.enabled && pcPolicy.configured && !pcPolicy.quota_exhausted);
}

function updateCassetteTrackLabel() {
  if (currentActiveView === "create") return;
  if (!bbTrackName) return;
  if (!isCreatorModeEnabled()) {
    bbTrackName.textContent = "Meghalaya";
    return;
  }
  const file = getSelectedPcFile();
  if (!file || !file.name) {
    bbTrackName.textContent = "";
    return;
  }
  const base = file.name.replace(/\.[^.]+$/, "");
  bbTrackName.textContent = base.length > 20 ? `${base.slice(0, 19)}…` : base;
}

function clearPcSampleWordHighlight() {
  if (!pcSampleWords) return;
  pcSampleWords.querySelectorAll("span[data-from][data-to]").forEach((span) => {
    span.classList.remove("read");
  });
}

function stopPcSamplePlayback({ resetText = true } = {}) {
  ++pcSamplePlayToken;
  if (pcSampleRaf) {
    cancelAnimationFrame(pcSampleRaf);
    pcSampleRaf = 0;
  }
  if (pcSampleAudio && !pcSampleAudio.paused) {
    pcSampleAudio.pause();
  }
  clearPcSampleWordHighlight();
  setCassettePlaying(false);
  if (pcSamplePlayBtn) {
    pcSamplePlayBtn.textContent = "▶ Play the sample";
  }
  if (resetText && pcSampleHint) {
    pcSampleHint.textContent = "No access code needed · Recorded excerpt";
  }
}

function tickPcSamplePlayback() {
  if (!pcSampleAudio || pcSampleAudio.paused) {
    pcSampleRaf = 0;
    return;
  }
  const t = pcSampleAudio.currentTime;
  if (t >= PC_EXCERPT_TO) {
    pcSampleAudio.pause();
    clearPcSampleWordHighlight();
    setCassettePlaying(false);
    if (pcSamplePlayBtn) pcSamplePlayBtn.textContent = "▶ Replay the line";
    if (pcSampleHint) {
      pcSampleHint.textContent = "Script says धीरे (slowly). Recording says तेज़ (fast).";
    }
    pcSampleRaf = 0;
    return;
  }
  if (pcSampleWords) {
    pcSampleWords.querySelectorAll("span[data-from][data-to]").forEach((span) => {
      const from = Number(span.dataset.from);
      const to = Number(span.dataset.to);
      span.classList.toggle("read", t >= from && t < to);
    });
  }
  pcSampleRaf = requestAnimationFrame(tickPcSamplePlayback);
}

function openPcInfoDialog({ mode = "privacy" } = {}) {
  if (!pcInfoDialog) return;
  if (pcInfoTitle) {
    pcInfoTitle.textContent = mode === "local" ? "Run Locally with Your Own Key" : "Retention & Privacy Details";
  }
  if (pcRetentionText && pcPolicy?.retention_disclosure) {
    pcRetentionText.textContent = pcPolicy.retention_disclosure;
  }
  if (pcInfoExtra) {
    pcInfoExtra.innerHTML =
      mode === "local"
        ? 'For personal uploads without public quotas, follow the repository README to run the local FastAPI app with your own Sarvam API key. Review Sarvam AI\'s <a href="https://docs.sarvam.ai/api/platform/data-retention" rel="noreferrer" target="_blank">data-retention policy</a> before uploading.'
        : 'Review Sarvam AI\'s <a href="https://docs.sarvam.ai/api/platform/data-retention" rel="noreferrer" target="_blank">data-retention policy</a>. Transcript differences from ASR alone never prove pronunciation errors.';
  }
  pcInfoDialog.showModal();
}

function clearPcError() {
  if (!pcErrorBanner) return;
  pcErrorBanner.textContent = "";
  pcErrorBanner.classList.add("hidden");
}

function renderPcAvailability() {
  if (currentActiveView === "create") return;
  const creatorEnabled = isCreatorModeEnabled();
  if (pcCreatorPanel) pcCreatorPanel.hidden = !creatorEnabled;
  if (pcPublicFallback) pcPublicFallback.hidden = creatorEnabled;

  if (pcCassetteModel) {
    const slot = creatorEnabled ? pcCassetteSlot : pcFallbackTapeSlot;
    if (slot && pcCassetteModel.parentElement !== slot) {
      slot.append(pcCassetteModel);
    }
  }
  if (creatorEnabled) {
    stopPcSamplePlayback({ resetText: false });
  } else if (pcAudioPreview && !pcAudioPreview.paused) {
    pcAudioPreview.pause();
  }
  setCassettePlaying(false);
  updateCassetteTrackLabel();

  if (pcAccessWrap) {
    pcAccessWrap.hidden = pcPolicy?.access_code_required === false;
  }

  const sttOnly = Boolean(pcPolicy && pcPolicy.enable_105b_review === false);
  if (pcRetentionText && pcPolicy?.retention_disclosure) {
    pcRetentionText.textContent = pcPolicy.retention_disclosure;
  }
  if (pcConsentText) {
    pcConsentText.textContent = sttOnly
      ? "I agree to send this verified PCM WAV (≤30 s, ≤3 MB) to Sarvam AI for speech-to-text timestamps. BoloBetter does not store your audio or script; pseudonymous quota counters are retained. Your script stays in BoloBetter server RAM; Sarvam AI may retain audio uploads under its workspace policy."
      : "I agree to send this verified PCM WAV (≤30 s, ≤3 MB) and mismatch notes to Sarvam AI for one check. BoloBetter does not store your audio or script; pseudonymous quota counters are retained. Sarvam AI may retain uploads under its workspace policy.";
  }
  if (pcCreatorPolicyNote) {
    pcCreatorPolicyNote.textContent = sttOnly
      ? "Pipeline: saaras:v4 word timestamps only · Script stays in BoloBetter RAM · ASR differences do not prove pronunciation errors"
      : "Pipeline: saaras:v4 timestamps + optional capped 105B notes (≤5 mismatches) · Ephemeral server RAM";
  }

  if (pcFallbackBadge) {
    if (!pcPolicy || !pcPolicy.enabled) {
      pcFallbackBadge.textContent = "● RECORDED DEMO · Public custom uploads disabled by default";
    } else if (pcPolicy.quota_exhausted) {
      pcFallbackBadge.textContent = "● BUDGET REACHED · Public testing paused · Recorded demo active";
    } else if (!pcPolicy.configured) {
      pcFallbackBadge.textContent = "● RECORDED DEMO · Public testing unavailable on this server";
    } else {
      pcFallbackBadge.textContent = "● RECORDED DEMO";
    }
  }

  if (pcAvailabilityBanner) {
    pcAvailabilityBanner.textContent =
      pcPolicy?.status_reason ||
      "Public custom audio testing is disabled by default on this deployment. Try the recorded demo or run BoloBetter locally with your own credentials.";
  }

  if (pcAnalyzeBtn) {
    pcAnalyzeBtn.disabled = !creatorEnabled || pcInFlight;
  }
}

async function loadPublicCustomPolicy({ force = false } = {}) {
  if (pcPolicyLoading || (pcPolicy && !force)) {
    renderPcAvailability();
    return;
  }
  pcPolicyLoading = true;
  if (pcStatusMeta) pcStatusMeta.textContent = "Checking custom upload availability…";
  try {
    const resp = await fetch(CUSTOM_TEST_URL, { headers: { Accept: "application/json" } });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    pcPolicy = await resp.json();
  } catch {
    pcPolicy = {
      enabled: false,
      configured: false,
      quota_exhausted: false,
      status_reason:
        "Public custom audio testing is disabled or unreachable on this static deployment. Use Try recorded demo or run BoloBetter locally.",
    };
  } finally {
    pcPolicyLoading = false;
    if (pcStatusMeta) pcStatusMeta.textContent = "";
    renderPcAvailability();
  }
}

ownClipBtn?.addEventListener("click", () => openTrack("create"));

pcTryRecordedBtn?.addEventListener("click", () => {
  setActiveView("home");
});

pcOpenReviewBtn?.addEventListener("click", () => {
  if (activeReviewIsCustom) applyScriptReviewBundle(demoBundle);
  setActiveView("script-review");
});

pcPrivacyBtn?.addEventListener("click", () => {
  openPcInfoDialog({ mode: "privacy" });
});

pcLocalSetupBtn?.addEventListener("click", () => {
  openPcInfoDialog({ mode: "local" });
});

pcInfoCloseTop?.addEventListener("click", () => pcInfoDialog?.close());
pcInfoCloseBtn?.addEventListener("click", () => pcInfoDialog?.close());
pcInfoDialog?.addEventListener("click", (event) => {
  if (event.target === pcInfoDialog) pcInfoDialog.close();
});

pcUseSampleBtn?.addEventListener("click", () => {
  if (!pcScriptInput) return;
  if (!pcScriptInput.value.trim()) {
    pcScriptInput.value = "मेघालय में नदियां धीरे बहती हैं।";
    pcScriptInput.dispatchEvent(new Event("input"));
    if (pcStatusMeta) pcStatusMeta.textContent = "Filled Meghalaya Cue 3 sample script.";
  } else {
    pcScriptInput.focus();
  }
});

function syncPcLangSummary() {
  if (!pcLangSummary || !pcLanguageSelect || !pcModeSelect) return;
  pcLangSummary.textContent = `${pcLanguageSelect.value} · ${pcModeSelect.value}`;
}

pcLanguageSelect?.addEventListener("change", syncPcLangSummary);
pcModeSelect?.addEventListener("change", syncPcLangSummary);

srRestoreDemoBtn?.addEventListener("click", () => {
  activeReviewIsCustom = false;
  if (demoBundle) applyScriptReviewBundle(demoBundle, { isCustom: false });
});

srClearCustomBtn?.addEventListener("click", () => {
  clearCustomUpload({ restoreDemo: true });
});

pcClearBtn?.addEventListener("click", () => {
  clearCustomUpload({ restoreDemo: true });
});

pcScriptInput?.addEventListener("input", () => {
  const len = pcScriptInput.value.length;
  if (pcScriptCount) {
    pcScriptCount.textContent = `${len.toLocaleString()} / ${CUSTOM_MAX_SCRIPT_CHARS.toLocaleString()}`;
  }
});

function handleSelectedPcFile(file) {
  clearPcError();
  if (pcPreviewUrl) {
    URL.revokeObjectURL(pcPreviewUrl);
    pcPreviewUrl = null;
  }
  setCassettePlaying(false);
  if (!file) {
    pcDroppedFile = null;
    updateCassetteTrackLabel();
    if (pcAudioMeta) pcAudioMeta.textContent = "PCM WAV · 30 s max · 3 MB max";
    if (pcAudioPreview) {
      pcAudioPreview.removeAttribute("src");
      pcAudioPreview.hidden = true;
    }
    return;
  }
  updateCassetteTrackLabel();
  const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
  if (pcAudioMeta) pcAudioMeta.textContent = `${file.name} · ${sizeMb} MB`;
  if (file.size > CUSTOM_MAX_AUDIO_BYTES) {
    showPcError("Audio file exceeds the 3 MB public upload limit.");
  }
  pcPreviewUrl = URL.createObjectURL(file);
  if (pcAudioPreview) {
    pcAudioPreview.src = pcPreviewUrl;
    pcAudioPreview.hidden = false;
    pcAudioPreview.onloadedmetadata = () => {
      if (Number.isFinite(pcAudioPreview.duration)) {
        if (pcAudioMeta) {
          pcAudioMeta.textContent = `${file.name} · ${sizeMb} MB · ${pcAudioPreview.duration.toFixed(2)} s`;
        }
        if (pcAudioPreview.duration > CUSTOM_MAX_AUDIO_SECONDS) {
          showPcError(
            `Audio duration is ${pcAudioPreview.duration.toFixed(2)} s, which exceeds the 30 s limit.`
          );
        }
      }
    };
  }
}

pcAudioInput?.addEventListener("change", () => {
  pcDroppedFile = null;
  const file = pcAudioInput.files && pcAudioInput.files[0];
  handleSelectedPcFile(file || null);
});

pcDrop?.addEventListener("dragover", (event) => {
  event.preventDefault();
  pcDrop.classList.add("is-dragover");
});

pcDrop?.addEventListener("dragleave", () => {
  pcDrop.classList.remove("is-dragover");
});

pcDrop?.addEventListener("drop", (event) => {
  event.preventDefault();
  pcDrop.classList.remove("is-dragover");
  const file = event.dataTransfer?.files && event.dataTransfer.files[0];
  if (!file) return;
  pcDroppedFile = file;
  try {
    const dt = new DataTransfer();
    dt.items.add(file);
    if (pcAudioInput) pcAudioInput.files = dt.files;
  } catch {
    // Keep pcDroppedFile fallback in browsers disallowing programmatic .files assignment.
  }
  handleSelectedPcFile(file);
});

pcAudioPreview?.addEventListener("playing", () => {
  if (isCreatorModeEnabled()) setCassettePlaying(true);
});
pcAudioPreview?.addEventListener("pause", () => setCassettePlaying(false));
pcAudioPreview?.addEventListener("waiting", () => setCassettePlaying(false));
pcAudioPreview?.addEventListener("ended", () => setCassettePlaying(false));

async function startPcSampleExcerpt() {
  if (!pcSampleAudio) return;
  const token = ++pcSamplePlayToken;
  bindPublicAudio(pcSampleAudio);
  if (!pcSampleAudio.getAttribute("src")) {
    setPublicAudioSource(pcSampleAudio, sampleUrl || AUDIO_URL);
  }
  if (pcSampleAudio.readyState < 1) {
    await waitForAudioMetadata(pcSampleAudio, 3000);
    if (token !== pcSamplePlayToken) return;
  }
  pcSampleAudio.currentTime = PC_EXCERPT_FROM;
  if (pcSampleAudio.readyState < 2) {
    await new Promise((resolve) => {
      let settled = false;
      const done = () => {
        if (settled) return;
        settled = true;
        pcSampleAudio.removeEventListener("seeked", done);
        pcSampleAudio.removeEventListener("canplay", done);
        resolve();
      };
      pcSampleAudio.addEventListener("seeked", done, { once: true });
      pcSampleAudio.addEventListener("canplay", done, { once: true });
      setTimeout(done, 1200);
    });
    if (token !== pcSamplePlayToken) return;
  }
  try {
    await pcSampleAudio.play();
  } catch {
    if (token === pcSamplePlayToken && pcSampleHint) {
      pcSampleHint.textContent = "Tap play to hear the recorded excerpt.";
    }
  }
}

pcSamplePlayBtn?.addEventListener("click", () => {
  if (!pcSampleAudio) return;
  if (pcSampleAudio.paused) {
    startPcSampleExcerpt();
  } else {
    pcSampleAudio.pause();
  }
});

pcSampleAudio?.addEventListener("playing", () => {
  if (!isCreatorModeEnabled()) {
    setCassettePlaying(true);
    if (pcSamplePlayBtn) pcSamplePlayBtn.textContent = "⏸ Pause";
    if (pcSampleHint) {
      pcSampleHint.textContent = "Listen for the marked word — script says धीरे, recording says तेज़.";
    }
    if (!pcSampleRaf) {
      pcSampleRaf = requestAnimationFrame(tickPcSamplePlayback);
    }
  }
});

pcSampleAudio?.addEventListener("pause", () => {
  if (pcSampleRaf) {
    cancelAnimationFrame(pcSampleRaf);
    pcSampleRaf = 0;
  }
  setCassettePlaying(false);
  if (pcSampleAudio.currentTime < PC_EXCERPT_TO && pcSamplePlayBtn) {
    pcSamplePlayBtn.textContent = "▶ Play the sample";
  }
});

pcSampleAudio?.addEventListener("waiting", () => {
  setCassettePlaying(false);
});

pcSampleAudio?.addEventListener("ended", () => {
  if (pcSampleRaf) {
    cancelAnimationFrame(pcSampleRaf);
    pcSampleRaf = 0;
  }
  clearPcSampleWordHighlight();
  setCassettePlaying(false);
  if (pcSamplePlayBtn) pcSamplePlayBtn.textContent = "▶ Replay the line";
  if (pcSampleHint) {
    pcSampleHint.textContent = "Script says धीरे (slowly). Recording says तेज़ (fast).";
  }
});

pcForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pcInFlight) return;
  clearPcError();

  if (!isCreatorModeEnabled()) {
    showPcError(
      (pcPolicy && pcPolicy.status_reason) ||
        "Public custom audio testing is disabled on this deployment."
    );
    return;
  }

  const scriptVal = (pcScriptInput?.value || "").trim();
  const file = getSelectedPcFile();
  const codeRequired = pcPolicy?.access_code_required !== false;
  const accessCodeVal = (pcAccessCode?.value || "").trim();
  const consentChecked = Boolean(pcConsent && pcConsent.checked);

  if (!scriptVal) {
    showPcError("Paste your intended Hindi or Hinglish script first.");
    pcScriptInput?.focus();
    return;
  }
  if (scriptVal.length > CUSTOM_MAX_SCRIPT_CHARS) {
    showPcError(`Intended script exceeds the ${CUSTOM_MAX_SCRIPT_CHARS.toLocaleString()} character limit.`);
    pcScriptInput?.focus();
    return;
  }
  if (!file || file.size === 0) {
    showPcError("Choose a verified PCM WAV recording (up to 30 s, max 3 MB).");
    pcAudioInput?.focus();
    return;
  }
  if (file.size > CUSTOM_MAX_AUDIO_BYTES) {
    showPcError("Audio file exceeds the 3 MB public upload limit.");
    pcAudioInput?.focus();
    return;
  }
  if (pcAudioPreview && Number.isFinite(pcAudioPreview.duration) && pcAudioPreview.duration > CUSTOM_MAX_AUDIO_SECONDS) {
    showPcError(`Audio duration exceeds the ${CUSTOM_MAX_AUDIO_SECONDS} s public upload limit.`);
    pcAudioInput?.focus();
    return;
  }
  if (codeRequired && !accessCodeVal) {
    showPcError("Enter a granted creator access code before running custom analysis.");
    pcAccessCode?.focus();
    return;
  }
  if (!consentChecked) {
    showPcError("Explicit processing consent is required before sending audio for transcription.");
    pcConsent?.focus();
    return;
  }

  const formData = new FormData();
  formData.append("intended_script", scriptVal);
  formData.append("audio_file", file, file.name);
  formData.append("language_code", pcLanguageSelect?.value || "hi-IN");
  formData.append("mode", pcModeSelect?.value || "transcribe");
  if (codeRequired) formData.append("access_code", accessCodeVal);
  formData.append("consent", "true");

  pcInFlight = true;
  if (pcAnalyzeBtn) {
    pcAnalyzeBtn.disabled = true;
    pcAnalyzeBtn.setAttribute("aria-busy", "true");
  }
  if (pcStatusMeta) pcStatusMeta.textContent = "Transcribing ephemerally in memory…";

  try {
    const resp = await fetch(CUSTOM_TEST_URL, {
      method: "POST",
      body: formData,
    });
    const payload = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (payload.code === "global_cap_reached" || resp.status === 503) {
        await loadPublicCustomPolicy({ force: true });
      }
      throw new Error(payload.detail || `Custom check rejected (HTTP ${resp.status}).`);
    }

    if (customState?.objectUrl) {
      URL.revokeObjectURL(customState.objectUrl);
    }
    const objectUrl = URL.createObjectURL(file);
    customState = {
      bundle: payload,
      decisions: {},
      file,
      objectUrl,
    };
    if (pcClearBtn) pcClearBtn.classList.remove("hidden");
    if (pcStatusMeta) pcStatusMeta.textContent = "Check complete. Loaded temporary result in Script Review.";
    applyScriptReviewBundle(payload, { isCustom: true, audioUrl: objectUrl });
    setActiveView("script-review");
  } catch (err) {
    showPcError(err instanceof Error ? err.message : "Custom audio check failed.");
    if (pcStatusMeta) pcStatusMeta.textContent = "";
  } finally {
    pcInFlight = false;
    pcAnalyzeBtn?.removeAttribute("aria-busy");
    renderPcAvailability();
  }
});

async function initPublicDemo() {
  const initialHashView = window.location.hash.replace(/^#/, "");
  if (VALID_VIEWS.has(initialHashView)) {
    setActiveView(initialHashView, { updateHash: false });
  } else {
    setActiveView("home", { updateHash: false });
  }

  browserState = readBrowserState();
  try {
    const [hindiRes, tamilRes] = await Promise.all([
      fetch(HINDI_DEMO_URL),
      fetch(TAMIL_DEMO_URL),
    ]);
    if (!hindiRes.ok || !tamilRes.ok) {
      throw new Error("Could not load static recorded demo fixtures.");
    }
    demoBundle = await hindiRes.json();
    tamilBundle = await tamilRes.json();

    if (!activeReviewIsCustom) applyScriptReviewBundle(demoBundle);
    syncPublicVoiceLabRatingsUi();
  } catch (err) {
    showError(err instanceof Error ? err.message : "Failed to initialize public static demo.");
  }
}

window.addEventListener("pagehide", () => {
  if (customState?.objectUrl) URL.revokeObjectURL(customState.objectUrl);
  if (pcPreviewUrl) URL.revokeObjectURL(pcPreviewUrl);
});

// The two workspaces share the cassette artwork only. No source files or text cross over.
const creator = createCaptionStudio({
  tape: pcCassetteModel,
  trackName: bbTrackName,
  onGate: () => setActiveView("public-custom"),
  // The kit's text files are exact copies of these two public fixture fields.
  // Never source them from the current review, which may contain personal edits.
  getPracticeKit: async () => {
    const [recording] = await Promise.all([loadPublicRecording(), publicDemoReady]);
    const { srt_text: captions, intended_script: script } = demoBundle?.analysis ?? {};
    if (!recording || !captions || !script) throw new Error("Sample unavailable.");
    return { recording, captions, script };
  },
});

const guide = createGuide({
  onExitToStudio: openTrack,
  fixture: "/fixtures/meghalaya_contrast.json",
  getAudio: async () => {
    // Keep the walkthrough responsive on slow connections.
    await Promise.race([loadPublicRecording(), new Promise((resolve) => setTimeout(resolve, 1500))]);
    return sampleUrl || AUDIO_URL;
  },
});
const publicDemoReady = initPublicDemo();
if (typeof attachStudioMeter === "function" && typeof decodeAudioPeakSeries === "function") {
  attachStudioMeter({ audioA: vlAudioA, getPeaks: (src) => decodeAudioPeakSeries(src, 160) });
}
