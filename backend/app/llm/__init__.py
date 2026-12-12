"""Which AI service SaySure uses, with automatic failover.

Any of these can be configured in .env; they are tried in PROVIDER_ORDER:
  OPENAI_API_KEY      OpenAI (chat, Whisper, voice, vision)
  GEMINI_API_KEY      Google Gemini via its OpenAI-compatible API (free tier; chat, vision), and its native
                      API for speech-to-text (it listens to the recording) when no Whisper service is free
  GROQ_API_KEY        Groq (free tier; chat and Whisper speech-to-text)
  OPENROUTER_API_KEY  OpenRouter (set OPENROUTER_MODEL)
  OLLAMA_MODEL        a local Ollama model (no key, runs offline)
Default order (checked live, 30 Nov 2026): Groq first (about 1 s, generous free limits), then Gemini (its free tier
allows only ~20 requests a day on the larger model), then OpenAI. Speech-to-text, voice and photo reading always go to
a service that can do them, whatever the order.
If one runs out of quota, rejects the key or is down, the next one answers and the first is rested
for a while. Each capability (speech-to-text, voice, image reading) goes to a service that has it.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional
import logging

from app.config import settings
from app.llm.base import Provider, ProviderError  # noqa: F401

_override: Optional[Provider] = None
_chain: Optional["Failover"] = None
_chain_key: Optional[tuple] = None
_lock = threading.Lock()
log = logging.getLogger("saysure")

# How long a service rests after each kind of failure (seconds)
# A per-minute limit usually clears in seconds. When no other service can take the request, wait and
# try the same one again (these delays) before resting it; never more than RATE_MAX_WAIT_S in total.
RATE_RETRY_DELAYS = (2.0, 4.0)
RATE_MAX_WAIT_S = 6.0
_sleep = time.sleep  # tests replace this

REST = {"quota": 600, "rate": 10, "auth": 24 * 3600, "model": 3600, "server": 20, "network": 30, "bad_output": 0}
TRANSIENT = ("rate", "server", "network")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _models(name: str, defaults: list[str]) -> list[str]:
    v = _env(name)
    return [m.strip() for m in v.split(",") if m.strip()] if v else list(defaults)


def make_provider(name: str):
    """One configured service by name, or None if it isn't set up."""
    return next((p for p in build_providers(only=name) if p.name == name), None)


def build_providers(only: Optional[str] = None) -> list:
    from app.llm.openai_provider import OpenAICompatible
    found = {}
    if _env("OPENAI_API_KEY"):
        found["openai"] = OpenAICompatible(
            "openai", _env("OPENAI_BASE_URL", "https://api.openai.com/v1"), _env("OPENAI_API_KEY"),
            _models("OPENAI_MODEL", [settings.llm_model]), _models("OPENAI_SMALL_MODEL", [settings.llm_small_model]),
            asr_model=_env("OPENAI_ASR_MODEL", settings.asr_model), tts_model=_env("OPENAI_TTS_MODEL", settings.tts_model),
            vision=True, label="OpenAI")
    if _env("GEMINI_API_KEY"):
        found["gemini"] = OpenAICompatible(
            "gemini", "https://generativelanguage.googleapis.com/v1beta/openai", _env("GEMINI_API_KEY"),
            # Checked live on 30 Nov 2026: gemini-2.5-flash(-lite) are closed to new keys; the larger models are
            # often overloaded on the free tier, so a lite model is the last resort of the main list too.
            _models("GEMINI_MODEL", ["gemini-3.8-flash", "gemini-flash-latest", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]),
            _models("GEMINI_SMALL_MODEL", ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]),
            vision=True, label="Gemini", audio_chat=_env("GEMINI_AUDIO", "1") != "0",
            # its voice: ~4 s a sentence; gemini-3.1-flash-tts-preview took ~50 s, so it is not listed
            speech_models=_models("GEMINI_TTS_MODEL", ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]),
            native_base=_env("GEMINI_NATIVE_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"))
    if _env("GROQ_API_KEY"):
        found["groq"] = OpenAICompatible(
            "groq", "https://api.groq.com/openai/v1", _env("GROQ_API_KEY"),
            _models("GROQ_MODEL", ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]),
            _models("GROQ_SMALL_MODEL", ["openai/gpt-oss-20b", "llama-3.1-8b-instant"]),
            asr_model=_env("GROQ_ASR_MODEL", "whisper-large-v3-turbo"), label="Groq")
    if _env("OPENROUTER_API_KEY") and _env("OPENROUTER_MODEL"):
        found["openrouter"] = OpenAICompatible(
            "openrouter", "https://openrouter.ai/api/v1", _env("OPENROUTER_API_KEY"),
            _models("OPENROUTER_MODEL", []), _models("OPENROUTER_SMALL_MODEL", []), label="OpenRouter",
            vision=_env("OPENROUTER_VISION", "0") == "1")
    if _env("OLLAMA_MODEL"):
        found["ollama"] = OpenAICompatible(
            "ollama", _env("OLLAMA_BASE_URL", "http://localhost:11434/v1"), "",
            _models("OLLAMA_MODEL", []), _models("OLLAMA_SMALL_MODEL", []), json_schema=True, label="Ollama (local)",
            vision=_env("OLLAMA_VISION", "0") == "1")  # e.g. llama3.2-vision, llava
    order = [x.strip() for x in _env("PROVIDER_ORDER", "groq,gemini,openai,openrouter,ollama").split(",")]
    out = [found[n] for n in order if n in found] + [p for n, p in found.items() if n not in order]
    return [p for p in out if only is None or p.name == only]


class Failover:
    """Looks like one provider; tries each configured service in turn."""

    def __init__(self, providers: list):
        self.providers = providers
        self.rest_until: dict[str, float] = {}
        self.last_error: dict[str, str] = {}
        self.active: Optional[str] = None

    @property
    def name(self) -> str:
        return self.active or self.providers[0].name

    @staticmethod
    def _can(p, cap: Optional[str]) -> bool:
        if cap == "asr":
            return bool(getattr(p, "asr_model", None) or getattr(p, "audio_chat", False))
        if cap == "tts":
            return bool(getattr(p, "tts_model", None) or getattr(p, "speech_models", None))
        if cap == "vision":
            return bool(getattr(p, "vision", False))
        return True

    def _capable(self, cap: Optional[str]) -> list:
        ps = [p for p in self.providers if self._can(p, cap)]
        if cap == "asr":  # a dedicated Whisper service first; a chat model that listens is the fallback
            ps.sort(key=lambda p: 0 if getattr(p, "asr_model", None) else 1)
        return ps

    @staticmethod
    def _lane(name: str, cap: Optional[str]) -> str:
        """A per-minute limit is per kind of request: Groq's chat limit does not stop its Whisper (seen live)."""
        return f"{name}:{cap or 'chat'}"

    def _until(self, p, cap: Optional[str]) -> float:
        return max(self.rest_until.get(p.name, 0), self.rest_until.get(self._lane(p.name, cap), 0))

    def _ready(self, cap: Optional[str] = None) -> list:
        now = time.time()
        return [p for p in self._capable(cap) if self._until(p, cap) <= now]

    def has(self, cap: str) -> bool:
        """Configured at all (whether or not it is resting right now)."""
        return bool(self._capable(cap))

    def available(self, cap: Optional[str] = None) -> bool:
        """Usable right now: configured and not resting after a failure."""
        return bool(self._ready(cap))

    def retry_in(self, cap: Optional[str] = None) -> int:
        """Seconds until a resting service for this capability may be tried again (0 = ready now)."""
        capable = self._capable(cap)
        if not capable or self._ready(cap):
            return 0
        return max(0, int(min(self._until(p, cap) for p in capable) - time.time()) + 1)

    def chat_engine(self) -> Optional[str]:
        """The service that answers now: the last one that worked if it is still free, else the first free one."""
        ready = self._ready(None)
        active = next((p for p in ready if p.name == self.active), None)
        p = active or (ready[0] if ready else None)
        return getattr(p, "label", None) if p else None

    def asr_engine(self) -> Optional[str]:
        ready = self._ready("asr")
        return ready[0].asr_label if ready and hasattr(ready[0], "asr_label") else None

    def _call(self, cap: Optional[str], method: str, *args, **kwargs):
        ready = self._ready(cap)
        if not ready:
            waiting = self._capable(cap)
            if not waiting:
                e = ProviderError("No configured AI service can do this.")
                e.kind = "unsupported"
                raise e
            if cap in ("asr", "tts"):
                # Speech must be quick: don't hammer a service that just failed; the browser takes over.
                p = min(waiting, key=lambda p: self._until(p, cap))
                e = ProviderError(f"{p.label} is resting for {self.retry_in(cap)} s after: "
                                  f"{self.last_error.get(p.name, 'an error')}")
                e.kind = "resting"
                raise e
            soonest = min(waiting, key=lambda p: self._until(p, cap))
            left = self._until(soonest, cap) - time.time()
            if 0 < left <= RATE_RETRY_DELAYS[-1]:   # a short rest (a per-minute limit): wait it out
                _sleep(left)
            ready = [soonest]  # all resting: try the soonest
        last: Optional[ProviderError] = None
        retried = False
        for n, p in enumerate(ready):
            last_option = n == len(ready) - 1
            waited, attempt = 0.0, 0
            while True:
                try:
                    out = getattr(p, method)(*args, **kwargs)
                    self.active = p.name
                    self.rest_until.pop(p.name, None)
                    self.rest_until.pop(self._lane(p.name, cap), None)
                    return out
                except ProviderError as e:
                    # Rate-limited and nobody else can take it: wait briefly and try the same service again.
                    delay = None
                    if (getattr(e, "kind", "") == "rate" and last_option and cap not in ("asr", "tts")
                            and attempt < len(RATE_RETRY_DELAYS)):
                        delay = max(RATE_RETRY_DELAYS[attempt], float(getattr(e, "retry_after", None) or 0))
                        if waited + delay > RATE_MAX_WAIT_S:
                            delay = None
                    if delay is None:
                        err = e
                        break
                    log.info("%s rate-limited on %s; retrying in %.1f s", p.label, method, delay)
                    _sleep(delay)
                    waited += delay
                    attempt += 1
                    retried = True
            e = err
            kind = getattr(e, "kind", "server")
            self.last_error[p.name] = str(e)
            rest = REST.get(kind, 0)
            wait = getattr(e, "retry_after", None)
            if kind == "rate" and wait:         # the service said how long: a per-minute limit clears fast
                rest = min(max(wait, 2), 60)
            elif wait:
                rest = max(rest, min(wait, 3600))
            if rest:
                key = self._lane(p.name, cap) if kind == "rate" else p.name
                self.rest_until[key] = max(self.rest_until.get(key, 0), time.time() + rest)
            log.warning("AI service %s failed on %s (%s): %s", p.name, method, kind, e)
            # Report the failure that will clear soonest: "Gemini is overloaded" says more about when AI is
            # back than "Groq rejected the key" from a service that was never going to answer.
            if last is None or (kind in TRANSIENT and getattr(last, "kind", "") not in TRANSIENT):
                last = e
        if len(ready) > 1:
            names = ", ".join(p.label for p in ready)
            err = ProviderError(f"All AI services failed ({names}): {last}")
            err.kind = getattr(last, "kind", "server")
            err.retry_after = getattr(last, "retry_after", None)
            err.retried = retried
            raise err
        last.retried = retried
        raise last

    def complete_json(self, *a, **k):
        return self._call(None, "complete_json", *a, **k)

    def transcribe(self, *a, **k):
        return self._call("asr", "transcribe", *a, **k)

    def transcribe_timed(self, *a, **k):
        return self._call("asr", "transcribe_timed", *a, **k)

    def speak(self, *a, **k):
        return self._call("tts", "speak", *a, **k)

    def read_image(self, *a, **k):
        return self._call("vision", "read_image", *a, **k)

    def status(self) -> list[dict]:
        now = time.time()
        return [{"name": p.name, "label": p.label, "models": p._models[:1], "speech_to_text": self._can(p, "asr"),
                 "voice": bool(p.tts_model or getattr(p, "speech_models", None)), "reads_images": p.vision,
                 "resting_for_s": max(0, int(self._until(p, None) - now)),
                 "last_error": self.last_error.get(p.name)} for p in self.providers]


def set_provider(provider: Optional[Provider]) -> None:
    """Swap the provider (used by tests to inject a scripted stand-in)."""
    global _override
    _override = provider


def get_provider() -> Optional[Provider]:
    """The configured service chain, or None when no AI service is configured (basic mode)."""
    global _chain, _chain_key
    if _override is not None:
        return _override
    key = tuple(_env(k) for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                                  "OPENROUTER_MODEL", "OLLAMA_MODEL", "PROVIDER_ORDER", "OPENAI_MODEL", "GEMINI_MODEL", "GROQ_MODEL"))
    with _lock:
        if _chain is None or key != _chain_key:
            providers = build_providers()
            _chain = Failover(providers) if providers else None
            _chain_key = key
        return _chain
