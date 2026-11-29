/* SaySure voice layer.
   - Tap the mic to talk; recording stops by itself after you pause (voice-activity detection).
   - Tapping the mic while SaySure is speaking interrupts it.
   - Speech -> Whisper (server) -> read-back of numbers/dates for confirmation -> question.
   - Replies are spoken with OpenAI speech, or the browser's own voice as a fallback.
   - No dictation app is required. Typing, or any dictation tool such as Wispr Flow, also works. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let audioEl = null;
  let lastSpoken = { items: null, index: 0, slow: false };
  let speakToken = 0;
  let serverTTS = true;          // turned off after the server says TTS is unavailable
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
  let prefetch = null;     // { index, promise } for the next item's server audio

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

  const useServer = () => serverTTS && window.SaySure?.state.aiConfigured && window.SaySure?.state.caps?.tts !== false && !window.SaySure?.state.aiDown;

  async function fetchAudio(text, slow) {
    const res = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, slow }) });
    if (res.status === 503 || res.status === 502) { serverTTS = false; throw new Error("server speech unavailable"); }
    if (!res.ok) throw new Error("tts failed");
    return URL.createObjectURL(await res.blob());
  }

  const voicesReady = () => new Promise((resolve) => {
    if (!("speechSynthesis" in window)) return resolve([]);
    const v = speechSynthesis.getVoices();
    if (v.length) return resolve(v);
    const t = setTimeout(() => resolve(speechSynthesis.getVoices()), 1200);
    speechSynthesis.addEventListener("voiceschanged", () => { clearTimeout(t); resolve(speechSynthesis.getVoices()); }, { once: true });
  });

  // If the browser can't speak, stay on this sentence (so nothing is skipped) and say why.
  function cannotSpeak(token) {
    if (token !== speakToken || !q) return;
    q.playing = false;
    showStop(false);
    status("Your browser has no speech voice available. Read along on screen and use the arrows to move on.");
    q.hooks?.onPause?.(q.index);
  }

  let warnedVoice = false;
  function voiceFor(voices, code) {
    return voices.find((x) => x.lang === code) || voices.find((x) => x.lang?.replace("_", "-").startsWith(code.slice(0, 2)));
  }

  // Speak one sentence. In Tamil or Hindi the sentence is split into script runs, so a quote from
  // an English document is read by an English voice and the explanation by a Tamil/Hindi voice.
  async function browserSay(text, slow, token, done) {
    const voices = await voicesReady();
    if (token !== speakToken) return;
    if (!voices.length) { cannotSpeak(token); return; }
    const parts = window.Lang ? window.Lang.runs(text) : [{ text, lang: "en-IN" }];
    let i = 0;
    const sayNext = () => {
      if (token !== speakToken) return;
      if (i >= parts.length) { done(); return; }
      const part = parts[i++];
      const u = new SpeechSynthesisUtterance(part.text);
      let v = voiceFor(voices, part.lang);
      if (!v && part.lang !== "en-IN") {
        if (!warnedVoice) { warnedVoice = true; status("This browser has no voice for this language, so the briefing is read in English where needed. Text on screen is in your language."); }
        v = voiceFor(voices, "en-IN");
      }
      u.lang = v?.lang || part.lang;
      if (v) u.voice = v;
      u.rate = slow ? 0.75 : 0.95;
      u.onend = sayNext;
      u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") cannotSpeak(token); };
      speechSynthesis.speak(u);
    };
    sayNext();
  }

  async function playItem() {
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
    lastSpoken = { items: q.items, index: q.index, slow };
    q.playing = true;
    showStop(true);
    q.hooks?.onSegment?.(q.index);
    const next = () => { if (token === speakToken && q) { q.index++; playItem(); } };
    if (useServer()) {
      try {
        const url = prefetch?.index === q.index ? await prefetch.promise : await fetchAudio(item.say, slow);
        if (token !== speakToken) return;
        // fetch the following sentence while this one plays
        const ni = q.index + 1;
        if (ni < q.items.length) {
          const p = fetchAudio(q.items[ni].say, q.items[ni].slow ?? q.slow);
          p.catch(() => {});
          prefetch = { index: ni, promise: p };
        }
        audioEl = new Audio(url);
        audioEl.onended = next;
        audioEl.onerror = next;
        await audioEl.play();
        return;
      } catch {
        if (token !== speakToken) return;
      }
    }
    browserSay(item.say, slow, token, next);
  }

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
  let failures = 0;
  let pending = null; // transcript waiting for "yes" / "no" after a read-back
  function failed(msg) {
    failures++;
    const extra = failures >= 2 ? L(" You can also type your question below.") : "";
    status(L(msg) + extra);
    speak(L(msg) + extra);
    if (failures >= 2) $("ask-input").focus();
  }
  function succeeded() { failures = 0; status(""); }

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

  async function startListening() {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      status("This browser can't record audio. Please type your question.");
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch {
      status("Microphone permission was denied. Allow it in your browser settings, or type instead.");
      return;
    }
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported?.(m)) || "";
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => {
      if (recorder._discard) return;
      onRecorded(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }));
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
      if (!heard && now - started > 8000) {        // nothing said
        stopListening(true);
        failed("I didn't hear anything. Tap the mic when you're ready.");
        return;
      }
      if ((heard && now - lastLoud > 1500) || now - started > 30000) { stopListening(); return; }
      rec.raf = requestAnimationFrame(tick);
    };
    rec = { recorder, stream, ctx, raf: 0 };
    recorder.start();
    micState(true);
    status("Listening… pause when you're done.");
    rec.raf = requestAnimationFrame(tick);
  }

  function stopListening(discard = false) {
    if (!rec) return;
    cancelAnimationFrame(rec.raf);
    rec.recorder._discard = discard;
    if (rec.recorder.state !== "inactive") rec.recorder.stop();
    rec.stream.getTracks().forEach((t) => t.stop());
    rec.ctx.close().catch(() => {});
    rec = null;
    micState(false);
    $("mic").style.removeProperty("--level");
  }

  async function onRecorded(blob) {
    busy = true;
    $("mic").classList.add("busy");
    status("Understanding what you said…");
    try {
      const fd = new FormData();
      const ext = blob.type.includes("mp4") ? "mp4" : blob.type.includes("ogg") ? "ogg" : "webm";
      fd.append("audio", blob, `speech.${ext}`);
      if (sid()) fd.append("session_id", sid());
      fd.append("language", lang());
      const res = await fetch("/api/transcribe", { method: "POST", body: fd });
      const body = await res.json().catch(() => ({}));
      if ((res.status === 502 || res.status === 503) && window.SaySure) {
        // OpenAI unavailable (quota, network): switch to the browser's own recognition
        window.SaySure.state.aiDown = true;
        const msg = "AI voice input isn't available right now, so I switched to your browser's speech recognition. Tap the mic and ask again.";
        status(msg); speak(msg);
        return;
      }
      if (!res.ok) throw new Error(body.error || "Sorry, I didn't catch that. Could you say it again?");
      succeeded();
      handleHeard(body.text, body.readback);
    } catch (e) {
      failed(e.message);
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
    $("confirm-text").textContent = `“${text}” ${prompt}`;
    $("confirm").hidden = false;
    speak(`${prompt} ${L("Say yes, or no.")}`);
    $("confirm-yes").onclick = () => { closeConfirm(); stop(); window.SaySure.ask(text); };
    $("confirm-edit").onclick = () => { closeConfirm(); editText(text); };
    $("confirm-yes").focus();
  }

  // ---------- Basic mode: the browser's own speech recognition ----------
  function browserRecognition() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      status("Voice input in basic mode needs Chrome or Edge. Please type, or use any dictation tool.");
      $("ask-input").focus();
      return;
    }
    const r = new SR();
    r.lang = window.Lang?.speech || "en-IN"; r.interimResults = false; r.maxAlternatives = 1;
    micState(true);
    status("Listening… pause when you're done.");
    r.onresult = async (e) => {
      const raw = e.results[0][0].transcript;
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
    };
    r.onerror = (e) => {
      if (e.error === "no-speech") failed("I didn't hear anything. Tap the mic when you're ready.");
      else if (e.error === "not-allowed") status("Microphone permission was denied. Allow it in your browser settings, or type instead.");
      else if (e.error === "network") failed("Speech recognition needs an internet connection.");
      else if (e.error !== "aborted") failed("Sorry, I didn't catch that. Could you say it again?");
    };
    r.onend = () => { micState(false); rec = null; };
    rec = { browser: r };
    r.start();
  }

  $("mic").addEventListener("click", () => {
    if (busy) return;
    stop(); // interrupt SaySure if it is speaking
    unlock();
    if (rec?.browser) { rec.browser.stop(); return; }
    if (rec) { stopListening(); return; }
    const st = window.SaySure?.state;
    if (st?.aiConfigured && st.caps?.asr !== false && !st.aiDown) startListening();
    else browserRecognition();
  });
  $("stop-speaking").addEventListener("click", stop);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") stop(); });

  window.Voice = { speak, speakQueue, stop, pause, resume, jump, setSlow, isActive, isPlaying,
                   unlock, runResult, handleHeard, get lastSpoken() { return lastSpoken; } };
})();
