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
  let lastSpoken = { text: "", slow: false };
  let speakToken = 0;
  let serverTTS = true;          // turned off after the server says TTS is unavailable
  let rec = null;                // { recorder, stream, ctx, raf, chunks }
  let busy = false;

  const status = (msg) => { $("mic-status").textContent = msg || ""; };
  const sid = () => window.SaySure?.state.sid;

  // ---------- speaking ----------
  function showStop(on) { $("stop-speaking").hidden = !on; }

  function stop() {
    speakToken++;
    if (audioEl) { audioEl.pause(); audioEl.src = ""; audioEl = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    showStop(false);
  }

  function browserSpeak(text, slow, token) {
    if (!("speechSynthesis" in window)) { status("This browser can't speak. Read the answer on screen."); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-IN";
    u.rate = slow ? 0.75 : 0.95;
    const v = speechSynthesis.getVoices().find((x) => x.lang === "en-IN") || speechSynthesis.getVoices().find((x) => x.lang?.startsWith("en"));
    if (v) u.voice = v;
    u.onend = u.onerror = () => { if (token === speakToken) showStop(false); };
    showStop(true);
    speechSynthesis.speak(u);
  }

  async function speak(text, { slow = false } = {}) {
    if (!text) return;
    stop();
    const token = speakToken;
    lastSpoken = { text, slow };
    const useServer = serverTTS && window.SaySure?.state.aiConfigured;
    if (useServer) {
      try {
        showStop(true);
        const res = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, slow }) });
        if (token !== speakToken) return;
        if (res.status === 503) { serverTTS = false; throw new Error("no server tts"); }
        if (!res.ok) throw new Error("tts failed");
        const blob = await res.blob();
        if (token !== speakToken) return;
        audioEl = new Audio(URL.createObjectURL(blob));
        audioEl.onended = () => { if (token === speakToken) showStop(false); };
        await audioEl.play();
        return;
      } catch {
        if (token !== speakToken) return;
      }
    }
    browserSpeak(text, slow, token);
  }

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
      if (r.action === "repeat") { speak(lastSpoken.text, { slow: r.slow || lastSpoken.slow }); return; }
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
    const extra = failures >= 2 ? " You can also type your question below." : "";
    status(msg + extra);
    speak(msg + extra);
    if (failures >= 2) $("ask-input").focus();
  }
  function succeeded() { failures = 0; status(""); }

  // Spoken "yes" / "no" answers the read-back (English, Tamil, Hindi).
  const YES = /^(yes|yeah|yep|correct|right|ok(ay)?|sure|haan|ha|aama|aamaa|sari|seri)\b/i;
  const NO = /^(no|nope|wrong|not right|illa|illai|nahi|nahin)\b/i;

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
      const res = await fetch("/api/transcribe", { method: "POST", body: fd });
      const body = await res.json().catch(() => ({}));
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
    speak(`${prompt} Say yes, or no.`);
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
    r.lang = "en-IN"; r.interimResults = false; r.maxAlternatives = 1;
    micState(true);
    status("Listening… pause when you're done.");
    r.onresult = async (e) => {
      const raw = e.results[0][0].transcript;
      try {
        const res = await fetch("/api/readback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: raw }) });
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
    if (window.SaySure?.state.aiConfigured) startListening();
    else browserRecognition();
  });
  $("stop-speaking").addEventListener("click", stop);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") stop(); });

  window.Voice = { speak, stop, unlock, runResult, handleHeard, get lastSpoken() { return lastSpoken; } };
})();
