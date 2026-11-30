"""Production behaviour: security headers, rate limits, clean errors, and AI key setup only from this computer."""
import os

from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app import setup_ai
from app.main import app
from app.security import ProductionMiddleware


def test_security_headers():
    c = TestClient(app)
    page = c.get("/")
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "unsafe-inline" not in csp
    assert page.headers["x-frame-options"] == "DENY" and page.headers["x-content-type-options"] == "nosniff"
    assert "microphone=(self)" in page.headers["permissions-policy"]
    api = c.get("/api/health")
    assert api.headers["cache-control"] == "no-store" and len(api.headers["x-request-id"]) == 12


def test_app_files_are_revalidated_so_a_redeploy_is_seen():
    c = TestClient(app)
    assert c.get("/").headers["cache-control"] == "no-cache"
    css = c.get("/static/styles.css")
    assert css.status_code == 200 and css.headers["cache-control"] == "no-cache"


def _mini(per=1000, heavy=1000):
    if True:
        async def ok(request):
            return JSONResponse({"ok": True})

        async def boom(request):
            raise RuntimeError("secret detail")
        a = Starlette(routes=[Route("/api/documents", ok, methods=["POST"]), Route("/api/other", ok, methods=["POST"]),
                              Route("/api/boom", boom)])
        a.add_middleware(ProductionMiddleware, per_minute=per, heavy_per_minute=heavy)
        return TestClient(a, raise_server_exceptions=False)


def test_rate_limits_heavy_endpoints_first():
    c = _mini(per=100, heavy=3)
    codes = [c.post("/api/documents").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    r = c.post("/api/documents")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and "wait" in r.json()["error"]
    assert c.post("/api/other").status_code == 200          # lighter endpoints have their own budget
    other_ip = c.post("/api/documents", headers={"x-forwarded-for": "10.0.0.9"})
    assert other_ip.status_code == 200                       # per client


def test_unexpected_errors_hide_details():
    r = _mini().get("/api/boom")
    assert r.status_code == 500 and "secret detail" not in r.text and "reference" in r.json()["error"]


def test_key_setup_only_from_this_computer(monkeypatch):
    monkeypatch.delenv("ALLOW_KEY_SETUP", raising=False)
    assert setup_ai.can_edit("127.0.0.1", {}) is True
    assert setup_ai.can_edit("127.0.0.1", {"x-forwarded-for": "1.2.3.4"}) is False   # behind a proxy = deployed
    assert setup_ai.can_edit("203.0.113.5", {}) is False
    monkeypatch.setenv("ALLOW_KEY_SETUP", "0")
    assert setup_ai.can_edit("127.0.0.1", {}) is False
    r = TestClient(app).post("/api/settings/ai", json={"service": "gemini", "key": "x"})   # TestClient host is "testclient"
    assert r.status_code == 403


def test_key_is_tested_saved_and_never_returned(monkeypatch, tmp_path):
    from app.llm.base import ProviderError
    calls = []

    class Fake:
        name, label = "gemini", "Gemini"

        def complete_json(self, *a, **k):
            calls.append(os.environ.get("GEMINI_API_KEY"))
            if os.environ.get("GEMINI_API_KEY") == "bad-key":
                e = ProviderError("rejected"); e.kind = "auth"; raise e
            return {"ok": True}
    monkeypatch.setattr(setup_ai, "make_provider", lambda name: Fake())
    monkeypatch.setattr(setup_ai, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("OTHER=1\nGEMINI_API_KEY=old\n")
    bad = setup_ai.connect("gemini", "bad-key")
    assert not bad["ok"] and "rejected" in bad["message"] and "GEMINI_API_KEY" not in os.environ
    good = setup_ai.connect("gemini", "AIza-good-key")
    assert good["ok"] and os.environ["GEMINI_API_KEY"] == "AIza-good-key"
    assert (tmp_path / ".env").read_text() == "OTHER=1\nGEMINI_API_KEY=AIza-good-key\n"
    assert "AIza-good-key" not in str(setup_ai.status())
    assert setup_ai.connect("gemini", "has space")["ok"] is False
    setup_ai.disconnect("gemini")
    assert "GEMINI_API_KEY" not in (tmp_path / ".env").read_text() and "GEMINI_API_KEY" not in os.environ


def test_health_says_which_build_is_running(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "6b0535b0123456789")
    assert TestClient(app).get("/api/health").json()["version"] == "6b0535b"
