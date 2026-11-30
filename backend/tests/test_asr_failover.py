"""Voice questions keep working when a speech-to-text service fails or rests, and a session's AI
answers come back once a service recovers. Tested against a local fake HTTP server (no network):
  - Whisper quota -> Gemini listens to the recording (native generateContent with inline audio)
  - every speech-to-text service resting -> capabilities.asr is false and /api/transcribe answers
    503 with fallback=browser at once, without calling the resting service again
  - /api/ask falls back to basic mode on a failure and returns to AI when a service is free again
"""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.llm import Failover, set_provider
from app.llm.base import ProviderError
from app.llm.openai_provider import OpenAICompatible, audio_mime, clean_transcript, parse_timed
from app.main import app
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"
WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 3000    # starts like a browser's webm recording


class Fake(BaseHTTPRequestHandler):
    script: dict = {}   # first path segment -> list of (status, body); the last one repeats
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            req = json.loads(body)
        except Exception:
            req = {"multipart_bytes": len(body)}
        prefix = self.path.split("/")[1]
        Fake.seen.append({"prefix": prefix, "path": self.path, "req": req, "headers": dict(self.headers)})
        steps = Fake.script[prefix]
        status, out = steps.pop(0) if len(steps) > 1 else steps[0]
        data = json.dumps(out).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def client():
    set_provider(None)
    yield TestClient(app)
    set_provider(None)


def whisper(server, name="openai"):
    return OpenAICompatible(name, f"{server}/{name}", "k", ["m"], ["s"], asr_model="whisper-1", label="OpenAI")


def gemini(server):
    return OpenAICompatible("gemini", f"{server}/gemchat", "gkey", ["gemini-2.5-flash"], ["lite"], vision=True,
                            label="Gemini", audio_chat=True, native_base=f"{server}/gem")


def said(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


QUOTA = (429, {"error": {"message": "You exceeded your current quota"}})


# ---------------------------------------------------------------- (a) speech-to-text failover

def test_whisper_quota_fails_over_to_gemini_listening(server):
    Fake.seen = []
    Fake.script = {"openai": [QUOTA], "gem": [(200, said("When is rent due?"))]}
    f = Failover([whisper(server), gemini(server)])
    assert f.transcribe(WEBM, "speech.webm", "lock-in, deposit", "en") == "When is rent due?"
    call = Fake.seen[-1]
    assert call["path"] == "/gem/models/lite:generateContent"   # the fast small model listens first
    headers = {k.lower(): v for k, v in call["headers"].items()}
    assert headers.get("x-goog-api-key") == "gkey" and "authorization" not in headers
    parts = call["req"]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "audio/webm"
    assert base64.b64decode(parts[1]["inline_data"]["data"]) == WEBM
    assert "lock-in, deposit" in parts[0]["text"] and "Do not answer" in parts[0]["text"]
    assert f.rest_until.get("openai", 0) > 0          # the exhausted Whisper rests
    assert f.asr_engine() == "Gemini audio" and f.available("asr")


def test_whisper_is_preferred_over_gemini_when_both_are_free(server):
    Fake.seen = []
    Fake.script = {"groq": [(200, {"text": "kiraya kitna hai"})], "gem": [(200, said("wrong"))]}
    f = Failover([gemini(server), whisper(server, "groq")])   # Gemini listed first on purpose
    assert f.transcribe(WEBM, "speech.webm", None, "hi") == "kiraya kitna hai"
    assert [c["prefix"] for c in Fake.seen] == ["groq"]


def test_gemini_timed_transcript_for_recorded_calls(server):
    Fake.script = {"gem": [(200, said("[0:01] Rent is 12,500 a month.\n[0:04] Deposit is Rs. 25,000."))]}
    segs = gemini(server).transcribe_timed(WEBM, "call.webm", "en")
    assert segs == [(1.0, "Rent is 12,500 a month."), (4.0, "Deposit is Rs. 25,000.")]


def test_audio_format_and_transcript_cleanup():
    assert audio_mime(b"OggS" + b"\x00" * 20) == "audio/ogg"
    assert audio_mime(b"\x00\x00\x00\x18ftypmp42") == "audio/mp4"
    assert audio_mime(b"????", "x.wav") == "audio/wav"
    assert clean_transcript('Transcript: "Can I keep a pet?"') == "Can I keep a pet?"
    assert clean_transcript("[no speech]") == "" and clean_transcript("(silence)") == ""
    assert parse_timed("hello there") == [(0.0, "hello there")]


def test_resting_asr_is_reported_and_not_called_again(server, client):
    Fake.seen = []
    Fake.script = {"openai": [QUOTA]}
    f = Failover([whisper(server)])
    set_provider(f)
    with pytest.raises(ProviderError):
        f.transcribe(WEBM, "speech.webm", None, "en")          # quota: OpenAI rests
    calls = len(Fake.seen)
    caps = client.get("/api/health").json()["capabilities"]
    assert caps["asr"] is False and caps["asr_retry_s"] > 0 and caps["asr_engine"] is None
    r = client.post("/api/transcribe", files={"audio": ("s.webm", WEBM, "audio/webm")})
    assert r.status_code == 503 and r.json()["fallback"] == "browser" and "resting" in r.json()["error"]
    assert len(Fake.seen) == calls                              # no new call to the resting service
    f.rest_until.clear()                                        # the rest period ends
    assert client.get("/api/health").json()["capabilities"]["asr"] is True


def test_transcribe_endpoint_uses_gemini_when_openai_is_out(server, client):
    Fake.script = {"openai": [QUOTA], "gem": [(200, said("If I leave after 4 months, what do I pay?"))]}
    set_provider(Failover([whisper(server), gemini(server)]))
    r = client.post("/api/transcribe", data={"language": "en"}, files={"audio": ("s.webm", WEBM, "audio/webm")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == "If I leave after 4 months, what do I pay?" and body["engine"] == "Gemini audio"
    assert body["readback"]["needed"]                           # numbers still read back first
    caps = client.get("/api/health").json()["capabilities"]
    assert caps["asr"] and caps["asr_engine"] == "Gemini audio"  # OpenAI rests; Gemini still listens


def test_transcribe_failure_is_a_clean_browser_fallback(server, client, caplog):
    Fake.script = {"gem": [(500, {"error": {"message": "boom"}})]}
    set_provider(Failover([gemini(server)]))
    with caplog.at_level("WARNING", logger="saysure"):
        r = client.post("/api/transcribe", files={"audio": ("s.webm", WEBM, "audio/webm")})
    assert r.status_code == 503 and r.json()["fallback"] == "browser"
    assert r.json()["capabilities"]["asr"] is False             # Gemini rests after a server error
    assert any("transcribe failed" in m and "Gemini is having problems" in m for m in caplog.messages)


def test_only_gemini_configured_still_has_voice(monkeypatch):
    from app.llm import build_providers
    for k in ("OPENAI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_MODEL", "PROVIDER_ORDER", "GEMINI_AUDIO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    f = Failover(build_providers())
    assert f.has("asr") and f.available("asr") and f.asr_engine() == "Gemini audio"
    assert f.providers[0]._native == "https://generativelanguage.googleapis.com/v1beta"
    monkeypatch.setenv("GEMINI_AUDIO", "0")                     # can be switched off
    assert not Failover(build_providers()).has("asr")


# ---------------------------------------------------------------- (c) answers recover after a failure

class Svc(ScriptedProvider):
    """A scripted service that Failover can rest and recover."""
    label = "Scripted"
    asr_model = tts_model = None
    vision = False
    _models = ["scripted"]


def _scripted():
    from tests.e2e.stub_server import BRIEFING, answer, verify
    from tests.test_analysis import _rental_extraction
    return Svc({"agreement_extraction": _rental_extraction(), "briefing": BRIEFING,
                "cited_answer": answer, "claim_verification": verify})


def _session(client):
    with open(FIX / "rental_agreement.pdf", "rb") as fh:
        sid = client.post("/api/documents", files={"file": ("rental_agreement.pdf", fh, "application/pdf")}).json()["session_id"]
    a = client.post(f"/api/sessions/{sid}/analyze").json()
    assert a["mode"] == "ai" and a["capabilities"]["chat"] is True
    return sid


def test_ask_returns_to_ai_when_the_service_recovers(client):
    svc = _scripted()
    f = Failover([svc])
    set_provider(f)
    sid = _session(client)
    q = {"text": "What happens if I leave early?"}

    svc.fail = True                                             # e.g. a rate limit
    a = client.post(f"/api/sessions/{sid}/ask", json=q).json()
    assert a["mode"] == "basic" and a["notices"][0].startswith("AI explanations are unavailable right now")
    assert "6.3" in {s["clause"] for s in a["sentences"]}       # still answered, from the document

    n = len(svc.calls)
    a = client.post(f"/api/sessions/{sid}/ask", json=q).json()  # still resting: not called again
    assert a["mode"] == "basic" and len(svc.calls) == n

    svc.fail = False
    f.rest_until.clear()                                        # rest over
    a = client.post(f"/api/sessions/{sid}/ask", json=q).json()
    assert a["mode"] == "ai" and not any("unavailable" in x for x in a["notices"])
    assert {s["clause"] for s in a["sentences"]} >= {"6.3", "6.2"}


def test_a_healthy_second_service_answers_without_any_notice(client):
    broken, ok = _scripted(), _scripted()
    broken.name, broken.fail = "broken", True
    set_provider(Failover([broken, ok]))
    with open(FIX / "rental_agreement.pdf", "rb") as fh:
        sid = client.post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")}).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/analyze").json()["mode"] == "ai"
    a = client.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()
    assert a["mode"] == "ai" and not any("unavailable" in x for x in a["notices"])


def test_single_service_is_retried_after_a_pause(client, monkeypatch):
    svc = ScriptedProvider(_scripted().responses)
    set_provider(svc)
    sid = _session(client)
    svc.fail = True
    assert client.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()["mode"] == "basic"
    svc.fail = False
    assert client.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()["mode"] == "basic"
    monkeypatch.setattr("app.main.AI_RETRY_S", 0)              # the pause has passed
    assert client.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()["mode"] == "ai"
