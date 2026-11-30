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
    note = ocr.CONSENT_WARNING if ocr.prefer_ai() else ocr.CLOUD_WARNING
    if engine == "openai" and note not in warnings:
        warnings.append(note)
    return text


def _cell(x) -> str:
    return " ".join(str(x or "").split())


def _table_lines(rows: list[list]) -> list[str]:
    """A table as readable lines: 'Risk: Misheard numbers; Mitigation: Read back before answering.'"""
    rows = [[_cell(c) for c in r] for r in rows if any(_cell(c) for c in r)]
    if not rows:
        return []
    head = rows[0]
    is_header = all(head) and all(len(h) <= 40 for h in head) and len(rows) > 1
    if is_header:  # drop index columns ("#", "S.No.") - they are not worth reading out
        keep = [i for i, h in enumerate(head) if not re.fullmatch(r"#|no\.?|s\.?\s?no\.?|sr\.?\s?no\.?|sl\.?\s?no\.?", h.strip().lower())]
        if keep and len(keep) < len(head):
            rows = [[r[i] if i < len(r) else "" for i in keep] for r in rows]
            head = rows[0]
    out = []
    for r in rows[1:] if is_header else rows:
        if is_header:
            parts = [f"{h}: {c}" for h, c in zip(head, r) if c]
        else:
            parts = [c for c in r if c]
        if parts:
            line = "; ".join(parts)
            out.append(line if line.endswith((".", "!", "?")) else line + ".")
    return out


def _page_text(page) -> str:
    """Text in reading order, with real tables (2+ rows and columns) turned into readable lines
    instead of cells run together."""
    try:
        tables = [t for t in page.find_tables() if len(t.rows) >= 2 and len((t.extract() or [[]])[0]) >= 2]
    except Exception:
        tables = []
    if not tables:
        return page.extract_text() or ""
    boxes = [t.bbox for t in tables]

    def outside(obj) -> bool:
        if obj.get("object_type") != "char":
            return True
        cx, cy = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)

    items = [(ln["top"], ln["text"]) for ln in page.filter(outside).extract_text_lines()]
    for t in tables:
        items.append((t.bbox[1], "\n".join(_table_lines(t.extract()))))
    return "\n".join(text for _, text in sorted(items, key=lambda x: x[0]) if text)


def extract_pdf(data: bytes) -> tuple[list[PageText], list[str]]:
    pages: list[PageText] = []
    warnings: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = _page_text(page)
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


_PAGE_NO = re.compile(r"^\s*(?:page\s*)?\d{1,4}\s*(?:(?:of|/)\s*\d{1,4})?\s*$", re.I)


def _norm_line(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _clean(pages: list[PageText]) -> list[PageText]:
    """pdfplumber writes unknown glyphs (usually bullets) as '(cid:127)'. Running headers and footers
    (the same line at the top or bottom of most pages, 'Page 3 of 16') are removed so they don't end
    up inside sentences."""
    for p in pages:
        p.text = _CID.sub("•", p.text)
    if len(pages) >= 3:
        seen: dict[str, int] = {}
        for p in pages:
            lines = [ln for ln in p.text.splitlines() if ln.strip()]
            for ln in set(lines[:2] + lines[-2:]):
                seen[_norm_line(ln)] = seen.get(_norm_line(ln), 0) + 1
        running = {k for k, n in seen.items() if n >= max(3, int(0.4 * len(pages))) and len(k) <= 120}
        for p in pages:
            p.text = "\n".join(ln for ln in p.text.splitlines()
                                if _norm_line(ln) not in running and not _PAGE_NO.match(ln))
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
