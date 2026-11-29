"""Connecting an AI service from inside the app (no file editing).

Only allowed from the computer SaySure runs on (a direct loopback connection, no proxy headers), or when
ALLOW_KEY_SETUP=1 is set on purpose. A deployed site never lets visitors change its keys. The key is
tested with a tiny request, then written to the project's .env (which is git-ignored) and used at once.
Keys are never sent back to the browser.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Optional

from app.llm import get_provider, make_provider
from app.llm.base import ProviderError

KEYS = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}
INFO = {
    "gemini": {"label": "Google Gemini", "free": True, "get": "https://aistudio.google.com/apikey",
               "does": "Explains documents and answers questions; reads photos."},
    "groq": {"label": "Groq", "free": True, "get": "https://console.groq.com/keys",
             "does": "Explains documents and answers questions; fast speech-to-text."},
    "openai": {"label": "OpenAI", "free": False, "get": "https://platform.openai.com/api-keys",
               "does": "Explanations, speech-to-text, natural voice, photos."},
}
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_lock = threading.Lock()
_PING = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}


def can_edit(client_host: Optional[str], headers) -> bool:
    flag = (os.getenv("ALLOW_KEY_SETUP") or "").strip()
    if flag == "0":
        return False
    if flag == "1":
        return True
    forwarded = any(h in headers for h in ("x-forwarded-for", "forwarded", "x-real-ip"))
    return bool(client_host in ("127.0.0.1", "::1", "localhost") and not forwarded)


def status() -> dict:
    p = get_provider()
    services = p.status() if hasattr(p, "status") else []
    return {"connected": [s["name"] for s in services], "services": services,
            "options": [{"id": k, **v} for k, v in INFO.items()]}


def _write_env(name: str, value: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.is_file() else []
    out, done = [], False
    for line in lines:
        if re.match(rf"\s*{re.escape(name)}\s*=", line):
            if value and not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if value and not done:
        out.append(f"{name}={value}")
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass


def connect(service: str, key: str) -> dict:
    """Test the key, then save it. Returns {ok, message}."""
    if service not in KEYS:
        return {"ok": False, "message": "Choose Gemini, Groq or OpenAI."}
    key = (key or "").strip()
    if not key or len(key) > 300 or re.search(r"\s", key):
        return {"ok": False, "message": "That doesn't look like an API key. Paste it exactly as shown, without spaces."}
    name = KEYS[service]
    with _lock:
        old = os.environ.get(name)
        os.environ[name] = key
        try:
            p = make_provider(service)
            try:
                p.complete_json("Reply with JSON only.", 'Return {"ok": true}.', _PING, "ping", small=True)
                note = None
            except ProviderError as e:
                kind = getattr(e, "kind", "")
                if kind == "auth":
                    raise
                if kind in ("network",):
                    note = f"Saved, but {INFO.get(service, {}).get('label', service)} couldn't be reached from here. It will be tried when you ask."
                elif kind == "quota":
                    note = "Saved, but this key has no quota left right now. SaySure will use another service or basic mode until it does."
                else:
                    note = f"Saved. The test request returned: {e}"
        except ProviderError as e:
            if old is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = old
            return {"ok": False, "message": f"{INFO.get(service, {}).get('label', service)} rejected this key. Check it and try again. ({e})"}
        _write_env(name, key)
    return {"ok": True, "message": note or f"Connected {INFO[service]['label']}. Explanations and answers now use it."}


def disconnect(service: str) -> dict:
    if service not in KEYS:
        return {"ok": False, "message": "Unknown service."}
    with _lock:
        os.environ.pop(KEYS[service], None)
        _write_env(KEYS[service], "")
    return {"ok": True, "message": f"Removed {INFO.get(service, {}).get('label', service)}."}
