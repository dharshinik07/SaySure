"""Scripted stand-in for the OpenAI provider. TEST USE ONLY.

It returns pre-written JSON per schema name so tests can check SaySure's own
logic (grounding, verification, citations, UI) without network access. It is
not part of the application and is never used when the app runs normally.
"""
from __future__ import annotations

import io
import wave
from typing import Callable, Optional, Union

Response = Union[dict, Callable[[str, str, dict], dict]]


class ScriptedProvider:
    name = "scripted-test-stub"

    def __init__(self, responses: dict[str, Response], transcript: str = "", fail: bool = False):
        self.responses = responses
        self.transcript = transcript
        self.calls: list[dict] = []
        self.fail = fail

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str, small: bool = False) -> dict:
        self.calls.append({"system": system, "user": user, "schema": schema, "schema_name": schema_name, "small": small})
        if self.fail:
            from app.llm.base import ProviderError
            raise ProviderError("Scripted failure")
        r = self.responses[schema_name]
        return r(system, user, schema) if callable(r) else r

    def read_image(self, image: bytes, mime: str = "image/jpeg") -> str:
        self.calls.append({"schema_name": "read_image", "bytes": len(image), "mime": mime})
        if self.fail:
            from app.llm.base import ProviderError
            raise ProviderError("OpenAI rate limit or quota reached")
        return getattr(self, "page_text", "")

    def transcribe_timed(self, audio: bytes, filename: str, language: str = "en"):
        self.calls.append({"schema_name": "transcribe_timed", "bytes": len(audio), "language": language})
        if self.fail:
            from app.llm.base import ProviderError
            raise ProviderError("OpenAI rate limit or quota reached")
        return getattr(self, "timed", None) or [(0.0, self.transcript)]

    def transcribe(self, audio: bytes, filename: str, prompt: Optional[str] = None, language: str = "en") -> str:
        self.calls.append({"schema_name": "transcribe", "bytes": len(audio), "language": language, "prompt": prompt})
        return self.transcript

    def speak(self, text: str, slow: bool = False, language: str = "en") -> tuple[bytes, str]:
        self.calls.append({"schema_name": "speak", "text": text, "slow": slow, "language": language})
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:  # 0.2 s of silence
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(b"\x00\x00" * 1600)
        return buf.getvalue(), "audio/wav"


def assert_strict(schema: dict) -> None:
    """Check the OpenAI strict-mode rules on every object in a schema."""
    def walk(n, path="$"):
        if isinstance(n, dict):
            if n.get("type") == "object" and "properties" in n:
                assert n.get("additionalProperties") is False, f"{path}: additionalProperties"
                assert set(n["required"]) == set(n["properties"]), f"{path}: required"
            assert "default" not in n, f"{path}: default"
            if "$ref" in n:
                assert len(n) == 1, f"{path}: $ref with siblings"
            for k, v in n.items():
                walk(v, f"{path}.{k}")
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, f"{path}[{i}]")
    walk(schema)
