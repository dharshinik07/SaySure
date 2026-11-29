"""Swappable model-provider interface (the blueprint asks for a swappable
LLM / ASR / TTS layer). OpenAI is the implementation chosen for the build."""
from __future__ import annotations

from typing import Optional, Protocol


class ProviderError(RuntimeError):
    """Raised when a provider call fails; message is safe to show the user."""


class Provider(Protocol):
    name: str

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str,
                      small: bool = False) -> dict:
        """Chat completion forced to match `schema` (strict JSON schema)."""

    def transcribe(self, audio: bytes, filename: str, prompt: Optional[str] = None, language: str = "en") -> str:
        """Speech to text."""

    def transcribe_timed(self, audio: bytes, filename: str, language: str = "en") -> list[tuple[float, str]]:
        """Speech to text with the start time (seconds) of each segment. Used for recorded conversations."""

    def read_image(self, image: bytes, mime: str = "image/jpeg") -> str:
        """OCR: the exact text in a photo or scanned page."""

    def speak(self, text: str, slow: bool = False) -> tuple[bytes, str]:
        """Text to speech. Returns (audio bytes, mime type)."""
