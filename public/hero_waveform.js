/* BoloBetter Original 3D Letterform Waveform Sculpture
 * Continuous sculptural Devanagari "बोलो" (Bolo = Speak) rising out of a
 * visible basalt-and-bronze acoustic soundwave lattice, rendered cleanly on its
 * dedicated WebGL canvas with a separate 2D studio poster beneath it.
 */

const COLS = 98;
const ROWS = 34;

const CUE_PRESETS = {
  meghalaya: {
    x: 0.25,
    timeLabel: "4.713s",
    token: "मेघालय",
    detail: "Spoken anchor · Verified alignment",
  },
  nadiyan: {
    x: 0.48,
    timeLabel: "5.314s",
    token: "नदियाँ → नदियां",
    detail: "Orthographic variant · 95% confidence",
  },
  peedhi: {
    x: 0.71,
    timeLabel: "12.261s",
    token: "पीढ़ी",
    detail: "Narrative cadence · Verified alignment",
  },
  prakriti: {
    x: 0.87,
    timeLabel: "23.810s",
    token: "प्रकृति",
    detail: "Closing phrase · Verified alignment",
  },
};

function drawArchitecturalBolo(ctx, width, height) {
  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  const lw = Math.max(7, Math.round(height * 0.072));
  ctx.lineWidth = lw;

  // Continuous shirorekha headline connecting बो and लो
  const barY = height * 0.37;
  ctx.beginPath();
  ctx.moveTo(width * 0.14, barY);
  ctx.lineTo(width * 0.86, barY);
  ctx.stroke();

  // Syllable बो
  const baX = width * 0.295;
  ctx.beginPath();
  ctx.moveTo(baX, barY);
  ctx.lineTo(baX, height * 0.83);
  ctx.stroke();

  ctx.beginPath();
  ctx.ellipse(width * 0.215, height * 0.60, width * 0.062, height * 0.13, 0, 0, Math.PI * 2);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(width * 0.18, height * 0.52);
  ctx.lineTo(width * 0.25, height * 0.68);
  ctx.stroke();

  const ma1X = width * 0.42;
  ctx.beginPath();
  ctx.moveTo(ma1X, barY);
  ctx.lineTo(ma1X, height * 0.83);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(ma1X, barY);
  ctx.quadraticCurveTo(width * 0.36, height * 0.12, width * 0.27, height * 0.16);
  ctx.stroke();

  // Syllable लो
  const laX = width * 0.695;
  ctx.beginPath();
  ctx.moveTo(laX, barY);
  ctx.lineTo(laX, height * 0.83);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(width * 0.545, height * 0.74);
  ctx.quadraticCurveTo(width * 0.52, height * 0.50, width * 0.59, height * 0.50);
  ctx.quadraticCurveTo(width * 0.635, height * 0.50, width * 0.625, height * 0.62);
  ctx.quadraticCurveTo(width * 0.65, height * 0.50, laX, height * 0.56);
  ctx.stroke();

  const ma2X = width * 0.815;
  ctx.beginPath();
  ctx.moveTo(ma2X, barY);
  ctx.lineTo(ma2X, height * 0.83);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(ma2X, barY);
  ctx.quadraticCurveTo(width * 0.75, height * 0.12, width * 0.66, height * 0.16);
  ctx.stroke();

  ctx.restore();
}

function buildLetterformHeightField() {
  const w = 720;
  const h = 230;
  const off = document.createElement("canvas");
  off.width = w;
  off.height = h;
  const ctx = off.getContext("2d", { willReadFrequently: true });
  ctx.clearRect(0, 0, w, h);

  // Connected "बोलो" word so shirorekha top bar unites all acoustic strokes
  ctx.fillStyle = "#ffffff";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = '600 132px "Kohinoor Devanagari", "Noto Sans Devanagari", "Devanagari Sangam MN", sans-serif';
  ctx.fillText("बोलो", w * 0.5, h * 0.58);

  let data = ctx.getImageData(0, 0, w, h).data;
  let litPixels = 0;
  for (let i = 3; i < data.length; i += 4) {
    if (data[i] > 80) litPixels++;
  }

  if (litPixels < 1400) {
    ctx.clearRect(0, 0, w, h);
    drawArchitecturalBolo(ctx, w, h);
    data = ctx.getImageData(0, 0, w, h).data;
  }

  const field = new Float32Array(COLS * ROWS);
  const padX = 0.09;
  const padY = 0.09;

  for (let row = 0; row < ROWS; row++) {
    const vNorm = padY + (row / (ROWS - 1)) * (1 - padY * 2);
    const py = Math.min(h - 1, Math.max(0, Math.round(vNorm * (h - 1))));
    for (let col = 0; col < COLS; col++) {
      const uNorm = padX + (col / (COLS - 1)) * (1 - padX * 2);
      const px = Math.min(w - 1, Math.max(0, Math.round(uNorm * (w - 1))));
      let sum = 0;
      let n = 0;
      for (let dy = 0; dy <= 1; dy++) {
        for (let dx = 0; dx <= 1; dx++) {
          const sx = Math.min(w - 1, px + dx);
          const sy = Math.min(h - 1, py + dy);
          sum += data[(sy * w + sx) * 4 + 3] / 255;
          n++;
        }
      }
      const val = sum / n;
      field[row * COLS + col] = val > 0.24 ? Math.min(1, (val - 0.14) * 1.16) : 0;
    }
  }
  return field;
}

function drawStaticPosterFrame(posterCanvas, field, focusX) {
  const rect = posterCanvas.parentElement?.getBoundingClientRect();
  const cssW = Math.max(300, Math.round(rect?.width || 680));
  const cssH = Math.max(240, Math.round(rect?.height || 390));
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  posterCanvas.width = Math.round(cssW * dpr);
  posterCanvas.height = Math.round(cssH * dpr);

  const ctx = posterCanvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(dpr, dpr);

  ctx.fillStyle = "#161412";
  ctx.fillRect(0, 0, cssW, cssH);

  const spot = ctx.createRadialGradient(
    cssW * focusX,
    cssH * 0.44,
    10,
    cssW * 0.5,
    cssH * 0.52,
    cssW * 0.65
  );
  spot.addColorStop(0, "rgba(217, 78, 24, 0.18)");
  spot.addColorStop(0.55, "rgba(56, 48, 41, 0.24)");
  spot.addColorStop(1, "rgba(22, 20, 18, 0)");
  ctx.fillStyle = spot;
  ctx.fillRect(0, 0, cssW, cssH);

  const originX = cssW * 0.5;
  const originY = cssH * 0.56;
  const spanW = cssW * 0.80;
  const spanD = cssH * 0.42;
  const maxBarH = cssH * 0.19;
  const barW = Math.max(1.8, (spanW / COLS) * 0.52);

  for (let row = 0; row < ROWS; row++) {
    const nz = row / (ROWS - 1) - 0.5;
    const persp = 1 - nz * 0.15;
    for (let col = 0; col < COLS; col++) {
      const nx = col / (COLS - 1) - 0.5;
      const normX = col / (COLS - 1);
      const mask = field[row * COLS + col];
      const wave = 0.5 + 0.5 * Math.sin(normX * 14.0 + row * 0.32);
      const dist = Math.abs(normX - focusX);
      const focus = Math.exp(-(dist * dist) / (2 * 0.068 * 0.068));

      const amp =
        mask > 0.12
          ? 0.48 + mask * 0.46 + mask * focus * 0.24
          : 0.10 + wave * 0.22 + focus * 0.18;
      const barH = Math.max(3, amp * maxBarH * persp);

      const x = originX + nx * spanW * persp - nz * cssW * 0.02;
      const y = originY + nz * spanD;

      if (mask > 0.15) {
        ctx.fillStyle = focus > 0.24 ? "#e85d22" : "#f0e8dd";
      } else {
        ctx.fillStyle = focus > 0.32 ? "#7a3b20" : wave > 0.65 ? "#4a4139" : "#302a24";
      }

      ctx.fillRect(x - barW * 0.5, y - barH, barW, barH);
    }
  }
}

export function initHeroWaveform() {
  const stage = document.getElementById("hero-waveform-stage");
  const posterCanvas = document.getElementById("hero-waveform-poster");
  const webglCanvas = document.getElementById("hero-waveform-canvas");
  if (!stage || !posterCanvas || !webglCanvas) return null;

  const readoutToken = document.getElementById("hero-wave-token");
  const readoutTime = document.getElementById("hero-wave-time");
  const readoutDetail = document.getElementById("hero-wave-detail");
  const toggleBtn = document.getElementById("hero-wave-toggle");
  const cueButtons = stage.querySelectorAll(".wave-cue-btn[data-cue]");

  const field = buildLetterformHeightField();
  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  const state = {
    activeCue: "nadiyan",
    focusX: CUE_PRESETS.nadiyan.x,
    targetFocusX: CUE_PRESETS.nadiyan.x,
    pointerX: 0,
    pointerY: 0,
    targetPointerX: 0,
    targetPointerY: 0,
    userPaused: false,
    inView: true,
    rafId: 0,
    time: 0,
    lastTs: 0,
    renderer: null,
    scene: null,
    camera: null,
    instanced: null,
    dummy: null,
    colorHelper: null,
    playhead: null,
    threeReady: false,
  };

  function updateReadout(presetKey) {
    const preset = CUE_PRESETS[presetKey] || CUE_PRESETS.nadiyan;
    if (readoutToken) readoutToken.textContent = preset.token;
    if (readoutTime) readoutTime.textContent = preset.timeLabel;
    if (readoutDetail) readoutDetail.textContent = preset.detail;
    cueButtons.forEach((btn) => {
      const selected = btn.dataset.cue === presetKey;
      btn.classList.toggle("is-active", selected);
      btn.setAttribute("aria-pressed", String(selected));
    });
  }

  function setCue(presetKey) {
    const preset = CUE_PRESETS[presetKey] || CUE_PRESETS.nadiyan;
    state.activeCue = presetKey;
    state.targetFocusX = preset.x;
    updateReadout(presetKey);
    if (!state.threeReady) {
      drawStaticPosterFrame(posterCanvas, field, preset.x);
    } else if (state.userPaused || reducedMotionQuery.matches) {
      renderFrame(0);
    }
  }

  cueButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      setCue(btn.dataset.cue || "nadiyan");
    });
  });

  function updateToggleLabel() {
    if (!toggleBtn) return;
    const paused = state.userPaused || reducedMotionQuery.matches;
    toggleBtn.textContent = paused ? "Resume wave" : "Pause wave";
    toggleBtn.setAttribute("aria-pressed", String(paused));
  }

  toggleBtn?.addEventListener("click", () => {
    state.userPaused = !state.userPaused;
    updateToggleLabel();
    if (!state.userPaused && !reducedMotionQuery.matches && state.inView && !document.hidden) {
      startLoop();
    }
  });

  stage.addEventListener("pointermove", (event) => {
    const rect = webglCanvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = (event.clientX - rect.left) / rect.width;
    const ny = (event.clientY - rect.top) / rect.height;
    state.targetPointerX = (nx - 0.5) * 2;
    state.targetPointerY = (ny - 0.5) * 2;
    state.targetFocusX = Math.min(0.94, Math.max(0.06, nx));
    if (state.threeReady && (state.userPaused || reducedMotionQuery.matches)) {
      renderFrame(0);
    }
  });

  stage.addEventListener("pointerleave", () => {
    state.targetPointerX = 0;
    state.targetPointerY = 0;
    state.targetFocusX = (CUE_PRESETS[state.activeCue] || CUE_PRESETS.nadiyan).x;
  });

  updateReadout(state.activeCue);
  updateToggleLabel();
  drawStaticPosterFrame(posterCanvas, field, state.focusX);

  function renderFrame(dt) {
    if (!state.threeReady || !state.renderer || !state.scene || !state.camera) return;

    state.focusX += (state.targetFocusX - state.focusX) * 0.1;
    state.pointerX += (state.targetPointerX - state.pointerX) * 0.08;
    state.pointerY += (state.targetPointerY - state.pointerY) * 0.08;

    if (!state.userPaused && !reducedMotionQuery.matches) {
      state.time += Math.min(dt, 0.05);
    }

    const t = state.time;
    const spacingX = 0.118;
    const spacingZ = 0.136;
    const widthWorld = (COLS - 1) * spacingX;
    const depthWorld = (ROWS - 1) * spacingZ;

    const cFloorLow = state.colorHelper.floorLow;
    const cFloorCrest = state.colorHelper.floorCrest;
    const cFloorFocus = state.colorHelper.floorFocus;
    const cLetter = state.colorHelper.letter;
    const cAccent = state.colorHelper.accent;
    const cWarmTip = state.colorHelper.tip;
    const tempColor = state.colorHelper.temp;

    const dummy = state.dummy;
    let idx = 0;

    for (let row = 0; row < ROWS; row++) {
      const nz = row / (ROWS - 1);
      const zPos = (nz - 0.5) * depthWorld;

      for (let col = 0; col < COLS; col++) {
        const nx = col / (COLS - 1);
        const xPos = (nx - 0.5) * widthWorld;
        const mask = field[row * COLS + col];

        const waveMain = 0.5 + 0.5 * Math.sin(nx * 14.5 - t * 1.45 + Math.cos(nz * 4.2) * 0.85);
        const waveHarmonic = 0.5 + 0.5 * Math.cos(nx * 24.0 + t * 0.9 - nz * 3.5);
        const waveMix = waveMain * 0.68 + waveHarmonic * 0.32;

        const dist = Math.abs(nx - state.focusX);
        const focusPulse = Math.exp(-(dist * dist) / (2 * 0.068 * 0.068));

        let height;
        if (mask > 0.12) {
          // Crisp compact relief keeps "बोलो" strokes open & legible while undulating
          const baseRelief = 0.52 + mask * 0.42;
          const ripple = 0.12 * mask * Math.sin(nx * 18.0 - t * 2.1 + nz * 2.8);
          const focusLift = 0.28 * mask * focusPulse * (0.8 + 0.2 * Math.cos(t * 3.2 - nx * 20.0));
          height = Math.max(0.24, baseRelief + ripple + focusLift);
        } else {
          // Visible acoustic frequency field around the letterforms
          const ripple = 0.11 + 0.24 * waveMix + 0.22 * focusPulse * (0.6 + 0.4 * Math.sin(nz * 8.0 + t * 2.6));
          height = Math.max(0.08, ripple);
        }

        dummy.position.set(xPos, 0, zPos);
        dummy.scale.set(1, height, 1);
        dummy.updateMatrix();
        state.instanced.setMatrixAt(idx, dummy.matrix);

        if (mask > 0.14) {
          tempColor.copy(cLetter).lerp(cWarmTip, Math.min(1, mask * 0.72));
          if (focusPulse > 0.14) {
            tempColor.lerp(cAccent, Math.min(0.95, focusPulse * 1.05));
          }
        } else {
          tempColor.copy(cFloorLow).lerp(cFloorCrest, waveMix * 0.82);
          if (focusPulse > 0.12) {
            tempColor.lerp(cFloorFocus, focusPulse * 0.78);
          }
        }

        state.instanced.setColorAt(idx, tempColor);
        idx++;
      }
    }

    state.instanced.instanceMatrix.needsUpdate = true;
    if (state.instanced.instanceColor) {
      state.instanced.instanceColor.needsUpdate = true;
    }

    if (state.playhead) {
      state.playhead.position.x = (state.focusX - 0.5) * widthWorld;
    }

    // Elevated ~55 deg architectural pitch reveals all Devanagari counters clearly
    const distScale = state.camera.userData.distScale || 1;
    state.camera.position.x = (-0.75 + state.pointerX * 0.8) * distScale;
    state.camera.position.y = (11.1 - state.pointerY * 0.65) * distScale;
    state.camera.position.z = 7.45 * distScale;
    state.camera.lookAt(0, 0.34, 0.05);

    state.renderer.render(state.scene, state.camera);
  }

  function tick(ts) {
    state.rafId = 0;
    if (!state.inView || document.hidden || state.userPaused || reducedMotionQuery.matches) {
      return;
    }
    const dt = state.lastTs ? (ts - state.lastTs) / 1000 : 0.016;
    state.lastTs = ts;
    renderFrame(dt);
    state.rafId = requestAnimationFrame(tick);
  }

  function startLoop() {
    if (!state.threeReady) return;
    if (state.rafId || state.userPaused || reducedMotionQuery.matches || !state.inView || document.hidden) {
      renderFrame(0);
      return;
    }
    state.lastTs = 0;
    state.rafId = requestAnimationFrame(tick);
  }

  function stopLoop() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = 0;
    }
  }

  function syncRendererSize() {
    if (!state.threeReady || !state.renderer || !state.camera) return;
    const rect = webglCanvas.parentElement?.getBoundingClientRect();
    const w = Math.max(300, Math.round(rect?.width || 680));
    const h = Math.max(240, Math.round(rect?.height || 390));
    const aspect = w / h;
    state.camera.aspect = aspect;
    const minDist = 13.4 / (Math.max(aspect, 0.88) * 0.5735);
    const baseDist = Math.hypot(11.1, 7.45);
    state.camera.userData.distScale = Math.max(1, minDist / baseDist);
    state.camera.updateProjectionMatrix();
    state.renderer.setSize(w, h, false);
    renderFrame(0);
  }

  async function mountThree() {
    try {
      const threeUrl = new URL("./vendor/three.module.min.js", import.meta.url).href;
      const THREE = await import(threeUrl);

      const renderer = new THREE.WebGLRenderer({
        canvas: webglCanvas,
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setClearColor(0x161412, 1);
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.12;

      const scene = new THREE.Scene();
      scene.background = new THREE.Color(0x161412);
      scene.fog = new THREE.Fog(0x161412, 20, 40);

      const rect = webglCanvas.parentElement?.getBoundingClientRect();
      const w = Math.max(300, Math.round(rect?.width || 680));
      const h = Math.max(240, Math.round(rect?.height || 390));
      renderer.setSize(w, h, false);

      const camera = new THREE.PerspectiveCamera(32, w / h, 0.5, 65);
      camera.userData.distScale = 1;
      camera.position.set(-0.75, 11.1, 7.45);
      camera.lookAt(0, 0.34, 0.05);

      // Strong overhead key + subtle terracotta rim highlights top letter crowns
      const ambient = new THREE.AmbientLight(0xf6efe6, 0.62);
      scene.add(ambient);

      const keyLight = new THREE.DirectionalLight(0xfff9f2, 2.35);
      keyLight.position.set(-2.5, 12.0, 3.8);
      scene.add(keyLight);

      const rimLight = new THREE.DirectionalLight(0xea580c, 1.15);
      rimLight.position.set(6.0, 3.8, -5.0);
      scene.add(rimLight);

      const plinthGeo = new THREE.BoxGeometry(12.2, 0.14, 4.9);
      const plinthMat = new THREE.MeshStandardMaterial({
        color: 0x1d1a17,
        roughness: 0.85,
        metalness: 0.1,
      });
      const plinth = new THREE.Mesh(plinthGeo, plinthMat);
      plinth.position.y = -0.07;
      scene.add(plinth);

      // Slim beveled acoustic pins with open dark spacing channels
      const finGeo = new THREE.BoxGeometry(0.068, 1.0, 0.088);
      finGeo.translate(0, 0.5, 0);
      const finMat = new THREE.MeshStandardMaterial({
        color: 0xffffff,
        roughness: 0.32,
        metalness: 0.22,
      });
      const instanced = new THREE.InstancedMesh(finGeo, finMat, COLS * ROWS);
      instanced.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      scene.add(instanced);

      const phGeo = new THREE.BoxGeometry(0.044, 0.036, 4.68);
      const phMat = new THREE.MeshBasicMaterial({ color: 0xea580c });
      const playhead = new THREE.Mesh(phGeo, phMat);
      playhead.position.set(0, 0.025, 0);
      scene.add(playhead);

      state.renderer = renderer;
      state.scene = scene;
      state.camera = camera;
      state.instanced = instanced;
      state.playhead = playhead;
      state.dummy = new THREE.Object3D();
      state.colorHelper = {
        floorLow: new THREE.Color(0x2e2823),
        floorCrest: new THREE.Color(0x5b5148),
        floorFocus: new THREE.Color(0x9a431b),
        letter: new THREE.Color(0xe5ddd2),
        accent: new THREE.Color(0xe6561b),
        tip: new THREE.Color(0xfaf6f0),
        temp: new THREE.Color(),
      };
      state.threeReady = true;

      syncRendererSize();
      renderer.compile(scene, camera);
      renderFrame(0);
      const gl = renderer.getContext();
      const programFailed = (renderer.info?.programs || []).some(
        (prog) => prog?.diagnostics && !prog.diagnostics.runnable
      );
      if (!gl || gl.isContextLost() || programFailed) {
        throw new Error("WebGL shader rejected");
      }
      stage.dataset.waveformMode = "webgl";
      if (!state.userPaused && !reducedMotionQuery.matches && state.inView && !document.hidden) {
        startLoop();
      }
    } catch {
      state.threeReady = false;
      stage.dataset.waveformMode = "poster";
      drawStaticPosterFrame(posterCanvas, field, state.focusX);
    }
  }

  const ro = typeof ResizeObserver !== "undefined"
    ? new ResizeObserver(() => {
        if (state.threeReady) syncRendererSize();
        else drawStaticPosterFrame(posterCanvas, field, state.focusX);
      })
    : null;
  ro?.observe(stage);

  const io = typeof IntersectionObserver !== "undefined"
    ? new IntersectionObserver(
        (entries) => {
          const entry = entries[0];
          state.inView = Boolean(entry?.isIntersecting);
          if (state.inView) startLoop();
          else stopLoop();
        },
        { threshold: 0.05 }
      )
    : null;
  io?.observe(stage);

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopLoop();
    else if (state.inView) startLoop();
  });

  if (typeof reducedMotionQuery.addEventListener === "function") {
    reducedMotionQuery.addEventListener("change", () => {
      updateToggleLabel();
      if (reducedMotionQuery.matches) {
        stopLoop();
        renderFrame(0);
      } else if (state.inView && !state.userPaused) {
        startLoop();
      }
    });
  }

  if ("requestIdleCallback" in window) {
    window.requestIdleCallback(() => mountThree(), { timeout: 90 });
  } else {
    setTimeout(() => mountThree(), 12);
  }

  return {
    setActive(isActive) {
      state.inView = isActive;
      if (isActive) {
        syncRendererSize();
        startLoop();
      } else {
        stopLoop();
      }
    },
    setCue,
  };
}
