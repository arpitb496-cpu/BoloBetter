/* Pure, bounded text and timing operations. No audio inference or network I/O. */
const CaptionTools = (() => {
  "use strict";
  const MAX_TEXT = 24000, MAX_WORDS = 1800, MAX_CUES = 300, MAX_LINE = 800;
  function clean(raw, max = MAX_TEXT) {
    const text = raw.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim();
    if (text.length > max) throw Error("Shorten the text to " + max + " characters.");
    if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufffd]/u.test(text))
      throw Error("Remove control characters and use UTF-8 plain text.");
    if (/[<>]/.test(text)) throw Error("Use plain text without markup or angle brackets.");
    return text;
  }
  function words(text) {
    const list = text.match(/\S+/gu) || [];
    if (list.length > MAX_WORDS) throw Error("Use up to 1,800 words per track.");
    return list;
  }
  function stamp(ms) {
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    return pad(Math.floor(ms / 3600000)) + ":" + pad(Math.floor(ms / 60000) % 60) + ":" +
      pad(Math.floor(ms / 1000) % 60) + "," + pad(ms % 1000, 3);
  }
  function parseTime(value) {
    const match = /^(\d{2}):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(value.trim());
    if (!match) throw Error("Use HH:MM:SS,mmm for each time.");
    return ((+match[1] * 60 + +match[2]) * 60 + +match[3]) * 1000 + +match[4];
  }
  function validate(cues, duration) {
    if (!Number.isSafeInteger(duration) || duration < 100 || duration > 600000)
      throw Error("Use audio between 0.1 seconds and 10 minutes.");
    if (!cues.length || cues.length > MAX_CUES) throw Error("Use 1 to 300 cues.");
    let last = 0;
    cues.forEach(({start, end, text}, i) => {
      const prefix = "Cue " + (i + 1) + " · ";
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 0 || end < 0)
        throw Error(prefix + "Use non-negative start and end times in HH:MM:SS,mmm format.");
      if (end <= start)
        throw Error(prefix + "End " + stamp(end) + " must be after start " + stamp(start) + ".");
      if (start < last)
        throw Error(prefix + "Timing overlap: starts " + stamp(start) + " before cue " + i +
          " ends " + stamp(last) + ". Keep the cues in order without overlap.");
      if (end > duration)
        throw Error(prefix + "End " + stamp(end) + " exceeds recording duration " + stamp(duration) +
          ". Choose the matching audio or adjust the timing explicitly; no captions were truncated.");
      if (!clean(text, MAX_LINE) || /\n\s*\n/.test(text))
        throw Error(prefix + "Add a caption without blank lines.");
      last = end;
    });
    words(clean(cues.map(c => c.text).join("\n")));
  }
  function parseSrt(raw, duration) {
    if (raw.length > 65536 || new TextEncoder().encode(raw).length > 65536) throw Error("SRT is too large. Use up to 64 KB.");
    const blocks = raw.replace(/^\uFEFF/, "").trim().replace(/\r\n?/g, "\n").split(/\n[ \t]*\n+/);
    const cues = blocks.map((block, i) => {
      const lines = block.trim().split("\n");
      if (/^\d+$/.test(lines[0].trim())) lines.shift();
      const pair = (lines.shift() || "").split("-->");
      if (pair.length !== 2 || lines.some(line => line.includes("-->")))
        throw Error("Check SRT cue " + (i + 1) + ". Put a blank line between cues.");
      return {start:parseTime(pair[0]), end:parseTime(pair[1]), text:clean(lines.join("\n"), MAX_LINE)};
    });
    validate(cues, duration);
    return cues;
  }
  function draft(raw, duration) {
    const lines = [];
    for (const line of clean(raw).split("\n")) {
      let part = "";
      for (const token of words(line)) {
        if (part && part.length + 1 + token.length > 78) {
          lines.push(part);
          part = "";
        }
        part += (part ? " " : "") + token;
      }
      if (part) lines.push(part);
    }
    if (duration < lines.length * 100) throw Error("Too many lines for this clip. Combine some lines.");
    const cues = lines.map((text,i) => ({text, start:Math.round(i * duration / lines.length),
      end:Math.round((i + 1) * duration / lines.length)}));
    validate(cues,duration);
    return cues;
  }
  // One edit-distance alignment across all cues. Boundaries do not count as changes.
  // A script-only word belongs to the following cue (last cue for a trailing omission).
  function compare(script, cues) {
    const a = words(clean(script));
    const refs = cues.flatMap((c, index) => words(c.text).map(word => ({word, index})));
    if (refs.length > MAX_WORDS) throw Error("Use up to 1,800 words per track.");
    const b = refs.map(r => r.word);
    const left = a.map(s => s.normalize("NFC")), right = b.map(s => s.normalize("NFC"));
    const stride = b.length + 1;
    const cost = new Uint16Array((a.length + 1) * stride);
    for (let j=0; j<=b.length; j++) cost[j]=j;
    for (let i=1; i<=a.length; i++) {
      cost[i*stride]=i;
      for (let j=1; j<=b.length; j++) {
        const k=i*stride+j;
        cost[k]=Math.min(cost[k-1]+1, cost[k-stride]+1,
          cost[k-stride-1]+Number(left[i-1] !== right[j-1]));
      }
    }
    if (!refs.length) throw Error("Supply captions before comparing.");
    const result = cues.map(() => ({script:[], caption:[], changes:0}));
    let i=a.length, j=b.length;
    while (i || j) {
      const k=i*stride+j, same = i && j && left[i-1] === right[j-1];
      const both = i && j && cost[k] === cost[k-stride-1] + (same ? 0 : 1);
      const onlyScript = !both && i && cost[k] === cost[k-stride]+1;
      const target = result[refs[onlyScript ? Math.min(j, b.length-1) : j-1].index];
      if (!same) target.changes++;
      if (both || onlyScript) target.script.push({text:a[--i], diff:!same});
      if (!onlyScript) target.caption.push({text:b[--j], diff:!same});
    }
    for (const item of result) { item.script.reverse(); item.caption.reverse(); }
    return result;
  }
  function serialize(cues, duration) {
    validate(cues,duration);
    return cues.map((c,i) => (i+1)+"\n"+stamp(c.start)+" --> "+stamp(c.end)+"\n"+clean(c.text, MAX_LINE)).join("\n\n")+"\n";
  }
  return {stamp, parseTime, clean, parseSrt, draft, compare, validate, serialize};
})();
