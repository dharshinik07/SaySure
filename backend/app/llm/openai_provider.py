"""OpenAI-compatible providers using only the Python standard library (no SDKs).

One class talks to any service with OpenAI's Chat Completions API: OpenAI itself, Google Gemini
(free tier), Groq (free tier, also Whisper), OpenRouter and a local Ollama. `Failover` (in
app.llm.__init__) tries them in order, so an exhausted OpenAI quota moves on to the next one.

- complete_json: JSON-schema structured output; if a service or model rejects json_schema, it
  retries in JSON mode with the schema in the prompt and checks the required keys itself.
- transcribe / transcribe_timed: Whisper-compatible /audio/transcriptions (OpenAI, Groq), or, for
  Gemini, its native generateContent API with the recording sent inline (audio_chat=True).
- speak: /audio/speech (OpenAI).
- read_image: OCR through a vision-capable chat model (OpenAI, Gemini).
Keys come from environment variables only.
"""
from __future__ import annotations

import base64
import json
import time
import re
import urllib.error
import urllib.request
import uuid
from typing import Optional

from app.config import settings

import logging
log = logging.getLogger("saysure")
USER_AGENT = "SaySure/1.0 (+https://github.com/dharshinik07/SaySure)"
from app.llm.base import ProviderError


def _error(provider: str, kind: str, msg: str) -> ProviderError:
    e = ProviderError(msg)
    e.kind = kind          # quota | auth | model | schema | server | network | bad_output
    e.provider = provider
    return e


def _retry_after(e, body: str) -> Optional[float]:
    """Seconds the service asks us to wait: a Retry-After header, or Gemini's RetryInfo "retryDelay": "17s"."""
    try:
        h = e.headers.get("Retry-After") if getattr(e, "headers", None) else None
        if h and str(h).strip().replace(".", "", 1).isdigit():
            return float(h)
    except Exception:
        pass
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body or "")
    return float(m.group(1)) if m else None


def _is_rate_limit(low: str, wait: Optional[float]) -> bool:
    """A per-minute limit (wait a few seconds) rather than a used-up daily quota or billing problem."""
    flat = re.sub(r"[\s_-]", "", low)
    if "perday" in flat or "daily" in low or "insufficient_quota" in low or "billing" in low and "perminute" not in flat:
        return False
    if "perminute" in flat or "rpm" in low or "tpm" in low or "too many requests" in low or "rate limit reached" in low:
        return True
    if wait is not None and wait <= 120:
        return True
    return "quota" not in low   # a bare 429 is usually the per-minute limit


def _loads_lenient(text: str) -> dict:
    """Parse JSON that may be wrapped in ``` fences or have text around it."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise


def _missing_keys(obj, schema: dict, defs: Optional[dict] = None, path: str = "") -> list[str]:
    """Required keys missing anywhere in obj (used when the service doesn't enforce the schema)."""
    defs = defs if defs is not None else schema.get("$defs", {})
    if "$ref" in schema:
        schema = defs.get(schema["$ref"].split("/")[-1], {})
    if "anyOf" in schema:
        options = [o for o in schema["anyOf"] if o.get("type") != "null"]
        return [] if obj is None or not options else _missing_keys(obj, options[0], defs, path)
    out = []
    if schema.get("type") == "object" and isinstance(obj, dict):
        for k in schema.get("required", []):
            if k not in obj:
                out.append(f"{path}{k}")
            else:
                out += _missing_keys(obj[k], schema.get("properties", {}).get(k, {}), defs, f"{path}{k}.")
    elif schema.get("type") == "array" and isinstance(obj, list):
        for i, item in enumerate(obj[:20]):
            out += _missing_keys(item, schema.get("items", {}), defs, f"{path}{i}.")
    elif schema.get("type") == "object" and not isinstance(obj, dict):
        out.append(path.rstrip(".") or "(root)")
    return out


class OpenAICompatible:
    def __init__(self, name: str, base_url: str, api_key: str, models: list[str], small_models: list[str],
                 asr_model: Optional[str] = None, tts_model: Optional[str] = None, vision: bool = False,
                 json_schema: bool = True, label: Optional[str] = None, audio_chat: bool = False,
                 native_base: Optional[str] = None, speech_models: Optional[list[str]] = None):
        self.name = name
        self.label = label or name
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._models = [m for m in models if m]
        self._small = [m for m in small_models if m] or self._models
        self.asr_model = asr_model
        self.tts_model = tts_model
        self.vision = vision
        self._json_schema = json_schema   # flips to False if the service rejects it
        self.audio_chat = audio_chat      # can transcribe by listening to inline audio (Gemini)
        self._native = (native_base or "").rstrip("/")
        self._busy: dict[str, float] = {}   # model -> time it may be tried again (overloaded or hanging)
        # Gemini speech models (native API): one voice that speaks English, Tamil, Hindi, Kannada, Telugu and
        # Malayalam from the text itself (checked by transcribing the audio back, Dec 2026)
        self.speech_models = [m for m in (speech_models or []) if m]
        if not self._models:
            raise ValueError(f"{name}: no model configured")

    # -- HTTP ----------------------------------------------------------------
    def _post(self, path: str, body: bytes, content_type: str, base: Optional[str] = None,
              headers: Optional[dict] = None) -> bytes:
        # A real User-Agent: Groq sits behind Cloudflare, which answers Python's default one with "403 error code:
        # 1010" (seen live, 30 Nov 2026) - which looked exactly like a rejected key.
        hdrs = {"Content-Type": content_type, "User-Agent": USER_AGENT, "Accept": "application/json"}
        if headers is not None:
            hdrs.update(headers)          # caller-supplied auth (e.g. Gemini's x-goog-api-key)
        elif self._key:
            hdrs["Authorization"] = f"Bearer {self._key}"
        if self.name == "openrouter":
            hdrs["X-Title"] = "SaySure"
        req = urllib.request.Request(f"{base or self._base}{path}", data=body, method="POST", headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=settings.request_timeout_s) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            detail, raw_text = "", ""
            try:
                raw_text = e.read().decode("utf-8", "replace")
                raw = json.loads(raw_text)
                err = raw[0].get("error", {}) if isinstance(raw, list) else raw.get("error", {})
                detail = err.get("message", "") if isinstance(err, dict) else str(err)
            except Exception:
                pass
            low = (detail + " " + raw_text).lower()
            if e.code == 403 and re.search(r"error code:\s*10\d\d", raw_text):
                raise _error(self.name, "network", f"{self.label}'s firewall blocked the request ({raw_text.strip()[:40]}).") from e
            if e.code in (401, 403):
                raise _error(self.name, "auth", f"{self.label} rejected the API key.") from e
            if e.code == 429 or "quota" in low or "rate limit" in low:
                wait = _retry_after(e, raw_text)
                log.info("%s answered %s: %s", self.label, e.code, re.sub(r"\s+", " ", raw_text)[:400])
                limits = sorted(set(re.findall(r'"quotaId":\s*"([^"]+)"', raw_text)))
                if limits:   # which limit it was (per minute or per day, which model) and when it resets
                    log.info("%s limits hit: %s; model %s; retry in %s", self.label, ", ".join(limits),
                             ",".join(sorted(set(re.findall(r'"model":\s*"([^"]+)"', raw_text)))) or "?",
                             (re.findall(r'"retryDelay":\s*"([^"]+)"', raw_text) or ["?"])[0])
                if _is_rate_limit(low, wait):
                    err = _error(self.name, "rate", f"{self.label} is busy (requests per minute limit); retry in "
                                                    f"{int(wait) if wait else 'a few'} s.")
                else:
                    err = _error(self.name, "quota", f"{self.label} rate limit or quota reached.")
                    if re.search(r"insufficient_quota|credit_balance|no credits|billing", low):
                        wait = 3600.0   # an account with no credit stays that way: don't pay 2 s every 10 minutes
                err.retry_after = wait
                raise err from e
            if e.code == 404 or ("model" in low and ("not found" in low or "does not exist" in low or "decommission" in low)):
                raise _error(self.name, "model", f"{self.label}: model not available ({detail or e.reason}).") from e
            if e.code == 400 and ("response_format" in low or "json_schema" in low or "schema" in low):
                raise _error(self.name, "schema", f"{self.label} does not accept this response format.") from e
            if e.code >= 500:
                raise _error(self.name, "server", f"{self.label} is having problems ({e.code}).") from e
            raise _error(self.name, "bad_request", f"{self.label} error {e.code}: {detail or e.reason}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise _error(self.name, "network", f"Could not reach {self.label}: {getattr(e, 'reason', e)}") from e

    BUSY_S = 120

    def _order(self, models: list[str]) -> list[str]:
        """Models to try, the ones that just said "overloaded" (or hung) last."""
        now = time.time()
        return sorted(models, key=lambda m: self._busy.get(m, 0) > now)

    def _skippable(self, e: ProviderError) -> bool:
        """A failure of this model, not of the service: gone, overloaded, or hanging. Try its sibling.
        On Gemini and Groq, request limits and quotas are counted per model too (seen live 30 Nov 2026: one model at its
        limit while the others answered), so a limit there also moves to the next model."""
        kind = getattr(e, "kind", "")
        if kind in ("rate", "quota") and self.name in ("gemini", "groq"):
            return True   # Groq too: "Rate limit reached for model `openai/gpt-oss-120b` ... tokens per minute"
        return kind in ("model", "server") or (kind == "network" and "timed out" in str(e))

    def _set_aside(self, model: str, e: ProviderError) -> None:
        kind = getattr(e, "kind", "")
        if kind == "model":
            return
        wait = getattr(e, "retry_after", None)
        # a daily per-model quota says when it resets (e.g. "retryDelay": "68490s"): skip the model until then (max 12 h)
        secs = {"quota": min(max(wait or 600, 600), 12 * 3600),
                "rate": min(max(wait or 30, 5), 120)}.get(kind, self.BUSY_S)
        self._busy[model] = time.time() + secs

    def _chat(self, messages: list, models: list[str], extra: dict) -> str:
        last = None
        # Model names change (Google closed gemini-2.5-flash to new keys in Nov 2026), and one model can be
        # overloaded ("503 The model is overloaded") or hang while its sibling answers in seconds: try the
        # next model before giving up on this service, and set the busy one aside for a couple of minutes.
        for model in self._order(models):
            payload = {"model": model, "temperature": 0, "messages": messages, **extra}
            t0 = time.time()
            try:
                raw = self._post("/chat/completions", json.dumps(payload).encode(), "application/json")
            except ProviderError as e:
                if self._skippable(e):
                    log.info("%s model %s skipped after %.1f s (%s); trying the next model", self.label, model,
                             time.time() - t0, getattr(e, "kind", "error"))
                    self._set_aside(model, e)
                    if last is None or getattr(last, "kind", "") == "model":
                        last = e          # report an overload rather than a missing fallback model
                    continue
                raise
            try:
                msg = json.loads(raw)["choices"][0]["message"]
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                raise _error(self.name, "bad_output", f"{self.label} returned an unexpected response.") from e
            if msg.get("refusal"):
                raise _error(self.name, "bad_output", f"The model declined: {msg['refusal']}")
            self._busy.pop(model, None)
            # remember a working model in place of one that is gone (not of one that was only busy)
            skipped = models[:models.index(model)]
            if skipped and all(m not in self._busy for m in skipped):
                models.remove(model)
                models.insert(0, model)
            return msg.get("content") or ""
        raise last or _error(self.name, "model", f"{self.label}: no model available.")

    # -- Provider interface --------------------------------------------------
    def complete_json(self, system: str, user: str, schema: dict, schema_name: str, small: bool = False) -> dict:
        models = self._small if small else self._models
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if self._json_schema:
            try:
                content = self._chat(messages, models, {"response_format": {
                    "type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}}})
                out = _loads_lenient(content)
                if not _missing_keys(out, schema):
                    return out
            except ProviderError as e:
                if getattr(e, "kind", "") not in ("schema", "bad_request"):
                    raise
                self._json_schema = False
            except json.JSONDecodeError:
                pass
        # JSON mode with the schema in the prompt, checked here
        guide = (f"{system}\n\nReturn ONLY one JSON object, no prose, matching this JSON Schema exactly "
                 f"(every property is required; use null where allowed):\n{json.dumps(schema)}")
        msgs = [{"role": "system", "content": guide}, {"role": "user", "content": user}]
        for attempt in range(2):
            try:
                content = self._chat(msgs, models, {"response_format": {"type": "json_object"}})
            except ProviderError as e:
                if getattr(e, "kind", "") not in ("schema", "bad_request"):
                    raise
                content = self._chat(msgs, models, {})
            try:
                out = _loads_lenient(content)
            except json.JSONDecodeError:
                out, missing = None, ["valid JSON"]
            else:
                missing = _missing_keys(out, schema)
            if not missing:
                return out
            msgs = msgs + [{"role": "assistant", "content": content},
                           {"role": "user", "content": f"That was missing: {', '.join(missing[:8])}. Return the full JSON object again."}]
        raise _error(self.name, "bad_output", f"{self.label} did not return the expected structure.")

    def read_image(self, image: bytes, mime: str = "image/jpeg") -> str:
        """OCR with a vision model: the exact text on the page, nothing added or fixed."""
        if not self.vision:
            raise _error(self.name, "unsupported", f"{self.label} can't read images here.")
        from app.ingest.ocr import as_data_url
        messages = [
            {"role": "system", "content": (
                "You transcribe photographed or scanned documents. Output only the text on the page, exactly as "
                "written: same words, numbers, clause numbering and line breaks, in the original language and script. "
                "Do not summarise, translate, correct or add anything. Write [unclear] for words you cannot read.")},
            {"role": "user", "content": [
                {"type": "text", "text": "Transcribe this page."},
                {"type": "image_url", "image_url": {"url": as_data_url(image, mime)}},
            ]},
        ]
        return self._chat(messages, self._small, {}).strip()

    @property
    def can_transcribe(self) -> bool:
        return bool(self.asr_model or self.audio_chat)

    @property
    def asr_label(self) -> str:
        return f"{self.label} Whisper" if self.asr_model else f"{self.label} audio"

    # -- Gemini: speak, in whatever language the text is in ----------------------
    def _speak_native(self, text: str) -> tuple[bytes, str]:
        body = json.dumps({
            "contents": [{"parts": [{"text": text[:1500]}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}},
        }).encode()
        errors: list[ProviderError] = []
        # Free tier, measured 12 Dec 2026: 3 requests a minute per speech model, and gemini-3.8-flash-tts only 10 a
        # day. A limited model hands over to its sibling.
        for model in self._order(list(self.speech_models)):
            try:
                raw = self._post(f"/models/{model}:generateContent", body, "application/json",
                                 base=self._native, headers={"x-goog-api-key": self._key})
            except ProviderError as e:
                if self._skippable(e):
                    self._set_aside(model, e)
                    errors.append(e)
                    continue
                raise
            try:
                part = json.loads(raw)["candidates"][0]["content"]["parts"][0]["inlineData"]
                audio = base64.b64decode(part["data"])
            except (KeyError, IndexError, ValueError, TypeError) as e:
                raise _error(self.name, "bad_output", f"{self.label} returned no audio.") from e
            mime = (part.get("mimeType") or "").lower()
            if "wav" in mime:
                return audio, "audio/wav"
            rate = re.search(r"rate=(\d+)", mime)
            return pcm_to_wav(audio, int(rate.group(1)) if rate else 24000), "audio/wav"   # raw 16-bit PCM
        if not errors:
            raise _error(self.name, "model", f"{self.label}: no speech model available.")
        # Report the most hopeful failure: one model out for the day must not rest the voice for an hour while its
        # sibling only needs a few seconds (seen live: flash-tts at its daily 10, flash-lite-tts at 3 a minute).
        return_soon = [e for e in errors if getattr(e, "kind", "") == "rate"]
        raise min(return_soon, key=lambda e: getattr(e, "retry_after", None) or 60) if return_soon else errors[-1]

    # -- Gemini: listen to the recording directly ------------------------------
    def _listen(self, audio: bytes, filename: str, instruction: str) -> str:
        if not self.audio_chat or not self._native:
            raise _error(self.name, "unsupported", f"{self.label} has no speech-to-text here.")
        body = json.dumps({
            "contents": [{"role": "user", "parts": [
                {"text": instruction},
                {"inline_data": {"mime_type": audio_mime(audio, filename), "data": base64.b64encode(audio).decode()}},
            ]}],
            "generationConfig": {"temperature": 0},
        }).encode()
        last = None
        # transcription is simple work: the fast "lite" models first, then the larger ones
        for model in self._order(list(dict.fromkeys(self._small + self._models))):
            try:
                raw = self._post(f"/models/{model}:generateContent", body, "application/json",
                                 base=self._native, headers={"x-goog-api-key": self._key})
            except ProviderError as e:
                if self._skippable(e):
                    self._set_aside(model, e)
                    last = e
                    continue
                raise
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                raise _error(self.name, "bad_output", "Speech-to-text returned an unexpected response.") from e
            cands = data.get("candidates") or []
            parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
            return clean_transcript("".join(p.get("text", "") for p in parts if isinstance(p, dict)))
        if last is not None and getattr(last, "kind", "") != "model":
            raise last   # every model overloaded or hanging: the service rests briefly, the browser listens
        # Every audio model missing: not worth resting the whole service (chat still works)
        e = _error(self.name, "bad_request", f"{self.label}: no model could transcribe audio ({last}).")
        raise e

    def _transcription(self, audio: bytes, filename: str, fields: dict) -> dict:
        if not self.asr_model:
            raise _error(self.name, "unsupported", f"{self.label} has no speech-to-text here.")
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            for item in (v if isinstance(v, list) else [v]):
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{item}\r\n'.encode())
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n".encode() + audio + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        raw = self._post("/audio/transcriptions", b"".join(parts), f"multipart/form-data; boundary={boundary}")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise _error(self.name, "bad_output", "Speech-to-text returned an unexpected response.") from e

    def transcribe(self, audio: bytes, filename: str, prompt: Optional[str] = None, language: str = "en") -> str:
        if not self.asr_model and self.audio_chat:
            return self._listen(audio, filename, listen_instruction(language, prompt))
        fields = {"model": self.asr_model, "language": language, "response_format": "json"}
        if prompt:
            fields["prompt"] = prompt
        try:
            return self._transcription(audio, filename, fields)["text"].strip()
        except KeyError as e:
            raise _error(self.name, "bad_output", "Speech-to-text returned an unexpected response.") from e

    def transcribe_timed(self, audio: bytes, filename: str, language: str = "en") -> list[tuple[float, str]]:
        if not self.asr_model and self.audio_chat:
            text = self._listen(audio, filename, listen_instruction(language, None, timed=True))
            return parse_timed(text)
        model = "whisper-1" if self.name == "openai" else self.asr_model
        fields = {"model": model, "language": language, "response_format": "verbose_json",
                  "timestamp_granularities[]": ["segment"]}
        body = self._transcription(audio, filename, fields)
        segs = body.get("segments")
        if not segs:
            text = (body.get("text") or "").strip()
            return [(0.0, text)] if text else []
        return [(float(x.get("start", 0)), str(x.get("text", "")).strip()) for x in segs if str(x.get("text", "")).strip()]

    def speak(self, text: str, slow: bool = False, language: str = "en") -> tuple[bytes, str]:
        if self.speech_models and self._native:
            return self._speak_native(text)
        if not self.tts_model:
            raise _error(self.name, "unsupported", f"{self.label} has no text-to-speech here.")
        payload = {"model": self.tts_model, "voice": settings.tts_voice, "input": text[:4000],
                   "response_format": "mp3", "speed": 0.8 if slow else 1.0}
        return self._post("/audio/speech", json.dumps(payload).encode(), "application/json"), "audio/mpeg"


def pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


LANG_NAMES = {"en": "English", "ta": "Tamil", "hi": "Hindi", "kn": "Kannada", "te": "Telugu", "ml": "Malayalam"}


def audio_mime(audio: bytes, filename: str = "") -> str:
    """The recording's real format, from its first bytes (browsers differ: webm, ogg, mp4)."""
    head = audio[:12]
    if head.startswith(b"\x1aE\xdf\xa3"):
        return "audio/webm"
    if head.startswith(b"OggS"):
        return "audio/ogg"
    if head.startswith(b"RIFF"):
        return "audio/wav"
    if head.startswith(b"fLaC"):
        return "audio/flac"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mp3"
    if head[4:8] == b"ftyp":
        return "audio/mp4"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return {"ogg": "audio/ogg", "wav": "audio/wav", "mp3": "audio/mp3", "mp4": "audio/mp4", "m4a": "audio/mp4",
            "flac": "audio/flac"}.get(ext, "audio/webm")


def listen_instruction(language: str, vocabulary: Optional[str], timed: bool = False) -> str:
    lang = LANG_NAMES.get((language or "en")[:2], "English")
    out = ("Transcribe this recording word for word. Write only what is actually said, in the language and "
           f"script it is spoken in (most likely {lang}, often mixed with English). Do not answer, translate, "
           "summarise, correct or add anything, and add no labels or quotes. If nothing is said, reply with nothing.")
    if timed:
        out += " Start each sentence on a new line with its start time as [m:ss]."
    if vocabulary:
        out += f" Words that may be spoken: {vocabulary[:600]}"
    return out


def clean_transcript(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^(?:transcript(?:ion)?|text)\s*:\s*", "", t, flags=re.I)
    if len(t) >= 2 and t[0] in "\"“'" and t[-1] in "\"”'":
        t = t[1:-1].strip()
    if re.fullmatch(r"[\[(]?(?:no speech|silence|inaudible|nothing (?:is )?said)[^\])]*[\])]?\.?", t, re.I):
        return ""
    return t


def parse_timed(text: str) -> list[tuple[float, str]]:
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*\[?(\d+):(\d{1,2})(?:\.\d+)?\]?\s*[-–:]?\s*(.+)", line)
        if m:
            out.append((int(m.group(1)) * 60 + int(m.group(2)), m.group(3).strip()))
        elif line.strip() and out:
            out[-1] = (out[-1][0], f"{out[-1][1]} {line.strip()}")
        elif line.strip():
            out.append((0.0, line.strip()))
    return [(float(t), x) for t, x in out if x]


def OpenAIProvider(api_key: str, base_url: str = settings.openai_base_url) -> OpenAICompatible:
    """OpenAI itself (kept for compatibility with earlier code)."""
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not set")
    return OpenAICompatible("openai", base_url, api_key, [settings.llm_model], [settings.llm_small_model],
                            asr_model=settings.asr_model, tts_model=settings.tts_model, vision=True, label="OpenAI")
