// Playback and the physical deck belong only to the local dubbing view.
const dubbingDeck = (() => {
  const get = id => document.getElementById(id);
  const view = get("view-dubbing");
  const player = get("dub-audio-player");
  const controls = get("dub-controls");
  const button = get("dub-play");
  const seek = get("dub-seek");
  const canvas = get("dub-wave");
  const clocks = view.querySelector(".db-clocks");
  const note = get("dub-play-note");
  const glyphs = {
    auto: "?", hi: "अ", en: "A", ta: "அ", bn: "অ", mr: "अ", te: "అ", gu: "અ", ml: "അ",
    kn: "ಅ", pa: "ਅ", or: "ଅ", as: "অ", ur: "ا", sd: "ا", ks: "ا", ar: "أ", ne: "अ",
    kok: "अ", brx: "अ", doi: "अ", mai: "अ", mni: "ম", sa: "अ", zh: "文", ja: "あ", ko: "아",
  };
  const reduced = () => document.documentElement.classList.contains("still")
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function language(select, animate = false) {
    const card = select.closest(".db-lang");
    const glyph = card.querySelector(".db-glyph");
    const lang = select.value.split("-")[0];
    glyph.lang = lang;
    glyph.textContent = glyphs[lang] || lang.toUpperCase().slice(0, 2);
    if (animate && !reduced()) {
      glyph.getAnimations().forEach(a => a.cancel());
      glyph.animate([
        { transform: "perspective(180px) rotateX(-74deg) translateY(-5px)", opacity: .2 },
        { transform: "perspective(180px) rotateX(7deg)", opacity: 1, offset: .7 },
        { transform: "perspective(180px) rotateX(0deg)" },
      ], { duration: 380, easing: "cubic-bezier(.22,.7,.25,1)" });
    }
  }

  let samples = null;
  let frame = 0;
  let outputLoaded = false;
  let outputUrl;
  function clock(seconds) {
    const t = Math.floor(seconds);
    return String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
  }
  function draw() {
    if (!samples || controls.hidden || view.hidden) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const ctx = canvas.getContext("2d");
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.scale(ratio, ratio);
    const cursor = width * player.currentTime / player.duration;
    const bars = Math.floor(width / 4);
    for (let i = 0; i < bars; i++) {
      const from = Math.floor(i * samples.length / bars);
      const to = Math.floor((i + 1) * samples.length / bars);
      let peak = 0;
      for (let j = from; j < to; j++) peak = Math.max(peak, samples[j]);
      const h = Math.max(2, peak * (height - 6));
      ctx.fillStyle = i * 4 <= cursor ? "#ae331c" : "#b7a18e";
      ctx.fillRect(i * 4, (height - h) / 2, 2.5, h);
    }
    ctx.fillStyle = "#2b211a";
    ctx.fillRect(Math.min(width - 2, cursor), 0, 2, height);
  }
  function update() {
    if (!Number.isFinite(player.duration) || player.duration <= 0) return;
    seek.max = player.duration;
    seek.value = player.currentTime;
    get("dub-time").textContent = clock(player.currentTime);
    get("dub-length").textContent = clock(player.duration);
    seek.setAttribute("aria-valuetext", clock(player.currentTime) + " of " + clock(player.duration));
    draw();
  }
  function transport(on) {
    view.classList.toggle("db-playing", on);
    button.setAttribute("aria-label", on ? "Pause dub" : "Play dub");
    button.querySelector("path").setAttribute("d", on ? "M5 4h5v16H5zM14 4h5v16h-5z" : "M6 3v18l15-9z");
    cancelAnimationFrame(frame);
    function tick() {
      update();
      if (!player.paused && !reduced() && !view.hidden) frame = requestAnimationFrame(tick);
    }
    if (on && !reduced()) tick();
  }
  player.addEventListener("playing", () => transport(true));
  for (const name of ["pause", "waiting", "ended", "emptied", "error"]) {
    player.addEventListener(name, () => transport(false));
  }
  player.addEventListener("timeupdate", update);
  player.addEventListener("loadedmetadata", update);
  seek.addEventListener("input", () => {
    player.currentTime = Number(seek.value);
    update();
  });
  button.addEventListener("click", async () => {
    if (!player.paused) return player.pause();
    if (view.hidden) return;
    try {
      note.textContent = "";
      await player.play();
    } catch {
      note.textContent = "Playback unavailable. Download the dub to listen.";
    }
  });
  new ResizeObserver(draw).observe(canvas);
  // Decode only the actual output. Native controls stay available for unsupported formats.
  async function loadOutput() {
    if (outputLoaded || view.hidden) return;
    outputLoaded = true;

    try {
      const response = await fetch("/api/dubbing/audio", { cache: "no-store" });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      outputUrl = URL.createObjectURL(blob);
      player.src = outputUrl;
      const bytes = await blob.arrayBuffer();
      const context = new OfflineAudioContext(1, 1, 24000);
      const buffer = await context.decodeAudioData(bytes);
      const peaks = new Float32Array(1024);
      let max = 0;
      for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
        const data = buffer.getChannelData(ch);
        for (let i = 0; i < data.length; i++) {
          const slot = Math.floor(i * peaks.length / data.length);
          const v = Math.abs(data[i]);
          if (v > peaks[slot]) peaks[slot] = v;
          if (v > max) max = v;
        }
      }
      samples = peaks.map(v => max ? v / max : 0);
      showWave();
    } catch {
      if (!outputUrl) player.src = "/api/dubbing/audio";
      note.textContent = "Waveform unavailable. Use the audio controls or download the file.";
    }
  }
  function showWave() {
    if (!samples || !Number.isFinite(player.duration) || player.duration <= 0) return;
    player.hidden = true;
    controls.hidden = clocks.hidden = false;
    update();
  }
  player.addEventListener("loadedmetadata", showWave);
  window.addEventListener("pagehide", event => {
    player.pause();
    if (!event.persisted && outputUrl) URL.revokeObjectURL(outputUrl);
  });
  return { language, loadOutput, pause: () => player.pause() };
})();
