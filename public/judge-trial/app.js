"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const API = "/api/judge_trial";
  const MAX_BYTES = 320044;
  const fields = $("trial-fields");
  const audioInput = $("audio-file");
  const script = $("intended-script");
  const code = $("access-code");
  const audioPreview = $("audio-preview");
  let available = false;
  let attempted = false;
  let selected = null;
  let previewUrl = null;
  let fileVersion = 0;
  let result = null;
  let submitController = null;
  let disposed = false;

  function setStatus(state, title, message, stamp) {
    $("status-panel").dataset.status = state;
    $("status-title").textContent = title;
    $("status-message").textContent = message;
    $("status-stamp").textContent = stamp;
  }

  function showMessage(message) {
    $("form-message").hidden = !message;
    $("form-message").textContent = message || "";
  }

  function clearPreview() {
    audioPreview.pause();
    audioPreview.removeAttribute("src");
    audioPreview.load();
    audioPreview.hidden = true;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    selected = null;
  }

  // Validate the exact 44-byte RIFF structure; never decode/re-encode or send an
  // unsupported container. The server repeats all checks independently.
  function validWav(buffer) {
    const byteLength = buffer.byteLength;
    if (byteLength < 32044 || byteLength > MAX_BYTES) return false;
    const v = new DataView(buffer);
    const word = (offset, text) => Array.from(text).every((c, i) => v.getUint8(offset + i) === c.charCodeAt(0));
    return word(0, "RIFF") && v.getUint32(4, true) === byteLength - 8 &&
      word(8, "WAVE") && word(12, "fmt ") && v.getUint32(16, true) === 16 &&
      v.getUint16(20, true) === 1 && v.getUint16(22, true) === 1 &&
      v.getUint32(24, true) === 16000 && v.getUint32(28, true) === 32000 &&
      v.getUint16(32, true) === 2 && v.getUint16(34, true) === 16 &&
      word(36, "data") && v.getUint32(40, true) === byteLength - 44 &&
      (byteLength - 44) % 2 === 0 && (byteLength - 44) / 32000 >= 1 &&
      (byteLength - 44) / 32000 <= 10;
  }

  function encodeWav(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 8192) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    }
    return btoa(binary);
  }

  async function getAvailability() {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(API, { method: "GET", cache: "no-store", credentials: "same-origin", signal: controller.signal });
      if (!response.ok) throw new Error("Status unavailable");
      const state = await response.json();
      if (disposed) return;
      if (state.enabled === true && state.status === "available" &&
          state.max_audio_seconds === 10 && state.max_script_chars === 250) {
        available = true;
        fields.disabled = false;
        setStatus("available", "An invitation can be checked.", "Enter the private code and a permissioned short recording. One authorized attempt only.", "Invite only");
      } else if (state.status === "disabled" || state.enabled === false) {
        setStatus("disabled", "The automatic trial is off.", "No recording can be sent. The recorded demos and browser-local editor remain available.", "Disabled");
      } else if (state.status === "exhausted") {
        setStatus("exhausted", "This campaign allowance is spent.", "No new requests are accepted. Use the recorded examples or manual editor.", "Exhausted");
      } else {
        setStatus("unavailable", "The trial is not available.", "No recording can be sent until a fresh approved campaign is ready.", "Unavailable");
      }
    } catch {
      if (disposed) return;
      setStatus("unavailable", "Availability could not be verified.", "No recording or script was sent. The automatic trial remains locked.", "Unavailable");
    } finally {
      clearTimeout(timer);
    }
  }

  audioInput.addEventListener("change", async () => {
    if (!available || attempted) return;
    const version = ++fileVersion;
    clearPreview();
    $("consent").checked = false;
    $("rights-confirmed").checked = false;
    showMessage("");
    const file = audioInput.files[0];
    if (!file) {
      $("audio-info").textContent = "No recording selected.";
      return;
    }
    if (!/\.wav$/i.test(file.name) || file.size < 32044 || file.size > MAX_BYTES) {
      audioInput.value = "";
      $("audio-info").textContent = "No recording selected.";
      showMessage("Choose a canonical PCM16 mono 16 kHz WAV lasting 1–10 seconds.");
      return;
    }
    $("audio-info").textContent = "Checking the WAV header…";
    try {
      const buffer = await file.arrayBuffer();
      if (version !== fileVersion || attempted) return;
      if (!validWav(buffer)) throw new Error("Invalid WAV");
      selected = buffer;
      previewUrl = URL.createObjectURL(new Blob([buffer], { type: "audio/wav" }));
      audioPreview.src = previewUrl;
      audioPreview.hidden = false;
      $("audio-info").textContent = ((buffer.byteLength - 44) / 32000).toFixed(2) + " s · Valid PCM16 mono 16 kHz WAV";
    } catch {
      if (version !== fileVersion || attempted) return;
      audioInput.value = "";
      $("audio-info").textContent = "No recording selected.";
      showMessage("This file is not a supported canonical PCM16 mono 16 kHz WAV. No file was sent.");
    }
  });

  script.addEventListener("input", () => {
    $("script-count").textContent = script.value.length + " / 250";
  });

  function validResult(value) {
    if (!value || !["completed", "stt_only"].includes(value.status) ||
        value.stt_calls !== 1 || typeof value.observed_text !== "string" ||
        !value.observed_text.trim() || typeof value.source_srt !== "string" ||
        !value.source_srt.trim()) return false;
    if (value.status === "completed") {
      return value.translation_calls === 1 && typeof value.translated_text === "string" &&
        !!value.translated_text.trim() && typeof value.target_srt === "string" &&
        !!value.target_srt.trim();
    }
    return value.translation_calls === 0 || value.translation_calls === 1;
  }

  $("trial-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!available || attempted || fields.disabled) return;
    if (!selected || !validWav(selected)) return showMessage("Select a valid WAV recording first.");
    const intended = script.value.trim();
    const invite = code.value.trim();
    if (!intended || Array.from(intended).length > 250) return showMessage("Enter the intended Hindi script (1–250 characters).");
    if (!invite || invite.length > 256) return showMessage("Enter the invitation code.");
    if (!$("consent").checked || !$("rights-confirmed").checked) return showMessage("Confirm recording rights and processing consent.");
    audioPreview.pause();
    attempted = true;
    available = false;
    fields.disabled = true;
    code.value = "";
    showMessage("");
    setStatus("attempted", "Processing one authorized attempt…", "The trial cannot retry this submission. Please wait for its actual response.", "Working");
    const controller = new AbortController();
    submitController = controller;
    const timer = setTimeout(() => controller.abort(), 40000);
    try {
      const response = await fetch(API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        cache: "no-store",
        signal: controller.signal,
        body: JSON.stringify({
          audio_base64: encodeWav(selected),
          intended_script: intended,
          source_language_code: "hi-IN",
          target_language_code: "ta-IN",
          access_code: invite,
          consent: true,
          rights_confirmed: true
        })
      });
      const value = await response.json();
      if (disposed) return;
      if (!response.ok || !validResult(value)) {
        const reason = value && typeof value.message === "string" ? value.message.slice(0, 300) : "A verified result was not returned.";
        setStatus("attempted", "No verified result to show.", reason + " This page will not retry; the campaign may already have consumed its allowance.", "Stopped");
        return;
      }
      result = value;
      $("reference-text").textContent = intended;
      $("observed-text").textContent = result.observed_text;
      $("translated-text").textContent = value.status === "completed" ? result.translated_text : "";
      $("translation-result").hidden = value.status !== "completed";
      $("result-notice").textContent = typeof value.notice === "string" && value.notice.trim() ? value.notice :
        "Machine-generated draft: listen to the source recording and review text and timing before publishing.";
      $("call-count").textContent = "Reported attempts: speech recognition " + result.stt_calls + " · translation " + result.translation_calls;
      $("results").hidden = false;
      setStatus("attempted", value.status === "completed" ? "The two-step trial returned a result." : "Speech result only — no translation returned.", "The campaign is now locked for this page. Review the actual response below; no automatic retry.", "Finished");
      $("results-title").focus();
    } catch {
      if (disposed) return;
      setStatus("attempted", "The outcome could not be verified.", "The connection or response was interrupted. The campaign may have consumed its allowance; this page will not retry.", "Stopped");
    } finally {
      clearTimeout(timer);
      submitController = null;
      code.value = "";
    }
  });

  function download(text, filename) {
    if (typeof text !== "string" || !text.trim()) return;
    const url = URL.createObjectURL(new Blob([text], { type: "application/x-subrip;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  $("download-source").addEventListener("click", () => {
    if (result) download(result.source_srt, "bolobetter-hindi-draft.srt");
  });
  $("download-target").addEventListener("click", () => {
    if (result && result.status === "completed") download(result.target_srt, "bolobetter-tamil-draft.srt");
  });
  function clearSession() {
    ++fileVersion;
    clearPreview();
    result = null;
    audioInput.value = "";
    script.value = "";
    code.value = "";
    $("script-count").textContent = "0 / 250";
    $("audio-info").textContent = "No recording selected.";
    $("consent").checked = false;
    $("rights-confirmed").checked = false;
    $("reference-text").textContent = "";
    $("observed-text").textContent = "";
    $("translated-text").textContent = "";
    $("result-notice").textContent = "";
    $("call-count").textContent = "";
    $("results").hidden = true;
    showMessage("");
  }
  $("clear-result").addEventListener("click", () => {
    clearSession();
    $("status-title").focus();
  });
  window.addEventListener("pagehide", () => {
    disposed = true;
    submitController?.abort();
    clearSession();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      available = false;
      attempted = true;
      fields.disabled = true;
      setStatus("unavailable", "This session was cleared.", "Return to the Listening Room. No automatic check is made.", "Locked");
    }
  });
  getAvailability();
})();
