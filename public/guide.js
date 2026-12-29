// Decodes WAV amplitude peaks once and shares across vinyl waveform and Voice Lab level monitor.
const _boloPeakCache = new Map();
async function decodeAudioPeakSeries(src, cols = 104, range = null) {
  if (!src || !window.OfflineAudioContext) return null;
  const cacheKey = src + "|" + cols + "|" + (range ? range.from + "-" + range.to : "full");
  if (_boloPeakCache.has(cacheKey)) return _boloPeakCache.get(cacheKey);
  try {
    const resp = await fetch(src);
    if (!resp.ok) return null;
    const buf = await resp.arrayBuffer();
    const decoded = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(buf);
    const data = decoded.getChannelData(0);
    const startSec = range ? Math.max(0, range.from) : 0;
    const spanSec = range ? Math.max(0.1, range.to - range.from) : data.length / decoded.sampleRate;
    const out = [];
    for (let i = 0; i < cols; i++) {
      const s = Math.max(0, Math.floor((startSec + (i / cols) * spanSec) * decoded.sampleRate));
      const e = Math.min(data.length, Math.floor((startSec + ((i + 1) / cols) * spanSec) * decoded.sampleRate));
      let pk = 0;
      for (let j = s; j < e; j++) pk = Math.max(pk, Math.abs(data[j]));
      out.push(pk);
    }
    const maxPk = Math.max(0.001, ...out);
    const scaled = out.map((p) => Math.max(6, Math.round(Math.pow(p / maxPk, 0.78) * 100)));
    _boloPeakCache.set(cacheKey, scaled);
    return scaled;
  } catch {
    return null;
  }
}

// Vinyl-record interactive guide backed by real recorded audio, decoded peaks, and genuine SRT export.
function createGuide({ fixture, getAudio, onExitToStudio }) {
  const get = (id) => document.getElementById(id);
  const body = document.body;
  const root = document.documentElement;
  const drawer = get("toolbox-drawer");
  const opener = get("opener");
  const closeMenuBtn = get("closemenu");
  const motionBtn = get("motion");
  const start = get("start-screen");
  const tour = get("tour");
  const player = get("tour-player");
  const mainBtn = get("tour-next");
  const backBtn = get("tour-back");
  const replayBtn = get("tour-replay");
  const restartBtn = get("tour-restart");
  const audBtn = get("aud");
  const waveEl = get("guide-wave");
  const options = get("word-options");
  const tipEl = get("tour-tip");
  const message = get("tour-message");
  const title = get("tour-title");
  const hint = get("tour-hint");
  const tagEl = get("tour-tag");
  const caption = get("tour-caption");
  const sheet = get("sheet");
  const deck = get("deck");
  const disc = get("disc");
  const sideEl = get("side");
  const statusEl = get("guide-status");
  const paper = get("paper");
  const inputs = [...options.querySelectorAll('input[type="radio"]')];
  const answerLabels = [...options.querySelectorAll("label.answer")];
  const routeSteps = [...document.querySelectorAll(".route span")];

  const arrowHtml = '<span aria-hidden="true" class="arrow">→</span>';
  const playHtml = '<span aria-hidden="true" class="play"></span>';
  const penSvg =
    '<svg aria-hidden="true" viewBox="0 0 310 30" preserveAspectRatio="none" class="scrib">' +
    '<path class="sketch" pathLength="1" stroke-width="4.5" d="M2 21Q80 0 231 7Q278 8 305 14Q198 5 64 23Q179 9 257 17"/></svg>';

  let sample = null;
  let words = [];
  let issue = null;
  let from = 0;
  let to = 0;
  let step = 0;
  let played = false;
  let peaks = null;
  let epoch = 0;
  let frame = 0;
  let noticeTimer = 0;
  let failsafeTimer = 0;
  let platterAnim = null;
  let motion = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const reel = disc.querySelector(".turning");

  const choice = () => inputs.find((input) => input.checked)?.value || "";

  function announce(msg) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    clearTimeout(noticeTimer);
    if (msg) {
      noticeTimer = setTimeout(() => {
        statusEl.textContent = "";
      }, 3000);
    }
  }

  function applyMotionState() {
    root.classList.toggle("still", !motion);
    if (motionBtn) {
      motionBtn.setAttribute("aria-pressed", String(motion));
      motionBtn.lastElementChild.textContent = motion ? "Motion on" : "Motion off";
    }
    if (!motion && platterAnim) {
      platterAnim.cancel();
      platterAnim = null;
    }
  }

  applyMotionState();
  motionBtn?.addEventListener("click", () => {
    motion = !motion;
    applyMotionState();
  });

  // Kinetic hero title matching the editorial reference.
  function renderHeroTitle() {
    const heroH1 = get("hero-title");
    if (!heroH1) return;
    const rows = ["Catch the", "wrong word."];
    heroH1.innerHTML = rows
      .map(
        (str, i) =>
          '<span class="row">' +
          [...str]
            .map(
              (ch, j) =>
                '<span style="--i:' + (j + 8 * i) + '">' + (ch === " " ? "&nbsp;" : ch) + "</span>"
            )
            .join("") +
          (i ? penSvg : "") +
          "</span>"
      )
      .join("");
  }
  renderHeroTitle();

  // Studio drawer open/close controls
  function openDrawer() {
    if (!drawer || drawer.open) return;
    stop();
    syncPlayback();
    drawer.showModal();
    opener?.setAttribute("aria-expanded", "true");
  }

  function closeDrawer() {
    if (!drawer || !drawer.open || drawer.classList.contains("closing")) return;
    drawer.classList.add("closing");
    setTimeout(() => {
      drawer.close();
      drawer.classList.remove("closing");
      opener?.setAttribute("aria-expanded", "false");
    }, motion ? 350 : 0);
  }

  opener?.addEventListener("click", openDrawer);
  closeMenuBtn?.addEventListener("click", closeDrawer);
  drawer?.addEventListener("cancel", (e) => {
    e.preventDefault();
    closeDrawer();
  });

  // Turntable pointer light sheen on mouse devices
  deck?.addEventListener("pointermove", (e) => {
    if (!motion || e.pointerType !== "mouse") return;
    const r = deck.getBoundingClientRect();
    deck.style.setProperty("--glint", (((e.clientX - r.left) / r.width - 0.5) * 37).toFixed(2) + "deg");
  });
  deck?.addEventListener("pointerleave", () => {
    deck.style.removeProperty("--glint");
  });

  function cancelSpin() {
    if (platterAnim) {
      if (platterAnim.playState === "running") platterAnim.pause();
      else {
        platterAnim.cancel();
        platterAnim = null;
      }
    }
  }

  function spinRecord() {
    if (!motion || !reel) return;
    if (platterAnim) platterAnim.cancel();
    const spanMs = Math.max(300, 1000 * Math.max(0.4, to - player.currentTime));
    const progress = to > from ? Math.max(0, Math.min(1, (player.currentTime - from) / (to - from))) : 0;
    platterAnim = reel.animate(
      [
        { transform: "rotate(" + Math.round(progress * 220) + "deg)" },
        { transform: "rotate(360deg)" },
      ],
      { duration: spanMs, easing: "cubic-bezier(.18,.07,.68,.99)", fill: "forwards" }
    );
  }

  function setAudioLabels() {
    const isPlay = body.classList.contains("playing");
    if (audBtn) audBtn.setAttribute("aria-label", isPlay ? "Pause audio" : "Play the line");
    if (disc) {
      disc.setAttribute(
        "aria-label",
        step === 0 ? "Play the recorded demo" : isPlay ? "Pause the record" : "Play the recorded line"
      );
    }
  }

  function stop() {
    clearTimeout(failsafeTimer);
    cancelAnimationFrame(frame);
    cancelSpin();
    player.pause();
    body.classList.remove("playing");
    caption?.querySelector(".reading")?.classList.remove("reading");
    tour?.classList.remove("listening");
    setAudioLabels();
  }

  async function computeRealPeaks(src) {
    if (!peaks) peaks = await decodeAudioPeakSeries(src, 104, { from, to });
    return peaks;
  }

  function renderWaveform(highlightDiff) {
    if (!waveEl || !sample) return;
    const bars = peaks || Array.from({ length: 96 }, (_, i) => (i % 2 ? 22 : 14));
    const win = Math.max(0.001, to - from);
    const totalMs = Math.round(win * 1000);
    const barsHtml = bars
      .map((amp, i) => {
        const t = from + ((i + 0.5) / bars.length) * win;
        const isAlert = highlightDiff && t >= issue.start && t <= issue.end;
        return (
          '<i aria-hidden="true" class="' +
          (isAlert ? "alert" : "") +
          '" style="--n:' +
          Math.max(4, amp) +
          "%;--d:" +
          i * 3 +
          'ms"></i>'
        );
      })
      .join("");
    waveEl.innerHTML =
      barsHtml +
      '<input id="seek" type="range" aria-label="Seek in the recorded line" min="0" max="' +
      totalMs +
      '" step="1" value="0">';
    const seekInput = get("seek");
    seekInput?.addEventListener("input", (e) => {
      const val = Number(e.target.value);
      if (Number.isFinite(val)) {
        player.currentTime = from + val / 1000;
        syncPlayback();
      }
    });
    syncPlayback();
  }

  function showSentence(highlightSelected, popWord = false) {
    caption.replaceChildren();
    caption.classList.toggle("changed", Boolean(popWord));
    const sel = choice();
    words.forEach((word, index) => {
      const span = document.createElement("span");
      span.dataset.word = String(index);
      const isTarget = word.start === issue.start;
      const text = isTarget && sel !== "recording" ? issue.intended : word.text;
      span.textContent = text;
      const markKeyword = isTarget && (highlightSelected || Boolean(sel));
      if (markKeyword) {
        span.className = "chosen-word keyword";
        span.insertAdjacentHTML("beforeend", penSvg);
      }
      caption.append(span);
    });
  }

  function updateReceipt() {
    if (!sheet) return;
    if (step !== 3 || !sample) {
      sheet.innerHTML = "";
      return;
    }
    const sel = choice();
    const chosenWord = sel === "recording" ? issue.observed : issue.intended;
    const cueCount = sample.recording_srt.split(" --> ").length - 1;
    const stampLabel = sel === "recording" ? "REVIEWED" : "DRAFT";
    sheet.innerHTML =
      '<div class="proofline"><strong>BoloBetter.</strong><span>SIDE B</span></div>' +
      '<div class="labelText">Subtitle<br>proof.</div>' +
      '<div class="snippet"><span class="time">0' +
      sample.cue +
      " &nbsp; " +
      from.toFixed(3) +
      " — " +
      to.toFixed(3) +
      "</span>मेघालय में नदियां <b>" +
      chosenWord +
      "</b> बहती हैं।</div>" +
      '<div class="proofline"><span>' +
      cueCount +
      ' CUES / SRT</span><span class="stamp">' +
      stampLabel +
      "</span></div>";
  }

  function updateFooterRoute() {
    routeSteps.forEach((el, idx) => {
      const on = idx === step - 1;
      el.classList.toggle("on", on);
      if (on) el.setAttribute("aria-current", "step");
      else el.removeAttribute("aria-current");
    });
  }

  function syncPlayback() {
    if (!sample) return;
    const win = Math.max(0.001, to - from);
    const t = Math.max(0, player.currentTime - from);
    const frac = Math.min(1, t / win);
    if (waveEl) {
      waveEl.style.setProperty("--pos", (frac * 100).toFixed(2) + "%");
      const seekInput = get("seek");
      if (seekInput) seekInput.value = String(Math.round(t * 1000));
      waveEl.querySelectorAll("i").forEach((bar, i, arr) => {
        bar.classList.toggle("played", i / arr.length < frac);
      });
    }
    const playing = !player.paused && player.currentTime >= from - 0.05 && player.currentTime <= to + 0.05;
    words.forEach((word, i) => {
      const span = caption.children[i];
      if (span) {
        span.classList.toggle("reading", playing && player.currentTime >= word.start && player.currentTime < word.end);
      }
    });
  }

  // Attach beside the control that actually initiated an SRT download.
  // No overlay, automatic redirect, playback, download contents or stored progress.
  function clearNext() {
    get("after-export")?.remove();
  }

  function afterExport(kind, custom = false) {
    clearNext();
    const isTour = kind === "tour";
    const isReview = !get("view-script-review").hidden;
    const isTranslation = kind === "translation";
    const shelf = get("view-collection");
    const anchor = isTour ? get("file-info")
      : isReview ? get("quick-download").closest(".cue-preview")
      : get(isTranslation ? "cs-download-srt-btn" : "download-srt-btn")
          .closest(".studio-actions, .view-head, .export-actions");
    if (!anchor) return;
    const panel = document.createElement("nav");
    panel.id = "after-export";
    panel.setAttribute("aria-label", "After subtitle download");
    const label = document.createElement("strong");
    label.textContent = isTour ? "Up next" : "Download started · Up next";
    panel.append(label);
    function add(view, text) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.next = view;
      button.textContent = text;
      button.addEventListener("click", () => {
        onExitToStudio(view, custom);
      });
      panel.append(button);
    }
    if (isTour) {
      restartBtn.hidden = true;
      const hasEditor = Boolean(get("view-create"));
      if (hasEditor) add("create", "Open caption editor →");
      add("script-review", hasEditor ? "Check the original spelling" : "Check the original spelling →");
      add("captions", shelf ? "Tamil captions" : "Captions & languages");
    } else if (isReview) {
      add("captions", custom && shelf ? "View full subtitles →" : "Review captions →");
    } else {
      if (!custom && shelf) add(isTranslation ? "voice-lab" : "captions",
        isTranslation ? "Rate the narration →" : "Review Tamil captions →");
      add("script-review", "Review transcript");
    }
    if (shelf) add("collection", "All demos");
    add("home", "Listening Room");
    // In the split editor the actions share a horizontal flex row.
    const row = anchor.closest(".view-head") || anchor;
    row.after(panel);
    panel.querySelector("button").focus({ preventScroll: true });
    panel.scrollIntoView({ block: "nearest", behavior: "instant" });
  }

  function showStep(n) {
    clearNext();
    stop();
    epoch++;
    step = n;
    const sceneName = ["home", "listen", "review", "export"][n] || "home";
    body.dataset.scene = sceneName;
    if (sideEl) sideEl.textContent = n >= 2 ? "B" : "A";
    start.hidden = n !== 0;
    tour.hidden = n === 0;
    updateFooterRoute();
    updateReceipt();
    setAudioLabels();

    if (n === 0) {
      if (player.readyState) player.currentTime = 0;
      renderHeroTitle();
      window.scrollTo(0, 0);
      return;
    }

    message.textContent = "";
    caption.hidden = n === 3;
    get("listen-line-wrap").hidden = n === 3;
    options.hidden = n !== 2;
    if (tipEl) tipEl.hidden = n !== 2;
    if (get("file-info")) get("file-info").hidden = n !== 3;
    if (replayBtn) replayBtn.hidden = n === 3;
    if (restartBtn) restartBtn.hidden = n !== 3;
    if (audBtn) audBtn.innerHTML = playHtml;

    tagEl.textContent = ["", "01 / Listen · Recorded demo", "02 / Review · Recorded demo", "03 / Export"][n];
    if (n === 1) {
      title.textContent = "Hear a difference?";
      hint.textContent = "We changed one word in the script. Listen for it.";
      mainBtn.innerHTML = "Review the word " + arrowHtml;
      mainBtn.disabled = false;
      mainBtn.hidden = false;
      backBtn.textContent = "← Back";
      if (replayBtn) replayBtn.hidden = !played;
    } else if (n === 2) {
      title.textContent = "What did you hear?";
      hint.textContent = "";
      const sel = choice();
      answerLabels.forEach((lbl) => {
        const val = lbl.querySelector("input")?.value;
        lbl.classList.toggle("active", Boolean(sel && val === sel));
      });
      mainBtn.innerHTML = "Preview subtitles " + arrowHtml;
      mainBtn.disabled = !sel;
      mainBtn.hidden = !sel;
      backBtn.textContent = "← Back";
      if (tipEl) {
        tipEl.textContent = !sel
          ? "Choose the word you want in the subtitles."
          : sel === "script"
            ? "Your draft says “slowly”. The recording says “fast”."
            : "The caption now matches the recording.";
      }
    } else if (n === 3) {
      const sel = choice();
      const keptRecording = sel === "recording";
      title.textContent = keptRecording ? "Ready for your edit." : "Draft ready.";
      const cueCount = sample.recording_srt.split(" --> ").length - 1;
      hint.textContent = keptRecording
        ? "You kept “तेज़” (fast). All " + cueCount + " captions keep their original timings."
        : "You kept “धीरे” (slowly). The recording still says “तेज़” (fast).";
      if (!keptRecording) {
        message.textContent = "The subtitle still says “slowly” while the recording says “fast”. Go back to change it.";
      }
      get("file-info").textContent = cueCount + " captions · Original timing preserved";
      mainBtn.innerHTML = 'Download subtitles <span aria-hidden="true" class="arrow">↓</span>';
      mainBtn.disabled = false;
      mainBtn.hidden = false;
      backBtn.textContent = "Change word";
    }

    if (n < 3) {
      renderWaveform(n === 2);
      showSentence(n === 2 || (n === 1 && played));
    }

    // Re-trigger staggered child reveal cleanly on scene change
    const targetWrap = n === 0 ? start : tour;
    [...targetWrap.children].forEach((el, idx) => {
      el.style.setProperty("--order", String(idx));
    });
    title.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function finishCue() {
    stop();
    played = true;
    syncPlayback();
    if (step === 1) {
      showSentence(true);
      if (replayBtn) replayBtn.hidden = false;
    }
    mainBtn.disabled = step === 2 && !choice();
  }

  async function playCue(startAtSec = null) {
    if (!sample) return;
    const token = ++epoch;
    const current = step;
    stop();
    message.textContent = "";
    const targetTime =
      startAtSec !== null
        ? startAtSec
        : player.currentTime >= from && player.currentTime < to - 0.05
          ? player.currentTime
          : from;

    clearTimeout(failsafeTimer);
    failsafeTimer = setTimeout(() => {
      if (token === epoch && body.classList.contains("playing")) {
        finishCue();
      }
    }, 8000);

    try {
      player.currentTime = targetTime;
      await player.play();
      if (token !== epoch || step !== current) return;
      body.classList.add("playing");
      tour.classList.add("listening");
      setAudioLabels();
      spinRecord();
      const tick = () => {
        if (token !== epoch || step !== current) return;
        if (player.currentTime >= to || player.ended) {
          finishCue();
          return;
        }
        syncPlayback();
        if (!player.paused && !player.ended) {
          frame = requestAnimationFrame(tick);
        }
      };
      tick();
    } catch {
      if (token !== epoch || step !== current) return;
      stop();
      announce("Audio could not play automatically. Tap Play or choose a word.");
      if (replayBtn && step < 3) replayBtn.hidden = false;
    }
  }

  function toggleAudio() {
    if (step === 0 || !sample) {
      openAndStartDemo(true);
      return;
    }
    if (!player.paused) {
      stop();
      syncPlayback();
      return;
    }
    playCue();
  }

  async function openAndStartDemo(autoplay = true) {
    const token = ++epoch;
    const triggerBtn = get("try-demo-btn");
    if (triggerBtn) triggerBtn.disabled = true;
    try {
      const response = await fetch(fixture);
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (token !== epoch) return;
      const src = await getAudio();
      if (!src || token !== epoch) return;
      sample = data;
      ({ issue, from, to, words } = data);
      inputs.forEach((input) => {
        input.checked = false;
      });
      answerLabels.forEach((lbl) => lbl.classList.remove("active"));
      played = false;
      player.src = src;
      player.playbackRate = 1;
      computeRealPeaks(src).then(() => {
        if (sample === data && (step === 1 || step === 2)) {
          renderWaveform(step === 2);
        }
      });
      showStep(1);
      if (autoplay) await playCue(from);
    } catch {
      announce("Couldn’t load the recorded demo audio.");
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  function leave(nextScene = "home") {
    clearNext();
    epoch++;
    stop();
    step = 0;
    sample = null;
    peaks = null;
    start.hidden = false;
    tour.hidden = true;
    player.removeAttribute("src");
    player.load();
    body.dataset.scene = nextScene;
    if (sideEl) sideEl.textContent = "A";
    updateFooterRoute();
    updateReceipt();
    const btn = get("try-demo-btn");
    if (btn) btn.disabled = false;
    setAudioLabels();
  }

  get("try-demo-btn")?.addEventListener("click", () => openAndStartDemo(true));
  disc?.addEventListener("click", toggleAudio);
  audBtn?.addEventListener("click", toggleAudio);
  replayBtn?.addEventListener("click", () => playCue(from));
  restartBtn?.addEventListener("click", () => {
    leave("home");
    renderHeroTitle();
  });

  options.addEventListener("change", () => {
    const sel = choice();
    answerLabels.forEach((lbl) => {
      const val = lbl.querySelector("input")?.value;
      lbl.classList.toggle("active", Boolean(sel && val === sel));
    });
    showSentence(true, true);
    mainBtn.disabled = !sel;
    mainBtn.hidden = !sel;
    if (tipEl) {
      tipEl.textContent =
        sel === "script"
          ? "Your draft says “slowly”. The recording says “fast”."
          : "The caption now matches the recording.";
    }
    playCue(from);
  });

  backBtn?.addEventListener("click", () => {
    if (step > 1) showStep(step - 1);
    else {
      leave("home");
      get("try-demo-btn")?.focus();
    }
  });

  mainBtn?.addEventListener("click", () => {
    if (step === 1) {
      showStep(2);
    } else if (step === 2 && choice()) {
      showStep(3);
    } else if (step === 3 && sample) {
      const match = choice() === "recording";
      const srt = match ? sample.recording_srt : sample.draft_srt;
      const filename = match ? "meghalaya-reviewed.srt" : "meghalaya-script-draft.srt";
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([srt], { type: "application/x-subrip;charset=utf-8" }));
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 15000);
      // The inline status already announces the download. Avoid covering the next actions.
      announce("");
      message.textContent = match
        ? "Download started · meghalaya-reviewed.srt"
        : "Draft download started. It still differs from the recording.";
      afterExport("tour");
    }
  });

  window.addEventListener("keydown", (e) => {
    const homeView = get("view-home");
    if (!homeView || homeView.hidden || drawer?.open) return;
    if (e.altKey || e.metaKey || e.ctrlKey || e.repeat || e.target.closest("input,textarea,button,select,a")) return;
    if (e.code === "Space") {
      e.preventDefault();
      toggleAudio();
    }
  });

  return { leave, closeDrawer, afterExport, clearNext };
}
