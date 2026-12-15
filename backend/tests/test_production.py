"""Production safeguards: body limits, shared AI cap, compression, session ceiling, OCR languages."""
import gzip

from starlette.testclient import TestClient

from app.main import app
from app.security import Limiter, ProductionMiddleware


def client():
    return TestClient(app)


def test_pages_and_scripts_are_compressed():
    c = client()
    for path in ("/", "/static/i18n.js", "/static/app.js", "/static/styles.css"):
        r = c.get(path, headers={"Accept-Encoding": "gzip"})
        assert r.status_code == 200
        assert r.headers.get("content-encoding") == "gzip", path
        assert "accept-encoding" in r.headers.get("vary", "").lower()


def test_speech_audio_is_never_gzipped(monkeypatch):
    from app import main

    class Voice:
        name, label = "stub", "Stub"

        def speak(self, text, slow=False, language="en"):
            return b"RIFF" + b"\0" * 4000, "audio/wav"
    monkeypatch.setattr(main, "get_provider", lambda: Voice())
    monkeypatch.setattr(main, "capabilities", lambda: {"tts": True})
    main._TTS_CACHE.clear()
    r = client().post("/api/tts", json={"text": "Hello there.", "language": "en"}, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers


def test_security_headers_on_every_response():
    r = client().get("/api/health")
    for h in ("x-request-id", "x-content-type-options", "x-frame-options", "referrer-policy",
              "cross-origin-resource-policy", "permissions-policy"):
        assert h in r.headers, h
    assert r.headers["cache-control"] == "no-store"
    assert "content-security-policy" in client().get("/").headers


def test_declared_oversized_json_is_refused_before_reading():
    r = client().post("/api/tts", content=b"{" + b" " * (3 * 1024 * 1024) + b"}",
                      headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and "too large" in r.json()["error"]


def test_oversized_body_without_length_is_refused_while_streaming():
    def chunks():
        for _ in range(40):
            yield b" " * (100 * 1024)
    r = client().post("/api/readback", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_upload_limit_follows_max_upload_mb(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    r = client().post("/api/documents", files={"file": ("a.pdf", b"%PDF" + b"0" * (3 * 1024 * 1024), "application/pdf")})
    assert r.status_code == 413


async def _ok(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"{}"})


def test_spoofed_addresses_still_hit_the_shared_ai_ceiling(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_GLOBAL_HEAVY_PER_MIN", "5")
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.responses import JSONResponse

    async def ask(request):
        return JSONResponse({})
    inner = Starlette(routes=[Route("/api/sessions/x/ask", ask, methods=["POST"])])
    c = TestClient(ProductionMiddleware(inner))
    codes = [c.post("/api/sessions/x/ask", json={}, headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code
             for i in range(8)]
    assert codes[:5] == [200] * 5 and set(codes[5:]) == {429}


def test_session_store_keeps_a_memory_ceiling():
    from app.analysis.assess import assess
    from app.ingest.pipeline import ingest_pages
    from app.ingest.sources import text_pages
    from app.sessions import SessionStore
    doc = ingest_pages("t", text_pages("1. Rent is Rs. 10,000 a month.\n2. Notice is one month."))
    st = SessionStore(60, max_sessions=3)
    made = [st.create(doc, assess(doc, None)) for _ in range(5)]
    assert len(st) == 3
    assert st.get(made[0].id) is None and st.get(made[-1].id) is not None


def test_session_ceiling_drops_the_least_recently_used():
    import time
    from app.analysis.assess import assess
    from app.ingest.pipeline import ingest_pages
    from app.ingest.sources import text_pages
    from app.sessions import SessionStore
    doc = ingest_pages("t", text_pages("1. Rent is Rs. 10,000 a month.\n2. Notice is one month."))
    st = SessionStore(60, max_sessions=2)
    a = st.create(doc, assess(doc, None)); time.sleep(0.01)
    b = st.create(doc, assess(doc, None)); time.sleep(0.01)
    st.get(a.id)                                   # a used again: b is now the oldest
    st.create(doc, assess(doc, None))
    assert st.get(a.id) is not None and st.get(b.id) is None


def test_scans_in_every_saysure_language_get_their_reader(monkeypatch):
    from app.ingest import ocr
    monkeypatch.delenv("OCR_LANGUAGES", raising=False)
    monkeypatch.setattr(ocr, "tesseract_languages", lambda: ("eng", "hin", "kan", "mal", "tam", "tel"))
    want = {"Tamil": "tam", "Devanagari": "hin", "Kannada": "kan", "Telugu": "tel", "Malayalam": "mal"}
    for script, lang in want.items():
        assert ocr._languages_for(script) == f"{lang}+eng", script
    assert ocr._languages_for("Latin") == "eng"


def test_json_log_lines(monkeypatch):
    import json
    import logging
    from app.security import _JsonFormatter
    rec = logging.LogRecord("saysure", logging.INFO, __file__, 1, "POST /api/x %s", (200,), None)
    out = json.loads(_JsonFormatter().format(rec))
    assert out["level"] == "INFO" and out["message"] == "POST /api/x 200"


def test_limiter_refills():
    l = Limiter(60)
    assert all(l.allow("k")[0] for _ in range(60))
    assert l.allow("k")[0] is False
