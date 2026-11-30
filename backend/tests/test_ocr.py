"""OCR engine choice: Tesseract found automatically, OpenAI vision fallback, and a clear message when neither
is available. These run on every machine (no Tesseract needed)."""
import io
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pytest

from tests.ocr_marks import requires_tesseract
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


def test_readable_text_skips_orientation_detection_and_garbage_does_not():
    from app.ingest.ocr import looks_readable
    assert looks_readable("The Tenant shall pay a monthly rent of Rs. 12,500 on or before the 5th of every month.")
    # what an English pass makes of a sideways photo or a Tamil page
    assert not looks_readable("Sa ~ |; ‘ee) Ai rf ‘| Bi’ = ae ss ng ‘a. Ps i, —_ a8 i")
    assert not looks_readable("")


@requires_tesseract
def test_upright_scan_is_read_in_one_pass(monkeypatch):
    """OCR speed on Render's free CPU: an upright English scan must not pay for orientation detection."""
    from pathlib import Path
    import pdfplumber
    from app.ingest import ocr
    calls = []
    monkeypatch.setattr(ocr, "_osd", lambda img: calls.append(1) or (0, ""))
    with pdfplumber.open(Path(__file__).parent / "fixtures" / "rental_agreement_scanned.pdf") as pdf:
        img = pdf.pages[0].to_image(resolution=300).original
    text = ocr._tesseract(img)
    assert "RENTAL AGREEMENT" in text and not calls


class _Vision:
    """A stand-in vision AI: it says what it read, so the test can tell who read the photo."""
    name = label = "Gemini"

    def read_image(self, image, mime="image/jpeg"):
        return ("1. Rent. The Tenant shall pay rent of Rs. 9,000 every month, read by the AI.\n"
                "2. Notice. Either party may end this agreement with one month notice.")

    def available(self, cap=None):
        return True

    def has(self, cap):
        return cap in (None, "vision")

    def chat_engine(self):
        return "Gemini"

    def asr_engine(self):
        return None

    def retry_in(self, cap=None):
        return 0


def _photo_bytes():
    from PIL import Image
    img = Image.new("RGB", (900, 1200), "white")
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def test_photos_are_read_privately_unless_the_user_ticks_ai_for_this_upload(monkeypatch):
    from starlette.testclient import TestClient
    from app.ingest import ocr
    from app.llm import set_provider
    from app.main import app
    monkeypatch.setattr(ocr, "engine", lambda: "tesseract")
    monkeypatch.setattr(ocr, "_tesseract", lambda img: (
        "1. Rent. The Tenant shall pay rent of Rs. 9,000 every month, read on this server.\n"
        "2. Notice. Either party may end this agreement with one month notice."))
    set_provider(_Vision())
    try:
        c = TestClient(app)
        assert c.get("/api/health").json()["ocr"]["ai_option"] is True
        private = c.post("/api/documents", files={"file": ("p.jpg", _photo_bytes(), "image/jpeg")}).json()
        assert "read on this server" in " ".join(x["text"] for x in private["clauses"])
        assert not any("AI vision" in w for w in private["warnings"])
        fast = c.post("/api/documents", files={"file": ("p.jpg", _photo_bytes(), "image/jpeg")}, data={"ocr": "ai"}).json()
        assert "read by the AI" in " ".join(x["text"] for x in fast["clauses"])
        assert any(w.startswith("You chose to have this scan or photo read by an AI") for w in fast["warnings"])
        # the choice does not leak into the next upload
        again = c.post("/api/documents", files={"file": ("p.jpg", _photo_bytes(), "image/jpeg")}).json()
        assert "read on this server" in " ".join(x["text"] for x in again["clauses"])
    finally:
        set_provider(None)


def test_no_ai_option_without_a_vision_service(monkeypatch):
    from app.ingest import ocr
    from app.llm import set_provider
    monkeypatch.setattr(ocr, "engine", lambda: "tesseract")
    set_provider(None)
    assert ocr.status()["ai_option"] is False
