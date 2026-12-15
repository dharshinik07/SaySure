import os
from pathlib import Path


def _load_dotenv() -> None:
    """Load KEY=VALUE lines from the project's .env (if present) without
    overriding real environment variables. Keys are never hardcoded."""
    for candidate in (Path(__file__).resolve().parents[2] / ".env", Path(__file__).resolve().parents[1] / ".env"):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


class Settings:
    # Ingestion
    ocr_min_chars_per_page: int = int(os.getenv("OCR_MIN_CHARS_PER_PAGE", "40"))
    ocr_languages: str = os.getenv("OCR_LANGUAGES", "eng")
    # Full path to tesseract.exe on Windows if it is not on PATH, e.g.
    # C:\\Program Files\\Tesseract-OCR\\tesseract.exe
    tesseract_cmd: str = os.getenv("TESSERACT_CMD", "")
    # auto: Tesseract if installed, else OpenAI vision if a key is set. Or: tesseract, openai, off.
    ocr_engine: str = os.getenv("OCR_ENGINE", "auto")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "20"))

    # OpenAI (models are configurable; change them in .env)
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    llm_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1")              # reasoning + extraction
    llm_small_model: str = os.getenv("OPENAI_SMALL_MODEL", "gpt-4.1-mini")  # classification + verification
    asr_model: str = os.getenv("OPENAI_ASR_MODEL", "whisper-1")
    tts_model: str = os.getenv("OPENAI_TTS_MODEL", "tts-1")
    tts_voice: str = os.getenv("OPENAI_TTS_VOICE", "alloy")
    request_timeout_s: int = int(os.getenv("OPENAI_TIMEOUT_S", "45"))

    # Sessions (temporary; deleted on "End session" or after this many minutes)
    session_ttl_minutes: int = int(os.getenv("SESSION_TTL_MINUTES", "120"))
    max_sessions: int = int(os.getenv("MAX_SESSIONS", "200"))   # open sessions kept in memory at once


settings = Settings()
