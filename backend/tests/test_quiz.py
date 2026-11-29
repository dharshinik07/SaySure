"""G11: comprehension check."""
from pathlib import Path

from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.llm import set_provider
from app.main import app
from app.qa.quiz import ai_quiz, basic_quiz, match_choice
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


def load(name):
    d = ingest(name, (FIX / name).read_bytes())
    return d, assess(d, None)


def test_basic_quiz_is_grounded_fill_the_gap():
    d, a = load("rental_agreement.pdf")
    qs = basic_quiz(d, a)
    assert len(qs) == 3
    q = qs[0]
    assert q.clause == "6.3" and "____" in q.text and q.options[q.answer] == "two months"
    assert len(set(q.options)) == 3
    for q in qs:  # the correct option really is in the cited clause
        assert q.options[q.answer].lower() in d.clause(q.clause).text.lower()
        assert q.say.startswith(f"Clause {q.clause} says:") and "blank" in q.say


def test_report_quiz_asks_which_section():
    d, a = load("unnumbered_report.pdf")
    qs = basic_quiz(d, a)
    assert qs and qs[0].prompt == "Which section says this?"
    assert qs[0].options[qs[0].answer] == d.clause(qs[0].clause).title


def test_match_spoken_answers():
    opts = ["Rs. 25,000", "Rs. 12,500", "Rs. 6,250"]
    assert match_choice("B", opts) == 1
    assert match_choice("the second one", opts) == 1
    assert match_choice("it's 12500", opts) == 1
    assert match_choice("option c", opts) == 2
    assert match_choice("I have no idea", opts) is None


def test_ai_quiz_drops_unbacked_answers():
    d, _ = load("rental_agreement.pdf")
    p = ScriptedProvider({"comprehension_quiz": {"questions": [
        {"question": "How much is the monthly rent?", "options": ["Rs. 10,000", "Rs. 12,500", "Rs. 15,000"],
         "correct_index": 1, "source_clause": "3.1"},
        {"question": "How much is the deposit?", "options": ["Rs. 40,000", "Rs. 99,000", "Rs. 60,000"],
         "correct_index": 1, "source_clause": "4.1"},                  # wrong: not in clause -> dropped
        {"question": "Notice?", "options": ["a", "b", "c"], "correct_index": 0, "source_clause": "99"},  # no clause
    ]}})
    qs = ai_quiz(d, p)
    assert [q.clause for q in qs] == ["3.1"] and qs[0].options[qs[0].answer] == "Rs. 12,500"


def test_quiz_api_flow(monkeypatch):
    monkeypatch.setattr("app.features.get_provider", lambda: None)
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
    c.post(f"/api/sessions/{sid}/analyze")
    qz = c.post(f"/api/sessions/{sid}/quiz").json()
    assert len(qz["questions"]) == 3 and "answer" not in qz["questions"][0]
    wrong = c.post(f"/api/sessions/{sid}/quiz/answer", json={"qid": 0, "text": "C"}).json()
    assert not wrong["correct"] and wrong["say"].startswith("Not quite. The answer is A, two months. Clause 6.3 says:")
    assert c.post(f"/api/sessions/{sid}/quiz/answer", json={"qid": 1, "text": "hmm"}).json()["understood"] is False
    c.post(f"/api/sessions/{sid}/quiz/answer", json={"qid": 1, "choice": 1})
    last = c.post(f"/api/sessions/{sid}/quiz/answer", json={"qid": 2, "text": "Rs. 200"}).json()
    assert last["done"] and last["score"] == 2 and "You got 2 of 3" in last["say"]
    cmd = c.post(f"/api/sessions/{sid}/ask", json={"text": "quiz me"}).json()
    assert cmd["kind"] == "control" and cmd["action"] == "quiz"
