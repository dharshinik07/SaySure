"""Text extraction with page numbers.

- Digital PDFs: embedded text via pdfplumber.
- Scanned pages (too little text): rendered and read by OCR (see app/ingest/ocr.py).
- Photos (JPG/PNG): auto-crop and deskew (photo.py), rotation fixed, then OCR.
"""
from __future__ import annotations

import io
import re

import pdfplumber
from PIL import Image

from app.config import settings
from app.ingest import ocr
from app.models.schemas import PageText

PDF_MAGIC = b"%PDF"
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")


def _ocr_image(img: Image.Image, warnings: list[str]) -> str:
    text, engine = ocr.read(img)
    if engine == "openai" and ocr.CLOUD_WARNING not in warnings:
        warnings.append(ocr.CLOUD_WARNING)
    return text


def extract_pdf(data: bytes) -> tuple[list[PageText], list[str]]:
    pages: list[PageText] = []
    warnings: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if len(text.strip()) >= settings.ocr_min_chars_per_page:
                pages.append(PageText(page=i, text=text, source="text"))
                continue
            img = page.to_image(resolution=300).original
            ocr_text = _ocr_image(img, warnings)
            pages.append(PageText(page=i, text=ocr_text, source="ocr"))
            if len(ocr_text.strip()) < settings.ocr_min_chars_per_page:
                warnings.append(f"Page {i} is mostly unreadable; please check it.")
    return pages, warnings


def extract_image(data: bytes) -> tuple[list[PageText], list[str]]:
    from app.ingest.photo import clean_photo
    img = clean_photo(Image.open(io.BytesIO(data)))  # auto-crop + deskew (G9)
    warnings: list[str] = []
    text = _ocr_image(img, warnings)
    if len(text.strip()) < settings.ocr_min_chars_per_page:
        warnings.append("The photo is mostly unreadable. Try better light and hold the camera flat.")
    return [PageText(page=1, text=text, source="ocr")], warnings


_CID = re.compile(r"\(cid:\d+\)")


def _clean(pages: list[PageText]) -> list[PageText]:
    """pdfplumber writes unknown glyphs (usually bullets) as '(cid:127)'."""
    for p in pages:
        p.text = _CID.sub("•", p.text)
    return pages


def extract(filename: str, data: bytes) -> tuple[list[PageText], list[str]]:
    pages, warnings = _extract(filename, data)
    return _clean(pages), warnings


def _extract(filename: str, data: bytes) -> tuple[list[PageText], list[str]]:
    if data[:4] == PDF_MAGIC:
        return extract_pdf(data)
    if filename.lower().endswith(IMAGE_EXTS):
        return extract_image(data)
    raise ValueError("Unsupported file. Upload a PDF or a photo (JPG/PNG).")
