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


# ---------------------------------------------------------------- "Use a link", checked against real sites (Dec 2026)

def test_links_typed_without_https_and_google_share_links():
    from app.ingest.sources import normalize_url
    assert normalize_url("en.wikipedia.org/wiki/Lease") == "https://en.wikipedia.org/wiki/Lease"
    assert normalize_url("  <https://example.com/terms>  ") == "https://example.com/terms"
    assert normalize_url("http://example.com") == "http://example.com"
    assert normalize_url("https://docs.google.com/document/d/AbC_12-x/edit?usp=sharing") == \
        "https://docs.google.com/document/d/AbC_12-x/export?format=txt"
    assert normalize_url("https://drive.google.com/file/d/XyZ_9/view?usp=sharing") == \
        "https://drive.google.com/uc?export=download&id=XyZ_9"
    assert normalize_url("not a link") == "not a link"   # still refused, with a clear message


def test_web_page_reading_skips_clutter_comments_and_duplicates():
    html = b"""<html><body>
      <a class="skip-link" href="#c">Skip to main text</a>
      <div id="cookie-banner">We use cookies. Accept all?</div>
      <!-- Post-processing cache key enwiki:pcache -->
      <main><h1>Terms of Use</h1>
        <ul><li><p>1. You must be 18 or older to use the service.</p></li></ul>
        <table><tr><td>2. Fees are charged every month and are not refundable once paid.</td></tr></table>
        <div>3. We may change these terms with 30 days notice by email to you.</div>
        <aside>Related: our privacy promise</aside>
      </main></body></html>"""
    text = html_to_pages(html)[0].text
    for gone in ("Skip to main text", "cookies", "Post-processing", "Related:"):
        assert gone not in text, gone
    assert text.count("You must be 18 or older") == 1                # <li><p> read once, not twice
    assert "Fees are charged every month" in text                     # text in a table cell
    assert "We may change these terms with 30 days notice" in text    # text straight in a <div>


def test_a_javascript_only_page_says_to_copy_and_paste():
    html = b"<html><head>" + b"<script src='a.js'></script>" * 4 + b"</head><body><div id='root'></div></body></html>"
    with pytest.raises(SourceError, match="JavaScript"):
        html_to_pages(html)


def _serve(monkeypatch, body: bytes, ctype: str, path: str = "/doc", encoding: str = "", status: int = 200):
    """A local web server standing in for a website (the private-address guard is switched off for it)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from app.ingest import sources

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            if encoding:
                self.send_header("Content-Encoding", encoding)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(sources, "_check_host", lambda url: None)
    return srv, f"http://127.0.0.1:{srv.server_address[1]}{path}"


def test_compressed_pages_are_read(monkeypatch):
    """Google's terms stalled for 20+ s uncompressed; asking for gzip brought them in 0.6 s."""
    import gzip
    from app.ingest.sources import fetch_url
    page = b"<html><body><main><p>" + b"1.1 You agree to these terms of service and the fees. " * 40 + b"</p></main></body></html>"
    srv, url = _serve(monkeypatch, gzip.compress(page), "text/html; charset=utf-8", encoding="gzip")
    try:
        name, data, kind = fetch_url(url)
    finally:
        srv.shutdown()
    assert kind == "html" and data == page


def test_a_compressed_bomb_is_refused(monkeypatch):
    import gzip
    from app.ingest import sources
    monkeypatch.setattr(sources, "MAX_BYTES", 10_000)
    srv, url = _serve(monkeypatch, gzip.compress(b"A" * 200_000), "text/plain", encoding="gzip")
    try:
        with pytest.raises(SourceError, match="too large"):
            sources.fetch_url(url)
    finally:
        srv.shutdown()


@pytest.mark.parametrize("body,ctype,path,kind_or_error", [
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png", "/scan.png", "image"),     # a photo of a document: OCR
    (b"%PDF-1.4 ...", "application/octet-stream", "/file", "pdf"),                  # GitHub raw serves PDFs like this
    (b"PK\x03\x04\x00\x00" + b"\x00" * 64, "application/octet-stream", "/offer.docx", "a Word file"),
    (b"Terms\n1. You pay every month.", "text/plain; charset=utf-8", "/terms.txt", "text"),
])
def test_what_a_link_points_to(monkeypatch, body, ctype, path, kind_or_error):
    from app.ingest.sources import fetch_url
    srv, url = _serve(monkeypatch, body, ctype, path)
    try:
        if kind_or_error.startswith("a "):
            with pytest.raises(SourceError, match=kind_or_error):
                fetch_url(url)
        else:
            assert fetch_url(url)[2] == kind_or_error
    finally:
        srv.shutdown()


@pytest.mark.parametrize("status,words", [(403, "doesn't let apps read"), (404, "wasn't found"), (503, "having problems")])
def test_website_errors_say_what_to_do(monkeypatch, status, words):
    from app.ingest.sources import fetch_url
    srv, url = _serve(monkeypatch, b"no", "text/html", status=status)
    try:
        with pytest.raises(SourceError, match=words):
            fetch_url(url)
    finally:
        srv.shutdown()


def test_nested_navigation_inside_navigation_is_removed_without_crashing():
    html = (b"<html><body><div role='navigation'><ul role='menu'><li>Home</li></ul></div>"
            b"<main><p>1. These terms apply to everyone who uses the service, every day.</p>" + b"<p>More text here.</p>" * 5 +
            b"</main></body></html>")
    text = html_to_pages(html)[0].text
    assert "Home" not in text and "These terms apply" in text
