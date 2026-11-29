"""Which AI service SaySure uses, with automatic failover.

Any of these can be configured in .env; they are tried in PROVIDER_ORDER:
  OPENAI_API_KEY      OpenAI (chat, Whisper, voice, vision)
  GEMINI_API_KEY      Google Gemini via its OpenAI-compatible API (free tier; chat, vision)
  GROQ_API_KEY        Groq (free tier; chat and Whisper speech-to-text)
  OPENROUTER_API_KEY  OpenRouter (set OPENROUTER_MODEL)
  OLLAMA_MODEL        a local Ollama model (no key, runs offline)
If one runs out of quota, rejects the key or is down, the next one answers and the first is rested
for a while. Each capability (speech-to-text, voice, image reading) goes to a service that has it.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

from app.config import settings
from app.llm.base import Provider, ProviderError  # noqa: F401

_override: Optional[Provider] = None
_chain: Optional["Failover"] = None
_chain_key: Optional[tuple] = None
_lock = threading.Lock()

# How long a service rests after each kind of failure (seconds)
REST = {"quota": 600, "auth": 24 * 3600, "model": 3600, "server": 60, "network": 60, "bad_output": 0}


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
            _models("GEMINI_MODEL", ["gemini-2.5-flash", "gemini-3.5-flash", "gemini-flash-latest"]),
            _models("GEMINI_SMALL_MODEL", ["gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-lite-latest"]),
            vision=True, label="Gemini")
    if _env("GROQ_API_KEY"):
        found["groq"] = OpenAICompatible(
            "groq", "https://api.groq.com/openai/v1", _env("GROQ_API_KEY"),
            _models("GROQ_MODEL", ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]),
            _models("GROQ_SMALL_MODEL", ["openai/gpt-oss-20b", "llama-3.1-8b-instant"]),
            asr_model=_env("GROQ_ASR_MODEL", "whisper-large-v3-turbo"), label="Groq")
    if _env("OPENROUTER_API_KEY") and _env("OPENROUTER_MODEL"):
        found["openrouter"] = OpenAICompatible(
            "openrouter", "https://openrouter.ai/api/v1", _env("OPENROUTER_API_KEY"),
            _models("OPENROUTER_MODEL", []), _models("OPENROUTER_SMALL_MODEL", []), label="OpenRouter")
    if _env("OLLAMA_MODEL"):
        found["ollama"] = OpenAICompatible(
            "ollama", _env("OLLAMA_BASE_URL", "http://localhost:11434/v1"), "",
            _models("OLLAMA_MODEL", []), _models("OLLAMA_SMALL_MODEL", []), json_schema=True, label="Ollama (local)")
    order = [x.strip() for x in _env("PROVIDER_ORDER", "openai,gemini,groq,openrouter,ollama").split(",")]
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

    def _ready(self, cap: Optional[str] = None) -> list:
        now = time.time()
        out = []
        for p in self.providers:
            if cap == "asr" and not p.asr_model or cap == "tts" and not p.tts_model or cap == "vision" and not p.vision:
                continue
            if self.rest_until.get(p.name, 0) <= now:
                out.append(p)
        return out

    def has(self, cap: str) -> bool:
        return any(True for p in self.providers if (cap == "asr" and p.asr_model) or (cap == "tts" and p.tts_model)
                   or (cap == "vision" and p.vision))

    def _call(self, cap: Optional[str], method: str, *args, **kwargs):
        ready = self._ready(cap)
        if not ready:
            waiting = [p for p in self.providers if (cap != "asr" or p.asr_model) and (cap != "tts" or p.tts_model)
                       and (cap != "vision" or p.vision)]
            if not waiting:
                e = ProviderError("No configured AI service can do this.")
                e.kind = "unsupported"
                raise e
            ready = [min(waiting, key=lambda p: self.rest_until.get(p.name, 0))]  # all resting: try the soonest
        last: Optional[ProviderError] = None
        for p in ready:
            try:
                out = getattr(p, method)(*args, **kwargs)
                self.active = p.name
                self.rest_until.pop(p.name, None)
                return out
            except ProviderError as e:
                kind = getattr(e, "kind", "server")
                self.last_error[p.name] = str(e)
                if REST.get(kind):
                    self.rest_until[p.name] = time.time() + REST[kind]
                last = e
        if len(ready) > 1:
            names = ", ".join(p.label for p in ready)
            err = ProviderError(f"All AI services failed ({names}). Last: {last}")
            err.kind = getattr(last, "kind", "server")
            raise err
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
        return [{"name": p.name, "label": p.label, "models": p._models[:1], "speech_to_text": bool(p.asr_model),
                 "voice": bool(p.tts_model), "reads_images": p.vision,
                 "resting_for_s": max(0, int(self.rest_until.get(p.name, 0) - now)),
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
