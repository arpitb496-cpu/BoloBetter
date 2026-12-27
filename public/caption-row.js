// The editor shortens times only for display. Exports always use the original SRT strings.
function createCaptionRow(cue, options) {
  const row = document.createElement("div");
  row.className = "cs-cue-row";
  const add = (parent, tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;
    parent.appendChild(node);
    return node;
  };

  const meta = add(row, "div", "cs-cue-meta");
  const number = String(cue.index).padStart(2, "0");
  add(meta, "span", "cs-cue-index", number);
  const compact = time => time.replace(/^00:/, "").replace(",", ".");
  const timing = add(meta, "span", "cs-cue-time", compact(cue.start_srt) + " → " + compact(cue.end_srt));
  timing.title = cue.start_srt + " --> " + cue.end_srt;
  const ids = cue.source_cue_indices || [];
  if (options.sentence && ids.length) {
    const source = ids.length === 1 ? "Source cue " + ids[0] : "Source cues " + ids[0] + "–" + ids[ids.length - 1];
    add(meta, "span", "cs-cue-source", source);
  }
  if (cue.is_edited) add(meta, "span", "cs-cue-edited", "Edited");

  const original = add(row, "div", "cs-original");
  add(original, "span", "cs-mobile-label", options.sourceLabel);
  const source = add(original, "div", "cs-cue-orig", cue.original_text);
  source.id = "cs-source-" + cue.index;
  source.lang = options.sourceLang;
  source.dir = "auto";
  if (options.note) {
    const note = add(original, "div", "cs-note", options.note);
    note.id = "cs-note-" + cue.index;
  }

  const edit = add(row, "div", "cs-translation");
  const label = add(edit, "label", "cs-mobile-label", options.targetLabel + " · Editable");
  const field = add(edit, "div", "cs-field");
  field.lang = options.targetLang;
  const input = add(field, "textarea", "cs-cue-input");
  input.id = "cs-translation-" + cue.index;
  label.htmlFor = input.id;
  input.lang = options.targetLang;
  input.dir = "auto";
  input.value = cue.translated_text;
  input.dataset.cueIndex = String(cue.index);
  input.setAttribute("aria-label", options.label);
  input.setAttribute("aria-describedby", source.id + (options.note ? " cs-note-" + cue.index : ""));
  // Mirror wrapping in browsers without content-sized textareas, including after resize.
  if (!CSS.supports("field-sizing", "content")) field.dataset.mirror = input.value;
  input.addEventListener("input", () => {
    if (field.hasAttribute("data-mirror")) field.dataset.mirror = input.value;
    options.onEdit(input.value);
  });
  return row;
}
