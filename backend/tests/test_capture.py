"""G9 capture: phone photos (auto-crop + deskew), pasted text, links (with SSRF protection)."""
import io
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image
from starlette.testclient import TestClient

from app.ingest.photo import auto_crop, find_skew
from app.ingest.pipeline import ingest
from app.ingest.sources import SourceError, _check_host, _SafeRedirects, html_to_pages, text_pages
from app.main import app
from tests.ocr_marks import requires_tesseract

FIX = Path(__file__).parent / "fixtures"


def tilted_photo(angle=4):
    page = pdfium.PdfDocument(str(FIX / "rental_agreement.pdf"))[0].render(scale=170 / 72).to_pil().convert("RGB")
    tilted = page.rotate(angle, expand=True, fillcolor=(60, 55, 50))
    canvas = Image.new("RGB", (tilted.width + 240, tilted.height + 300), (60, 55, 50))
    canvas.paste(tilted, (120, 150))
    return canvas


def test_photo_is_cropped_and_straightened():
    photo = tilted_photo(4)
    cropped = auto_crop(photo)
    assert cropped.size[0] < photo.size[0] and cropped.size[1] < photo.size[1]
    assert find_skew(cropped) == pytest.approx(-4, abs=0.5)


@requires_tesseract
def test_tilted_photo_reads_clauses():
    buf = io.BytesIO()
    tilted_photo(4).save(buf, "JPEG", quality=85)
    d = ingest("photo.jpg", buf.getvalue())
    assert d.used_ocr and "12,500" in d.clause("3.1").text and "11 months" in d.clause("2.2").text


def test_pasted_text():
    pages = text_pages("1. Fees\n1.1 You pay Rs. 499 every month.\n2. Cancel\n2.1 Cancel any time.")
    assert pages[0].source == "text"
    with pytest.raises(SourceError):
        text_pages("short")


def test_html_page_to_text():
    html = b"""<html><body><nav>Menu Login</nav><main><h1>Terms of Service</h1>
    <h2>1. Billing</h2><p>1.1 Your subscription renews automatically each year.</p>
    <script>track()</script><h2>2. Privacy</h2><p>2.1 We may share your personal data with partners.</p></main>
    <footer>Copyright</footer></body></html>"""
    text = html_to_pages(html)[0].text
    assert "Menu" not in text and "track()" not in text and "Copyright" not in text
    assert "1.1 Your subscription renews automatically each year." in text


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8000/", "http://10.0.0.5/x",
                                 "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "ftp://example.com"])
def test_unsafe_links_are_refused(url):
    with pytest.raises(SourceError):
        _check_host(url)


def test_redirect_to_private_address_is_refused():
    with pytest.raises(SourceError):
        _SafeRedirects().redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1/admin")


def test_upload_endpoint_accepts_text():
    c = TestClient(app)
    r = c.post("/api/documents", data={"text": "TERMS\n1. Plan\n1.1 Your plan renews automatically every month.\n"
                                               "2. Data\n2.1 We may share your personal data with partners."})
    d = r.json()
    assert r.status_code == 200 and d["filename"] == "Pasted text"
    assert {f["clause"] for f in d["analysis"]["flags"]} == {"1.1", "2.1"}
    assert c.post("/api/documents", data={"url": "http://127.0.0.1:9/"}).status_code == 400
