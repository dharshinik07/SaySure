"""Basic mode (no API key): answers, briefing and obligations come from the
agreement's own sentences, always cited. Plus transcript normalization."""
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.analysis.timeline import build_basic_timeline
from app.ingest.pipeline import ingest
from app.main import app
from app.qa.basic import basic_answer, basic_briefing, split_sentences
from app.qa.retrieve import ClauseIndex
from app.voice.normalize import normalize_transcript

FIX = Path(__file__).parent / "fixtures"


def load(name):
    d = ingest(name, (FIX / name).read_bytes())
    return d, assess(d, None), ClauseIndex(ingest(name, (FIX / name).read_bytes()))


def ask(name, q):
    d, a, _ = load(name)
    return basic_answer(q, d, ClauseIndex(d), a)


def test_sentence_split_keeps_abbreviations_and_initials():
    s = split_sentences("This is made between Mr. R. Senthil Kumar and Ms. Priya. Rent is Rs. 12,500 a month. Pay on time.")
    assert s == ["This is made between Mr. R. Senthil Kumar and Ms. Priya.", "Rent is Rs. 12,500 a month.", "Pay on time."]


@pytest.mark.parametrize("name,question,clause", [
    ("rental_agreement.pdf", "If I leave after four months, what do I pay?", "6.3"),
    ("rental_agreement.pdf", "When do I get my deposit back?", "4.2"),
    ("rental_agreement.pdf", "How much is rent?", "3.1"),
    ("internship_offer.pdf", "Is there a bond?", "3"),
    ("internship_offer.pdf", "Who owns my code?", "4"),
    ("business_loan.pdf", "Can I pay off early?", "4"),
    ("business_loan.pdf", "What if I miss an EMI?", "7"),
])
def test_basic_answers_quote_the_right_clause(name, question, clause):
    r = ask(name, question)
    assert not r.not_found and r.sentences[0].clause == clause
    d, _, _ = load(name)
    # Nothing invented: plain-language wording, but every number comes from the cited clause
    # or from a sum that checks out.
    from app.qa.verify import check_calculation, numbers_in_text
    for sent in r.sentences:
        calc = check_calculation(sent.calculation)
        assert calc is not None, sent.calculation
        assert numbers_in_text(sent.text, d.clause(sent.clause).text, tuple(calc)), sent.text


@pytest.mark.parametrize("name,question", [
    ("rental_agreement.pdf", "Can I keep a pet?"),
    ("internship_offer.pdf", "When do I get my deposit back?"),   # only a synonym match ("return") -> not enough
    ("business_loan.pdf", "How much is the stipend?"),
])
def test_basic_not_found(name, question):
    assert ask(name, question).not_found


def test_basic_escalates_serious_clauses():
    assert ask("business_loan.pdf", "Who guarantees the loan?").escalate


def test_basic_briefing():
    d, a, _ = load("rental_agreement.pdf")
    b = basic_briefing(d, a)
    assert b.spoken.startswith("This looks like a rental agreement.")
    assert "Mr. R. Senthil Kumar" in b.sections[0].sentences[0].text
    assert [s.clause for s in b.sections[1].sentences] == ["3.1", "3.2", "4.1"]
    assert "Red, clause 6.3" in b.spoken


def test_basic_timeline_quotes_obligations():
    d, _, _ = load("business_loan.pdf")
    tl = build_basic_timeline(d)
    assert tl.recurring[0].clause == "3.1" and tl.recurring[0].amount == "Rs. 18,076"
    assert tl.recurring[0].when == "36 monthly instalments" and tl.recurring[0].who == ""


@pytest.mark.parametrize("heard,fixed", [
    ("read clothes 6 slowly", "read clause 6 slowly"),
    ("read clause six point three slowly", "read clause 6.3 slowly"),
    ("what about the lock in period", "what about the lock-in period"),
    ("is there a lean on my shop", "is there a lien on my shop"),
    ("what if I miss an e m i", "what if I miss an EMI"),
    ("I want to close the account", "I want to close the account"),
    ("my class 10 marks", "my class 10 marks"),
])
def test_normalize_mishearings(heard, fixed):
    assert normalize_transcript(heard) == fixed


def test_readback_endpoint():
    c = TestClient(app)
    r = c.post("/api/readback", json={"text": "if I leave after four months do I lose rupees 25000"}).json()
    assert r["text"].endswith("Rs. 25000")
    assert r["readback"]["prompt"] == "I heard four months and 25,000 rupees. Is that right?"
    assert c.post("/api/readback", json={"text": "  "}).status_code == 422


def test_spoken_mishearing_reaches_navigation(monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
    r = c.post(f"/api/sessions/{sid}/ask", json={"text": "read clothes six point three slowly"}).json()
    assert r["kind"] == "navigate" and r["clause_id"] == "6.3" and r["slow"]


def test_samples_are_served():
    c = TestClient(app)
    for name in ("rental_agreement.pdf", "internship_offer.pdf", "business_loan.pdf"):
        r = c.get(f"/static/samples/{name}")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
