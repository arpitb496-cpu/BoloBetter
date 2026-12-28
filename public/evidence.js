/* Public, read-only recorded evidence ledger. Filter only existing HTML; no requests or persistence. */
(() => {
  "use strict";
  const view = document.getElementById("view-evidence");
  if (!view) return;
  const filters = [...view.querySelectorAll("[data-evidence-filter]")];
  const cards = [...view.querySelectorAll("[data-evidence-kind]")];
  const count = view.querySelector("#ev-count");
  for (const button of filters) {
    button.addEventListener("click", () => {
      const selection = button.dataset.evidenceFilter;
      let shown = 0;
      for (const filter of filters) filter.setAttribute("aria-pressed", String(filter === button));
      for (const card of cards) {
        const visible = selection === "all" || card.dataset.evidenceKind === selection;
        card.hidden = !visible;
        if (visible) shown++;
      }
      count.textContent = `Showing ${shown} of ${cards.length} session records.`;
    });
  }
})();
