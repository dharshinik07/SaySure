/* SaySure voice layer.
   - Tap the mic to talk; recording stops by itself after you pause (voice-activity detection).
   - Tapping the mic while SaySure is speaking interrupts it.
   - Speech -> server speech-to-text (Whisper, or Gemini listening) -> read-back of numbers/dates -> question.
     The browser's own recognition runs alongside as a silent backup, so if the server can't transcribe
     (quota, network, resting), the question is still answered without asking the user to repeat it.
   - Replies are spoken in the chosen language: the device's own voice for that language, else SaySure's
     online voice (all six languages). An English voice never reads another language.
   - No dictation app is required. Typing, or any dictation tool such as Wispr Flow, also works. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let audioEl = null;
  let lastSpoken = { items: null, index: 0, slow: false };
  let speakToken = 0;
  let rec = null;                // { recorder, stream, ctx, raf, chunks }
  let busy = false;

  const L = (en) => (window.Lang ? window.Lang.t(en) : en);
  const lang = () => window.Lang?.code || "en";
  const status = (msg) => { $("mic-status").textContent = msg ? L(msg) : ""; };
  const sid = () => window.SaySure?.state.sid;

  // ---------- speaking: a queue of sentences ----------
  // Every spoken thing is a queue of items { say, slow }. Hooks tell the page which
  // item is playing so it can highlight that sentence and its clause.
  let q = null;            // { items, index, hooks, playing }
  let prefetch = null;     // { start, text, language, promise }: the next chunk of online audio, fetched while one plays

  function showStop(on) { $("stop-speaking").hidden = !on; }

  function halt() {
    speakToken++;
    if (audioEl) { audioEl.pause(); audioEl.src = ""; audioEl = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    prefetch = null;
  }

  function stop() {
    halt();
    const hooks = q?.hooks;
    if (q) q.playing = false;
    q = null;
    showStop(false);
    hooks?.onStop?.();
  }

  // Which voice speaks:
  // 1. the device's own voice, when it really speaks this language (Edge, Android, Safari often have Tamil/Hindi);
  // 2. otherwise SaySure's online voice, which speaks all six languages (Gemini speech, checked by transcribing back);
  // 3. never an English voice reading Tamil, Kannada... If neither can speak, the sentence waits on screen with a
  //    message, so nothing is skipped and the user knows why.
  const serverOn = () => window.SaySure?.state.aiConfigured && window.SaySure?.state.caps?.tts !== false;
  const langName = () => window.Lang?.NATIVE?.[lang()] || "English";
  const say = (msg) => L(msg).replace("{lang}", langName());

  async function fetchAudio(text, slow, language) {
    const res = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, slow, language }) });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      const err = new Error(body.error || "server speech unavailable");
      err.retry = Number(body.retry_s) || 0;
      throw err;
    }
    return URL.createObjectURL(await res.blob());
  }

  const voicesReady = () => new Promise((resolve) => {
    if (!("speechSynthesis" in window)) return resolve([]);
    const v = speechSynthesis.getVoices();
    if (v.length) return resolve(v);
    const t = setTimeout(() => resolve(speechSynthesis.getVoices()), 1200);
    speechSynthesis.addEventListener("voiceschanged", () => { clearTimeout(t); resolve(speechSynthesis.getVoices()); }, { once: true });
  });

  function voiceFor(voices, code) {
    const norm = (l) => (l || "").replace("_", "-").toLowerCase();
    const want = code.toLowerCase();
    return voices.find((x) => norm(x.lang) === want) || voices.find((x) => norm(x.lang).startsWith(want.slice(0, 2) + "-"))
      || voices.find((x) => norm(x.lang) === want.slice(0, 2));
  }

  // The sentence split into script runs (an English quote inside a Tamil explanation), each with its device voice;
  // null when any run's language has no voice on this device.
  function devicePlan(voices, text) {
    if (!voices.length) return null;
    const parts = window.Lang ? window.Lang.runs(text) : [{ text, lang: "en-IN" }];
    const plan = parts.map((p) => ({ ...p, voice: voiceFor(voices, p.lang) }));
    return plan.every((p) => p.voice) ? plan : null;
  }

  // Nobody can speak this sentence now: stay on it (nothing is skipped) and say why.
  const NO_VOICE = "This device has no {lang} voice and SaySure's online voice is not available right now. Read along on screen, or press play to try again.";
  let voiceNote = false;   // a voice message is on screen; cleared as soon as speech works again
  const note = (msg) => { $("mic-status").textContent = say(msg); voiceNote = true; };
  const clearNote = () => { if (voiceNote) { status(""); voiceNote = false; } };
  function cannotSpeak(token, msg = NO_VOICE) {
    if (token !== speakToken || !q) return;
    q.playing = false;
    showStop(false);
    note(msg);
    q.hooks?.onPause?.(q.index);
  }

  function deviceSay(plan, slow, token, done) {
    let i = 0;
    const sayNext = () => {
      if (token !== speakToken) return;
      if (i >= plan.length) { done(); return; }
      const part = plan[i++];
      const u = new SpeechSynthesisUtterance(part.text);
      u.voice = part.voice;
      u.lang = part.voice.lang || part.lang;
      u.rate = slow ? 0.75 : 0.95;
      u.onend = sayNext;
      u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") cannotSpeak(token); };
      speechSynthesis.speak(u);
    };
    sayNext();
  }

  // The online voice speaks up to three sentences per request (free speech tiers allow only a few requests a minute
  // and a day); the highlight still moves sentence by sentence, timed by each sentence's share of the clip.
  function chunkAt(i) {
    const out = [];
    let chars = 0;
    for (let k = i; k < q.items.length && out.length < 3; k++) {
      const t = q.items[k].say;
      if (out.length && chars + t.length > 420) break;
      out.push(t);
      chars += t.length;
    }
    return { start: i, texts: out, text: out.join(" ") };
  }
  function audioFor(chunk, language) {
    if (prefetch?.start === chunk.start && prefetch.text === chunk.text && prefetch.language === language) {
      const p = prefetch.promise; prefetch = null; return p;
    }
    return fetchAudio(chunk.text, false, language);
  }
  function prefetchAfter(chunk, language) {
    const ni = chunk.start + chunk.texts.length;
    if (ni >= q.items.length) return;
    const next = chunkAt(ni);
    const p = fetchAudio(next.text, false, language);
    p.catch(() => {});
    prefetch = { start: ni, text: next.text, language, promise: p };
  }

  async function playItem(waited = 0) {
    if (!q || q.index >= q.items.length) {
      const hooks = q?.hooks;
      if (q) q.playing = false;
      q = null;
      showStop(false);
      hooks?.onDone?.();
      return;
    }
    const token = ++speakToken;
    const item = q.items[q.index];
    const slow = item.slow ?? q.slow;
    const language = lang();
    lastSpoken = { items: q.items, index: q.index, slow };
    q.playing = true;
    showStop(true);
    q.hooks?.onSegment?.(q.index);
    const next = () => { if (token === speakToken && q) { q.index++; playItem(); } };
    const voices = await voicesReady();
    if (token !== speakToken) return;
    const plan = devicePlan(voices, item.say);
    if (plan) { voiceSource = "device"; clearNote(); deviceSay(plan, slow, token, next); return; }
    if (!serverOn()) { cannotSpeak(token); return; }
    try {
      const chunk = chunkAt(q.index);
      const url = await audioFor(chunk, language);
      if (token !== speakToken) return;
      prefetchAfter(chunk, language);
      voiceSource = "online";
      clearNote();
      audioEl = new Audio(url);
      audioEl.playbackRate = slow ? 0.8 : 1;   // "Slower" slows the audio here; the server always makes normal speed
      // where each sentence ends in the clip, by its share of the letters
      const total = chunk.texts.reduce((n, t) => n + t.length, 0);
      let acc = 0;
      const ends = chunk.texts.map((t) => (acc += t.length) / total);
      let shown = 0;
      audioEl.ontimeupdate = () => {
        if (token !== speakToken || !q || !audioEl?.duration) return;
        const f = audioEl.currentTime / audioEl.duration;
        while (shown < ends.length - 1 && f >= ends[shown]) {
          shown++;
          q.index = chunk.start + shown;
          lastSpoken = { items: q.items, index: q.index, slow };
          q.hooks?.onSegment?.(q.index);
        }
      };
      audioEl.onended = () => { if (token === speakToken && q) { q.index = chunk.start + chunk.texts.length; playItem(); } };
      audioEl.onerror = () => cannotSpeak(token);
      await audioEl.play();
    } catch (e) {
      if (token !== speakToken) return;
      if (e.name === "NotAllowedError") { cannotSpeak(token, "Tap play to hear SaySure (the browser needs a tap before it plays sound)."); return; }
      // a per-minute limit on the free online voice: wait a few seconds rather than skip or switch to English
      if (e.retry > 0 && e.retry <= 30 && waited < 90) {
        note("Getting the {lang} voice ready…");
        setTimeout(() => { if (token === speakToken && q) playItem(waited + e.retry); }, e.retry * 1000 + 300);
        return;
      }
      cannotSpeak(token);
    }
  }
  let voiceSource = null;   // "device" | "online": which voice spoke last (for tests and the status line)

  function speakQueue(items, { hooks, slow = false, start = 0 } = {}) {
    items = (items || []).filter((x) => x && x.say);
    if (!items.length) return;
    stop();
    q = { items, index: Math.min(start, items.length - 1), hooks, slow, playing: false };
    playItem();
  }

  // Simple one-off speech (answers, messages, clause reading)
  function speak(text, { slow = false, hooks } = {}) {
    if (!text) return;
    speakQueue([{ say: text }], { slow, hooks });
  }

  // Player controls
  function pause() {
    if (!q) return;
    halt();
    q.playing = false;
    showStop(false);
    q.hooks?.onPause?.(q.index);
  }
  function resume() { if (q && !q.playing) playItem(); }
  function jump(delta) {
    if (!q) return false;
    halt();
    q.index = Math.max(0, Math.min(q.items.length - 1, q.index + delta));
    playItem();
    return true;
  }
  function setSlow(on) {
    if (!q) return;
    q.slow = on;
    if (q.playing) { halt(); playItem(); }
  }
  const isActive = () => !!q;
  const isPlaying = () => !!q?.playing;

  // Mobile browsers only allow audio after a tap; call this from a tap handler.
  function unlock() {
    try {
      const a = new Audio("data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=");
      a.play().catch(() => {});
      if ("speechSynthesis" in window) speechSynthesis.getVoices();
    } catch { /* ignore */ }
  }

  // ---------- server command results ----------
  function runResult(r, ui) {
    if (r.kind === "control") {
      if (r.action === "stop") { stop(); return; }
      if (r.action === "quiz") { ui.startQuiz?.(); return; }
      if (r.action === "walkthrough") { ui.playEveryClause?.(); return; }
      if (r.action === "repeat") {
        if (lastSpoken.items) speakQueue([lastSpoken.items[lastSpoken.index]], { slow: r.slow || lastSpoken.slow });
        return;
      }
    }
    if (r.kind === "message") { ui.log(r.question, r.spoken); speak(r.spoken); return; }
    if (r.kind === "navigate") {
      ui.log(r.question, `Going to ${r.citation}.`);
      ui.goToClause(r.clause_id, { read: false });
      if (r.read) speak(r.spoken, { slow: r.slow });
    }
  }

  // ---------- listening ----------
  function micState(on) {
    $("mic").setAttribute("aria-pressed", String(on));
    $("mic").setAttribute("aria-label", on ? "Stop listening" : "Tap to speak");
  }

  // ---------- gentle error recovery ----------
  // Problems are shown, not spoken: only answers, read-backs and a blocked microphone are said aloud.
  let failures = 0;
  let pending = null; // transcript waiting for "yes" / "no" after a read-back
  function nudgeTyping(msg) {
    status(msg);
    const form = $("ask-form");
    form.classList.remove("nudge"); void form.offsetWidth; form.classList.add("nudge");
    setTimeout(() => form.classList.remove("nudge"), 1400);
    $("ask-input").focus();
  }
  function failed(msg) {
    failures++;
    if (failures >= 2) nudgeTyping(L(msg) + L(" You can also type your question below."));
    else status(msg);
  }
  function succeeded() { failures = 0; status(""); }
  function blocked(msg) { status(msg); speak(L(msg)); }   // the one problem worth saying aloud

  // ---------- which engine listens ----------
  // "server": the AI service transcribes (Whisper, or Gemini listening). "browser": the browser's
  // own recognition. The user can switch; a resting server is re-checked when its rest ends.
  let enginePref = "auto";       // "auto" | "browser"
  let recheckTimer = 0;
  const st = () => window.SaySure?.state || {};
  const canRecord = () => !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);
  const hasBrowserSR = () => !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  const serverConfigured = () => !!st().aiConfigured && canRecord();
  function voiceMode() {
    const caps = st().caps || {};
    return enginePref !== "browser" && serverConfigured() && caps.asr !== false ? "server" : "browser";
  }
  function updateEngine() {
    const btn = $("voice-engine");
    if (!btn) return;
    const mode = voiceMode();
    const caps = st().caps || {};
    let text, kind, title;
    if (mode === "server") {
      text = `${L("Voice:")} ${caps.asr_engine || L("server AI")}`;
      kind = "server"; title = L("Tap to use your browser's speech recognition instead");
    } else if (serverConfigured() && enginePref !== "browser") {
      text = `${L("Voice: browser speech")} · ${L("retry server")}`;
      kind = "fallback"; title = L("Server speech-to-text is resting. Tap to check it again.");
    } else if (serverConfigured()) {
      text = `${L("Voice: browser speech")} · ${L("use server")}`;
      kind = "browser"; title = L("Tap to use the AI service's speech-to-text");
    } else {
      text = L("Voice: browser speech");
      kind = "browser"; title = hasBrowserSR() ? L("Connect an AI key for server speech-to-text") : L("This browser has no speech recognition. Please type.");
    }
    btn.dataset.engine = kind;
    btn.title = title;
    $("voice-engine-text").textContent = text;
  }
  async function refreshCaps() {
    clearTimeout(recheckTimer);
    try {
      const h = await (await fetch("/api/health")).json();
      const s = st();
      if (window.SaySure) s.caps = { ...(s.caps || {}), ...(h.capabilities || {}) };
      if (h.capabilities && !h.capabilities.asr && h.capabilities.asr_retry_s > 0) {
        recheckTimer = setTimeout(refreshCaps, Math.min(h.capabilities.asr_retry_s, 600) * 1000 + 500);
      }
    } catch { /* offline: keep what we know */ }
    updateEngine();
    window.SaySure?.updateStatus?.();
  }
  function serverUnavailable(body) {
    const s = st();
    s.caps = { ...(s.caps || {}), ...(body?.capabilities || {}), asr: false };  // answers still use AI; only the ear changes
    const wait = body?.capabilities?.asr_retry_s || 60;
    clearTimeout(recheckTimer);
    recheckTimer = setTimeout(refreshCaps, Math.min(wait, 600) * 1000 + 500);
    updateEngine();
  }
  $("voice-engine")?.addEventListener("click", async () => {
    if (!serverConfigured()) { if (!hasBrowserSR()) nudgeTyping(L("This browser has no speech recognition. Please type.")); return; }
    if (voiceMode() === "server") { enginePref = "browser"; updateEngine(); status("Using your browser's speech recognition."); return; }
    enginePref = "auto";
    status("Checking the voice service…");
    await refreshCaps();
    status(voiceMode() === "server" ? "Voice service is back." : "The voice service is still resting. Your browser is listening for now.");
  });

  window.Lang?.onChange?.(() => updateEngine());

  // Spoken "yes" / "no" answers the read-back (English, Tamil, Hindi).
  const YES = /^(yes|yeah|yep|correct|right|ok(ay)?|sure|haan|han|ha|ji|aama|aamaa|aam|sari|seri|ஆமா|ஆமாம்|ஆம்|சரி|हाँ|हां|हा|जी|ठीक)(?![\p{L}\p{M}])/iu;
  const NO = /^(no|nope|wrong|not right|illa|illai|venda|nahi|nahin|na|இல்ல|இல்லை|வேண்டாம்|नहीं|नही|ना|गलत|ग़लत)(?![\p{L}\p{M}])/iu;

  function handleHeard(text, rb) {
    if (pending && YES.test(text.trim())) { const q = pending; closeConfirm(); window.SaySure.ask(q); return; }
    if (pending && NO.test(text.trim())) { const q = pending; closeConfirm(); editText(q); return; }
    closeConfirm();
    if (rb?.needed) confirmHeard(text, rb.prompt);
    else window.SaySure.ask(text);
  }

  // Text recognised in the browser: read numbers back first (server), or just ask.
  async function heardInBrowser(raw) {
    try {
      const res = await fetch("/api/readback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: raw, language: lang() }) });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error);
      succeeded();
      handleHeard(body.text, body.readback);
    } catch {
      succeeded();
      handleHeard(raw, null);
    }
  }

  // ---------- silent backup: the browser listens too while the recording runs ----------
  function startBackup() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return null;
    const b = { finals: [], interim: "", ended: false, waiters: [], r: null };
    try {
      const r = new SR();
      r.lang = window.Lang?.speech || "en-IN";
      r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
      r.onresult = (e) => {
        let interim = "";
        for (let i = e.resultIndex || 0; i < e.results.length; i++) {
          const res = e.results[i];
          const t = (res[0]?.transcript || "").trim();
          if (res.isFinal) b.finals[i] = t; else interim += ` ${t}`;
        }
        b.interim = interim.trim();
      };
      r.onerror = () => {};             // a backup never complains
      r.onend = () => { b.ended = true; b.waiters.splice(0).forEach((f) => f()); };
      r.start();
      b.r = r;
    } catch { return null; }
    return b;
  }
  const backupNow = (b) => (b ? (b.finals.filter(Boolean).join(" ").trim() || b.interim) : "");
  // Stop the backup and wait briefly for its last words.
  function backupText(b, waitMs = 900) {
    if (!b) return Promise.resolve("");
    return new Promise((resolve) => {
      const done = () => resolve(backupNow(b));
      if (b.ended) return done();
      const t = setTimeout(done, waitMs);
      b.waiters.push(() => { clearTimeout(t); done(); });
      try { b.r.stop(); } catch { done(); }
    });
  }
  function dropBackup(b) { if (b?.r) { b.r.onresult = null; try { b.r.abort ? b.r.abort() : b.r.stop(); } catch { /* ignore */ } } }

  // Set while the microphone is opening, which can take a few seconds on a slow phone. A second tap in that
  // time cancels it; without this it opened the microphone twice and left the first recording running.
  let opening = null;
  async function startListening() {
    if (!canRecord()) { browserRecognition(); return; }
    const open = opening = { cancelled: false };
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch {
      if (opening === open) opening = null;
      if (open.cancelled) return;
      blocked("Microphone permission was denied. Allow it in your browser settings, or type instead.");
      return;
    }
    if (opening === open) opening = null;
    if (open.cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported?.(m)) || "";
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    const backup = startBackup();
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => {
      if (recorder._discard) return;
      onRecorded(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }), backup);
    };

    // Voice-activity detection with a noise floor measured in the first 0.4 s.
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    const started = performance.now();
    let heard = false, lastLoud = performance.now(), floor = 0, floorN = 0, warned = false;
    const tick = () => {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0; for (const x of buf) sum += x * x;
      const rms = Math.sqrt(sum / buf.length);
      $("mic").style.setProperty("--level", String(1 + Math.min(rms * 6, 0.35)));
      const now = performance.now();
      if (now - started < 400) { floor += rms; floorN++; rec.raf = requestAnimationFrame(tick); return; }
      const base = floorN ? floor / floorN : 0;
      if (!warned && base > 0.06) { warned = true; status("It's a bit noisy. Hold the phone closer and speak clearly."); }
      const threshold = Math.max(0.02, base * 2.2);
      if (rms > threshold) { heard = true; lastLoud = now; }
      if (!heard && now - started > 8000) {        // the level never rose: check whether the browser caught words anyway
        const b = stopListening(true);
        backupText(b).then((t) => (t ? heardInBrowser(t) : failed("I didn't hear anything. Tap the mic when you're ready.")));
        return;
      }
      if ((heard && now - lastLoud > 1500) || now - started > 30000) { stopListening(); return; }
      rec.raf = requestAnimationFrame(tick);
    };
    rec = { recorder, stream, ctx, raf: 0, backup };
    recorder.start();
    micState(true);
    status("Listening… pause when you're done.");
    rec.raf = requestAnimationFrame(tick);
  }

  // Returns the backup recogniser when the recording is discarded, so the caller can still use it.
  function stopListening(discard = false) {
    if (!rec) return null;
    const backup = rec.backup;
    cancelAnimationFrame(rec.raf);
    rec.recorder._discard = discard;
    if (rec.recorder.state !== "inactive") rec.recorder.stop();
    rec.stream.getTracks().forEach((t) => t.stop());
    rec.ctx.close().catch(() => {});
    rec = null;
    micState(false);
    $("mic").style.removeProperty("--level");
    return discard ? backup : null;
  }

  async function onRecorded(blob, backup) {
    busy = true;
    $("mic").classList.add("busy");
    status("Understanding what you said…");
    try {
      let res = null, body = {};
      try {
        const fd = new FormData();
        const ext = blob.type.includes("mp4") ? "mp4" : blob.type.includes("ogg") ? "ogg" : "webm";
        fd.append("audio", blob, `speech.${ext}`);
        if (sid()) fd.append("session_id", sid());
        fd.append("language", lang());
        res = await fetch("/api/transcribe", { method: "POST", body: fd });
        body = await res.json().catch(() => ({}));
      } catch { res = null; }            // offline or the request failed

      if (res?.ok && body.text) {
        dropBackup(backup);
        if (body.engine && window.SaySure) { st().caps = { ...(st().caps || {}), asr: true, asr_engine: body.engine }; updateEngine(); }
        succeeded();
        handleHeard(body.text, body.readback);
        return;
      }
      const serverDown = !res || res.status === 502 || res.status === 503;
      if (serverDown) serverUnavailable(body);
      // Never lose the question: use what the browser heard alongside the recording.
      const fallback = await backupText(backup);
      if (fallback) {
        await heardInBrowser(fallback);
        if (serverDown) status("Voice service busy, so your browser's transcript was used.");
        return;
      }
      if (serverDown) {
        if (hasBrowserSR()) failed("Voice service is busy. Tap the mic again: your browser will listen.");
        else nudgeTyping(L("Voice service is busy. Please type your question."));
        return;
      }
      failed(body.error || "Sorry, I didn't catch that. Could you say it again?");
    } finally {
      busy = false;
      $("mic").classList.remove("busy");
    }
  }

  // ---------- read-back confirmation (numbers, money, dates) ----------
  function closeConfirm() { pending = null; $("confirm").hidden = true; }
  function editText(text) { stop(); $("ask-input").value = text; $("ask-input").focus(); }
  function confirmHeard(text, prompt) {
    pending = text;
    const ct = $("confirm-text");   // what was heard, typed; then the read-back question in large type
    ct.replaceChildren(Object.assign(document.createElement("span"), { className: "heard", textContent: `“${text}”` }),
                       document.createTextNode(prompt));
    $("confirm").hidden = false;
    speak(`${prompt} ${L("Say yes, or no.")}`);
    $("confirm-yes").onclick = () => { closeConfirm(); stop(); window.SaySure.ask(text); };
    $("confirm-edit").onclick = () => { closeConfirm(); editText(text); };
    $("confirm-yes").focus();
  }

  // ---------- the browser's own speech recognition ----------
  function browserRecognition() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      nudgeTyping(L("Voice input here needs Chrome or Edge. Please type, or use any dictation tool."));
      return;
    }
    const r = new SR();
    r.lang = window.Lang?.speech || "en-IN"; r.interimResults = false; r.maxAlternatives = 1;
    micState(true);
    status("Listening… pause when you're done.");
    r.onresult = (e) => heardInBrowser(e.results[0][0].transcript);
    r.onerror = (e) => {
      if (e.error === "no-speech") failed("I didn't hear anything. Tap the mic when you're ready.");
      else if (e.error === "not-allowed" || e.error === "service-not-allowed") blocked("Microphone permission was denied. Allow it in your browser settings, or type instead.");
      else if (e.error === "network") nudgeTyping(L("Speech recognition needs an internet connection. Please type your question."));
      else if (e.error !== "aborted") failed("Sorry, I didn't catch that. Could you say it again?");
    };
    r.onend = () => { micState(false); rec = null; };
    rec = { browser: r };
    try { r.start(); } catch { micState(false); rec = null; nudgeTyping(L("Please type your question.")); }
  }

  $("mic").addEventListener("click", () => {
    if (busy) return;
    stop(); // interrupt SaySure if it is speaking
    unlock();
    if (rec?.browser) { rec.browser.stop(); return; }
    if (rec) { stopListening(); return; }
    if (opening) { opening.cancelled = true; opening = null; status(""); return; }
    if (voiceMode() === "server") startListening();
    else browserRecognition();
  });
  $("stop-speaking").addEventListener("click", stop);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") stop(); });

  // A language switch silences the old language at once; the page then resumes in the new one.
  window.Lang?.onChange(() => { if (q) pause(); });

  window.Voice = { speak, speakQueue, stop, pause, resume, jump, setSlow, isActive, isPlaying,
                   unlock, runResult, handleHeard, updateEngine, refreshCaps, voiceMode,
                   get lastSpoken() { return lastSpoken; }, get voiceSource() { return voiceSource; } };
})();
