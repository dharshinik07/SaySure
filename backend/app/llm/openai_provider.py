"""OpenAI provider using only the Python standard library (no SDK needed).

- Chat Completions with response_format=json_schema (strict) for extraction,
  briefing, answers and verification.
- Whisper (audio/transcriptions) for speech-to-text.
- Audio speech endpoint for spoken replies.
The API key comes from the OPENAI_API_KEY environment variable only.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Optional

from app.config import settings
from app.llm.base import ProviderError


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str = settings.openai_base_url):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is not set")
        self._key = api_key
        self._base = base_url.rstrip("/")

    # -- HTTP helpers --------------------------------------------------------
    def _post(self, path: str, body: bytes, content_type: str) -> bytes:
        req = urllib.request.Request(
            f"{self._base}{path}", data=body, method="POST",
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": content_type},
        )
        try:
            with urllib.request.urlopen(req, timeout=settings.request_timeout_s) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = json.loads(e.read().decode()).get("error", {}).get("message", "")
            except Exception:
                pass
            if e.code == 401:
                raise ProviderError("OpenAI rejected the API key. Check OPENAI_API_KEY.") from e
            if e.code == 429:
                raise ProviderError("OpenAI rate limit or quota reached. Try again shortly.") from e
            raise ProviderError(f"OpenAI error {e.code}: {detail or e.reason}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise ProviderError(f"Could not reach OpenAI: {getattr(e, 'reason', e)}") from e

    # -- Provider interface --------------------------------------------------
    def complete_json(self, system: str, user: str, schema: dict, schema_name: str,
                      small: bool = False) -> dict:
        payload = {
            "model": settings.llm_small_model if small else settings.llm_model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        raw = self._post("/chat/completions", json.dumps(payload).encode(), "application/json")
        try:
            msg = json.loads(raw)["choices"][0]["message"]
            if msg.get("refusal"):
                raise ProviderError(f"The model declined: {msg['refusal']}")
            return json.loads(msg["content"])
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise ProviderError("OpenAI returned an unexpected response.") from e

    def read_image(self, image: bytes, mime: str = "image/jpeg") -> str:
        """OCR with the vision model: the exact text on the page, nothing added or fixed."""
        from app.ingest.ocr import as_data_url
        payload = {
            "model": settings.llm_small_model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": (
                    "You transcribe photographed or scanned documents. Output only the text on the page, exactly as "
                    "written: same words, numbers, clause numbering and line breaks, in the original language and script. "
                    "Do not summarise, translate, correct or add anything. Write [unclear] for words you cannot read.")},
                {"role": "user", "content": [
                    {"type": "text", "text": "Transcribe this page."},
                    {"type": "image_url", "image_url": {"url": as_data_url(image, mime), "detail": "high"}},
                ]},
            ],
        }
        raw = self._post("/chat/completions", json.dumps(payload).encode(), "application/json")
        try:
            msg = json.loads(raw)["choices"][0]["message"]
            if msg.get("refusal"):
                raise ProviderError(f"The model declined: {msg['refusal']}")
            return (msg.get("content") or "").strip()
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise ProviderError("OpenAI returned an unexpected response.") from e

    def _transcription(self, audio: bytes, filename: str, fields: dict) -> dict:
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
            raise ProviderError("Whisper returned an unexpected response.") from e

    def transcribe(self, audio: bytes, filename: str, prompt: Optional[str] = None, language: str = "en") -> str:
        fields = {"model": settings.asr_model, "language": language, "response_format": "json"}
        if prompt:
            fields["prompt"] = prompt
        try:
            return self._transcription(audio, filename, fields)["text"].strip()
        except KeyError as e:
            raise ProviderError("Whisper returned an unexpected response.") from e

    def transcribe_timed(self, audio: bytes, filename: str, language: str = "en") -> list[tuple[float, str]]:
        # whisper-1 returns segment timestamps with verbose_json
        fields = {"model": "whisper-1", "language": language, "response_format": "verbose_json",
                  "timestamp_granularities[]": ["segment"]}
        body = self._transcription(audio, filename, fields)
        segs = body.get("segments")
        if not segs:
            text = (body.get("text") or "").strip()
            return [(0.0, text)] if text else []
        return [(float(x.get("start", 0)), str(x.get("text", "")).strip()) for x in segs if str(x.get("text", "")).strip()]

    def speak(self, text: str, slow: bool = False) -> tuple[bytes, str]:
        payload = {
            "model": settings.tts_model, "voice": settings.tts_voice, "input": text[:4000],
            "response_format": "mp3", "speed": 0.8 if slow else 1.0,
        }
        return self._post("/audio/speech", json.dumps(payload).encode(), "application/json"), "audio/mpeg"
