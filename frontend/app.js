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
  const SEV_WORD = { red: "Serious", amber: "Check this", green: "Fine" };
  const L = (en) => (window.Lang ? window.Lang.t(en) : en);
  const lang = () => window.Lang?.code || "en";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ---------- helpers ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const clauseById = (id) => state.doc?.clauses.find((c) => c.clause_id === id);
  const labelOf = (id) => clauseById(id)?.label || "Clause";
  const isTalk = () => state.doc?.clauses?.[0]?.label === "At";  // G13 recorded conversation
  const citeLabel = (id, page) => (id === "preamble" ? `Opening, p. ${page}` : labelOf(id) === "At" ? `${L("At")} ${id}`
                                   : `${labelOf(id)} ${id}, p. ${page}`);
  const citeChip = (id, page) =>
    `<button type="button" class="cite" data-clause="${esc(id)}" aria-label="${esc(L("Open"))}: ${esc(citeLabel(id, page))}">${esc(citeLabel(id, page))}</button>`;
  const nameOf = (c) => (c.clause_id === "preamble" ? "Opening" : `${c.label || "Clause"} ${c.clause_id}`);

  // No request waits forever: reading a long scan with OCR or an AI briefing can take a while, but not this long.
  const API_TIMEOUT_MS = 180000;

  async function api(path, opts = {}) {
    let res;
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), API_TIMEOUT_MS);
    try { res = await fetch(path, { ...opts, signal: opts.signal || stop.signal }); }
    catch (e) {
      throw new Error(e?.name === "AbortError" && !opts.signal ? "SaySure is taking too long to answer. Please try again."
                                                               : "Can't reach SaySure. Check your connection and try again.");
    } finally { clearTimeout(timer); }
    let body = null;
    try { body = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) throw new Error(body?.error || `Something went wrong (${res.status}). Please try again.`);
    return body;
  }

  // Sections below the first screen arrive as they scroll into view (all shown at once for reduced motion)
  (function revealOnScroll() {
    const parts = document.querySelectorAll(".reveal");
    if (!("IntersectionObserver" in window) || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      parts.forEach((el) => el.classList.add("in"));
      return;
    }
    document.documentElement.classList.add("motion");
    const io = new IntersectionObserver((seen) => seen.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), { threshold: 0.12, rootMargin: "0px 0px -6% 0px" });
    parts.forEach((el) => io.observe(el));
  })();

  // The first screen follows the pointer: a soft violet light, and the example tilting toward it for depth
  (function heroDepth() {
    const hero = document.querySelector(".hero");
    if (!hero || !matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)").matches) return;
    let frame = 0, last = null;
    const paint = () => {
      frame = 0;
      const r = hero.getBoundingClientRect();
      const x = last.clientX - r.left, y = last.clientY - r.top;
      hero.style.setProperty("--mx", `${Math.round(x)}px`);
      hero.style.setProperty("--my", `${Math.round(y)}px`);
      hero.style.setProperty("--px", (x / r.width * 2 - 1).toFixed(3));
      hero.style.setProperty("--py", (y / r.height * 2 - 1).toFixed(3));
      hero.classList.add("lit");
    };
    hero.addEventListener("pointermove", (e) => { last = e; if (!frame) frame = requestAnimationFrame(paint); });
    hero.addEventListener("pointerleave", () => {
      hero.classList.remove("lit");
      hero.style.setProperty("--px", "0");
      hero.style.setProperty("--py", "0");
    });
  })();

  function showConnection() {
    $("offline").hidden = navigator.onLine !== false;
  }
  window.addEventListener("offline", showConnection);
  window.addEventListener("online", showConnection);

  function show(screen) {
    for (const id of ["screen-upload", "screen-reading", "screen-main"]) {
      const el = $(id);
      const was = el.hidden;
      el.hidden = id !== screen;
      if (id === screen && was) { el.classList.remove("arrive"); void el.offsetWidth; el.classList.add("arrive"); }   // replay the entrance
    }
    if (screen === "screen-main") requestAnimationFrame(moveTabMark);   // measured once the desk is visible
    $("dock").hidden = screen !== "screen-main";
    $("end-session").hidden = screen !== "screen-main";
    document.body.classList.toggle("wide", screen === "screen-main");
    window.scrollTo({ top: 0 });
  }

  // Messages (including the server's errors) in the chosen language. Numbers and references are kept exactly:
  // "Please wait 12 seconds" is looked up as "Please wait {n} seconds" and the 12 put back.
  function Lmsg(msg) {
    const direct = L(msg);
    if (direct !== msg || !window.Lang || window.Lang.code === "en") return direct;
    const ref = msg.match(/\(reference ([0-9a-f]+)\)/);
    if (ref) return L(msg.replace(ref[1], "{ref}")).replace("{ref}", ref[1]);
    const nums = msg.match(/\d+/g);
    if (!nums) return msg;
    const shape = msg.replace(/\d+/g, "{n}");
    const said = L(shape);
    if (said === shape) return msg;
    let i = 0;
    return said.replace(/\{n\}/g, () => nums[i++] ?? "");
  }

  function setStatus(el, msg, isError = false) {
    el.textContent = msg ? Lmsg(msg) : "";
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

  const READABLE = /\.(pdf|jpe?g|png|webp|tiff?)$/i;
  async function upload(file) {
    if (!file) return;
    if (!READABLE.test(file.name || "") && !/^(application\/pdf|image\/)/.test(file.type || "")) {
      setStatus($("upload-status"), L("SaySure reads PDFs and photos (JPG, PNG). For text, use Paste text."), true);
      $("drop").classList.remove("shake"); void $("drop").offsetWidth; $("drop").classList.add("shake");
      return;
    }
    if (file.size > 20 * 1024 * 1024) { setStatus($("upload-status"), "That file is larger than 20 MB. Try a smaller PDF.", true); return; }
    const fd = new FormData();
    fd.append("file", file);
    const ai = !$("ai-read").hidden && $("ai-read-box").checked;   // the user's choice, for this upload only
    if (ai) fd.append("ocr", "ai");
    const isPhoto = /^image\//.test(file.type || "") || /\.(jpe?g|png|webp|tiff?)$/i.test(file.name || "");
    return submitSource(fd, file.name, "/api/documents",
      isPhoto && !ai && !$("ai-read").hidden ? L("Reading the photo privately on this server. This can take up to a minute.") : "");
  }

  // A file, pasted text ({text}) or a link ({url}) all go through the same reading flow
  async function submitSource(fd, label, endpoint = "/api/documents", note = "") {
    window.Voice?.unlock(); // this tap allows the briefing to play by itself
    resetSteps();
    $("reading-file").textContent = label;
    setStatus($("reading-status"), "");
    $("reading-back").hidden = true;
    $("reading-title").textContent = "Reading your document";
    show("screen-reading");
    step("read", "active");
    if (note) setStatus($("reading-status"), note);
    try {
      const data = await api(endpoint, { method: "POST", body: fd });
      Object.assign(state, { sid: data.session_id, doc: data, analysis: data.analysis, aiConfigured: data.ai_configured, caps: data.capabilities, aiDown: false });
      const sections = data.clauses.filter((c) => !["preamble", "signatures"].includes(c.clause_id));
      const isSections = sections.length && sections.every((c) => c.label === "Section");
      const isTalk = Array.isArray(data.promises);
      step("read", "done", isTalk ? `Wrote down ${data.clauses.length} thing${data.clauses.length === 1 ? "" : "s"} said, with times`
                                  : `Read ${data.page_count} page${data.page_count === 1 ? "" : "s"}${data.used_ocr ? " (from a scan)" : ""}`);
      await sleep(250);
      step("split", "done", isTalk ? `Found ${data.promises.length} promise${data.promises.length === 1 ? "" : "s"} about money, dates or actions` : isSections ? `Split into ${sections.length} sections by its headings` : `Found ${sections.length} numbered clauses`);
      await sleep(250);
      const n = data.analysis.flags.filter((f) => f.severity !== "green").length;
      step("risks", "done", n ? `${n} clause${n === 1 ? "" : "s"} worth a closer look` : "No risky clauses flagged");
      step("brief", "active", state.aiConfigured ? "Writing your briefing and checking every point…" : "Preparing your spoken briefing");
      const an = await api(`/api/sessions/${state.sid}/analyze`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ language: lang() }),
      });
      Object.assign(state, { analysis: an.analysis, briefing: an.briefing, timeline: an.timeline, mode: an.mode,
                             notice: an.notice, roles: an.roles || [], role: an.role, reasons: an.reasons || {} });
      if (an.mode === "basic" && state.aiConfigured) state.aiDown = true;
      if (an.capabilities) state.caps = an.capabilities;     // live: a resting speech service is not offered
      window.Voice?.updateEngine?.();
      step("brief", "done", "Briefing ready");
      await sleep(300);
      renderMain();
      show("screen-main");
      startBriefing(0);
      return true;
    } catch (e) {
      $("reading-title").textContent = "We couldn't read that";
      setStatus($("reading-status"), e.message, true);
      $("reading-back").hidden = false;
      document.querySelectorAll('[data-state="active"]').forEach((li) => (li.dataset.state = "failed"));
      return false;
    } finally {
      $("file").value = "";
      $("camera").value = "";
    }
  }

  $("camera").addEventListener("change", (e) => upload(e.target.files[0]));
  for (const [btn, form] of [["show-paste", "paste-form"], ["show-link", "link-form"]]) {
    $(btn).addEventListener("click", () => {
      const open = $(form).hidden;
      $("paste-form").hidden = true; $("link-form").hidden = true;
      $("show-paste").setAttribute("aria-expanded", "false"); $("show-link").setAttribute("aria-expanded", "false");
      $(form).hidden = !open;
      $(btn).setAttribute("aria-expanded", String(open));
      if (open) $(form).querySelector("textarea, input").focus();
    });
  }
  // Problems with what was typed are shown right here, next to the field: no trip to the reading screen.
  function fieldProblem(field, msg) {
    setStatus($("upload-status"), L(msg), true);
    field.classList.remove("shake"); void field.offsetWidth; field.classList.add("shake");
    field.setAttribute("aria-invalid", "true");
    field.focus();
  }
  for (const id of ["paste-text", "link-url"]) {
    $(id).addEventListener("input", () => { $(id).removeAttribute("aria-invalid"); setStatus($("upload-status"), ""); });
  }
  $("paste-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("paste-text").value.trim();
    if (!text) return fieldProblem($("paste-text"), "Paste the agreement or terms first.");
    if (text.split(/\s+/).length < 8) return fieldProblem($("paste-text"), "That text is too short to explain. Paste the full agreement or terms.");
    const fd = new FormData(); fd.append("text", text);
    submitSource(fd, "Pasted text");
  });
  $("link-form").addEventListener("submit", (e) => {
    e.preventDefault();
    let url = $("link-url").value.trim();
    if (!url) return fieldProblem($("link-url"), "Type or paste a link first.");
    if (!/^https?:\/\//i.test(url) && /^[\w-]+(\.[\w-]+)+(\/|$)/.test(url)) url = `https://${url}`;   // "example.com/terms"
    if (!/^https?:\/\/[^\s/]+\.[^\s]+/i.test(url)) return fieldProblem($("link-url"), "Use a link that starts with http:// or https://.");
    const fd = new FormData(); fd.append("url", url);
    submitSource(fd, url);
  });

  // ---------- G13: record a spoken agreement (with everyone's consent) ----------
  // With an OpenAI key the audio goes to Whisper for timestamps; live captions from the browser's own
  // recognition are shown while recording and are used instead when there is no key or Whisper fails.
  const rec = { on: false, t0: 0, timer: null, lines: [], interim: null, recog: null, media: null, chunks: [], stream: null };
  const fmt = (sec) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;

  function drawLines() {
    const rows = rec.lines.map((l) => `<li><b>${fmt(l.start)}</b>${esc(l.text)}</li>`);
    if (rec.interim) rows.push(`<li class="interim"><b>${fmt(rec.interim.start)}</b>${esc(rec.interim.text)}</li>`);
    $("record-lines").innerHTML = rows.join("");
    $("record-lines").scrollTop = $("record-lines").scrollHeight;
  }

  function startCaptions() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return false;
    const r = new SR();
    r.lang = window.Lang?.speech || "en-IN"; r.continuous = true; r.interimResults = true;
    let started = null;
    r.onresult = (e) => {
      const now = (Date.now() - rec.t0) / 1000;
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const text = e.results[i][0].transcript.trim();
        if (started === null) started = now;
        if (e.results[i].isFinal) {
          if (text) rec.lines.push({ start: started, text });
          started = null; rec.interim = null;
        } else rec.interim = { start: started, text };
      }
      drawLines();
    };
    r.onend = () => { if (rec.on) try { r.start(); } catch { /* already running */ } };  // Chrome stops on long silence
    r.onerror = (e) => { if (e.error === "not-allowed") setStatus($("record-status"), "Microphone permission was denied. Allow it in your browser settings, or type instead.", true); };
    try { r.start(); } catch { return false; }
    rec.recog = r;
    return true;
  }

  async function startRecording() {
    Object.assign(rec, { on: true, t0: Date.now(), lines: [], interim: null, chunks: [], media: null });
    $("record-lines").innerHTML = "";
    let health = {};
    try { health = await (await fetch("/api/health")).json(); } catch { /* offline */ }
    if (health.ai_configured && health.capabilities?.asr && window.MediaRecorder && navigator.mediaDevices) {
      try {
        rec.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
        rec.media = new MediaRecorder(rec.stream);
        rec.media.ondataavailable = (e) => e.data.size && rec.chunks.push(e.data);
        rec.media.start(1000);
      } catch { rec.media = null; }
    }
    const captions = startCaptions();
    if (!rec.media && !captions) {
      rec.on = false;
      setStatus($("record-status"), L("Live captions need Chrome or Edge, or an OpenAI key for recordings."), true);
      return;
    }
    $("record-dialog").classList.add("recording");
    $("record-start").textContent = L("Stop and explain");
    $("record-consent").disabled = true;
    setStatus($("record-status"), L("Recording. Speak normally; keep the phone between you."));
    rec.timer = setInterval(() => { $("record-time").textContent = fmt((Date.now() - rec.t0) / 1000); }, 500);
  }

  function endRecording() {
    rec.on = false;
    clearInterval(rec.timer);
    try { rec.recog?.stop(); } catch { /* ignore */ }
    rec.stream?.getTracks().forEach((t) => t.stop());
    $("record-dialog").classList.remove("recording");
    $("record-start").textContent = L("Start recording");
    $("record-consent").disabled = false;
  }

  async function stopRecording() {
    const media = rec.media;
    const stopped = media && media.state !== "inactive" ? new Promise((r) => { media.onstop = r; }) : Promise.resolve();
    if (media && media.state !== "inactive") media.stop();
    endRecording();
    await stopped;
    if (rec.interim?.text) rec.lines.push(rec.interim);
    const fd = new FormData();
    fd.append("consent", "all");
    fd.append("language", lang());
    const captions = () => fd.set("utterances", JSON.stringify(rec.lines));
    if (rec.chunks.length) fd.append("audio", new Blob(rec.chunks, { type: media.mimeType }), "conversation.webm");
    else if (rec.lines.length) captions();
    else { setStatus($("record-status"), L("Nothing was heard yet. Try again closer to the speaker."), true); return; }
    $("record-dialog").close();
    // Whisper unavailable (quota, network): fall back to the live captions taken during the call
    const before = fd.get("audio");
    const ok = await submitSource(fd, L("Recorded conversation"), "/api/verbal");
    if (ok === false && before && rec.lines.length) {
      fd.delete("audio"); captions();
      await submitSource(fd, L("Recorded conversation"), "/api/verbal");
    }
  }

  $("open-record").addEventListener("click", () => {
    $("record-consent").checked = false;
    $("record-start").disabled = true;
    $("record-time").textContent = "0:00";
    $("record-lines").innerHTML = "";
    setStatus($("record-status"), "");
    $("record-dialog").showModal();
  });
  $("record-consent").addEventListener("change", (e) => { $("record-start").disabled = !e.target.checked; });
  $("record-start").addEventListener("click", () => (rec.on ? stopRecording() : startRecording()));
  $("record-dialog").addEventListener("close", () => { if (rec.on) { rec.media?.stop(); endRecording(); } });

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
    setStatus($("mic-status"), "");   // a message about the last document does not belong to this one
    updateStatus();
    const d = state.doc;
    const type = state.analysis.document_type;
    const g = state.doc.genre || { agreement: true };
    const kindName = g.agreement || !g.kind ? TYPE_NAMES[type] || "Document" : g.kind[0].toUpperCase() + g.kind.slice(1);
    // Wording follows the document: agreements have clauses; reports, plans and letters have sections
    $("view-all").textContent = L(g.agreement ? "Every clause" : "Every section");
    $("tab-clauses").textContent = L(g.agreement ? "Clauses" : "Sections");
    $("ask-hint").textContent = L(g.agreement
      ? "Try “What happens if I leave after four months?”, “Skip to payment terms”, or “Read clause 6.3 slowly”."
      : "Try “What is the main point?”, “What does section 2 say?”, or “Explain every section”.");
    $("doc-title").innerHTML = `${esc(L(isTalk() ? "Recorded conversation" : kindName))}<span class="mode ${state.mode}">${L(state.mode === "ai" ? "AI explanations" : "Basic mode")}</span>`;
    $("doc-sub").textContent = isTalk() ? `${d.clauses.length} ${L("lines, with times")}`
                                         : `${d.filename}, ${d.page_count} ${L(d.page_count === 1 ? "page" : "pages")}`;
    $("open-compare").hidden = isTalk();  // comparing versions is for written agreements
    $("log").dataset.empty = L("Your questions and SaySure's answers appear here.");
    $("main-notice").hidden = !state.notice;
    $("main-notice").textContent = L(state.notice || "");
    $("doc-warnings").innerHTML = d.warnings.map((w) => `<li>${esc(w)}</li>`).join("");
    const parts = d.clauses.filter((c) => !["preamble", "signatures"].includes(c.clause_id));
    const unit = parts.length && parts[0].label === "Section" ? "sections" : "clauses";
    $("read-summary").textContent = isTalk() ? `${L("What we heard")}: ${parts.length} ${L("lines, with times")}` : `What we read: ${d.page_count} page${d.page_count === 1 ? "" : "s"}, ${parts.length} ${unit}. Check the text`;
    $("read-outline").innerHTML = d.clauses.map((c) =>
      `<li><b>${esc(nameOf(c))}</b> ${esc(c.title || "")} <span class="outline-text">${esc((c.text || "").slice(0, 160))}${c.text.length > 160 ? "…" : ""}</span> <span class="sub">(p. ${c.page_start})</span></li>`
    ).join("");
    renderRoles();
    state.answering = null;
    playerMode("brief");
    $("tab-risks").hidden = !state.analysis.flags.length && type === "other";
    const tl = state.timeline;
    $("tab-obligations").hidden = type === "other" && !(tl && (tl.recurring.length || tl.dated.length || tl.triggers.length));
    renderTranscript();
    renderRisks();
    renderObligations();
    renderClauses();
    renderPaper();
    renderSuggest();
    $("suggest").hidden = false;
    $("ask-hint").hidden = true;
    selectTab("briefing");
    $("log").innerHTML = "";
  }

  // ---------- The paper: the original, lit where it is being explained ----------
  const paperDocked = () => matchMedia("(min-width: 1280px)").matches;
  function renderPaper() {
    const d = state.doc;
    const sev = {};
    for (const f of state.analysis.flags || []) {
      if (f.severity === "red" || (f.severity === "amber" && sev[f.clause] !== "red")) sev[f.clause] = f.severity;
    }
    $("paper-meta").textContent = isTalk() ? `${d.clauses.length} ${L("lines, with times")}`
      : `${d.page_count} ${L(d.page_count === 1 ? "page" : "pages")}`;
    $("paper-body").innerHTML = d.clauses.filter((c) => c.text || c.title).map((c) => {
      const id = c.clause_id === "preamble" ? "" : c.clause_id === "signatures" ? "✎" : c.clause_id;
      const stamp = sev[c.clause_id] ? `<span class="pc-stamp ${sev[c.clause_id]}">${esc(L(sev[c.clause_id] === "red" ? "Serious" : "Check"))}</span>` : "";
      const explain = c.text && !["preamble", "signatures"].includes(c.clause_id)
        ? `<button type="button" class="pc-explain" data-explain="${esc(c.clause_id)}">${esc(L("Explain this"))}</button>` : "";
      return `<div class="pc${c.parent_id ? " child" : ""}${c.text ? "" : " head"}${stamp ? ` flagged ${sev[c.clause_id]}` : ""}" data-pc="${esc(c.clause_id)}">` +
        `<span class="pc-id">${esc(id)}</span><div class="pc-text">${stamp}${c.title ? `<span class="pc-title">${esc(c.title)}</span>` : ""}${esc(c.text || "")}</div>${explain}</div>`;
    }).join("");
    requestAnimationFrame(renderRail);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      document.querySelectorAll("#paper-body .pc-stamp").forEach((st, i) => {
        st.style.animationDelay = `${0.35 + i * 0.09}s`;   // CSSOM, allowed by the strict CSP
        st.classList.add("press-in");
      });
    }
  }

  // The paper's margin map: where the stamped clauses are, and which one is being spoken. Tap to jump.
  function renderRail() {
    const rail = $("paper-rail"), body = $("paper-body");
    if (!rail || !body.offsetParent) { rail && (rail.hidden = true); return; }
    const h = body.scrollHeight;
    const flagged = [...body.querySelectorAll(".pc.flagged")];
    rail.hidden = !flagged.length || h <= body.clientHeight + 4;
    if (rail.hidden) return;
    rail.style.top = `${body.offsetTop}px`;
    rail.replaceChildren(...flagged.map((el) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `rail-mark ${el.classList.contains("red") ? "red" : "amber"}`;
      b.dataset.goto = el.dataset.pc;
      b.style.top = `${Math.min(97, (el.offsetTop / h) * 100).toFixed(2)}%`;
      b.style.animationDelay = `${0.5 + flagged.indexOf(el) * 0.06}s`;
      b.setAttribute("aria-label", `${L(el.classList.contains("red") ? "Serious" : "Check")}: ${nameOf(clauseById(el.dataset.pc) || { clause_id: el.dataset.pc })}`);
      return b;
    }), Object.assign(document.createElement("span"), { className: "rail-now", id: "rail-now", hidden: true }));
    moveRailNow();
  }
  function moveRailNow() {
    const now = $("rail-now"), lit = document.querySelector(".pc.lit"), body = $("paper-body");
    if (!now) return;
    now.hidden = !lit;
    if (lit) now.style.top = `${Math.min(97, (lit.offsetTop / body.scrollHeight) * 100).toFixed(2)}%`;
  }
  $("paper-rail").addEventListener("click", (e) => {
    const b = e.target.closest("[data-goto]");
    if (b) paperFocus(b.dataset.goto, "flash");
  });
  addEventListener("resize", () => { if (state.doc) renderRail(); });
  function paperFocus(id, how = "lit") {
    if (!id) return;
    const el = document.querySelector(`.pc[data-pc="${CSS.escape(id)}"]`);
    if (!el) return;
    if (how === "lit") document.querySelectorAll(".pc.lit").forEach((x) => x !== el && x.classList.remove("lit"));
    el.classList.remove("flash");
    void el.offsetWidth;  // restart the flash animation
    el.classList.add(how);
    if (how === "lit") moveRailNow();
    const body = $("paper-body");
    const visible = paperDocked() || $("paper").classList.contains("open");
    if (visible) {
      const top = el.offsetTop - body.offsetTop - 40;
      body.scrollTo({ top: Math.max(0, top), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }
  }
  function openPaper(id) {
    $("paper").classList.add("open");
    document.body.classList.add("paper-open");
    setTimeout(() => { renderRail(); if (id) paperFocus(id, "flash"); }, 380);
    $("paper-close").focus();
  }
  function closePaper() {
    $("paper").classList.remove("open");
    document.body.classList.remove("paper-open");
  }
  $("open-paper").addEventListener("click", () => openPaper(document.querySelector(".pc.lit")?.dataset.pc));
  $("paper-close").addEventListener("click", closePaper);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("paper").classList.contains("open")) closePaper(); });
  $("paper-body").addEventListener("click", (e) => {
    const b = e.target.closest("[data-explain]");
    if (!b) return;
    const c = clauseById(b.dataset.explain);
    closePaper();
    ask(`Explain ${nameOf(c).toLowerCase()}`);
  });

  // ---------- Questions worth asking, for this kind of document ----------
  const SUGGEST = {
    rental: ["If I leave after 4 months, what do I pay?", "When is rent due?", "How long is the notice period?", "What are the risks?"],
    employment: ["If I leave after 6 months, what happens?", "What is my stipend?", "What are the risks?", "Summarise this for me"],
    loan: ["Can I prepay the loan after 6 months?", "What happens if I miss two instalments?", "What is the EMI?", "What are the risks?"],
    insurance: ["What is not covered?", "How do I make a claim?", "What are the risks?", "Summarise this for me"],
    terms_of_service: ["Can they share my data?", "How do I cancel?", "What are the risks?", "Summarise this for me"],
    other: ["Summarise this for me", "What is the main point?", "What should happen next?", "Explain every section"],
    agreement: ["Summarise this for me", "What are the risks?", "What must I do?", "Explain every clause"],
  };
  function renderSuggest() {
    const g = state.doc.genre || { agreement: true };
    const type = state.analysis.document_type;
    const list = isTalk() ? ["What was promised?", "When will I get the deposit back?"]
      : g.agreement ? SUGGEST[type] || SUGGEST.agreement : SUGGEST.other;
    $("suggest").innerHTML = list.map((q) => `<button type="button" data-suggest="${esc(q)}">${esc(L(q))}</button>`).join("");
  }
  $("suggest").addEventListener("click", (e) => {
    const b = e.target.closest("[data-suggest]");
    if (b) { window.Voice?.unlock?.(); ask(b.dataset.suggest); }
  });

  // ---------- G6: personalised risk ----------
  // The status line under the mic: which AI answers, and whose side the answers take
  function updateStatus(busy = false) {
    const el = $("ai-engine");
    if (!el) return;
    const caps = state.caps || {};
    let text, kind;
    if (state.mode === "ai" && !state.aiDown && !busy) {
      text = `${L("AI:")} ${caps.chat_engine || L("on")}`; kind = "server";
    } else if (state.aiConfigured) {
      text = busy ? L("AI busy for a moment: document's own words") : L("AI resting: document's own words"); kind = "fallback";
    } else {
      text = L("Basic mode: no AI key"); kind = "browser";
    }
    el.dataset.engine = kind;
    $("ai-engine-text").textContent = text;
    const role = (state.roles || []).find((r) => r.id === state.role);
    $("role-indicator").hidden = !role;
    if (role) $("role-indicator").textContent = `${L("You:")} ${L(role.label)}`;
    window.Voice?.updateEngine?.();
  }

  function renderRoles() {
    updateStatus();
    const roles = state.roles || [];
    $("role-picker").hidden = !roles.length;
    $("role-chips").innerHTML = roles.map((r) =>
      `<button type="button" class="role-chip" data-role="${esc(r.id)}" aria-pressed="${state.role === r.id}">${esc(L(r.label))}</button>`).join("");
  }

  function applyAnalysis(r) {
    const resumeAt = state.brief.active ? state.brief.index : null;
    if (resumeAt !== null) window.Voice?.stop();
    Object.assign(state, { analysis: r.analysis, briefing: r.briefing, shortBriefing: r.briefing, timeline: r.timeline || state.timeline, role: r.role,
                           reasons: r.reasons || {} });
    if (state.view === "all") setView("short");
    renderRoles();
    renderTranscript();
    renderRisks();
    renderObligations();
    renderPaper();          // the stamps on the original follow the new ratings
    return resumeAt;
  }

  // Switching language re-makes the briefing in that language and carries on from the same point.
  window.Lang?.onChange(async (code) => {
    window.Voice?.pause();   // never keep talking in the old language (pausing keeps the place to resume from)
    if (!state.sid || !state.briefing) return;
    const sid = state.sid;
    try {
      const r = await api(`/api/sessions/${sid}/language`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ language: code }),
      });
      // the session may have ended (or another document opened) while the briefing was being re-made
      if (state.sid !== sid || !state.doc) return;
      const resumeAt = applyAnalysis(r);
      renderMain();
      window.Lang.apply();
      if (resumeAt !== null) startBriefing(Math.min(resumeAt, (state.briefing.segments || []).length - 1));
    } catch (e) { setStatus($("mic-status"), e.message, true); }
  });

  async function chooseRole(id) {
    const role = state.role === id ? null : id;  // tap again to clear
    try {
      const r = await api(`/api/sessions/${state.sid}/role`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role }),
      });
      applyAnalysis(r);
      // Show and say what changed for them: the "For you" line of the new briefing
      const list = segs();
      const i = list.findIndex((x) => x.heading === L("For you") || /^(For you|உங்களுக்கு|आपके लिए)$/.test(x.heading));
      if (i >= 0) showSegment(i, false);
      const said = r.spoken || (role ? L("Got it. I've adjusted the risks for you.") : L("Okay, showing general risks."));
      speak(i >= 0 ? `${said} ${list[i].say}` : said);
    } catch (e) { setStatus($("mic-status"), e.message, true); }
  }
  $("role-chips").addEventListener("click", (e) => {
    const b = e.target.closest("[data-role]");
    if (b) chooseRole(b.dataset.role);
  });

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
      const sev = s.severity ? `<span class="sev ${s.severity}">${L(SEV_WORD[s.severity])}</span> ` : "";
      html += `<p class="seg" data-seg="${i}"><button type="button" class="seg-play" data-seg-play="${i}" aria-label="Play from here"></button>${sev}${esc(s.text)}${s.clause ? citeChip(s.clause, s.page) : ""}</p>`;
    });
    html += `</div>`;
    if (state.briefing.dropped_claims) {
      const n = state.briefing.dropped_claims;
      html += `<p class="source-note">${n} point${n > 1 ? "s were" : " was"} left out because ${n > 1 ? "they" : "it"} could not be confirmed in the document's text.</p>`;
    }
    p.innerHTML = html;
    if (($("player").dataset.mode || "brief") === "brief") drawBar(list.length);
    if (!state.answering) showSegment(0, false);
  }

  // The player shows whatever SaySure is saying now: the briefing, or the answer to your question.
  const drawBar = (n) => { $("player-bar").innerHTML = Array.from({ length: n }, (_, i) => `<span data-bar="${i}"></span>`).join(""); };
  const markBar = (i) => document.querySelectorAll("[data-bar]").forEach((el) => {
    const k = +el.dataset.bar;
    el.className = k < i ? "done" : k === i ? "now" : "";
  });
  function inkText(text) {     // each new sentence is inked in, like a stamp being pressed
    const el = $("player-text");
    if (el.textContent === text) return;
    el.textContent = text;
    el.classList.remove("ink"); void el.offsetWidth; el.classList.add("ink");
  }
  function playerMode(mode) {
    const p = $("player");
    if ((p.dataset.mode || "brief") === mode) return;
    p.dataset.mode = mode;
    p.setAttribute("aria-label", L(mode === "answer" ? "Spoken answer" : "Spoken briefing"));
    $("player-q").hidden = mode !== "answer";
    if (mode === "brief") { state.answering = null; drawBar(segs().length); }
    p.classList.remove("swap"); void p.offsetWidth; p.classList.add("swap");   // a short ink-wipe shows the switch
  }
  function answerParts(el, r) {
    const nodes = [...el.querySelectorAll(".ans-seg")];
    const say = r.say?.length ? r.say : [r.spoken];
    return say.map((s, i) => {
      const n = nodes[i];
      if (!n) return { text: s, cites: "" };
      const c = n.cloneNode(true);
      c.querySelectorAll(".cite, .calc").forEach((x) => x.remove());
      return { text: c.textContent.trim() || s, cites: [...n.querySelectorAll(".calc, .cite")].map((x) => x.outerHTML).join("") };
    });
  }
  function showAnswerPart(i, playing) {
    const a = state.answering;
    if (!a) return;
    const part = a.parts[i];
    if (!part) return;
    playerMode("answer");
    a.index = i;
    $("player-section").textContent = L(a.r.not_found ? "Not in the document" : "Your answer");
    $("player-count").textContent = a.parts.length > 1 ? `${i + 1} ${L("of")} ${a.parts.length}` : "";
    inkText(part.text);
    $("player-cite").innerHTML = part.cites;
    markBar(i);
    setPlayIcon(playing);
  }

  function showSegment(i, playing) {
    const list = segs();
    const s = list[i];
    if (!s) return;
    playerMode("brief");
    $("player-section").textContent = s.heading;
    $("player-count").textContent = `${i + 1} of ${list.length}`;
    inkText(s.text);
    $("player-cite").innerHTML = (s.severity ? `<span class="sev ${s.severity}">${L(SEV_WORD[s.severity])}</span>` : "") + (s.clause ? citeChip(s.clause, s.page) : "");
    markBar(i);
    document.querySelectorAll(".seg.speaking").forEach((el) => el.classList.remove("speaking"));
    const el = document.querySelector(`[data-seg="${i}"]`);
    if (playing && el) el.classList.add("speaking");
    document.querySelectorAll("[data-num]").forEach((n) => n.classList.toggle("lit", playing && s.text.includes(n.dataset.num)));
    if (s.clause) paperFocus(s.clause, "lit");
    setPlayIcon(playing);
  }

  // ---------- short briefing / every clause ----------
  state.view = "short";
  function setView(view) {
    state.view = view;
    $("view-short").setAttribute("aria-pressed", String(view === "short"));
    $("view-all").setAttribute("aria-pressed", String(view === "all"));
  }
  async function playEveryClause() {
    if (!state.sid) return;
    window.Voice?.stop();
    setView("all");
    try {
      const r = await api(`/api/sessions/${state.sid}/walkthrough`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ language: lang() }),
      });
      state.briefing = r.briefing;
      renderTranscript();
      selectTab("briefing");
      startBriefing(0);
    } catch (e) { setView("short"); setStatus($("mic-status"), e.message, true); }
  }
  function playShort() {
    window.Voice?.stop();
    setView("short");
    if (state.shortBriefing) state.briefing = state.shortBriefing;
    renderTranscript();
    startBriefing(0);
  }
  $("view-all").addEventListener("click", () => {
    window.Voice?.unlock();
    if (state.view !== "all") playEveryClause();
    else if (state.answering) startBriefing(state.brief.done ? 0 : state.brief.index);
  });
  $("view-short").addEventListener("click", () => {
    window.Voice?.unlock();
    if (state.view !== "short") playShort();
    else if (state.answering) startBriefing(state.brief.done ? 0 : state.brief.index);   // back from an answer
  });

  function setPlayIcon(playing) {
    $("player").classList.toggle("is-playing", playing);
    document.body.classList.toggle("is-speaking", playing);   // the lit clause on the paper pulses while spoken
    $("p-play").setAttribute("aria-label", state.answering ? (playing ? "Pause answer" : "Play answer again")
      : playing ? "Pause briefing" : state.brief.done ? "Play briefing again" : "Play briefing");
  }

  function startBriefing(from = 0) {
    const list = segs();
    if (!list.length || !window.Voice) return;
    state.answering = null;
    playerMode("brief");
    state.brief = { index: from, active: true, done: false };
    window.Voice.speakQueue(list.map((s) => ({ say: s.say })), {
      start: from, slow: state.slow,
      hooks: {
        onSegment: (i) => { state.brief.index = i; showSegment(i, true); },
        onPause: (i) => { if (!state.answering) showSegment(i, false); },
        onStop: () => { state.brief.active = false; if (!state.answering) showSegment(state.brief.index, false); },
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
    const a = state.answering;
    if ((state.brief.active || a) && window.Voice.isActive()) {
      if (window.Voice.isPlaying()) window.Voice.pause(); else window.Voice.resume();
    } else if (a) {
      speakAnswer(a.el, a.r, a.done ? 0 : a.index);
    } else {
      startBriefing(state.brief.done ? 0 : state.brief.index);
    }
  });
  const stepPlayer = (d) => {
    const a = state.answering;
    if ((state.brief.active || a) && window.Voice.isActive()) window.Voice.jump(d);
    else if (a) speakAnswer(a.el, a.r, Math.max(0, Math.min(a.parts.length - 1, a.index + d)));
    else startBriefing(Math.max(0, Math.min(segs().length - 1, state.brief.index + d)));
  };
  $("p-prev").addEventListener("click", () => stepPlayer(-1));
  $("p-next").addEventListener("click", () => stepPlayer(1));
  $("p-speed").addEventListener("click", () => {
    state.slow = !state.slow;
    $("p-speed").setAttribute("aria-pressed", String(state.slow));
    $("p-speed").textContent = state.slow ? "Normal speed" : "Slower";
    window.Voice?.setSlow(state.slow);
  });

  // ---------- G11: comprehension check ----------
  const quiz = { active: false, questions: [], i: 0, answered: false };

  function showQuiz(on) {
    $("quiz").hidden = !on;
    $("player").hidden = on;
    quiz.active = on;
  }

  async function startQuiz() {
    window.Voice?.stop();
    try {
      const r = await api(`/api/sessions/${state.sid}/quiz`, { method: "POST" });
      Object.assign(quiz, { questions: r.questions, i: 0 });
      showQuiz(true);
      showQuestion(r.intro);
      $("quiz").scrollIntoView({ block: "nearest" });
    } catch (e) { setStatus($("mic-status"), e.message, true); }
  }

  function showQuestion(intro) {
    const q = quiz.questions[quiz.i];
    quiz.answered = false;
    $("quiz-count").textContent = `${quiz.i + 1} of ${quiz.questions.length}`;
    $("quiz-prompt").textContent = q.prompt;
    $("quiz-text").textContent = q.text;
    $("quiz-feedback").textContent = "";
    $("quiz-next").hidden = true;
    $("quiz-options").innerHTML = q.options.map((o, k) =>
      `<button type="button" class="quiz-opt" data-opt="${k}"><b>${"ABC"[k]}</b> ${esc(o)}</button>`).join("");
    window.Voice?.speakQueue([intro, q.say].filter(Boolean).map((say) => ({ say })), { slow: state.slow });
  }

  async function answerQuiz(payload) {
    if (!quiz.active || quiz.answered) return;
    const q = quiz.questions[quiz.i];
    try {
      const r = await api(`/api/sessions/${state.sid}/quiz/answer`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qid: q.id, ...payload }),
      });
      if (!r.understood) { speak(r.say); $("quiz-feedback").textContent = r.say; return; }
      quiz.answered = true;
      document.querySelectorAll(".quiz-opt").forEach((b) => {
        const k = +b.dataset.opt;
        b.disabled = true;
        if (k === r.answer) b.classList.add("right");
        if (k === r.choice && !r.correct) b.classList.add("wrong");
      });
      $("quiz-feedback").textContent = r.say;
      const last = quiz.i >= quiz.questions.length - 1;
      $("quiz-next").hidden = last;
      window.Voice?.speakQueue([{ say: r.say }], {
        slow: state.slow,
        hooks: { onDone: () => { if (!last && quiz.active && quiz.answered) { quiz.i++; showQuestion(); } } },
      });
    } catch (e) { setStatus($("quiz-feedback"), e.message, true); }
  }

  $("quiz-options").addEventListener("click", (e) => {
    const b = e.target.closest("[data-opt]");
    if (b) answerQuiz({ choice: +b.dataset.opt });
  });
  $("quiz-next").addEventListener("click", () => { window.Voice?.stop(); quiz.i++; showQuestion(); });
  $("quiz-close").addEventListener("click", () => { window.Voice?.stop(); showQuiz(false); });
  $("p-quiz").addEventListener("click", startQuiz);

  // ---------- risks / obligations / clauses ----------
  function renderRisks() {
    const rank = { red: 0, amber: 1, green: 2 };
    const flags = [...state.analysis.flags].sort((a, b) => rank[a.severity] - rank[b.severity]);
    const p = $("panel-risks");
    if (!flags.length) {
      p.innerHTML = `<p class="empty">Nothing was flagged as risky. Please still listen to the payment and ending terms.</p>`;
      return;
    }
    const count = (sev) => flags.filter((f) => f.severity === sev).length;
    const tally = [["red", "serious"], ["amber", "to check"], ["green", "fine"]]
      .filter(([sev]) => count(sev)).map(([sev, word]) => `<span class="tally ${sev}"><b>${count(sev)}</b> ${L(word)}</span>`).join("");
    // questions for the other party, gathered from the serious and check-this clauses (questions only, never advice)
    const asks = [];
    for (const f of flags) {
      if (f.severity === "green") continue;
      for (const q of f.ask || []) if (!asks.some((a) => a.q === q)) asks.push({ q, f });
    }
    p.innerHTML = `<p class="tally-row">${tally}</p>
      <ul class="risk-list">${flags.map((f) => `
      <li class="risk" data-sev="${f.severity}">
        <div>
          <div class="risk-head"><span class="sev ${f.severity}">${L(SEV_WORD[f.severity])}</span>${citeChip(f.clause, f.page)}${f.clause_title ? `<span class="sub">${esc(f.clause_title)}</span>` : ""}${f.personal ? `<span class="for-you">For you</span>` : ""}${f.source === "ai" ? `<span class="ai-found" title="${esc(L("Only the AI flagged this. Read the clause to be sure."))}">${L("AI found this: check the clause")}</span>` : ""}</div>
          <p>${esc(state.reasons?.[f.reason] || f.reason)}</p>
          ${f.escalate ? `<p class="lawyer">This could seriously affect you. Consider talking to a lawyer or trusted advisor before agreeing. <button type="button" class="text-btn help-link">Free legal help</button></p>` : ""}
        </div>
      </li>`).join("")}</ul>
      ${asks.length ? `<section class="ask-before" aria-labelledby="ask-before-h">
        <h3 id="ask-before-h">Before you sign, you could ask</h3>
        <ul>${asks.slice(0, 8).map(({ q, f }) => `<li><span>${esc(L(q))}</span>${citeChip(f.clause, f.page)}</li>`).join("")}</ul>
      </section>` : ""}
      <p class="source-note">${state.analysis.ai_used ? "Flags combine SaySure's clause checks with AI reading, and each one points to its clause." : "These flags come from SaySure's clause checks, and each one points to its clause."}</p>`;
  }

  function renderObligations() {
    window.Timeline.render($("panel-obligations"), state, { esc, citeChip });
    const tl = state.timeline;
    if (tl && (tl.recurring.length || tl.dated.length)) {
      $("panel-obligations").insertAdjacentHTML("afterbegin",
        `<div class="cal-row"><button type="button" id="add-calendar" class="primary small">Add reminders to my calendar</button><span id="cal-status" class="sub" role="status"></span></div>`);
    }
  }

  // G5: reminders as a calendar file (works with Google Calendar, Outlook, Apple Calendar)
  async function addToCalendar() {
    try {
      const res = await fetch(`/api/sessions/${state.sid}/calendar.ics`);
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || "Couldn't make the calendar file.");
      const added = res.headers.get("X-SaySure-Added");
      const url = URL.createObjectURL(await res.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: "saysure-reminders.ics" });
      document.body.appendChild(a); a.click(); a.remove();
      const msg = `Downloaded ${added} reminder${added === "1" ? "" : "s"}. Open the file to add ${added === "1" ? "it" : "them"} to your calendar, with an alert the day before.`;
      $("cal-status").textContent = msg;
      speak(msg);
    } catch (e) { $("cal-status").textContent = e.message; }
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
  const TABS = ["briefing", "risks", "obligations", "clauses", "changes"];
  function selectTab(name) {
    for (const t of TABS) {
      $(`tab-${t}`).setAttribute("aria-selected", String(t === name));
      $(`panel-${t}`).hidden = t !== name;
    }
    moveTabMark();
  }
  // The violet underline slides to the chosen tab
  function moveTabMark() {
    const bar = $("screen-main").querySelector(".tabs");
    const on = bar.querySelector('[aria-selected="true"]');
    if (!on || !on.offsetWidth) return;
    bar.style.setProperty("--tab-x", `${on.offsetLeft}px`);
    bar.style.setProperty("--tab-w", `${on.offsetWidth}px`);
    bar.classList.add("slide");
  }
  addEventListener("resize", moveTabMark);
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
    if (cite) {
      if (paperDocked()) paperFocus(cite.dataset.clause, "flash"); else openClause(cite.dataset.clause);
      return;
    }
    const read = e.target.closest("[data-read]");
    if (read) { goToClause(read.dataset.read, { read: true }); return; }
    if (e.target.closest(".help-link")) { $("help-dialog").showModal(); return; }
    if (e.target.closest("#add-calendar")) { addToCalendar(); return; }
    const segPlay = e.target.closest("[data-seg-play]");
    if (segPlay) { startBriefing(+segPlay.dataset.segPlay); }
  });

  // ---------- conversation ----------
  function addQuestion(text) {
    $("suggest").hidden = true;
    $("ask-hint").hidden = true;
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
      let k = 0;
      const lead = r.lead ? `<p class="ans-seg ans-lead" data-ans="${k++}">${esc(r.lead)}</p>` : "";
      const general = (r.general || []).map((g) => `<p class="ans-seg ans-general" data-ans="${k++}" data-note="${esc(L("General meaning, not from your document"))}">${esc(g)}</p>`).join("");
      const calc = (c) => (c ? `<span class="calc" title="${esc(L("Worked out from the clause"))}">${esc(c.replace(/ x /g, " × "))}</span>` : "");
      el.innerHTML = lead + general + r.sentences.map((s) => `<p class="ans-seg" data-ans="${k++}">${esc(s.text)}${calc(s.calculation)}${citeChip(s.clause, s.page)}${(s.also || []).map((a) => citeChip(a, (state.doc.clauses.find((c) => c.clause_id === a) || {}).page_start || s.page)).join("")}</p>`).join("") +
        (r.escalate ? `<p class="lawyer">${esc(L("This is important. Consider speaking to a lawyer or trusted advisor before agreeing."))} <button type="button" class="text-btn help-link">${esc(L("Free legal help"))}</button></p>` : "") +
        (r.follow_up ? `<button type="button" class="follow" data-follow="${esc(r.follow_up)}">${esc(r.follow_up)}</button>` : "");
    }
    updateStatus((r.notices || []).some((n) => /^The AI service is busy for a moment/.test(n)));
    if (r.mode === "ai" && state.aiDown) {  // AI recovered mid-session: show it
      state.aiDown = false; state.mode = "ai"; state.notice = null;
      $("main-notice").hidden = true;
      const badge = $("doc-title").querySelector(".mode");
      if (badge) { badge.className = "mode ai"; badge.textContent = L("AI explanations"); }
      updateStatus();
    }
    for (const n of r.notices || []) {
      if (quietNote(n)) continue;
      el.insertAdjacentHTML("beforeend", `<p class="note">${esc(n)}</p>`);
      if (/^AI explanations are unavailable/.test(n)) {  // AI failed mid-session: switch modes visibly
        state.aiDown = true; state.mode = "basic"; state.notice = n;
        $("main-notice").hidden = false; $("main-notice").textContent = n;
        $("doc-title").querySelector(".mode").className = "mode basic";
        $("doc-title").querySelector(".mode").textContent = L("Basic mode");
      }
    }
    el.querySelector(".follow")?.addEventListener("click", (e) => ask(e.currentTarget.dataset.follow));
    el.insertAdjacentHTML("beforeend", `<button type="button" class="text-btn replay">Play again</button>`);
    el.querySelector(".replay").addEventListener("click", () => speakAnswer(el, r));
    el.scrollIntoView({ block: "nearest" });
    const first = el.querySelector(".cite");  // show the answer's source on the paper, voice or not
    if (first && paperDocked()) paperFocus(first.dataset.clause, "flash");
  }

  function speakAnswer(el, r, start = 0) {
    const items = (r.say?.length ? r.say : [r.spoken]).map((say) => ({ say }));
    const question = el.previousElementSibling?.classList.contains("q") ? el.previousElementSibling.textContent : "";
    state.answering = { el, r, parts: answerParts(el, r), index: start, done: false };
    if (state.brief.active) state.brief.active = false;
    playerMode("answer");
    $("player-q").textContent = question ? `“${question}”` : "";
    drawBar(state.answering.parts.length);
    showAnswerPart(start, false);
    const quiet = () => { el.classList.remove("is-speaking"); el.querySelectorAll(".speaking").forEach((p) => p.classList.remove("speaking")); };
    const mine = () => state.answering && state.answering.el === el;
    window.Voice?.speakQueue(items, {
      slow: state.slow, start,
      hooks: {
        onSegment: (i) => {
          el.querySelectorAll(".ans-seg").forEach((p) => p.classList.toggle("speaking", +p.dataset.ans === i));
          el.classList.add("is-speaking");
          if (mine()) showAnswerPart(i, true);
          const c = el.querySelector(`.ans-seg[data-ans="${i}"] .cite`);
          if (c) paperFocus(c.dataset.clause, "flash");
        },
        onPause: (i) => { if (mine()) showAnswerPart(i, false); },
        onDone: () => {
          quiet();
          if (!mine()) return;
          state.answering.done = true;
          showAnswerPart(0, false);   // rest on the headline answer, not on its last line
          document.querySelectorAll("[data-bar]").forEach((b) => (b.className = "done"));
        },
        onStop: () => { quiet(); if (mine()) setPlayIcon(false); },
      },
    });
  }

  async function ask(text) {
    text = (text || "").trim();
    if (!text || !state.sid) return;
    window.Voice?.stop();
    if (quiz.active) {  // while the quick check is open, speech answers it
      if (/^(stop|end|exit|close)( the)?( quiz| check)?$/i.test(text)) { showQuiz(false); return; }
      if (!quiz.answered) { answerQuiz({ text }); return; }
    }
    const el = addQuestion(text);
    try {
      const r = await api(`/api/sessions/${state.sid}/ask`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, language: lang() }),
      });
      if (r.kind === "clarify") {
        el.classList.remove("thinking");
        el.innerHTML = `<p>${esc(r.clarify.question)}</p><div class="choices">${r.clarify.options
          .map((o) => `<button type="button" class="choice">${esc(o)}</button>`).join("")}</div>`;
        el.querySelectorAll(".choice").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));
        speak(r.spoken);
        return;
      }
      if (r.kind === "role") {
        el.previousElementSibling.remove(); el.remove();
        applyAnalysis(r);
        logNote(r.question, r.spoken);
        speak(r.spoken);
        return;
      }
      if (r.kind !== "answer") {
        // Navigation / control commands ("skip to payment terms", "go back", "stop")
        el.previousElementSibling.remove(); el.remove();
        window.Voice?.runResult(r, { goToClause, log: logNote, startQuiz, playEveryClause });
        return;
      }
      renderAnswer(el, r);
      speakAnswer(el, r);
    } catch (e) {
      el.classList.remove("thinking");
      el.classList.add("error");
      el.innerHTML = `<p>${esc(e.message)}</p><button class="primary small retry">Try again</button>`;
      el.querySelector(".retry").addEventListener("click", () => { el.previousElementSibling.remove(); el.remove(); ask(text); });
      el.scrollIntoView({ block: "nearest" });   // shown, not spoken: problems are never read aloud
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
    showQuiz(false);
    Object.assign(state, { sid: null, doc: null, analysis: null, briefing: null, timeline: null, mode: null, notice: null,
                           current: null, aiDown: false, answering: null, brief: { index: 0, active: false, done: false } });
    $("log").innerHTML = "";
    // a clean desk for the next document: close the paste and link forms, empty them
    for (const [btn, form] of [["show-paste", "paste-form"], ["show-link", "link-form"]]) {
      $(form).hidden = true; $(btn).setAttribute("aria-expanded", "false");
    }
    $("paste-text").value = ""; $("link-url").value = "";
    setStatus($("upload-status"), "Session ended. Your document has been deleted from this session.");
    $("tab-changes").hidden = true;
    renderSaved();
    show("screen-upload");
  }
  $("end-session").addEventListener("click", endSession);

  // ---------- V2: compare two versions ----------
  $("open-compare").addEventListener("click", () => {
    setStatus($("compare-status"), "");
    $("compare-sample").hidden = state.doc?.filename !== "rental_agreement.pdf";
    $("compare-dialog").showModal();
  });
  async function runCompare(file) {
    if (!file) return;
    setStatus($("compare-status"), "Comparing…");
    const fd = new FormData(); fd.append("file", file);
    try {
      const r = await api(`/api/sessions/${state.sid}/compare`, { method: "POST", body: fd });
      $("compare-dialog").close();
      renderChanges(r);
      $("tab-changes").hidden = false;
      selectTab("changes");
      window.Voice?.speakQueue(r.say.map((say) => ({ say })), { slow: state.slow });
    } catch (e) { setStatus($("compare-status"), e.message, true); }
    finally { $("compare-file").value = ""; }
  }
  $("compare-file").addEventListener("change", (e) => runCompare(e.target.files[0]));
  $("compare-sample").addEventListener("click", async () => {
    const res = await fetch("/static/samples/rental_agreement_v2.pdf");
    runCompare(new File([await res.blob()], "rental_agreement_v2.pdf", { type: "application/pdf" }));
  });
  function renderChanges(r) {
    const KIND = { changed: "Changed", added: "New", removed: "Removed" };
    $("panel-changes").innerHTML = `<p class="sub">Comparing ${esc(r.old_name)} with ${esc(r.new_name)}.</p>` + (r.changes.length ? `<ul class="change-list">${r.changes.map((c) => `
      <li class="change" data-kind="${c.kind}">
        <div class="risk-head"><span class="kind">${KIND[c.kind]}</span><b>${esc(c.label)} ${esc(c.clause)}</b>${c.title ? `<span class="sub">${esc(c.title)}</span>` : ""}${c.new_risk ? `<span class="sev ${c.new_risk}">${L(SEV_WORD[c.new_risk])}</span>` : ""}</div>
        ${c.values.length ? `<p class="values">${c.values.map(([a, b]) => `<s>${esc(a)}</s> → <b>${esc(b)}</b>`).join("; ")}</p>` : ""}
        ${c.kind !== "added" && c.old_text ? `<p class="old"><span class="sub">Before:</span> ${esc(c.old_text)}</p>` : ""}
        ${c.new_text ? `<p><span class="sub">${c.kind === "added" ? "New text" : "Now"}:</span> ${esc(c.new_text)}</p>` : ""}
      </li>`).join("")}</ul>` : `<p class="empty">No changes found.</p>`);
  }

  // ---------- V2: share a summary (consent first) ----------
  function shareText() {
    const a = state.analysis, b = state.briefing;
    const lines = [`SaySure summary: ${TYPE_NAMES[a.document_type] || "Document"} (${state.doc.page_count} pages)`];
    if (b?.display_numbers?.length) lines.push(`Key amounts and dates: ${b.display_numbers.slice(0, 6).join(", ")}`);
    const top = a.top_risks.slice(0, 3);
    if (top.length) {
      lines.push("Things to watch:");
      for (const f of top) lines.push(`- ${SEV_WORD[f.severity]}, ${labelOf(f.clause)} ${f.clause}: ${f.reason}`);
    }
    lines.push("SaySure explains documents; it is not legal advice.");
    return lines.join("\n");
  }
  $("open-share").addEventListener("click", () => {
    const text = shareText();
    $("share-preview").textContent = text;
    $("share-consent").checked = false;
    $("share-whatsapp").classList.add("disabled"); $("share-whatsapp").setAttribute("aria-disabled", "true");
    $("share-whatsapp").removeAttribute("href");
    $("share-copy").disabled = true;
    $("share-dialog").showModal();
  });
  $("share-consent").addEventListener("change", (e) => {
    const ok = e.target.checked;
    $("share-whatsapp").classList.toggle("disabled", !ok);
    $("share-whatsapp").setAttribute("aria-disabled", String(!ok));
    if (ok) $("share-whatsapp").href = `https://wa.me/?text=${encodeURIComponent($("share-preview").textContent)}`;
    else $("share-whatsapp").removeAttribute("href");
    $("share-copy").disabled = !ok;
  });
  $("share-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("share-preview").textContent); $("share-copy").textContent = "Copied"; } catch { /* ignore */ }
  });

  // ---------- Memory: optional encrypted save ----------
  const SAVED_KEY = "saysure.saved";
  const readSaved = () => { try { return JSON.parse(localStorage.getItem(SAVED_KEY) || "[]").filter((x) => x.expires * 1000 > Date.now()); } catch { return []; } };
  const writeSaved = (list) => { try { localStorage.setItem(SAVED_KEY, JSON.stringify(list)); } catch { /* storage blocked */ } };
  function renderSaved() {
    const list = readSaved();
    $("saved-list").hidden = !list.length;
    $("saved-items").innerHTML = list.map((x) => `
      <li><span><b>${esc(x.name)}</b> <span class="sub">${esc(TYPE_NAMES[x.document_type] || "Document")}, kept until ${new Date(x.expires * 1000).toLocaleDateString()}</span></span>
      <span class="saved-actions"><button type="button" class="primary small" data-open-saved="${esc(x.saved_id)}">Open</button>
      <button type="button" class="text-btn" data-delete-saved="${esc(x.saved_id)}">Delete</button></span></li>`).join("");
  }
  $("open-save").addEventListener("click", () => { setStatus($("save-status"), ""); $("save-dialog").showModal(); });
  $("save-confirm").addEventListener("click", async () => {
    try {
      const r = await api(`/api/sessions/${state.sid}/save`, { method: "POST" });
      writeSaved([...readSaved().filter((x) => x.saved_id !== r.saved_id), r]);
      setStatus($("save-status"), `Saved, encrypted, for ${r.days} days. Find it on the start screen.`);
    } catch (e) { setStatus($("save-status"), e.message, true); }
  });
  $("saved-items").addEventListener("click", async (e) => {
    const open = e.target.closest("[data-open-saved]"), del = e.target.closest("[data-delete-saved]");
    const id = (open || del)?.dataset.openSaved || (open || del)?.dataset.deleteSaved;
    if (!id) return;
    const item = readSaved().find((x) => x.saved_id === id);
    if (!item) return;
    if (del) {
      try { await api(`/api/saved/${id}/delete`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: item.key }) }); } catch { /* already gone */ }
      writeSaved(readSaved().filter((x) => x.saved_id !== id));
      renderSaved();
      return;
    }
    window.Voice?.unlock();
    try {
      const r = await api(`/api/saved/${id}/open`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: item.key }) });
      const d = r.document, an = r.analysis;
      Object.assign(state, { sid: d.session_id, doc: d, aiConfigured: d.ai_configured, caps: d.capabilities, aiDown: false,
        analysis: an.analysis, briefing: an.briefing, timeline: an.timeline, mode: an.mode, notice: an.notice,
        roles: an.roles || [], role: an.role, reasons: an.reasons || {} });
      renderMain(); show("screen-main"); startBriefing(0);
    } catch (e) {
      setStatus($("upload-status"), e.message, true);
      writeSaved(readSaved().filter((x) => x.saved_id !== id)); renderSaved();
    }
  });
  renderSaved();

  // ---------- The landing demo: what the paper says, and what SaySure tells you ----------
  // Real clauses from the three sample documents, with what SaySure actually works out for them.
  const DEMO = [
    { doc: "Rental agreement", clause: "Clause 6.3",
      legal: "If the Tenant leaves during the lock-in period, the Tenant <mark>forfeits two months' rent</mark> from the deposit.",
      plain: "Leave before 6 months and you lose Rs. 25,000 of your deposit.", sev: "red" },
    { doc: "Internship offer", clause: "Clause 3",
      legal: "If you accept a full-time offer, you agree to serve the Company for 24 months. If you leave before that, you shall <mark>pay Rs. 1,50,000</mark> as liquidated damages.",
      plain: "Take the job and quit within two years, and you owe Rs. 1,50,000.", sev: "red" },
    { doc: "Shop loan", clause: "Clause 4",
      legal: "Prepayment within the first 12 months <mark>attracts a charge of 4%</mark> of the outstanding amount.",
      plain: "Pay the loan off in the first year and you are charged 4% extra.", sev: "amber" },
  ];
  let demoAt = 0, demoTimer = null;
  function showDemo(i) {
    const d = DEMO[i];
    const fig = $("demo");
    const apply = () => {
      $("demo-doc").textContent = L(d.doc);
      $("demo-clause").textContent = d.clause;
      $("demo-legal").innerHTML = d.legal;
      $("demo-plain").textContent = L(d.plain);
      const st = $("demo-stamp");   // pressed again for every example (CSS animation restarts with the class)
      st.className = "demo-stamp"; void st.offsetWidth;
      st.className = `demo-stamp ${d.sev} press`;
      st.textContent = L(d.sev === "red" ? "Serious" : "Check");
      fig.querySelector(".demo-label").textContent = L("SaySure says");
      fig.querySelectorAll("[data-demo]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.demo === i)));
      fig.classList.remove("swap");
      restartBar();
    };
    demoAt = i;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { apply(); return; }
    fig.classList.add("swap");
    setTimeout(apply, 320);
  }
  // the active dot fills like a progress bar until the next example (empty while paused under the pointer)
  function restartBar() {
    const fig = $("demo");
    fig.classList.remove("cycling");
    if (demoTimer) { void fig.offsetWidth; fig.classList.add("cycling"); }
  }
  function stopDemo() {
    clearInterval(demoTimer);
    demoTimer = null;
    restartBar();
  }
  function runDemo() {
    clearInterval(demoTimer);
    demoTimer = null;
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      demoTimer = setInterval(() => { if (!$("screen-upload").hidden) showDemo((demoAt + 1) % DEMO.length); }, 6500);
    }
    restartBar();
  }
  $("demo").addEventListener("click", (e) => {
    const b = e.target.closest("[data-demo]");
    if (b) { showDemo(+b.dataset.demo); runDemo(); }
  });
  $("demo").addEventListener("mouseenter", stopDemo);
  $("demo").addEventListener("mouseleave", runDemo);
  $("demo").addEventListener("focusin", stopDemo);
  showDemo(0);
  runDemo();
  window.Lang?.onChange(() => showDemo(demoAt));

  // ---------- AI connection: fuller explanations ----------
  const AI_GET = { gemini: "https://aistudio.google.com/apikey", groq: "https://console.groq.com/keys", openai: "https://platform.openai.com/api-keys" };
  let aiInfo = null;
  function drawAi() {
    const card = $("ai-card");
    if (!aiInfo) return;
    const on = aiInfo.connected.length > 0;
    const names = aiInfo.services.map((x) => x.label).join(", ");
    card.classList.toggle("on", on);
    $("ai-state").textContent = on
      ? L("AI explanations are on") + `: ${names}.`
      : L("Basic mode: answers use the document's own words. Add a free AI key for fuller explanations.");
    $("open-ai").hidden = !aiInfo.can_edit;
    $("open-ai").textContent = L(on ? "Manage AI" : "Connect a free AI");
    if (!on && !aiInfo.can_edit) $("ai-state").textContent += " " + L("Whoever runs this SaySure can add a free Gemini or Groq key.");
    // Visitors don't need a list of services. Show the card only on the computer running SaySure, with no key yet.
    card.hidden = on || !aiInfo.can_edit;
    $("ai-connected").innerHTML = aiInfo.services.map((x) =>
      `<li><span>${esc(x.label)}${x.resting_for_s ? ` (${esc(L("resting after an error"))})` : ""}</span>` +
      (aiInfo.can_edit ? `<button type="button" class="text-btn" data-remove="${esc(x.name)}">${esc(L("Remove"))}</button>` : "") + "</li>").join("");
  }
  async function loadAi() {
    try { aiInfo = await api("/api/settings/ai"); drawAi(); } catch { /* older server */ }
  }
  $("open-ai").addEventListener("click", () => { setStatus($("ai-status"), ""); $("ai-key").value = ""; $("ai-dialog").showModal(); });
  document.querySelectorAll('input[name="ai-service"]').forEach((r) => r.addEventListener("change", () => { $("ai-get").href = AI_GET[r.value]; }));
  $("ai-save").addEventListener("click", async () => {
    const service = document.querySelector('input[name="ai-service"]:checked').value;
    const key = $("ai-key").value.trim();
    if (!key) { setStatus($("ai-status"), L("Paste your key first."), true); return; }
    $("ai-save").disabled = true;
    setStatus($("ai-status"), L("Testing the key…"));
    try {
      const r = await fetch("/api/settings/ai", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ service, key }) });
      const d = await r.json();
      aiInfo = d.services ? d : aiInfo;
      setStatus($("ai-status"), d.message || d.error || "", !r.ok);
      if (r.ok) { $("ai-key").value = ""; drawAi(); }
    } catch (e) { setStatus($("ai-status"), e.message, true); }
    $("ai-save").disabled = false;
  });
  $("ai-connected").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-remove]");
    if (!b) return;
    const r = await fetch("/api/settings/ai", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ service: b.dataset.remove, remove: true }) });
    const d = await r.json();
    if (d.services) { aiInfo = d; drawAi(); }
    setStatus($("ai-status"), d.message || "", !r.ok);
  });
  loadAi();
  window.Lang?.onChange(() => drawAi());

  // the glass top bar gets an edge once the page scrolls under it
  const topBar = document.querySelector(".bar");
  const edgeBar = () => topBar?.classList.toggle("scrolled", window.scrollY > 4);
  window.addEventListener("scroll", edgeBar, { passive: true });
  edgeBar();
  // a language switch fades the words in (restart the animation each time)
  window.Lang?.onChange(() => {
    document.body.classList.remove("relang");
    void document.body.offsetWidth;
    document.body.classList.add("relang");
  });

  // Say before upload whether photos and scans can be read here, and by whom.
  (async () => {
    try {
      const o = (await (await fetch("/api/health")).json()).ocr;
      const note = $("ocr-note");
      if (!o) return;
      if (!o.engine) { note.dataset.en = o.hint; note.textContent = o.hint; note.className = "ocr-note warn"; note.hidden = false; }
      if (o.ai_option) {   // offered, never on by default and never remembered
        $("ai-read").hidden = false;
        $("ai-read-box").checked = false;
        $("ai-read-service").textContent = o.ai_service ? `(${o.ai_service})` : "";
      }
      else if (o.cloud) {
        const msg = "Photos and scans are read by an AI service here, so names and numbers on the image are not masked.";
        note.dataset.en = msg; note.textContent = L(msg); note.className = "ocr-note"; note.hidden = false;
      }
    } catch { /* offline: uploads will explain */ }
  })();
  $("open-help").addEventListener("click", () => $("help-dialog").showModal());

  // expose for voice.js and tests
  window.SaySure = { ask, state, goToClause, selectTab, startBriefing, updateStatus };

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
