"""Reading text from photos and scanned pages.

Engines, in order:
1. Tesseract, found automatically: TESSERACT_CMD, then PATH, then the usual install folders on
   Windows and macOS (so a default Windows install works without editing .env).
2. OpenAI's vision model, only when Tesseract is missing, an API key is set and OCR_ENGINE allows it.
   The page image goes to OpenAI as it is (an image can't be masked), so the app says so on the
   upload screen and in the document's warnings.

Tamil and Hindi scans: Tesseract's script detection picks tam/hin language data when it is installed.
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil
import sys
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

import pytesseract
from PIL import Image, ImageOps

from app.config import settings

ENGINES = ("auto", "tesseract", "openai", "off")
CONSENT_WARNING = ("You chose to have this scan or photo read by an AI vision model, which is faster. The image was sent as it "
                   "is, so names and numbers on it were not masked.")

# Private by default (Tesseract, on this server). A user may tick "read faster with AI" for one upload: that consent
# travels with the request in this context variable, never as a setting that outlives it.
_prefer_ai: ContextVar[bool] = ContextVar("saysure_prefer_ai_ocr", default=False)


def prefer_ai() -> bool:
    return _prefer_ai.get()


def read_with_consent(fn, *args, ai: bool = False):
    """Run an ingest step with the user's choice for this upload only."""
    token = _prefer_ai.set(bool(ai))
    try:
        return fn(*args)
    finally:
        _prefer_ai.reset(token)


def vision_available() -> bool:
    from app.llm import get_provider
    p = get_provider()
    if p is None or not hasattr(p, "read_image"):
        return False
    return p.available("vision") if hasattr(p, "available") else True
CLOUD_WARNING = ("This scan or photo was read by an AI vision model (OpenAI or Gemini) because Tesseract OCR isn't installed. "
                 "The image was sent as it is, so names and numbers on it were not masked.")


def _candidates() -> list[str]:
    out = []
    if settings.tesseract_cmd:
        out.append(settings.tesseract_cmd)
    found = shutil.which("tesseract")
    if found:
        out.append(found)
    if sys.platform.startswith("win") or os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                out.append(os.path.join(base, "Tesseract-OCR", "tesseract.exe"))
        out.append(os.path.join(os.environ.get("USERPROFILE", ""), "scoop", "shims", "tesseract.exe"))
        out.append(r"C:\ProgramData\chocolatey\bin\tesseract.exe")
    else:
        out += ["/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/usr/bin/tesseract"]
    return out


@lru_cache(maxsize=1)
def find_tesseract() -> str | None:
    """Path of a working Tesseract, or None."""
    for cmd in _candidates():
        if not cmd or not (Path(cmd).is_file() or shutil.which(cmd)):
            continue
        pytesseract.pytesseract.tesseract_cmd = cmd
        try:
            pytesseract.get_tesseract_version()
            return cmd
        except (pytesseract.TesseractNotFoundError, OSError, RuntimeError):
            continue
    return None


# Tesseract's script name (from orientation detection) -> its language pack, for the six SaySure languages
SCRIPT_LANGS = {"Tamil": "tam", "Devanagari": "hin", "Kannada": "kan", "Telugu": "tel", "Malayalam": "mal"}


@lru_cache(maxsize=1)
def tesseract_languages() -> tuple[str, ...]:
    if not find_tesseract():
        return ()
    try:
        return tuple(sorted(set(pytesseract.get_languages(config="")) - {"osd"}))
    except (pytesseract.TesseractError, OSError, RuntimeError):
        return ("eng",)


def _engine_setting() -> str:
    e = (os.getenv("OCR_ENGINE") or settings.ocr_engine or "auto").strip().lower()
    return e if e in ENGINES else "auto"


def engine() -> str | None:
    """Which engine will read the next photo or scan: 'tesseract', 'openai' or None."""
    want = _engine_setting()
    if want == "off":
        return None
    if want in ("auto", "tesseract") and find_tesseract():
        return "tesseract"
    if want in ("auto", "openai"):
        from app.llm import get_provider
        p = get_provider()
        if p is not None and hasattr(p, "read_image") and (not hasattr(p, "has") or p.has("vision")):
            return "openai"
    return None


def install_hint() -> str:
    if os.name == "nt":
        how = ("install Tesseract (winget install UB-Mannheim.TesseractOCR, or the installer from "
               "github.com/UB-Mannheim/tesseract/wiki) and restart SaySure")
    elif sys.platform == "darwin":
        how = "install Tesseract (brew install tesseract tesseract-lang) and restart SaySure"
    else:
        how = "install Tesseract (sudo apt install tesseract-ocr tesseract-ocr-tam tesseract-ocr-hin tesseract-ocr-kan tesseract-ocr-tel tesseract-ocr-mal) and restart SaySure"
    return f"To read photos and scans, {how}, or add an OpenAI key. Digital PDFs, pasted text and links work now."


def status() -> dict:
    """For /api/health and the upload screen."""
    eng = engine()
    return {
        "engine": eng,
        "tesseract": bool(find_tesseract()),
        "languages": [x for x in tesseract_languages() if x in ("eng", *SCRIPT_LANGS.values())],
        "cloud": eng == "openai",
        "service": _vision_service() if eng == "openai" else None,
        # Offer "read faster with AI" only where the private reader is local and a vision AI is free right now
        "ai_option": eng == "tesseract" and vision_available(),
        "ai_service": _vision_service() if eng == "tesseract" and vision_available() else None,
        "hint": None if eng else install_hint(),
    }


def _vision_service() -> str:
    from app.llm import get_provider
    p = get_provider()
    ready = p._ready("vision") if hasattr(p, "_ready") else []   # a service resting after an error is not reading
    for x in ready or getattr(p, "providers", []):
        if x.vision:
            return x.label
    return getattr(p, "label", "OpenAI")


def _prepare(img: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(ImageOps.exif_transpose(img).convert("L"))


def _osd(img: Image.Image) -> tuple[int, str]:
    """(rotation in degrees, script name) from Tesseract's orientation and script detection."""
    try:
        osd = pytesseract.image_to_osd(img)
    except (pytesseract.TesseractError, OSError, RuntimeError):
        return 0, ""  # OSD needs enough text
    rot = re.search(r"Rotate: (\d+)", osd)
    script = re.search(r"Script: (\w+)", osd)
    return (int(rot.group(1)) if rot else 0), (script.group(1) if script else "")


def _languages_for(script: str) -> str:
    chosen = (os.getenv("OCR_LANGUAGES") or "").strip()
    if chosen and chosen != "eng":  # an explicit choice wins ("eng" was the old template default)
        return chosen
    have = set(tesseract_languages())
    langs = ["eng"] if "eng" in have or not have else []
    extra = SCRIPT_LANGS.get(script)
    if extra and extra in have:
        langs.insert(0, extra)  # e.g. "hin+eng": Hindi text with English words mixed in
    return "+".join(langs) or "eng"


OCR_MAX_SIDE = 2000   # px; printed text reads as well as at 300 dpi, and 3x faster (Render's free CPU: 124 s -> ~35 s)
_WORD = re.compile(r"^[A-Za-z][a-z]{1,}[.,;:)]?$|^[A-Z]{2,}[.,;:)]?$|^[\d.,/%:()-]+$|^Rs\.?$")


def looks_readable(text: str) -> bool:
    """An upright Latin-script page reads as words. A sideways photo, or a Tamil or Hindi page read as
    English, comes out as fragments: then orientation and script detection are worth their cost."""
    tokens = text.split()
    if len(tokens) < 8:
        return False
    return sum(1 for t in tokens if _WORD.match(t)) / len(tokens) >= 0.6


def _tesseract(img: Image.Image) -> str:
    img = _prepare(img)
    if max(img.size) > OCR_MAX_SIDE:
        img = img.copy()
        img.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
    chosen = (os.getenv("OCR_LANGUAGES") or "").strip()
    if not chosen or chosen == "eng":
        first = pytesseract.image_to_string(img, lang=_languages_for(""))
        if looks_readable(first):
            return first   # the common case: one pass, no orientation/script detection
    rotate, script = _osd(img)
    if rotate:  # phone photos taken sideways
        img = img.rotate(-rotate, expand=True)
    return pytesseract.image_to_string(img, lang=_languages_for(script))


def _openai(img: Image.Image) -> str:
    from app.llm import get_provider
    from app.llm.base import ProviderError
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((2000, 2000))  # enough to read; keeps the upload small
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    try:
        return get_provider().read_image(buf.getvalue(), "image/jpeg")
    except ProviderError as e:
        raise ValueError(f"Couldn't read this photo or scan: {e} {install_hint()}") from e


def read(img: Image.Image) -> tuple[str, str]:
    """Text in the image, and the engine that read it."""
    eng = engine()
    if eng == "tesseract" and prefer_ai() and vision_available():
        return _openai(img), "openai"     # the user asked for the faster AI reading, for this upload
    if eng == "tesseract":
        return _tesseract(img), eng
    if eng == "openai":
        return _openai(img), eng
    raise ValueError("This looks like a scan or photo, and no OCR is available on this computer. " + install_hint())


def as_data_url(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"
