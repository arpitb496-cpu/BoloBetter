"use strict";
/* A private, tab-only editor. The optional server check has a separate form and state. */
function createCaptionStudio({tape, trackName, onGate, getPracticeKit}) {
  const T = CaptionTools;
  const el = id => document.getElementById("make-"+id);
  const audio = el("sound"), pick = el("audio"), srt = el("srt");
  const comparison = el("pair");
  const intro = el("intro").textContent;
  let source = "", duration = 0, audioTicket = 0, textTicket = 0;
  let practice = null, readingAudio = false;
  let loading = false, active = false, selected = 0, stopAt = null, frame = 0;
  let rows = [], original = [], differences = [], rough = false, hasScript = false;
  // 23 formal Sarvam Translate language labels, plus manual-only Other.
  // Labels apply to user-supplied text; they make no claim about live translation.
  const languages = [["as-IN","Assamese"],["bn-IN","Bengali"],["brx-IN","Bodo"],["doi-IN","Dogri"],["en-IN","English"],["gu-IN","Gujarati"],["hi-IN","Hindi"],["kn-IN","Kannada"],["ks-IN","Kashmiri"],["kok-IN","Konkani"],["mai-IN","Maithili"],["ml-IN","Malayalam"],["mni-IN","Manipuri"],["mr-IN","Marathi"],["ne-IN","Nepali"],["or-IN","Odia"],["pa-IN","Punjabi"],["sa-IN","Sanskrit"],["sat-IN","Santali"],["sd-IN","Sindhi"],["ta-IN","Tamil"],["te-IN","Telugu"],["ur-IN","Urdu"],["other","Other (manual)"]];
  const lang = id => el(id+"-lang").value;
  const differentLanguages = () => lang("source") !== lang("target") || lang("source") === "other";
  function setLanguageLabels() {
    const multilingual = differentLanguages();
    el("script-label").textContent = multilingual ? "Original recording script (optional reference)" : "Intended script";
    el("captions-label").textContent = multilingual ? "Translated captions in your chosen subtitle language" : "Existing captions";
    el("copy-label").textContent = multilingual ? "Or paste your translation or timed target SRT" : "Or paste your transcript or SRT";
    el("language-note").textContent = multilingual ? "Bring human or externally translated text. Source and target languages are not compared word by word. Import target SRT for exact timing; plain text gets rough timings." : "Language labels stay in this tab. To edit translated captions, select a different subtitle language. No automatic translation runs here.";
  }
  for (const side of ["source","target"]) {
    el(side+"-lang").replaceChildren(...languages.map(([code,name])=>new Option(name,code)));
    el(side+"-lang").value = "hi-IN";
    el(side+"-lang").addEventListener("change", () => { setLanguageLabels(); status(); });
  }
  setLanguageLabels();
  const click = (id, fn) => el(id).addEventListener("click", fn);
  function status(s = "") {
    el("status").textContent = s;
    el("error").textContent = "";
    el("finish").hidden = true;
  }
  function fail(msg) {
    status();
    el("error").textContent = msg;
    if (active) el("error").focus();
  }
  function check(fn) {
    try { fn(); }
    catch (e) { fail(e instanceof Error && !(e instanceof DOMException) ? e.message : "Could not use this file."); }
  }
  function reels(running) {
    if (active) tape.querySelector("svg").dataset.playing = String(running);
  }
  function cancelRange() {
    stopAt = null;
    cancelAnimationFrame(frame);
    el("play").textContent = "▶ Play cue";
  }
  function stop() {
    cancelRange();
    audio.pause();
    reels(false);
  }
  function monitor() {
    if (stopAt === null) return;
    if (audio.currentTime >= stopAt) {
      const end = stopAt;
      stop();
      audio.currentTime = end;
    } else frame = requestAnimationFrame(monitor);
  }
  audio.addEventListener("playing", () => reels(true));
  audio.addEventListener("pause", () => { if (audio.paused) { cancelRange(); reels(false); } });
  audio.addEventListener("waiting", () => reels(false));
  function unload() {
    audioTicket++;
    readingAudio = false;
    el("origin").textContent = "On this device";
    stop();
    audio.removeAttribute("src");
    audio.load();
    if (source) URL.revokeObjectURL(source);
    source = "";
    duration = 0;
    pick.value = "";
    el("file").textContent = el("duration").textContent = "";
    el("player").hidden = true;
    el("picker").hidden = false;
    if (active) trackName.textContent = "Your recording";
  }
  // Only a blank session can receive the sample. Lock the manual controls until
  // metadata arrives, and ignore late completions after clearing or leaving.
  function finishPractice(note = "") {
    if (practice) clearTimeout(practice.timeout);
    practice = null;
    el("grid").inert = false;
    el("kit-open").disabled = false;
    el("kit-note").textContent = note;
  }
  function practiceFailed() {
    unload();
    finishPractice("Couldn’t open the sample. Download the files below or choose your own audio.");
  }
  click("kit-open", async () => {
    if (practice || !active) return;
    if (source || readingAudio || loading || rows.length || el("script").value || el("copy").value ||
        lang("source") !== "hi-IN" || lang("target") !== "hi-IN") {
      el("kit-note").textContent = "Your session is unchanged. Save any work and clear the session before opening the sample.";
      return;
    }
    status();
    el("kit-open").disabled = true;
    el("grid").inert = true;
    el("kit-note").textContent = "Opening the recorded sample…";
    const request = {timeout:setTimeout(practiceFailed, 15000)};
    practice = request;
    try {
      const kit = await getPracticeKit();
      if (practice !== request) return;
      request.kit = kit;
      // Own this URL so Clear session never revokes the guided demo's player.
      source = URL.createObjectURL(kit.recording);
      audio.src = source;
    } catch {
      if (practice === request) practiceFailed();
    }
  });
  function audioError() {
    if (!source || !audio.error) return;
    if (practice) return practiceFailed();
    if (rows.length) {
      // A decoder can fail after reading metadata. Keep the in-progress edits exportable.
      stop();
      fail("Playback failed. Download your current subtitles before replacing the recording.");
      return;
    }
    unload();
    fail("Cannot play this file. Choose a browser-supported WAV or MP3.");
  }
  audio.addEventListener("error", audioError);
  audio.addEventListener("loadedmetadata", () => {
    if (!source || audio.currentSrc !== source) return;
    duration = Math.round(audio.duration * 1000);
    if (!Number.isSafeInteger(duration) || duration < 100 || duration > 600000) {
      if (practice) return practiceFailed();
      unload();
      fail("Use audio between 0.1 seconds and 10 minutes.");
      return;
    }
    el("duration").textContent = T.stamp(duration).slice(3);
    el("player").hidden = false;
    el("picker").hidden = true;
    if (active) trackName.textContent = "Original take";
    status();
    if (practice) {
      const {script, captions} = practice.kit;
      el("file").textContent = "Meghalaya · Sample";
      el("origin").textContent = "Recorded sample";
      el("script").value = script;
      el("copy").value = captions;
      finishPractice();
      try {
        openEditor();
        el("intro").textContent = "Listen and choose a spelling. A text difference alone can’t prove a pronunciation error.";
        window.scrollTo({top:0, behavior:"instant"});
      } catch {
        reset();
        el("kit-note").textContent = "Couldn’t read the sample captions. Download the files below or choose your own audio.";
      }
    }
  });
  pick.addEventListener("change", async () => {
    const file = pick.files[0];
    if (!file) return;
    unload();
    const ticket = audioTicket;
    if (!/\.(mp3|wav)$/i.test(file.name) || file.size > 25*1024*1024 || file.size < 12)
      return fail("Choose a WAV or MP3 up to 25 MiB.");
    readingAudio = true;
    status("Reading audio on this device…");
    try {
      const header = new Uint8Array(await file.slice(0,12).arrayBuffer());
      if (ticket !== audioTicket) return;
      const head = String.fromCharCode(...header);
      const wav = /\.wav$/i.test(file.name);
      if (wav ? !(head.startsWith("RIFF") && head.endsWith("WAVE"))
              : !(head.startsWith("ID3") || (header[0] === 255 && (header[1] & 0xe0) === 0xe0)))
        return fail("The audio header does not match the file extension.");
      el("file").textContent = file.name;
      source = URL.createObjectURL(file.slice(0,file.size,wav ? "audio/wav" : "audio/mpeg"));
      audio.src = source;
    } catch {
      if (ticket === audioTicket) fail("Cannot read that audio. Choose a local file.");
    } finally {
      if (ticket === audioTicket) readingAudio = false;
    }
  });
  click("change", () => { stop(); pick.click(); });
  function removeSrt() {
    ++textTicket;
    srt.value = "";
    loading = false;
    el("srt-file").textContent = "";
    el("srt-info").hidden = true;
    el("srt-picker").hidden = false;
  }
  click("remove", () => {
    removeSrt();
    el("copy").value = "";
    status();
  });
  srt.addEventListener("change", async () => {
    const file = srt.files[0];
    if (!file) return;
    removeSrt();
    const ticket = textTicket;
    if (!/\.srt$/i.test(file.name) || file.size > 65536 || !file.size)
      return fail("Choose a non-empty UTF-8 .srt file up to 64 KiB.");
    if (el("copy").value.trim() && !confirm("Replace the pasted captions with this file?")) return;
    loading = true;
    status("Reading subtitles…");
    try {
      const raw = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
      if (ticket !== textTicket) return;
      if (!raw.includes("-->")) return fail("Choose a timed SRT file. Paste plain text in the transcript box.");
      el("copy").value = raw;
      el("srt-file").textContent = file.name;
      el("srt-info").hidden = false;
      el("srt-picker").hidden = true;
      status();
    } catch {
      if (ticket === textTicket) fail("Save your SRT as UTF-8 and try again.");
    } finally {
      if (ticket === textTicket) loading = false;
    }
  });
  // A truncated paste could silently drop the end of a script or SRT.
  for (const id of ["script", "copy", "text"]) {
    const field = el(id);
    field.addEventListener("paste", e => {
      const pasted = e.clipboardData?.getData("text/plain") || "";
      const kept = field.value.length - (field.selectionEnd - field.selectionStart);
      if (pasted.length + kept > field.maxLength) {
        e.preventDefault();
        fail("Paste a shorter excerpt. The limit here is " + field.maxLength + " characters.");
      }
    });
  }
  el("copy").addEventListener("input", () => { removeSrt(); status(); });
  function renderWords(target, tokens) {
    target.replaceChildren();
    for (const word of tokens) {
      const span = document.createElement(word.diff ? "mark" : "span");
      span.textContent = word.text;
      target.append(span, " ");
    }
    if (!tokens.length) target.textContent = "—";
  }
  function setCompare() {
    const data = differences[selected];
    comparison.hidden = !data;
    if (!data) return;
    renderWords(el("reference"),data.script);
    renderWords(el("original"),data.caption);
    el("use").disabled = !data.script.length || !data.changes;
    el("mismatch").disabled = !differences.some((d,i) => d.changes && i !== selected);
  }
  function render(i) {
    stop();
    selected = i;
    const row = rows[i];
    el("list").value = String(i);
    el("prev").disabled = i === 0;
    el("next").disabled = i === rows.length-1;
    el("text").value = row.text;
    el("in").value = T.stamp(row.start);
    el("out").value = T.stamp(row.end);
    el("summary").textContent = hasScript
      ? "Source cues with differences · " + differences.filter(x=>x.changes).length + " of " + rows.length
      : differentLanguages() ? "Manual multilingual review · No word-error comparison" : "Manual review by ear";
    setCompare();
    if (!audio.error) audio.currentTime = row.start/1000;
    status();
  }
  function save() {
    const next = {text:T.clean(el("text").value,800),start:T.parseTime(el("in").value),end:T.parseTime(el("out").value)};
    const candidate = rows.slice();
    candidate[selected] = next;
    T.validate(candidate,duration);
    rows = candidate;
  }
  function dirty() {
    return rows.some((r,i)=>r.text!==original[i].text || r.start!==original[i].start || r.end!==original[i].end) ||
      (rows.length && (el("text").value!==rows[selected].text || el("in").value!==T.stamp(rows[selected].start)
        || el("out").value!==T.stamp(rows[selected].end)));
  }
  function closeEditor() {
    stop();
    rows = []; original = []; differences = [];
    el("list").replaceChildren();
    el("summary").textContent = el("timing").textContent = "";
    el("reference").replaceChildren();
    el("original").replaceChildren();
    for (const field of ["text","in","out"]) el(field).value = "";
    el("editor").hidden = true;
    el("setup").hidden = false;
    el("change").hidden = false;
    el("title").firstChild.textContent = "Check my captions";
    el("intro").textContent = intro;
    status();
  }
  function reset() {
    finishPractice();
    closeEditor();
    unload();
    removeSrt();
    el("copy").value = el("script").value = "";
    el("source-lang").value = el("target-lang").value = "hi-IN";
    setLanguageLabels();
  }
  function clear() {
    if ((source || rows.length || el("copy").value || el("script").value)
        && !confirm("Clear this recording, source text and all caption edits?")) return;
    reset();
    pick.focus();
  }
  click("clear", clear);
  click("new", clear);
  click("continue", () => { status(); el("text").focus(); });
  click("back", () => {
    if (dirty() && !confirm("Return to the source and discard your cue edits?")) return;
    closeEditor();
    el("script").focus();
  });
  function openEditor() {
    if (!duration) return fail("Choose a playable recording first.");
    if (loading) return fail("Wait for the SRT file to finish loading.");
    const raw = el("copy").value.trim(), script = T.clean(el("script").value);
    if (differentLanguages() && !raw) return fail("Provide your translated captions as text or SRT. No automatic translation is run.");
    if (!raw && !script) return fail("Paste your script or provide existing captions.");
    rough = !raw.includes("-->");
    if (rough && /\d{1,2}:\d\d:\d\d[,.]\d+/.test(raw))
      return fail("Check the SRT time separator. Use --> between start and end.");
    const parsed = rough ? T.draft(raw || script,duration) : T.parseSrt(raw,duration);
    hasScript = !differentLanguages() && Boolean(raw && script);
    differences = hasScript ? T.compare(script,parsed) : [];
    original = parsed;
    rows = parsed.slice();
    const first = differences.findIndex(d => d.changes);
    el("list").replaceChildren(...rows.map((_,i) =>
      new Option("Cue " + (i+1) + " / " + rows.length + (differences[i]?.changes ? " •" : ""), String(i))));
    el("title").firstChild.textContent = "Review by ear";
    el("intro").textContent = hasScript
      ? "Highlights show where your texts differ. Listen before changing the subtitle."
      : differentLanguages() ? "Review your supplied target-language captions against the original audio. No automatic translation or word-error comparison is running." : "Play each cue and edit the subtitle. No speech recognition is running.";
    el("timing").textContent = rough
      ? "Draft timing · Evenly spaced, not speech-aligned. Adjust by ear before export."
      : "Imported SRT timing · Stays unchanged unless you edit it.";
    el("editor").hidden = false;
    el("setup").hidden = true;
    el("change").hidden = true;
    render(Math.max(0,first));
    el("play").focus();
  }
  click("start", () => check(openEditor));
  function go(i) {
    el("list").value = String(selected);
    if (i < 0 || i >= rows.length) return;
    check(() => { save(); render(i); });
  }
  click("next", () => go(selected+1));
  click("prev", () => go(selected-1));
  el("list").addEventListener("change", () => go(Number(el("list").value)));
  click("mismatch", () => {
    for (let n=1;n<rows.length;n++) {
      const i=(selected+n)%rows.length;
      if (differences[i]?.changes) return go(i);
    }
  });
  click("use", () => {
    const wording = differences[selected].script.map(w=>w.text).join(" ");
    if (wording.length>800) return fail("This alignment is too long. Edit this cue by hand.");
    el("text").value = wording;
    el("text").focus();
    status();
  });
  click("restore", () => check(() => {
    const candidate = rows.slice();
    candidate[selected] = original[selected];
    T.validate(candidate,duration);
    rows = candidate;
    render(selected);
  }));
  for (const id of ["in","out"]) {
    click(id+"-now", () => {
      el(id).value = T.stamp(Math.round(audio.currentTime*1000));
      status();
    });
  }
  for (const id of ["in","out","text"]) el(id).addEventListener("input", () => status());
  click("play", () => check(() => {
    if (stopAt !== null) return stop();
    if (audio.error) return fail("Playback failed. Download your edits before replacing the recording.");
    save();
    const row = rows[selected];
    stop();
    audio.currentTime = row.start/1000;
    stopAt = row.end/1000;
    el("play").textContent = "Ⅱ Pause cue";
    frame = requestAnimationFrame(monitor);
    const ticket = audioTicket;
    audio.play().catch(err => {
      if (ticket === audioTicket && stopAt !== null && err.name !== "AbortError") {
        stop();
        fail("Cannot play this cue. Use the recording controls.");
      }
    });
  }));
  function download(text, name, type) {
    const link=document.createElement("a");
    link.href=URL.createObjectURL(new Blob([text],{type}));
    link.download=name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href),3000);
  }
  click("download", () => check(() => {
    save();
    download(T.serialize(rows,duration),rough?"captions-draft.srt":"captions.srt","application/x-subrip;charset=utf-8");
    status(rough ? "Draft download started. Check the timing in your video editor." : "Subtitle download started.");
    el("finish").hidden = false;
    el("continue").focus();
  }));
  click("report", () => check(() => {
    save();
    const report = {
      source:"browser-local", transcription:false, automatic_translation:false, audio_ms:duration,
      recording_language:lang("source"), subtitle_language:lang("target"),
      initial_timing:rough?"even draft":"imported", cues:rows.length,
      original_text_differences:hasScript ? differences.reduce((n,d)=>n+d.changes,0) : null,
      edited_cues:rows.filter((r,i)=>r.text!==original[i].text).length,
      retimed_cues:rows.filter((r,i)=>r.start!==original[i].start||r.end!==original[i].end).length
    };
    download(JSON.stringify(report,null,2),"caption-review.json","application/json");
    status("Summary downloaded. Contains review statistics only.");
  }));
  click("gate", onGate);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", reset);
  reset();
  return {
    show(visible) {
      if (!visible && practice) reset();
      if (!visible && active) stop();
      active = visible;
      if (active) {
        el("tape").append(tape);
        trackName.textContent = duration ? "Original take" : "Your recording";
      }
    }
  };
}
