"""Step 5 tests: number read-back, navigation commands, Whisper + speech endpoints."""
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.ingest.pipeline import ingest
from app.llm import set_provider
from app.main import app
from app.voice.commands import parse_command
from app.voice.numbers import indian_format, readback
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def rental():
    return ingest("rental_agreement.pdf", (FIX / "rental_agreement.pdf").read_bytes())


@pytest.fixture
def loan():
    return ingest("business_loan.pdf", (FIX / "business_loan.pdf").read_bytes())


# --- Read-back -------------------------------------------------------------------

def test_indian_number_format():
    assert indian_format(25000) == "25,000"
    assert indian_format(150000) == "1,50,000"
    assert indian_format(5000000) == "50,00,000"
    assert indian_format(999) == "999"


@pytest.mark.parametrize("heard,expected", [
    ("If I pay ₹25,000 is that enough?", "I heard 25,000 rupees. Is that right?"),
    ("what if rent is 25000 rupees", "I heard 25,000 rupees. Is that right?"),
    ("the bond is 1.5 lakh", "I heard 1,50,000 rupees. Is that right?"),
    ("If I leave after four months what do I pay", "I heard four months. Is that right?"),
    ("Is the rent due on 5th June and what about 18%?", "I heard 5th June and 18 percent. Is that right?"),
])
def test_readback(heard, expected):
    assert readback(heard)["prompt"] == expected


def test_no_readback_for_clause_numbers_or_plain_questions():
    assert not readback("read clause 6.3 slowly")["needed"]
    assert not readback("can I keep a pet?")["needed"]


# --- Navigation -------------------------------------------------------------------

def test_skip_to_payment_terms(rental):
    r = parse_command("Skip to payment terms", rental, None, [])
    assert r["kind"] == "navigate" and r["clause_id"] == "3" and r["read"]
    assert "Rs. 12,500" in r["spoken"]  # heading-only clause reads its sub-clauses


def test_read_clause_slowly(rental):
    r = parse_command("Read clause 6.3 slowly", rental, None, [])
    assert r["clause_id"] == "6.3" and r["slow"]
    assert r["spoken"].startswith("Clause 6.3.")


def test_what_about_termination(rental, loan):
    assert parse_command("What about termination?", rental, None, [])["clause_id"] == "6"
    assert parse_command("go to the guarantee section", loan, None, [])["clause_id"] == "5"


def test_go_back_and_next(rental):
    hist: list[str] = []
    a = parse_command("read clause 3.1", rental, None, hist)
    b = parse_command("go to clause 6.3", rental, a["clause_id"], hist)
    assert hist == ["3.1"]
    back = parse_command("go back", rental, b["clause_id"], hist)
    assert back["clause_id"] == "3.1" and hist == []
    nxt = parse_command("next clause", rental, "3.1", hist)
    assert nxt["clause_id"] == "3.2"


def test_missing_clause_and_controls(rental):
    assert parse_command("read clause 12", rental, None, [])["spoken"] == "This agreement does not have a clause 12."
    assert parse_command("stop", rental, None, [])["action"] == "stop"
    assert parse_command("repeat that", rental, None, [])["action"] == "repeat"
    assert parse_command("skip to pets", rental, None, [])["kind"] == "message"


def test_questions_are_not_commands(rental):
    assert parse_command("What happens if I leave after four months?", rental, None, []) is None
    assert parse_command("When do I get my deposit back?", rental, None, []) is None
    assert parse_command("What about pets?", rental, None, []) is None  # no clause -> Q&A answers "not mentioned"


# --- API -------------------------------------------------------------------------

@pytest.fixture
def client():
    yield TestClient(app)
    set_provider(None)


def _sid(client):
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        return client.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]


def test_navigation_works_without_ai(client, monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    sid = _sid(client)
    r = client.post(f"/api/sessions/{sid}/ask", json={"text": "skip to the deposit section"}).json()
    assert r["kind"] == "navigate" and r["clause_id"] == "4"
    r = client.post(f"/api/sessions/{sid}/ask", json={"text": "read clause 7.1"}).json()
    r = client.post(f"/api/sessions/{sid}/ask", json={"text": "go back"}).json()
    assert r["clause_id"] == "4"


def test_transcribe_with_readback(client):
    p = ScriptedProvider({}, transcript="If I leave after 4 months do I lose ₹25,000?")
    set_provider(p)
    sid = _sid(client)
    r = client.post("/api/transcribe", data={"session_id": sid},
                    files={"audio": ("speech.webm", b"\x1aE\xdf\xa3" + b"\x00" * 4000, "audio/webm")})
    assert r.status_code == 200
    body = r.json()
    assert body["readback"]["prompt"] == "I heard 4 months and 25,000 rupees. Is that right?"
    assert p.calls[-1]["schema_name"] == "transcribe"


def test_transcribe_and_tts_need_key(client, monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    r = client.post("/api/transcribe", files={"audio": ("s.webm", b"\x00" * 4000, "audio/webm")})
    assert r.status_code == 503
    assert client.post("/api/tts", json={"text": "hello"}).status_code == 503


def test_tts_returns_audio(client):
    set_provider(ScriptedProvider({}))
    r = client.post("/api/tts", json={"text": "According to clause 6.3, ...", "slow": True})
    assert r.status_code == 200 and r.headers["content-type"].startswith("audio/")
    assert r.content[:4] == b"RIFF"


def test_articles_are_not_numbers():
    assert readback("what if I miss an EMI for 3 months")["prompt"] == "I heard 3 months. Is that right?"
    assert not readback("what happens if I miss an EMI")["needed"]
