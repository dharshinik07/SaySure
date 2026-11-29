/* SaySure web app.
   Upload -> reading screen (live progress) -> spoken briefing starts by itself ->
   ask by voice or text -> cited answers, spoken sentence by sentence.
   Voice (mic, Whisper/browser recognition, read-back, speech queue) lives in voice.js. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = {
    sid: null, doc: null, analysis: null, briefing: null, timeline: null, mode: null, notice: null,
    aiConfigured: false, aiDown: false, current: null,
    brief: { index: 0, active: false, done: false }, slow: false,
  };
  const TYPE_NAMES = {
    rental: "Rental agreement", employment: "Offer letter", loan: "Loan agreement",
    insurance: "Insurance policy", terms_of_service: "Terms of service", other: "Document",
  };
  const SEV_WORD = { red: "Red", amber: "Amber", green: "Green" };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ---------- helpers ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clauseById = (id) => state.doc?.clauses.find((c) => c.clause_id === id);
  const labelOf = (id) => clauseById(id)?.label || "Clause";
  const citeLabel = (id, page) => (id === "preamble" ? `Opening, p. ${page}` : `${labelOf(id)} ${id}, p. ${page}`);
  const citeChip = (id, page) =>
    `<button type="button" class="cite" data-clause="${esc(id)}" aria-label="Open ${esc(citeLabel(id, page))}">${esc(citeLabel(id, page))}</button>`;
  const nameOf = (c) => (c.clause_id === "preamble" ? "Opening" : `${c.label || "Clause"} ${c.clause_id}`);

  async function api(path, opts = {}) {
    let res;
    try { res = await fetch(path, opts); } catch { throw new Error("Can't reach SaySure. Check your connection and try again."); }
    let body = null;
    try { body = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) throw new Error(body?.error || `Something went wrong (${res.status}). Please try again.`);
    return body;
  }

  function show(screen) {
    for (const id of ["screen-upload", "screen-reading", "screen-main"]) $(id).hidden = id !== screen;
    $("dock").hidden = screen !== "screen-main";
    $("end-session").hidden = screen !== "screen-main";
    document.body.classList.toggle("wide", screen === "screen-main");
    window.scrollTo({ top: 0 });
  }

  function setStatus(el, msg, isError = false) {
    el.textContent = msg || "";
    el.classList.toggle("error", isError);
  }

  const speak = (text, opts = {}) => window.Voice?.speak(text, { slow: state.slow, ...opts });

  // ---------- upload -> reading -> briefing ----------
  function step(name, status, text) {
    const li = document.querySelector(`[data-step="${name}"]`);
    li.dataset.state = status;
    if (text) li.querySelector(".step-text").textContent = text;
  }

  function resetSteps() {
    const labels = { read: "Reading the pages", split: "Finding clauses and pages", risks: "Checking for risks", brief: "Preparing your spoken briefing" };
    for (const [k, v] of Object.entries(labels)) step(k, "pending", v);
  }

  async function upload(file) {
    if (!file) return;
    window.Voice?.unlock(); // this tap allows the briefing to play by itself
    if (file.size > 20 * 1024 * 1024) { setStatus($("upload-status"), "That file is larger than 20 MB. Try a smaller PDF.", true); return; }
    resetSteps();
    $("reading-file").textContent = file.name;
    setStatus($("reading-status"), "");
    $("reading-back").hidden = true;
    $("reading-title").textContent = "Reading your document";
    show("screen-reading");
    step("read", "active");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const data = await api("/api/documents", { method: "POST", body: fd });
      Object.assign(state, { sid: data.session_id, doc: data, analysis: data.analysis, aiConfigured: data.ai_configured, aiDown: false });
      const sections = data.clauses.filter((c) => c.clause_id !== "preamble");
      const isSections = sections.length && sections.every((c) => c.label === "Section");
      step("read", "done", `Read ${data.page_count} page${data.page_count === 1 ? "" : "s"}${data.used_ocr ? " (from a scan)" : ""}`);
      await sleep(250);
      step("split", "done", isSections ? `Split into ${sections.length} sections by its headings` : `Found ${sections.length} numbered clauses`);
      await sleep(250);
      const n = data.analysis.flags.filter((f) => f.severity !== "green").length;
      step("risks", "done", n ? `${n} clause${n === 1 ? "" : "s"} worth a closer look` : "No risky clauses flagged");
      step("brief", "active", state.aiConfigured ? "Writing your briefing and checking every point…" : "Preparing your spoken briefing");
      const an = await api(`/api/sessions/${state.sid}/analyze`, { method: "POST" });
      Object.assign(state, { analysis: an.analysis, briefing: an.briefing, timeline: an.timeline, mode: an.mode, notice: an.notice });
      if (an.mode === "basic" && state.aiConfigured) state.aiDown = true;
      step("brief", "done", "Briefing ready");
      await sleep(300);
      renderMain();
      show("screen-main");
      startBriefing(0);
    } catch (e) {
      $("reading-title").textContent = "We couldn't read that";
      setStatus($("reading-status"), e.message, true);
      $("reading-back").hidden = false;
      document.querySelectorAll('[data-state="active"]').forEach((li) => (li.dataset.state = "failed"));
    } finally {
      $("file").value = "";
    }
  }

  $("reading-back").addEventListener("click", () => show("screen-upload"));

  document.querySelectorAll("[data-sample]").forEach((b) => b.addEventListener("click", async () => {
    window.Voice?.unlock();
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

  // ---------- main ----------
  function renderMain() {
    const d = state.doc;
    const type = state.analysis.document_type;
    $("doc-title").innerHTML = `${esc(TYPE_NAMES[type] || "Document")}<span class="mode ${state.mode}">${state.mode === "ai" ? "AI explanations" : "Basic mode"}</span>`;
    $("doc-sub").textContent = `${d.filename}, ${d.page_count} page${d.page_count === 1 ? "" : "s"}`;
    $("main-notice").hidden = !state.notice;
    $("main-notice").textContent = state.notice || "";
    $("doc-warnings").innerHTML = d.warnings.map((w) => `<li>${esc(w)}</li>`).join("");
    const parts = d.clauses.filter((c) => c.clause_id !== "preamble");
    const unit = parts.length && parts[0].label === "Section" ? "sections" : "clauses";
    $("read-summary").textContent = `What we read: ${d.page_count} page${d.page_count === 1 ? "" : "s"}, ${parts.length} ${unit}. Check the text`;
    $("read-outline").innerHTML = d.clauses.map((c) =>
      `<li><b>${esc(nameOf(c))}</b> ${esc(c.title || "")} <span class="outline-text">${esc((c.text || "").slice(0, 160))}${c.text.length > 160 ? "…" : ""}</span> <span class="sub">(p. ${c.page_start})</span></li>`
    ).join("");
    $("tab-risks").hidden = !state.analysis.flags.length && type === "other";
    const tl = state.timeline;
    $("tab-obligations").hidden = type === "other" && !(tl && (tl.recurring.length || tl.dated.length || tl.triggers.length));
    renderTranscript();
    renderRisks();
    renderObligations();
    renderClauses();
    selectTab("briefing");
    $("log").innerHTML = "";
  }

  // ---------- the spoken briefing (player + transcript) ----------
  const segs = () => state.briefing?.segments || [];

  function renderTranscript() {
    const p = $("panel-briefing");
    const list = segs();
    if (!list.length) { p.innerHTML = `<p class="empty">No briefing is available for this document. Ask a question instead.</p>`; return; }
    const nums = state.briefing.display_numbers || [];
    let html = nums.length ? `<ul class="numbers" aria-label="Key numbers">${nums.map((n) => `<li data-num="${esc(n)}">${esc(n)}</li>`).join("")}</ul>` : "";
    let heading = null;
    list.forEach((s, i) => {
      if (s.heading !== heading) {
        if (heading !== null) html += `</div>`;
        heading = s.heading;
        html += `<div class="brief-section"><h3>${esc(heading)}</h3>`;
      }
      const sev = s.severity ? `<span class="sev ${s.severity}">${SEV_WORD[s.severity]}</span> ` : "";
      html += `<p class="seg" data-seg="${i}"><button type="button" class="seg-play" data-seg-play="${i}" aria-label="Play from here"></button>${sev}${esc(s.text)}${s.clause ? citeChip(s.clause, s.page) : ""}</p>`;
    });
    html += `</div>`;
    if (state.briefing.dropped_claims) {
      const n = state.briefing.dropped_claims;
      html += `<p class="source-note">${n} point${n > 1 ? "s were" : " was"} left out because ${n > 1 ? "they" : "it"} could not be confirmed in the document's text.</p>`;
    }
    p.innerHTML = html;
    $("player-bar").innerHTML = list.map((_, i) => `<span data-bar="${i}"></span>`).join("");
    showSegment(0, false);
  }

  function showSegment(i, playing) {
    const list = segs();
    const s = list[i];
    if (!s) return;
    $("player-section").textContent = s.heading;
    $("player-count").textContent = `${i + 1} of ${list.length}`;
    $("player-text").textContent = s.text;
    $("player-cite").innerHTML = (s.severity ? `<span class="sev ${s.severity}">${SEV_WORD[s.severity]}</span>` : "") + (s.clause ? citeChip(s.clause, s.page) : "");
    document.querySelectorAll("[data-bar]").forEach((el) => {
      const k = +el.dataset.bar;
      el.className = k < i ? "done" : k === i ? "now" : "";
    });
    document.querySelectorAll(".seg.speaking").forEach((el) => el.classList.remove("speaking"));
    const el = document.querySelector(`[data-seg="${i}"]`);
    if (playing && el) el.classList.add("speaking");
    document.querySelectorAll("[data-num]").forEach((n) => n.classList.toggle("lit", playing && s.text.includes(n.dataset.num)));
    setPlayIcon(playing);
  }

  function setPlayIcon(playing) {
    $("player").classList.toggle("is-playing", playing);
    $("p-play").setAttribute("aria-label", playing ? "Pause briefing" : state.brief.done ? "Play briefing again" : "Play briefing");
  }

  function startBriefing(from = 0) {
    const list = segs();
    if (!list.length || !window.Voice) return;
    state.brief = { index: from, active: true, done: false };
    window.Voice.speakQueue(list.map((s) => ({ say: s.say })), {
      start: from, slow: state.slow,
      hooks: {
        onSegment: (i) => { state.brief.index = i; showSegment(i, true); },
        onPause: (i) => { showSegment(i, false); },
        onStop: () => { state.brief.active = false; showSegment(state.brief.index, false); },
        onDone: () => {
          state.brief = { index: 0, active: false, done: true };
          showSegment(list.length - 1, false);
          document.querySelectorAll("[data-bar]").forEach((el) => (el.className = "done"));
        },
      },
    });
  }

  $("p-play").addEventListener("click", () => {
    window.Voice?.unlock();
    if (state.brief.active && window.Voice.isActive()) {
      if (window.Voice.isPlaying()) window.Voice.pause(); else window.Voice.resume();
    } else {
      startBriefing(state.brief.done ? 0 : state.brief.index);
    }
  });
  $("p-prev").addEventListener("click", () => {
    if (state.brief.active && window.Voice.isActive()) window.Voice.jump(-1);
    else startBriefing(Math.max(0, state.brief.index - 1));
  });
  $("p-next").addEventListener("click", () => {
    if (state.brief.active && window.Voice.isActive()) window.Voice.jump(1);
    else startBriefing(Math.min(segs().length - 1, state.brief.index + 1));
  });
  $("p-speed").addEventListener("click", () => {
    state.slow = !state.slow;
    $("p-speed").setAttribute("aria-pressed", String(state.slow));
    $("p-speed").textContent = state.slow ? "Normal speed" : "Slower";
    window.Voice?.setSlow(state.slow);
  });

  // ---------- risks / obligations / clauses ----------
  function renderRisks() {
    const rank = { red: 0, amber: 1, green: 2 };
    const flags = [...state.analysis.flags].sort((a, b) => rank[a.severity] - rank[b.severity]);
    const p = $("panel-risks");
    if (!flags.length) {
      p.innerHTML = `<p class="empty">Nothing was flagged as risky. Please still listen to the payment and ending terms.</p>`;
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
      <p class="source-note">${state.analysis.ai_used ? "Flags combine SaySure's clause checks with AI reading, and each one points to its clause." : "These flags come from SaySure's clause checks, and each one points to its clause."}</p>`;
  }

  function renderObligations() {
    window.Timeline.render($("panel-obligations"), state, { esc, citeChip });
  }

  function renderClauses() {
    $("panel-clauses").innerHTML = `<ul class="clause-list">${state.doc.clauses.map((c) => `
      <li class="clause${c.parent_id ? " child" : ""}" id="clause-${esc(c.clause_id)}">
        <h3>${esc(nameOf(c))}${c.title ? `: ${esc(c.title)}` : ""}</h3>
        <p class="sub">Page ${c.page_start}${c.page_end !== c.page_start ? `–${c.page_end}` : ""}${c.references.length ? `. Refers to ${labelOf(c.references[0]).toLowerCase()} ${c.references.map(esc).join(", ")}` : ""}</p>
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
    const visible = TABS.filter((t) => !$(`tab-${t}`).hidden);
    const i = visible.findIndex((t) => $(`tab-${t}`).getAttribute("aria-selected") === "true");
    const next = visible[(i + (e.key === "ArrowRight" ? 1 : visible.length - 1)) % visible.length];
    selectTab(next);
    $(`tab-${next}`).focus();
  });

  // ---------- clause navigation ----------
  function clauseSpeech(c) {
    const name = c.clause_id === "preamble" ? "The opening section" : `${c.label || "Clause"} ${c.clause_id}${c.title ? `, ${c.title}` : ""}`;
    return `${name}. ${(c.text || "This is a heading. Its details are in the parts below it.").replace(/\s*[•▪●]\s*/g, " ")}`;
  }

  function goToClause(id, { read = false, slow = false } = {}) {
    const c = clauseById(id);
    if (!c) return false;
    state.current = id; // the server keeps the history for "go back"
    selectTab("clauses");
    document.querySelectorAll(".clause.current").forEach((el) => el.classList.remove("current"));
    const el = document.getElementById(`clause-${id}`);
    if (el) {
      el.classList.add("current");
      el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    }
    if (read) speak(clauseSpeech(c), { slow: slow || state.slow });
    return true;
  }

  function openClause(id) {
    const c = clauseById(id);
    if (!c) return;
    $("clause-dialog-title").textContent = c.clause_id === "preamble" ? "Opening section" : `${nameOf(c)}${c.title ? `: ${c.title}` : ""}`;
    $("clause-dialog-meta").textContent = `Page ${c.page_start}${c.page_end !== c.page_start ? `–${c.page_end}` : ""}`;
    $("clause-dialog-text").textContent = c.text || "(Heading only. See the parts under it.)";
    $("clause-dialog-read").onclick = () => speak(clauseSpeech(c));
    $("clause-dialog").showModal();
  }

  document.addEventListener("click", (e) => {
    const cite = e.target.closest(".cite");
    if (cite) { openClause(cite.dataset.clause); return; }
    const read = e.target.closest("[data-read]");
    if (read) { goToClause(read.dataset.read, { read: true }); return; }
    const segPlay = e.target.closest("[data-seg-play]");
    if (segPlay) { startBriefing(+segPlay.dataset.segPlay); }
  });

  // ---------- conversation ----------
  function addQuestion(text) {
    const li = document.createElement("li");
    li.className = "q";
    li.textContent = text;
    $("log").appendChild(li);
    const a = document.createElement("li");
    a.className = "a thinking";
    a.innerHTML = `<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> Checking the document…`;
    $("log").appendChild(a);
    a.scrollIntoView({ block: "nearest" });
    return a;
  }

  const numbersHTML = (nums) => (nums?.length ? `<ul class="numbers small" aria-label="Key numbers">${nums.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "");
  const quietNote = (n) => n === state.notice || /^Basic mode:/.test(n) && state.mode === "basic";

  function renderAnswer(el, r) {
    el.classList.remove("thinking");
    if (r.not_found) {
      el.classList.add("notfound");
      el.innerHTML = `<p>${esc(r.spoken)}</p>`;
    } else {
      el.innerHTML = r.sentences.map((s, i) => `<p class="ans-seg" data-ans="${i}">${esc(s.text)}${citeChip(s.clause, s.page)}</p>`).join("") +
        numbersHTML(r.display_numbers) +
        (r.escalate ? `<p class="lawyer">This is important. Consider speaking to a lawyer or trusted advisor before agreeing.</p>` : "") +
        (r.follow_up ? `<p class="note">${esc(r.follow_up)}</p>` : "");
    }
    for (const n of r.notices || []) {
      if (quietNote(n)) continue;
      el.insertAdjacentHTML("beforeend", `<p class="note">${esc(n)}</p>`);
      if (/^AI explanations are unavailable/.test(n)) {  // AI failed mid-session: switch modes visibly
        state.aiDown = true; state.mode = "basic"; state.notice = n;
        $("main-notice").hidden = false; $("main-notice").textContent = n;
        $("doc-title").querySelector(".mode").className = "mode basic";
        $("doc-title").querySelector(".mode").textContent = "Basic mode";
      }
    }
    el.insertAdjacentHTML("beforeend", `<button type="button" class="text-btn replay">Play again</button>`);
    el.querySelector(".replay").addEventListener("click", () => speakAnswer(el, r));
    el.scrollIntoView({ block: "nearest" });
  }

  function speakAnswer(el, r) {
    const items = (r.say?.length ? r.say : [r.spoken]).map((say) => ({ say }));
    window.Voice?.speakQueue(items, {
      slow: state.slow,
      hooks: {
        onSegment: (i) => {
          el.querySelectorAll(".ans-seg").forEach((p) => p.classList.toggle("speaking", +p.dataset.ans === i));
          el.classList.add("is-speaking");
        },
        onDone: () => { el.classList.remove("is-speaking"); el.querySelectorAll(".speaking").forEach((p) => p.classList.remove("speaking")); },
        onStop: () => { el.classList.remove("is-speaking"); el.querySelectorAll(".speaking").forEach((p) => p.classList.remove("speaking")); },
      },
    });
  }

  async function ask(text) {
    text = (text || "").trim();
    if (!text || !state.sid) return;
    window.Voice?.stop();
    const el = addQuestion(text);
    try {
      const r = await api(`/api/sessions/${state.sid}/ask`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
      });
      if (r.kind === "clarify") {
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
      speakAnswer(el, r);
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
    Object.assign(state, { sid: null, doc: null, analysis: null, briefing: null, timeline: null, mode: null, notice: null,
                           current: null, aiDown: false, brief: { index: 0, active: false, done: false } });
    $("log").innerHTML = "";
    setStatus($("upload-status"), "Session ended. Your document has been deleted.");
    show("screen-upload");
  }
  $("end-session").addEventListener("click", endSession);

  // expose for voice.js and tests
  window.SaySure = { ask, state, goToClause, selectTab, startBriefing };

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
