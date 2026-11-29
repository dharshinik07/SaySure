"""OCR engine choice: Tesseract found automatically, OpenAI vision fallback, and a clear message when neither
is available. These run on every machine (no Tesseract needed)."""
import io
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pytest
from starlette.testclient import TestClient

from app.ingest import ocr
from app.ingest.pipeline import ingest
from app.llm import set_provider
from app.main import app
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def fresh_cache():
    ocr.find_tesseract.cache_clear(); ocr.tesseract_languages.cache_clear()
    yield
    set_provider(None)
    ocr.find_tesseract.cache_clear(); ocr.tesseract_languages.cache_clear()


@pytest.fixture
def no_tesseract(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    monkeypatch.setattr(ocr, "tesseract_languages", lambda: ())


def photo_bytes():
    img = pdfium.PdfDocument(str(FIX / "rental_agreement.pdf"))[0].render(scale=150 / 72).to_pil().convert("RGB")
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def page_one_text():
    with pdfplumber.open(FIX / "rental_agreement.pdf") as pdf:
        return pdf.pages[0].extract_text()


def test_no_ocr_gives_install_steps_not_a_crash(no_tesseract, monkeypatch):
    monkeypatch.setattr("app.llm.get_provider", lambda: None)
    with pytest.raises(ValueError) as e:
        ingest("photo.jpg", photo_bytes())
    msg = str(e.value)
    assert "no OCR is available" in msg and "install Tesseract" in msg and "Digital PDFs" in msg


def test_digital_pdf_needs_no_ocr(no_tesseract, monkeypatch):
    monkeypatch.setattr("app.llm.get_provider", lambda: None)
    d = ingest("r.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    assert not d.used_ocr and d.clause("3.1") is not None


def test_openai_vision_reads_photo_when_tesseract_is_missing(no_tesseract):
    p = ScriptedProvider({})
    p.page_text = page_one_text()
    set_provider(p)
    d = ingest("photo.jpg", photo_bytes())
    assert [c["schema_name"] for c in p.calls] == ["read_image"] and p.calls[0]["mime"] == "image/jpeg"
    assert d.used_ocr and "12,500" in d.clause("3.1").text
    assert ocr.CLOUD_WARNING in d.warnings  # the user is told the image went to OpenAI unmasked


def test_vision_failure_explains_what_to_do(no_tesseract):
    set_provider(ScriptedProvider({}, fail=True))
    with pytest.raises(ValueError, match="quota.*install Tesseract"):
        ingest("photo.jpg", photo_bytes())


def test_ocr_engine_setting(no_tesseract, monkeypatch):
    set_provider(ScriptedProvider({}))
    assert ocr.engine() == "openai"
    monkeypatch.setenv("OCR_ENGINE", "tesseract")   # never send images to the cloud
    assert ocr.engine() is None
    monkeypatch.setenv("OCR_ENGINE", "off")
    assert ocr.engine() is None


def test_windows_install_folders_are_searched(monkeypatch):
    monkeypatch.setattr(ocr.sys, "platform", "win32")
    monkeypatch.setattr(ocr.shutil, "which", lambda _: None)
    monkeypatch.setattr(ocr.settings, "tesseract_cmd", "")
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\madhan\AppData\Local")
    paths = [p.replace("/", "\\") for p in ocr._candidates()]
    assert r"C:\Program Files\Tesseract-OCR\tesseract.exe" in paths
    assert r"C:\Users\madhan\AppData\Local\Programs\Tesseract-OCR\tesseract.exe" in paths


def test_bad_tesseract_cmd_falls_back_to_path(monkeypatch):
    monkeypatch.setattr(ocr.settings, "tesseract_cmd", r"C:\nowhere\tesseract.exe")
    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract" if name == "tesseract" else None)
    assert ocr._candidates()[:2] == [r"C:\nowhere\tesseract.exe", "/usr/bin/tesseract"]


@pytest.mark.parametrize("script,have,expected", [
    ("Latin", ("eng", "hin", "tam"), "eng"),
    ("Devanagari", ("eng", "hin"), "hin+eng"),
    ("Tamil", ("eng", "tam"), "tam+eng"),
    ("Tamil", ("eng",), "eng"),          # Tamil data not installed: still read the English parts
])
def test_tamil_and_hindi_scans_use_matching_language_data(monkeypatch, script, have, expected):
    monkeypatch.delenv("OCR_LANGUAGES", raising=False)
    monkeypatch.setattr(ocr, "tesseract_languages", lambda: have)
    assert ocr._languages_for(script) == expected


def test_health_reports_ocr(no_tesseract, monkeypatch):
    monkeypatch.setattr("app.llm.get_provider", lambda: None)
    o = TestClient(app).get("/api/health").json()["ocr"]
    assert o["engine"] is None and "install Tesseract" in o["hint"]


def test_explicit_ocr_languages_win_but_old_default_does_not(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_languages", lambda: ("eng", "hin"))
    monkeypatch.setenv("OCR_LANGUAGES", "eng+tam")
    assert ocr._languages_for("Devanagari") == "eng+tam"
    monkeypatch.setenv("OCR_LANGUAGES", "eng")   # copied from the old .env.example
    assert ocr._languages_for("Devanagari") == "hin+eng"
