"""Step 4 tests: retrieval, cited answers, verification pass, not-found,
briefing, and the HTTP API end to end (with the scripted test provider)."""
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.llm import set_provider
from app.main import app
from app.qa.answer import NOT_FOUND, UNVERIFIED, answer_question
from app.qa.briefing import make_briefing
from app.qa.retrieve import ClauseIndex
from app.qa.verify import Claim, numbers_in_text, verify_claims
from tests.stub_provider import ScriptedProvider, assert_strict

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def rental():
    p = FIX / "rental_agreement.pdf"
    if not p.exists():
        pytest.skip("run make_samples.py")
    return ingest(p.name, p.read_bytes())


def all_supported(system, user, schema):
    n = user.count("CLAIM:")
    return {"verdicts": [{"index": i, "supported": True, "reason": "stated"} for i in range(n)]}


# --- Retrieval -------------------------------------------------------------------

def test_retrieval_maps_plain_words_to_clauses(rental):
    idx = ClauseIndex(rental)
    ids = [c.clause_id for c in idx.retrieve("What happens if I leave early?")]
    assert "6.3" in ids and "6.2" in ids and "preamble" in ids
    ids = [c.clause_id for c in idx.retrieve("When do I get my deposit back?")]
    assert "4.2" in ids
    assert "5" in ids and "6.3" in ids  # pulled in by 4.2's cross-references


def test_explicit_clause_number_wins(rental):
    ids = [c.clause_id for c in ClauseIndex(rental).retrieve("explain clause 7.1")]
    assert "7.1" in ids


# --- Verification ---------------------------------------------------------------

def test_numbers_must_be_in_cited_text():
    assert numbers_in_text("Rent is Rs. 12,500 a month.", "monthly rent of Rs. 12,500 on or before")
    assert not numbers_in_text("You would pay Rs. 25,000.", "two months' rent from the deposit")


def test_verification_drops_unsupported_claims(rental):
    retrieved = [rental.clause("6.3"), rental.clause("3.1")]
    claims = [
        Claim(text="If you leave during the lock-in, you lose two months' rent from your deposit.", source_clause="6.3"),
        Claim(text="That would be Rs. 25,000.", source_clause="6.3"),          # computed number -> dropped
        Claim(text="You must pay a cleaning fee.", source_clause="9"),         # clause not retrieved -> dropped
        Claim(text="Rent is Rs. 12,500 every month.", source_clause="3.1"),    # model says unsupported below
    ]

    def verdicts(system, user, schema):
        return {"verdicts": [{"index": 0, "supported": True, "reason": "stated"},
                             {"index": 1, "supported": False, "reason": "rent is due by the 5th, claim omits"}]}

    kept, report = verify_claims(claims, retrieved, ScriptedProvider({"claim_verification": verdicts}))
    assert [k.source_clause for k in kept] == ["6.3"]
    assert sum(1 for r in report if not r["supported"]) == 3


# --- Answers ---------------------------------------------------------------------

def test_cited_answer_flow(rental):
    analysis = assess(rental, None)
    provider = ScriptedProvider({
        "cited_answer": {"not_found": False, "follow_up": "Want me to explain the notice period too?", "claims": [
            {"text": "If you leave during the 6-month lock-in, you forfeit two months' rent from your deposit.", "source_clause": "6.3"},
            {"text": "The lock-in lasts 6 months from the start date.", "source_clause": "6.2"},
        ]},
        "claim_verification": all_supported,
    })
    r = answer_question("If I leave after four months, what do I pay?", rental, ClauseIndex(rental), analysis, provider)
    assert not r.not_found
    assert [s.citation for s in r.sentences] == ["Clause 6.3, page 2", "Clause 6.2, page 2"]
    assert r.spoken.startswith("According to clause 6.3, if you leave")
    assert "According to clause 6.2" in r.spoken
    assert r.escalate  # 6.3 is a red flag
    assert "6 months" in r.display_numbers
    ans_call = next(c for c in provider.calls if c["schema_name"] == "cited_answer")
    assert_strict(ans_call["schema"])
    assert "You are SaySure" in ans_call["system"]  # Appendix B prompt in use


def test_not_found(rental):
    provider = ScriptedProvider({"cited_answer": {"not_found": True, "claims": [], "follow_up": None}})
    r = answer_question("Can I keep a pet?", rental, ClauseIndex(rental), None, provider)
    assert r.not_found and r.spoken == NOT_FOUND
    assert not any(c["schema_name"] == "claim_verification" for c in provider.calls)


def test_all_claims_unverified_means_no_guess(rental):
    provider = ScriptedProvider({
        "cited_answer": {"not_found": False, "follow_up": None,
                         "claims": [{"text": "Pets are allowed.", "source_clause": "1.2"}]},
        "claim_verification": {"verdicts": [{"index": 0, "supported": False, "reason": "not stated"}]},
    })
    r = answer_question("Can I keep a pet?", rental, ClauseIndex(rental), None, provider)
    assert r.not_found and r.spoken == UNVERIFIED


# --- Briefing -------------------------------------------------------------------

def test_briefing_format_and_verification(rental):
    analysis = assess(rental, None)
    provider = ScriptedProvider({
        "briefing": {
            "what_it_is": [{"text": "This is an 11-month rental agreement between the owner and you, the tenant.", "source_clause": "2.1"}],
            "pay": [{"text": "You pay Rs. 12,500 rent by the 5th of every month.", "source_clause": "3.1"},
                    {"text": "You also pay Rs. 3,000 for parking.", "source_clause": "3.1"}],   # not in text -> dropped
            "must_do": [{"text": "You can use the room only to live in.", "source_clause": "1.2"}],
            "how_it_ends": [{"text": "Either side can end it with two months' written notice.", "source_clause": "6.1"}],
        },
        "claim_verification": all_supported,
    })
    b = make_briefing(rental, analysis, provider)
    assert [s.heading for s in b.sections] == ["What this is", "What you pay", "What you must do", "How it ends"]
    assert b.dropped_claims == 1
    assert "Rs. 12,500" in b.display_numbers
    assert "Red, clause 6.3" in b.spoken
    assert b.spoken.endswith("Want me to go deeper on any part? Tap the mic and ask, or try a quick check.")
    segs = b.segments
    assert segs[0].heading == "What this is" and segs[0].citation == "Clause 2.1, page 1"
    assert segs[0].say.startswith("According to clause 2.1, this is an 11-month")
    assert [s.severity for s in segs if s.heading == "Things to watch"][0] == "red"
    assert segs[-1].heading == "Your turn"


# --- HTTP API -------------------------------------------------------------------

@pytest.fixture
def client():
    set_provider(None)
    yield TestClient(app)
    set_provider(None)


def _upload(client, name="rental_agreement.pdf"):
    with open(FIX / name, "rb") as f:
        return client.post("/api/documents", files={"file": (name, f, "application/pdf")})


def test_api_upload_without_ai_uses_basic_mode(client, monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    r = _upload(client)
    assert r.status_code == 200
    d = r.json()
    assert d["document_type"] == "rental" and d["ai_configured"] is False
    assert any(c["clause_id"] == "6.3" for c in d["clauses"])
    assert any(f["clause"] == "6.3" and f["severity"] == "red" for f in d["analysis"]["flags"])
    a = client.post(f"/api/sessions/{d['session_id']}/analyze").json()
    assert a["mode"] == "basic" and "Gemini or Groq key" in a["notice"]
    pay = next(s for s in a["briefing"]["sections"] if s["key"] == "pay")
    assert pay["sentences"][0]["citation"] == "Clause 3.1, page 1"
    assert "Rs. 12,500" in a["briefing"]["display_numbers"]
    assert a["timeline"]["recurring"][0]["clause"] == "3.1"
    r = client.post(f"/api/sessions/{d['session_id']}/ask", json={"text": "If I leave after four months, what do I pay?"}).json()
    assert r["kind"] == "answer" and r["sentences"][0]["clause"] == "6.3"
    # understood, not just quoted: the lock-in is applied to "four months" and the sum is shown
    assert r["spoken"].startswith("Yes, it costs you. 4 months is inside the 6 months lock-in (Clause 6.2).")
    assert r["sentences"][0]["calculation"] == "2 x 12,500 = 25,000" and "Rs. 25,000" in r["sentences"][0]["text"]
    assert "6.1" in [x["clause"] for x in r["sentences"]]  # and the notice you must give
    r = client.post(f"/api/sessions/{d['session_id']}/ask", json={"text": "Can I keep a pet?"}).json()
    assert r["not_found"]


def test_api_rejects_non_pdf(client):
    r = client.post("/api/documents", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_api_full_flow_with_provider(client):
    provider = ScriptedProvider({
        "agreement_extraction": lambda s, u, sc: __import__("tests.test_analysis", fromlist=["x"])._rental_extraction(),
        "briefing": {"what_it_is": [{"text": "This is a rental agreement.", "source_clause": "preamble"}],
                     "pay": [], "must_do": [], "how_it_ends": []},
        "cited_answer": {"not_found": False, "follow_up": None,
                         "claims": [{"text": "The deposit is returned within 30 days of you leaving, after deductions.", "source_clause": "4.2"}]},
        "claim_verification": all_supported,
    })
    set_provider(provider)
    d = _upload(client).json()
    sid = d["session_id"]
    a = client.post(f"/api/sessions/{sid}/analyze").json()
    assert a["analysis"]["ai_used"] and a["briefing"]["sections"][0]["sentences"][0]["citation"] == "Opening section, page 1"
    r = client.post(f"/api/sessions/{sid}/ask", json={"text": "When do I get my deposit back?"}).json()
    assert r["sentences"][0]["citation"] == "Clause 4.2, page 2"
    log = client.get(f"/api/sessions/{sid}/log").json()["log"]
    assert log[0]["answer"]["sentences"][0]["clause"] == "4.2"     # every answer logged with its clauses
    assert client.delete(f"/api/sessions/{sid}").json()["deleted"]
    assert client.post(f"/api/sessions/{sid}/ask", json={"text": "x"}).status_code == 404  # deleted


def test_api_provider_error_falls_back_to_basic_mode(client):
    set_provider(ScriptedProvider({}, fail=True))      # e.g. OpenAI quota reached
    sid = _upload(client).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/analyze")
    assert r.status_code == 200
    d = r.json()
    assert d["mode"] == "basic" and "Scripted failure" in d["notice"] and "basic mode" in d["notice"]
    assert d["briefing"]["sections"][1]["sentences"][0]["clause"] == "3.1"
    a = client.post(f"/api/sessions/{sid}/ask", json={"text": "When do I get my deposit back?"}).json()
    assert a["sentences"][0]["clause"] == "4.2"


def test_ask_falls_back_when_ai_fails_mid_session(client):
    ok = ScriptedProvider({
        "agreement_extraction": lambda s, u, sc: __import__("tests.test_analysis", fromlist=["x"])._rental_extraction(),
        "briefing": {"what_it_is": [], "pay": [], "must_do": [], "how_it_ends": []},
    })
    set_provider(ok)
    sid = _upload(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/analyze").json()["mode"] == "ai"
    ok.fail = True                                         # quota runs out later
    a = client.post(f"/api/sessions/{sid}/ask", json={"text": "When do I get my deposit back?"}).json()
    assert a["sentences"][0]["clause"] == "4.2"
    assert a["notices"][0].startswith("AI explanations are unavailable right now")



def test_ambiguous_question_asks_with_options(rental):
    provider = ScriptedProvider({"cited_answer": {
        "not_found": False, "claims": [], "follow_up": None,
        "clarify": {"question": "Do you mean the security deposit or the maintenance charge?",
                    "options": ["How much is the security deposit?", "How much is the maintenance charge?"]}}})
    r = answer_question("How much is the deposit?", rental, ClauseIndex(rental), None, provider)
    assert r.kind == "clarify" and r.spoken == "Do you mean the security deposit or the maintenance charge?"
    assert r.clarify.options == ["How much is the security deposit?", "How much is the maintenance charge?"]
    schema = provider.calls[0]["schema"]
    assert "clarify" in schema["required"]           # strict mode: the model must always say yes/no to clarifying


def test_clarify_needs_two_options(rental):
    provider = ScriptedProvider({"cited_answer": {"not_found": True, "claims": [], "follow_up": None,
                                                  "clarify": {"question": "Which?", "options": ["Only one"]}}})
    r = answer_question("deposit?", rental, ClauseIndex(rental), None, provider)
    assert r.kind == "answer" and r.clarify is None               # one option is not a choice
    assert r.sentences[0].clause == "4.1" and "50,000" in r.sentences[0].text   # the model gave up; the deposit clause answers
