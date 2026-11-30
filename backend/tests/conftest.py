"""Test settings: rate limits high enough for the suite (tests/test_production.py checks them on purpose)."""
import os

# Tests never call a real AI service, even when the developer's .env holds keys: blank them before
# app.config loads .env (it only fills variables that are not set at all).
for _k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_MODEL", "PROVIDER_ORDER"):
    os.environ[_k] = ""
os.environ.setdefault("RATE_LIMIT_PER_MIN", "100000")
os.environ.setdefault("RATE_LIMIT_HEAVY_PER_MIN", "100000")

import pytest


@pytest.fixture(autouse=True)
def _no_rate_limit_waits():
    """Rate-limit backoff really sleeps in production; tests record the waits instead of sleeping.
    (Patched by hand, not with monkeypatch, so other fixtures' teardown order is unchanged.)"""
    import app.llm as llm
    waits: list = []
    real, llm._sleep = llm._sleep, waits.append
    yield waits
    llm._sleep = real
