/* SaySure web app: upload -> check text -> briefing, risks, clauses, cited Q&A.
   Voice (mic, Whisper, read-back, speech) lives in voice.js as window.Voice. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = { sid: null, doc: null, analysis: null, briefing: null, timeline: null, mode: null, notice: null, aiConfigured: false, current: null };
  const TYPE_NAMES = {
    rental: "Rental agreement", employment: "Employment or internship offer", loan: "Loan agreement",
    insurance: "Insurance policy", terms_of_service: "Terms of service", other: "Agreement",
  };
  const SEV_WORD = { red: "Red", amber: "Amber", green: "Green" };

  // ---------- helpers ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clauseById = (id) => state.doc?.clauses.find((c) => c.clause_id === id);
  const citeLabel = (id, page) => (id === "preamble" ? `Opening, p. ${page}` : `Clause ${id}, p. ${page}`);
  const citeChip = (id, page) =>
    `<button type="button" class="cite" data-clause="${esc(id)}" aria-label="Open ${esc(citeLabel(id, page))}">${esc(citeLabel(id, page))}</button>`;

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    let body = null;
    try { body = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) throw new Error(body?.error || `Request failed (${res.status})`);
    return body;
  }

  function show(screen) {
    for (const id of ["screen-upload", "screen-review", "screen-main"]) $(id).hidden = id !== screen;
    $("dock").hidden = screen !== "screen-main";
    $("end-session").hidden = screen === "screen-upload";
    document.body.classList.toggle("wide", screen === "screen-main");
    window.scrollTo({ top: 0 });
  }

  function setStatus(el, msg, isError = false) {
    el.textContent = msg || "";
    el.classList.toggle("error", isError);
  }

  const speak = (text, opts) => window.Voice?.speak(text, opts);

  // ---------- upload ----------
  async function upload(file) {
    if (!file) return;
    setStatus($("upload-status"), `Reading ${file.name}…`);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const data = await api("/api/documents", { method: "POST", body: fd });
      state.sid = data.session_id;
      state.doc = data;
      state.analysis = data.analysis;
      state.aiConfigured = data.ai_configured;
      renderReview();
      show("screen-review");
      setStatus($("upload-status"), "");
    } catch (e) {
      setStatus($("upload-status"), e.message, true);
    } finally {
      $("file").value = "";
    }
  }

  document.querySelectorAll("[data-sample]").forEach((b) => b.addEventListener("click", async () => {
    document.querySelectorAll("[data-sample]").forEach((x) => (x.disabled = true));
    try {
      const res = await fetch(`/static/samples/${b.dataset.sample}`);
      if (!res.ok) throw new Error("Couldn't load the sample.");
      await upload(new File([await res.blob()], b.dataset.sample, { type: "application/pdf" }));
    } catch (e) {
      setStatus($("upload-status"), e.message, true);
    } finally {
      document.querySelectorAll("[data-sample]").forEach((x) => (x.disabled = false));
    }
  }));

  const drop = $("drop");
  $("file").addEventListener("change", (e) => upload(e.target.files[0]));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files[0]); });

  // ---------- review ----------
  function renderReview() {
    const d = state.doc;
    const numbered = d.clauses.filter((c) => c.clause_id !== "preamble").length;
    $("review-meta").textContent =
      `${d.filename}: ${d.page_count} page${d.page_count === 1 ? "" : "s"}, ${numbered} numbered clauses. ` +
      `It looks like a ${TYPE_NAMES[d.document_type].toLowerCase()}.` +
      (d.used_ocr ? " We read it from a scan or photo, so check the numbers carefully." : "");
    $("review-warnings").innerHTML = d.warnings.map((w) => `<li>${esc(w)}</li>`).join("");
    $("review-outline").innerHTML = d.clauses.map((c) =>
      `<li><b>${c.clause_id === "preamble" ? "Opening" : esc(c.clause_id)}</b> ${esc(c.title || "")} ${esc((c.text || "").slice(0, 140))}${c.text.length > 140 ? "…" : ""} <span class="sub">(p. ${c.page_start})</span></li>`
    ).join("");
    setStatus($("review-status"), state.aiConfigured ? "" :
      "Basic mode: no AI key is set, so SaySure will quote the agreement's own words, each with its clause.");
  }

  $("restart").addEventListener("click", endSession);

  $("explain").addEventListener("click", async () => {
    const btn = $("explain");
    btn.disabled = true;
    window.Voice?.unlock();  // this tap allows audio playback on mobile
    setStatus($("review-status"), state.aiConfigured ? "Reading the agreement and checking every point against its clause… (about 20–40 seconds)" : "Preparing your briefing…");
    try {
      const data = await api(`/api/sessions/${state.sid}/analyze`, { method: "POST" });
      state.analysis = data.analysis;
      state.briefing = data.briefing;
      state.timeline = data.timeline;
      state.mode = data.mode;
      state.notice = data.notice;
      renderMain(data.notice);
      show("screen-main");
      if (state.briefing) speak(state.briefing.spoken);
    } catch (e) {
      setStatus($("review-status"), e.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  // ---------- main ----------
  function renderMain(notice) {
    const d = state.doc;
    $("doc-title").innerHTML = `${esc(TYPE_NAMES[state.analysis.document_type] || "Agreement")}<span class="mode ${state.mode}">${state.mode === "ai" ? "AI explanations" : "Basic mode"}</span>`;
    $("doc-sub").textContent = `${d.filename}, ${d.page_count} page${d.page_count === 1 ? "" : "s"}`;
    $("main-notice").hidden = !notice;
    $("main-notice").textContent = notice || "";
    renderBriefing();
    renderRisks();
    renderObligations();
    renderClauses();
    selectTab("briefing");
  }

  function sentencesHTML(sentences) {
    return sentences.map((s) => `<p>${esc(s.text)}${citeChip(s.clause, s.page)}</p>`).join("");
  }
  const numbersHTML = (nums) => (nums?.length ? `<ul class="numbers" aria-label="Key numbers">${nums.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "");

  function renderBriefing() {
    const p = $("panel-briefing");
    const b = state.briefing;
    if (!b) {
      p.innerHTML = `<p class="empty">The spoken briefing needs AI to be set up. The risk flags and every clause are still available in the other tabs.</p>`;
      return;
    }
    const sections = b.sections.map((s) => `
      <div class="brief-section">
        <h3>${esc(s.heading)}</h3>
        ${s.sentences.length ? sentencesHTML(s.sentences) : `<p class="empty">${state.mode === "basic" ? "Nothing else found for this. Ask a question or see the Clauses tab." : "This agreement does not mention this."}</p>`}
      </div>`).join("");
    const top = state.analysis.top_risks.slice(0, 3);
    p.innerHTML = `
      ${numbersHTML(b.display_numbers)}
      ${sections}
      <div class="brief-section">
        <h3>Top things to watch</h3>
        ${top.length ? top.map(riskLine).join("") : `<p class="empty">Nothing stood out as risky.</p>`}
      </div>
      ${b.dropped_claims ? `<p class="source-note">${b.dropped_claims} point${b.dropped_claims > 1 ? "s were" : " was"} left out because ${b.dropped_claims > 1 ? "they" : "it"} could not be confirmed in the agreement's text.</p>` : ""}
      <button class="primary small play" data-say="briefing">Play briefing again</button>`;
  }

  const riskLine = (f) =>
    `<p><span class="sev ${f.severity}">${SEV_WORD[f.severity]}</span> ${esc(f.reason)}${citeChip(f.clause, f.page)}</p>`;

  function renderRisks() {
    const flags = [...state.analysis.flags].sort((a, b) => ({ red: 0, amber: 1, green: 2 }[a.severity] - { red: 0, amber: 1, green: 2 }[b.severity]));
    const p = $("panel-risks");
    if (!flags.length) {
      p.innerHTML = `<p class="empty">No risky clauses were flagged. Please still read the payment and ending terms.</p>`;
      return;
    }
    p.innerHTML = `<ul class="risk-list">${flags.map((f) => `
      <li class="risk" data-sev="${f.severity}">
        <div>
          <div class="risk-head"><span class="sev ${f.severity}">${SEV_WORD[f.severity]}</span>${citeChip(f.clause, f.page)}${f.clause_title ? `<span class="sub">${esc(f.clause_title)}</span>` : ""}</div>
          <p>${esc(f.reason)}</p>
          ${f.escalate ? `<p class="lawyer">This could seriously affect you. Consider talking to a lawyer or trusted advisor before agreeing.</p>` : ""}
        </div>
      </li>`).join("")}</ul>
      <p class="source-note">${state.analysis.ai_used ? "Flags combine SaySure's clause checks with AI reading, and each one points to its clause." : "These flags come from SaySure's clause checks. Set up AI for plain-English reasons tailored to each clause."}</p>`;
  }

  function renderObligations() {
    window.Timeline.render($("panel-obligations"), state, { esc, citeChip });
  }

  function renderClauses() {
    $("panel-clauses").innerHTML = `<ul class="clause-list">${state.doc.clauses.map((c) => `
      <li class="clause${c.parent_id ? " child" : ""}" id="clause-${esc(c.clause_id)}">
        <h3>${c.clause_id === "preamble" ? "Opening" : `Clause ${esc(c.clause_id)}`}${c.title ? `: ${esc(c.title)}` : ""}</h3>
        <p class="sub">Page ${c.page_start}${c.page_end !== c.page_start ? `–${c.page_end}` : ""}${c.references.length ? `. Refers to clause ${c.references.map(esc).join(", ")}` : ""}</p>
        ${c.text ? `<p>${esc(c.text)}</p>` : ""}
        <button class="text-btn read" data-read="${esc(c.clause_id)}">Read aloud</button>
      </li>`).join("")}</ul>`;
  }

  // ---------- tabs ----------
  const TABS = ["briefing", "risks", "obligations", "clauses"];
  function selectTab(name) {
    for (const t of TABS) {
      $(`tab-${t}`).setAttribute("aria-selected", String(t === name));
      $(`panel-${t}`).hidden = t !== name;
    }
  }
  for (const t of TABS) $(`tab-${t}`).addEventListener("click", () => selectTab(t));
  $("screen-main").querySelector(".tabs").addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const i = TABS.findIndex((t) => $(`tab-${t}`).getAttribute("aria-selected") === "true");
    const next = TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    selectTab(next);
    $(`tab-${next}`).focus();
  });

  // ---------- clause navigation ----------
  function clauseSpeech(c, slow) {
    const name = c.clause_id === "preamble" ? "The opening section" : `Clause ${c.clause_id}${c.title ? `, ${c.title}` : ""}`;
    return { text: `${name}. ${c.text || "This is a heading. Its details are in the clauses below it."}`, slow };
  }

  function goToClause(id, { read = false, slow = false } = {}) {
    const c = clauseById(id);
    if (!c) return false;
    state.current = id;  // the server keeps the history for "go back"
    selectTab("clauses");
    document.querySelectorAll(".clause.current").forEach((el) => el.classList.remove("current"));
    const el = document.getElementById(`clause-${id}`);
    if (el) {
      el.classList.add("current");
      el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    }
    if (read) { const s = clauseSpeech(c, slow); speak(s.text, { slow: s.slow }); }
    return true;
  }

  function openClause(id) {
    const c = clauseById(id);
    if (!c) return;
    $("clause-dialog-title").textContent = c.clause_id === "preamble" ? "Opening section" : `Clause ${c.clause_id}${c.title ? `: ${c.title}` : ""}`;
    $("clause-dialog-meta").textContent = `Page ${c.page_start}${c.page_end !== c.page_start ? `–${c.page_end}` : ""}`;
    $("clause-dialog-text").textContent = c.text || "(Heading only. See the clauses under it.)";
    $("clause-dialog-read").onclick = () => { const s = clauseSpeech(c, false); speak(s.text); };
    $("clause-dialog").showModal();
  }

  document.addEventListener("click", (e) => {
    const cite = e.target.closest(".cite");
    if (cite) { openClause(cite.dataset.clause); return; }
    const read = e.target.closest("[data-read]");
    if (read) { goToClause(read.dataset.read, { read: true }); return; }
    if (e.target.closest("[data-say='briefing']") && state.briefing) speak(state.briefing.spoken);
  });

  // ---------- conversation ----------
  function addQuestion(text) {
    const li = document.createElement("li");
    li.className = "q";
    li.textContent = text;
    $("log").appendChild(li);
    const a = document.createElement("li");
    a.className = "a thinking";
    a.textContent = "Checking the agreement…";
    $("log").appendChild(a);
    a.scrollIntoView({ block: "nearest" });
    return a;
  }

  function renderAnswer(el, r) {
    el.classList.remove("thinking");
    if (r.not_found) {
      el.classList.add("notfound");
      el.innerHTML = `<p>${esc(r.spoken)}</p>`;
    } else {
      el.innerHTML = sentencesHTML(r.sentences) + numbersHTML(r.display_numbers) +
        (r.escalate ? `<p class="lawyer">This is important. Consider speaking to a lawyer or trusted advisor before agreeing.</p>` : "") +
        (r.follow_up ? `<p class="note">${esc(r.follow_up)}</p>` : "");
    }
    for (const n of r.notices || []) if (n !== state.notice) el.insertAdjacentHTML("beforeend", `<p class="note">${esc(n)}</p>`);
    el.scrollIntoView({ block: "nearest" });
  }

  async function ask(text) {
    text = (text || "").trim();
    if (!text) return;
    window.Voice?.stop();
    const el = addQuestion(text);
    try {
      const r = await api(`/api/sessions/${state.sid}/ask`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
      });
      if (r.kind === "clarify") {
        // Ambiguous question: ask which one, with tappable choices
        el.classList.remove("thinking");
        el.innerHTML = `<p>${esc(r.clarify.question)}</p><div class="choices">${r.clarify.options
          .map((o) => `<button type="button" class="choice">${esc(o)}</button>`).join("")}</div>`;
        el.querySelectorAll(".choice").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));
        speak(r.spoken);
        return;
      }
      if (r.kind !== "answer") {
        // Navigation / control commands ("skip to payment terms", "go back", "stop")
        el.previousElementSibling.remove(); el.remove();
        window.Voice?.runResult(r, { goToClause, log: logNote });
        return;
      }
      renderAnswer(el, r);
      speak(r.spoken);
    } catch (e) {
      el.classList.remove("thinking");
      el.classList.add("error");
      el.innerHTML = `<p>${esc(e.message)}</p><button class="primary small retry">Try again</button>`;
      el.querySelector(".retry").addEventListener("click", () => { el.previousElementSibling.remove(); el.remove(); ask(text); });
      speak(e.message);
    }
  }

  function logNote(question, answerText) {
    const q = document.createElement("li"); q.className = "q"; q.textContent = question;
    const a = document.createElement("li"); a.className = "a"; a.innerHTML = `<p>${esc(answerText)}</p>`;
    $("log").append(q, a);
    a.scrollIntoView({ block: "nearest" });
  }

  $("ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("ask-input").value;
    $("ask-input").value = "";
    ask(v);
  });

  // ---------- end session ----------
  async function endSession() {
    window.Voice?.stop();
    if (state.sid) { try { await api(`/api/sessions/${state.sid}`, { method: "DELETE" }); } catch { /* already gone */ } }
    Object.assign(state, { sid: null, doc: null, analysis: null, briefing: null, timeline: null, current: null });
    $("log").innerHTML = "";
    setStatus($("upload-status"), "Session ended. Your document has been deleted.");
    show("screen-upload");
  }
  $("end-session").addEventListener("click", endSession);

  // expose for voice.js
  window.SaySure = { ask, state, goToClause, selectTab };

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
