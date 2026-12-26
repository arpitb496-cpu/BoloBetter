// The controlled example never changes the saved spelling review.
function createGuide({ fixture, getAudio }) {
  const get = (id) => document.getElementById(id);
  const menu = get("toolbox");
  const start = get("start-screen");
  const tour = get("tour");
  const player = get("tour-player");
  const main = get("tour-next");
  const replay = get("tour-replay");
  const options = get("word-options");
  const status = get("play-status");
  const message = get("tour-message");
  const title = get("tour-title");
  const inputs = [...options.querySelectorAll("input")];
  const steps = [...tour.querySelectorAll("li")];
  const caption = get("tour-caption");
  const wave = tour.querySelector("canvas");
  let sample, words, issue, from, to, step = 0, played = false;
  let epoch = 0, frame = 0;
  const choice = () => inputs.find((input) => input.checked)?.value;

  document.addEventListener("click", (event) => {
    if (!menu.querySelector("summary").contains(event.target)) menu.open = false;
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu.open) {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });
  menu.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !menu.contains(event.relatedTarget)) menu.open = false;
  });

  let failsafe;
  function stop() {
    clearTimeout(failsafe);
    cancelAnimationFrame(frame);
    player.pause();
    caption.querySelector(".reading")?.classList.remove("reading");
    tour.classList.remove("listening");
  }

  function leave() {
    epoch++;
    stop();
    step = 0;
    start.hidden = false;
    tour.hidden = true;
    player.removeAttribute("src");
    player.load();
    sample = null;
    get("try-demo-btn").disabled = false;
    replay.disabled = false;
  }

  function showSentence() {
    caption.replaceChildren();
    words.forEach((word, index) => {
      if (index) caption.append(" ");
      const el = document.createElement("span");
      const match = word.start === issue.start;
      el.textContent = match && choice() !== "recording" ? issue.intended : word.text;
      if (match) el.className = "chosen-word";
      caption.append(el);
    });
  }

  function showStep(n) {
    stop();
    epoch++;
    step = n;
    message.textContent = "";
    steps.forEach((item, index) => {
      if (index === n - 1) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
      item.classList.toggle("complete", index < n - 1);
      item.querySelector("span").textContent = index < n - 1 ? "✓" : String(index + 1);
    });
    get("listen-panel").hidden = n !== 1;
    options.hidden = n !== 2;
    get("file-panel").hidden = n !== 3;
    get("tour-back").disabled = false;
    main.disabled = n === 2 && !choice();
    replay.disabled = false;
    replay.hidden = n === 3 || (n === 1 && !played);
    title.textContent = ["Listen to the sample", "Fast or slow?", "Your subtitles are ready"][n - 1];
    get("tour-hint").textContent = [
      "We changed one word in this script. Listen for what the narrator actually says.",
      "The recording says “fast” but the draft says “slowly”. Which word should viewers see?",
      "Import this SRT subtitle file into your video editor to add timed captions."
    ][n - 1];
    main.textContent = [played ? "Review the caption →" : "▶  Play sample", "Continue →", "Download subtitles"][n - 1];
    status.textContent = played ? "Played" : "2 sec";
    if (n === 3) {
      const count = sample.recording_srt.split(" --> ").length - 1;
      if (choice() === "script") {
        title.textContent = "You kept the script wording";
        message.textContent = "The subtitle still says “slowly” while the recording says “fast”. Go back to change it.";
      }
      get("file-info").textContent = count + " captions · Original timing preserved";
    }
    showSentence();
    title.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function finished() {
    stop();
    played = true;
    status.textContent = "Played";
    get("listen-panel").style.setProperty("--played", "100%");
    main.disabled = step === 2 && !choice();
    if (step === 1) main.textContent = "Review the caption →";
    replay.hidden = false;
    replay.disabled = false;
  }

  function cannotPlay() {
    if (!step) return;
    epoch++;
    showStep(step);
    message.textContent = "The sample couldn’t play. Try again or read the caption.";
    replay.hidden = false;
    if (step === 1) main.textContent = "Review the caption →";
  }

  async function play() {
    const token = ++epoch;
    const current = step;
    stop();
    message.textContent = "";
    main.disabled = replay.disabled = true;
    clearTimeout(failsafe);
    failsafe = setTimeout(() => cannotPlay(), 8000);
    if (current === 1) main.textContent = "Playing…";
    try {
      player.currentTime = from;
      await player.play();
      if (token !== epoch || step !== current) return;
      tour.classList.add("listening");
      const tick = () => {
        if (token !== epoch || current !== step) return;
        const t = player.currentTime;
        if (t >= to || player.ended) return finished();
        if (status.textContent !== "Playing") status.textContent = "Playing";
        get("listen-panel").style.setProperty("--played", Math.max(0, 100 * (t - from) / (to - from)) + "%");
        words.forEach((word, i) => caption.children[i].classList.toggle("reading", t >= word.start && t < word.end));
        frame = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      if (token !== epoch || current !== step) return;
      cannotPlay();
    }
  }

  get("try-demo-btn").addEventListener("click", async (event) => {
    const token = ++epoch;
    const btn = event.currentTarget;
    btn.disabled = true;
    try {
      const response = await fetch(fixture);
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (token !== epoch) return;
      const src = await getAudio();
      if (!src || token !== epoch) return;
      sample = data;
      ({ issue, from, to, words } = data);
      inputs.forEach((input) => { input.checked = false; });
      played = false;
      player.src = src;
      player.playbackRate = 1;
      get("listen-panel").style.setProperty("--played", "0%");
      wave.hidden = false;
      wave.parentElement.hidden = true;
      drawPhrase(wave, data, () => fetch(src).then((r) => r.arrayBuffer()), issue.start, issue.end, from, to);
      start.hidden = true;
      tour.hidden = false;
      showStep(1);
    } catch {
      showError("Couldn’t open the recorded example. Please reload this page.");
    } finally {
      btn.disabled = false;
    }
  });

  options.addEventListener("change", () => {
    main.disabled = !player.paused;
    showSentence();
  });
  replay.addEventListener("click", play);
  get("tour-back").addEventListener("click", () => {
    if (step > 1) showStep(step - 1);
    else {
      leave();
      get("try-demo-btn").focus();
    }
  });
  main.addEventListener("click", async () => {
    if (step === 1) {
      if (played || message.textContent) showStep(2);
      else await play();
    } else if (step === 2 && choice()) {
      showStep(3);
    } else if (step === 3) {
      const match = choice() === "recording";
      const srt = match ? sample.recording_srt : sample.draft_srt;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([srt], { type: "application/x-subrip;charset=utf-8" }));
      link.download = match ? "meghalaya-reviewed.srt" : "meghalaya-script-draft.srt";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(link.href);
      message.textContent = match ? "Download started. Look for meghalaya-reviewed.srt in your downloads." :
        "Script draft downloaded. It still differs from the recording.";
    }
  });
  return { leave };
}
