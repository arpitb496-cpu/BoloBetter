/* Public interactive demo running 100% in the browser on static fixtures and static audio. */

const STORAGE_KEY = "bolobetter_public_demo_v1";
const HINDI_DEMO_URL = "/fixtures/meghalaya_recorded_demo.json";
const TAMIL_DEMO_URL = "/fixtures/meghalaya_tamil_sentence_demo.json";
const AUDIO_URL = "/audio/meghalaya_sample.wav";

const SENTENCE_END_CHARS = new Set([".", "।", "॥", "?", "!"]);
const TRAILING_PUNCT_CHARS = new Set([",", ".", "।", "॥", "?", "!", ";", ":"]);
const VALID_VIEWS = new Set(["home", "script-review", "voice-lab", "captions", "report"]);

const CATEGORY_LABELS = {
  orthographic_variant: "Orthographic variant",
  possible_transcription_mistake: "Possible transcription mistake",
  possible_genuinely_changed_word: "Possible changed word",
};

const navTabs = document.querySelectorAll(".nav-tab[data-view]");
const appViews = document.querySelectorAll("main > .app-view[data-view]");
const navBrandLink = document.querySelectorAll(".brand-link[data-view-target], .footer-brand[data-view-target]");
const tryDemoBtn = document.getElementById("try-demo-btn");
const homeOpenReportBtn = document.getElementById("home-open-report-btn");
const srNextCaptionsBtn = document.getElementById("sr-next-captions-btn");
const studioJumpBtns = document.querySelectorAll(".studio-step-btn[data-view-jump]");
let heroWaveformCtrl = null;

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
const issuesCountEl = document.getElementById("issues-count");
const issuesEmptyEl = document.getElementById("issues-empty");
const issuesListEl = document.getElementById("issues-list");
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
const csMetricReqid = document.getElementById("cs-metric-reqid");
const csReviewStatusPill = document.getElementById("cs-review-status-pill");
const csEditStatus = document.getElementById("cs-edit-status");
const csSaveEditsBtn = document.getElementById("cs-save-edits-btn");
const csCuesList = document.getElementById("cs-cues-list");
const csOrigSrt = document.getElementById("cs-orig-srt");
const csTransSrt = document.getElementById("cs-trans-srt");

const repDecisionStatus = document.getElementById("rep-decision-status");
const repTamilEditsStatus = document.getElementById("rep-tamil-edits-status");
const reportExportBtn = document.getElementById("report-export-btn");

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

// ---------- View Router (Single Visible View at Any Time) ----------

function ensurePublicAudioLoaded(targetView) {
  if (targetView === "script-review" && audioPlayer && !audioPlayer.getAttribute("src")) {
    audioPlayer.preload = "metadata";
    audioPlayer.src = AUDIO_URL;
  }
  if (targetView === "voice-lab" && vlAudioA && !vlAudioA.getAttribute("src")) {
    vlAudioA.preload = "metadata";
    vlAudioA.src = AUDIO_URL;
  }
}

function setActiveView(viewName, options = {}) {
  const { updateHash = true } = options;
  const target = VALID_VIEWS.has(viewName) ? viewName : "home";
  ensurePublicAudioLoaded(target);
  if (currentActiveView === "script-review" && target !== "script-review") {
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
  currentActiveView = target;

  navTabs.forEach((tab) => {
    const active = tab.dataset.view === target;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
  });

  appViews.forEach((section) => {
    section.hidden = section.dataset.view !== target;
  });

  if (heroWaveformCtrl) {
    heroWaveformCtrl.setActive(target === "home");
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

homeOpenReportBtn?.addEventListener("click", () => {
  setActiveView("report");
});

studioJumpBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    setActiveView(btn.dataset.viewJump || "script-review");
  });
});

tryDemoBtn?.addEventListener("click", () => {
  setActiveView("script-review");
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
  } catch {
    // Fallback gracefully to in-memory browser session if storage is restricted.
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

function computeCorrectedSrtClient() {
  const analysis = demoBundle.analysis;
  const reviews = demoBundle.review.reviews || [];
  const issues = analysis.alignment.potential_issues || [];
  const reviewByIdx = new Map(reviews.map((r) => [r.issue_index, r]));
  const overrides = new Map();
  let appliedCount = 0;

  for (const [key, decision] of Object.entries(browserState.decisions)) {
    if (decision !== "accepted") {
      continue;
    }
    const issueIdx = Number(key);
    const issue = issues[issueIdx];
    const review = reviewByIdx.get(issueIdx);
    if (!issue || !review || review.suggested_caption_text === null) {
      continue;
    }
    if (issue.hyp_index === null || issue.start === null || issue.end === null) {
      continue;
    }
    const suggestion = String(review.suggested_caption_text).trim();
    if (suggestion === "") {
      overrides.set(issue.hyp_index, null);
    } else {
      const origRaw = analysis.observed_words[issue.hyp_index].text;
      overrides.set(issue.hyp_index, preserveTrailingPunctuation(origRaw, suggestion));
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

function waitForAudioMetadata(audioEl, timeoutMs = 5000) {
  if (audioEl.readyState >= 1 && Number.isFinite(audioEl.duration)) {
    return Promise.resolve();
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
      cleanup();
      reject(new Error("Failed to load static audio metadata."));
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
  nowPlayingWord.textContent = `Paused at ${formatSecMs(bounds.end)} — segment ${formatSecMs(bounds.start)}–${formatSecMs(bounds.end)} finished.`;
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
  browserState.decisions = {
    ...browserState.decisions,
    [String(issueIndex)]: nextDecision,
  };
  persistBrowserState();
  renderInteractiveState();
}

function renderIssuesAndSrt() {
  const analysis = demoBundle.analysis;
  const issues = analysis.alignment.potential_issues || [];
  const reviews = demoBundle.review.reviews || [];
  const reviewsByIdx = new Map(reviews.map((r) => [r.issue_index, r]));

  issuesListEl.innerHTML = "";
  issuesCountEl.textContent = String(issues.length);

  if (issues.length === 0) {
    issuesEmptyEl.classList.remove("hidden");
  } else {
    issuesEmptyEl.classList.add("hidden");
  }

  const labelMap = {
    changed: "Changed (potential)",
    missing: "Missing (potential)",
    extra: "Extra (potential)",
  };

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
    const diffSpan = document.createElement("span");
    diffSpan.setAttribute("lang", "hi");
    diffSpan.textContent = `${issue.intended ?? "—"} → ${issue.observed ?? "—"}`;
    wordsWrap.append(typePill, diffSpan);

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
      btn.title = `Seek to ${formatSecMs(jumpTarget)} and play until ${formatSecMs(issue.end)}`;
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
        ctxBtn.addEventListener("click", () =>
          seekAndPlay(Math.max(0, jumpTarget - 0.5), {
            label: `${issue.intended ?? "—"} → ${issue.observed ?? "—"} (context)`,
            endSeconds: issue.end + 0.5,
          })
        );
        metaWrap.appendChild(ctxBtn);
      }
    }

    top.append(wordsWrap, metaWrap);
    card.appendChild(top);

    const reviewItem = reviewsByIdx.get(idx);
    if (reviewItem) {
      const decision = browserState.decisions[String(idx)] || "pending";
      const reviewBox = document.createElement("div");
      reviewBox.className = "review-box";

      const badgeRow = document.createElement("div");
      badgeRow.className = "review-badges";

      const catBadge = document.createElement("span");
      catBadge.className = `category-pill ${reviewItem.category}`;
      catBadge.textContent = CATEGORY_LABELS[reviewItem.category] || reviewItem.category;

      const confBadge = document.createElement("span");
      confBadge.className = "conf-pill";
      confBadge.textContent = `Confidence: ${Math.round(reviewItem.confidence * 100)}%`;

      badgeRow.append(catBadge, confBadge);

      const expP = document.createElement("p");
      expP.className = "review-explanation";
      expP.setAttribute("lang", "hi");
      expP.textContent = reviewItem.hindi_explanation;

      const uncP = document.createElement("p");
      uncP.className = "review-uncertainty";
      uncP.setAttribute("lang", "hi");
      uncP.textContent = reviewItem.uncertainty_note;

      const actionsRow = document.createElement("div");
      actionsRow.className = "review-actions";

      const sugSpan = document.createElement("span");
      sugSpan.className = "suggestion-chip";
      sugSpan.setAttribute("lang", "hi");
      sugSpan.textContent = `Suggested caption: ${reviewItem.suggested_caption_text}`;
      actionsRow.appendChild(sugSpan);

      if (reviewItem.can_apply_to_timed_caption) {
        const btnGroup = document.createElement("div");
        btnGroup.className = "decision-buttons";

        const acceptBtn = document.createElement("button");
        acceptBtn.type = "button";
        acceptBtn.className = `decision-btn accept ${decision === "accepted" ? "active" : ""}`;
        acceptBtn.textContent = decision === "accepted" ? "Accepted" : "Accept";
        acceptBtn.addEventListener("click", () =>
          updateDecision(idx, decision === "accepted" ? "pending" : "accepted")
        );

        const rejectBtn = document.createElement("button");
        rejectBtn.type = "button";
        rejectBtn.className = `decision-btn reject ${decision === "rejected" ? "active" : ""}`;
        rejectBtn.textContent = decision === "rejected" ? "Rejected" : "Reject";
        rejectBtn.addEventListener("click", () =>
          updateDecision(idx, decision === "rejected" ? "pending" : "rejected")
        );

        btnGroup.append(acceptBtn, rejectBtn);
        actionsRow.appendChild(btnGroup);
      }

      reviewBox.append(badgeRow, expP, uncP, actionsRow);
      card.appendChild(reviewBox);
    }

    issuesListEl.appendChild(card);
  });

  const { srtText, appliedCount } = computeCorrectedSrtClient();
  currentCorrectedSrt = srtText;
  appliedCountBadgeEl.textContent = String(appliedCount);
  if (appliedCount > 0) {
    activeSrtTab = "corrected";
    srtStatusEl.textContent = `Applied ${appliedCount} suggestion(s) in browser state with verified timestamps preserved`;
  } else {
    srtStatusEl.textContent = "Preserves verified Saaras v4 word timestamps (browser-local)";
  }
  updateSrtView();

  const decision0 = browserState.decisions["0"] || "pending";
  if (repDecisionStatus) {
    repDecisionStatus.textContent = `Browser state: ${decision0}`;
  }
}

function updateSrtView() {
  const observedText = demoBundle ? demoBundle.analysis.srt_text : "";
  const correctedText = currentCorrectedSrt || observedText;

  tabObservedSrtBtn.classList.toggle("active", activeSrtTab === "observed");
  tabObservedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "observed"));
  tabCorrectedSrtBtn.classList.toggle("active", activeSrtTab === "corrected");
  tabCorrectedSrtBtn.setAttribute("aria-selected", String(activeSrtTab === "corrected"));

  srtOutputEl.value = activeSrtTab === "corrected" ? correctedText : observedText;
}

function syncCueEditStatus() {
  if (csDraftEdits.size === 0) {
    csEditStatus.textContent = "All cues synced (browser localStorage)";
    csSaveEditsBtn.disabled = true;
  } else {
    csEditStatus.textContent = `${csDraftEdits.size} cue(s) have unsaved local edits`;
    csSaveEditsBtn.disabled = false;
  }
}

function renderTamilFixtureSection() {
  if (!tamilBundle || !demoBundle) {
    return;
  }
  const tr = tamilBundle.translation;
  const totalIssues = demoBundle.analysis.alignment.potential_issues.length;
  let accepted = 0;
  let rejected = 0;
  for (let i = 0; i < totalIssues; i += 1) {
    const dec = browserState.decisions[String(i)];
    if (dec === "accepted") accepted += 1;
    else if (dec === "rejected") rejected += 1;
  }
  const pending = totalIssues - accepted - rejected;
  if (pending === 0) {
    csApprovalBanner.className = "notice-bar is-demo";
    csApprovalBanner.textContent = `Human-approved Hindi SRT ready in browser state (${accepted} accepted, ${rejected} rejected).`;
  } else {
    csApprovalBanner.className = "notice-bar is-caution";
    csApprovalBanner.textContent = `${pending} Hindi mismatch decision pending in Script Review (${accepted} accepted, ${rejected} rejected) — previewing recorded Tamil fixture.`;
  }

  csMetricModel.textContent = `${tr.model} · ${tr.mode}`;
  csMetricLangPair.textContent = `${tr.detected_source_language_code} → ${tr.target_language_code} (${tr.translation_unit})`;
  csMetricChars.textContent = `${tr.source_char_count} chars`;
  csMetricCalls.textContent = `${tr.api_call_count} recorded sentence request(s)`;
  csMetricLatency.textContent = `${Math.round(tr.latency_ms)} ms`;
  csMetricReqid.textContent = `Req: ${(tr.request_ids || [])[0] || "recorded"}`;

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
    const row = document.createElement("div");
    row.className = "cs-cue-row";

    const meta = document.createElement("div");
    meta.className = "cs-cue-meta";

    const idxEl = document.createElement("span");
    idxEl.className = "cs-cue-index";
    idxEl.textContent = `Sentence #${cue.index}`;

    const timeEl = document.createElement("span");
    timeEl.className = "cs-cue-time";
    timeEl.textContent = `${cue.start_srt} --> ${cue.end_srt}`;
    meta.append(idxEl, timeEl);

    const srcIds = cue.source_cue_indices || [];
    if (srcIds.length > 0) {
      const srcPill = document.createElement("span");
      srcPill.className = "cs-cue-source-pill";
      srcPill.textContent =
        srcIds.length > 1 ? `Merged cues ${srcIds[0]}–${srcIds[srcIds.length - 1]}` : `Source cue ${srcIds[0]}`;
      meta.appendChild(srcPill);
    }

    if (cue.is_edited) {
      const editedPill = document.createElement("span");
      editedPill.className = "cs-cue-edited-pill";
      editedPill.textContent = "Edited in Browser";
      meta.appendChild(editedPill);
    }

    const origBox = document.createElement("div");
    origBox.className = "cs-cue-orig";
    origBox.setAttribute("lang", "hi");
    origBox.textContent = cue.original_text;

    const inputEl = document.createElement("textarea");
    inputEl.className = "cs-cue-input";
    inputEl.setAttribute("lang", "ta");
    inputEl.value = cue.translated_text;
    inputEl.dataset.cueIndex = String(cue.index);
    inputEl.setAttribute("aria-label", `Edited Tamil translation for sentence ${cue.index}`);
    inputEl.addEventListener("input", () => {
      const trimmed = inputEl.value.trim();
      if (trimmed !== cue.translated_text.trim()) {
        csDraftEdits.set(cue.index, inputEl.value);
      } else {
        csDraftEdits.delete(cue.index);
      }
      syncCueEditStatus();
    });

    row.append(meta, origBox, inputEl);
    csCuesList.appendChild(row);
  });

  csReviewStatusPill.className = "tier-pill tier-documented";
  csReviewStatusPill.textContent =
    editedCount > 0
      ? `Human Review · ${editedCount}/${renderedCues.length} cue(s) edited locally`
      : "Machine Translation · Review Required";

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
  downloadFile(
    activeSrtTab === "corrected" ? "bolobetter-corrected.srt" : "bolobetter-observed.srt",
    srtOutputEl.value,
    "application/x-subrip;charset=utf-8"
  );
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
  persistBrowserState();
  renderInteractiveState();
  csEditStatus.textContent = "Saved edits to browser localStorage (timestamps unchanged)";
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
    tamil_translation_summary: {
      model: tamilBundle.translation.model,
      translation_unit: tamilBundle.translation.translation_unit,
      source_char_count: tamilBundle.translation.source_char_count,
      api_call_count: tamilBundle.translation.api_call_count,
      latency_ms: tamilBundle.translation.latency_ms,
      edited_cues: Object.keys(browserState.tamilEdits).map(Number),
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
  renderInteractiveState();
  nowPlayingWord.textContent = "Browser state reset to initial recorded fixtures.";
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

    const data = demoBundle.analysis;
    scriptInput.value = data.intended_script;
    const words = data.intended_script.trim().split(/\s+/).filter(Boolean);
    scriptWordCount.textContent = `${words.length} words`;

    audioMeta.textContent = `${data.audio_filename} · ${Number(data.audio_duration_seconds).toFixed(2)}s`;
    nowPlayingWord.textContent = `Loaded static ${data.audio_filename} (0 API calls) — press play or click any word.`;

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
    metricLang.textContent = `${data.detected_language_code} · ${data.mode}`;
    reviewStatusEl.textContent = `Pre-saved ${demoBundle.review.model} (${demoBundle.review.reviews.length} item) · Decisions stored in browser`;

    renderSideBySide(data.alignment.items);
    renderInteractiveState();
  } catch (err) {
    showError(err instanceof Error ? err.message : "Failed to initialize public static demo.");
  }
}

initPublicDemo();
import("/hero_waveform.js")
  .then((mod) => {
    heroWaveformCtrl = mod.initHeroWaveform();
    if (heroWaveformCtrl) {
      heroWaveformCtrl.setActive(currentActiveView === "home");
    }
  })
  .catch(() => {});
