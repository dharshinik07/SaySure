"""Tests that need a real Tesseract install. Without it they are skipped (not failed): scanned PDFs and
photos then use the OpenAI vision fallback, which tests/test_ocr.py covers on every machine."""
import pytest

from app.ingest.ocr import find_tesseract, install_hint

requires_tesseract = pytest.mark.skipif(
    find_tesseract() is None,
    reason="Tesseract OCR is not installed on this machine. " + install_hint(),
)
