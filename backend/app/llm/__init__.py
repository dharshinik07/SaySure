from __future__ import annotations

from typing import Optional

from app.config import settings
from app.llm.base import Provider, ProviderError  # noqa: F401

_override: Optional[Provider] = None


def set_provider(provider: Optional[Provider]) -> None:
    """Swap the provider (used by tests to inject a scripted stand-in)."""
    global _override
    _override = provider


def get_provider() -> Optional[Provider]:
    """The configured provider, or None when no OPENAI_API_KEY is set."""
    if _override is not None:
        return _override
    if settings.openai_api_key:
        from app.llm.openai_provider import OpenAIProvider
        return OpenAIProvider(settings.openai_api_key)
    return None
