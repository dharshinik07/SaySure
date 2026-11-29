/* Step 6: "What you owe" timeline: recurring, fixed dates, and if-something-happens. */
(() => {
  "use strict";
  const GROUPS = [
    ["recurring", "Again and again"],
    ["dated", "On a fixed date"],
    ["triggers", "Only if something happens"],
  ];

  function item(it, { esc, citeChip }) {
    return `<li>
      ${it.when ? `<span class="when">${esc(it.when)}</span><br>` : ""}
      <span>${it.who ? `${esc(it.who)}: ` : ""}${esc(it.what)}</span>${it.amount ? ` <span class="amount">${esc(it.amount)}</span>` : ""}${citeChip(it.clause, it.page)}
      ${it.penalty ? `<br><span class="sub">If not done: ${esc(it.penalty)}</span>` : ""}
    </li>`;
  }

  window.Timeline = {
    render(panel, state, helpers) {
      const tl = state.timeline;
      if (!tl) {
        panel.innerHTML = `<p class="empty">No payments or duties were found. Check the Clauses tab.</p>`;
        return;
      }
      const html = GROUPS.filter(([k]) => tl[k].length).map(([k, title]) =>
        `<h3 class="group-title">${title}</h3><ol class="timeline">${tl[k].map((it) => item(it, helpers)).join("")}</ol>`
      ).join("");
      panel.innerHTML = html || `<p class="empty">This agreement does not list payments or duties for you.</p>`;
    },
  };
})();
