"""Simple questions get grounded, cited answers; correct paraphrases pass verification; the chosen role
changes risks, the briefing and the AI's answers.

- Retrieval: a short document goes to the model whole; a long one never falls back to the preamble alone.
- Verification compares numbers by value ("two months" = "2 months", "Rs. 1.5 lakh" = "Rs. 1,50,000")
  but still rejects a changed number.
- When the model wrongly says "not mentioned", or every claim fails the check, SaySure retries once more
  strictly, then answers from the document's own cited sentences instead of dead-ending.
- Roles exist for every agreement type, re-rate AI-found flags too, add a "For you" line to the briefing,
  and are passed to the model with the risks as rated for that person.
"""
import logging
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.analysis.assess import Analysis, RiskFlag, assess, top_risks
from app.analysis.personalise import ADJUST, ROLES, personalise, roles_for
from app.ingest.pipeline import ingest, ingest_pages
from app.ingest.sources import text_pages
from app.llm import set_provider
from app.main import app
from app.models.schemas import DocumentType
from app.qa.answer import GROUNDED_NOTE, answer_question
from app.qa.retrieve import ClauseIndex
from app.qa.verify import Claim, normalize_numbers, numbers_in_text, verify_claims
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return ingest(name, (FIX / name).read_bytes())


@pytest.fixture(scope="module")
def rental():
    return load("rental_agreement.pdf")


@pytest.fixture(scope="module")
def loan():
    return load("business_loan.pdf")


@pytest.fixture(scope="module")
def report():
    return load("unnumbered_report.pdf")


def supported(system, user, schema):
    return {"verdicts": [{"index": i, "supported": True, "reason": "stated"} for i in range(user.count("CLAIM:"))]}


def says_not_found(*_):
    return {"not_found": True, "claims": [], "follow_up": None, "clarify": None}


# ---------------------------------------------------------------- retrieval

def test_short_document_is_retrieved_whole(rental):
    idx = ClauseIndex(rental)
    assert idx.small
    ids = {c.clause_id for c in idx.retrieve("zebra crossing")}          # nothing matches at all
    assert ids == {c.clause_id for c in rental.clauses if c.text}
    assert "6.3" in {c.clause_id for c in idx.relevant("What happens if I leave early?")}


def test_long_document_never_falls_back_to_the_preamble_alone():
    body = "MASTER SERVICES AGREEMENT between Acme Pvt Ltd and the Customer.\n" + "\n".join(
        f"{i}. Section {i} title\nThe Provider shall perform obligation number {i} as described in Schedule {i} "
        f"with reasonable care, skill and diligence, keeping records for audit. " * 3 for i in range(1, 41))
    doc = ingest_pages("long.txt", text_pages(body))
    idx = ClauseIndex(doc)
    assert not idx.small
    got = [c.clause_id for c in idx.relevant("what is it about")]
    assert len([x for x in got if x != "preamble"]) >= 3 and "1" in got
    assert len(idx.retrieve("what is it about")) < len(doc.clauses)    # long: not padded


@pytest.mark.parametrize("question,clause", [
    ("Who are the parties?", "preamble"),
    ("How long does it last?", "2.1"),
    ("What does it cost each month?", "3.1"),
    ("What is the duration?", "2.1"),
])
def test_broad_questions_find_the_right_clause(rental, question, clause):
    assert clause in [c.clause_id for c in ClauseIndex(rental).relevant(question)]


# ---------------------------------------------------------------- verification

@pytest.mark.parametrize("claim,clause,ok", [
    ("You must give 2 months' notice.", "Either party may end this agreement by giving two months' written notice.", True),
    ("You get thirty days to pay.", "payable within 30 days", True),
    ("The loan is Rs. 1,50,000.", "a loan of Rs. 1.5 lakh", True),
    ("Interest is 18% a year.", "interest at eighteen per cent per annum", True),
    ("It lasts 12 months.", "for a period of one year", True),
    ("The deposit is Rs. 50,000.00.", "a deposit of Rs. 50,000/-", True),
    ("You must give 3 months' notice.", "by giving two months' written notice", False),   # changed number
    ("The rent is Rs. 15,000.", "a monthly rent of Rs. 12,500", False),
])
def test_numbers_compared_by_value(claim, clause, ok):
    assert numbers_in_text(claim, clause) is ok


def test_normalize_numbers():
    assert normalize_numbers("twenty-five thousand rupees and two months") == "25000 rupees and 2 months"
    assert normalize_numbers("Rs. 1,50,000/-") == "Rs. 150000/-"


def test_word_number_paraphrase_survives_the_full_check(rental):
    claims = [Claim(text="Either side can end it with 2 months' written notice.", source_clause="6.1")]
    kept, report = verify_claims(claims, rental.clauses, None)
    assert kept and report[0]["supported"]
    assert "two" in rental.clause("6.1").text.lower()                  # the clause says it in words


def test_verifier_is_told_paraphrase_is_fine():
    from app.qa.prompts import VERIFY_SYSTEM
    assert "plain-English summary" in VERIFY_SYSTEM and '"two" = "2"' in VERIFY_SYSTEM


# ---------------------------------------------------------------- answers are never a needless dead end

@pytest.mark.parametrize("question,clause,lead", [
    ("What is the rent?", "3.1", "12,500"),
    ("How much is the deposit?", "4.1", "50,000"),
    ("Who are the parties?", "preamble", "parties"),
    ("How long is the agreement?", "2.1", "11 months"),
])
def test_model_wrongly_says_not_mentioned_on_a_simple_question(rental, question, clause, lead):
    a = assess(rental, None)
    r = answer_question(question, rental, ClauseIndex(rental), a, ScriptedProvider({"cited_answer": says_not_found}))
    assert not r.not_found and r.sentences and r.sentences[0].clause == clause
    assert lead in (r.lead or "") + " ".join(s.text for s in r.sentences)
    assert GROUNDED_NOTE in r.notices


def test_truly_absent_topic_still_says_not_mentioned(rental):
    r = answer_question("Can I keep a pet?", rental, ClauseIndex(rental), None, ScriptedProvider({"cited_answer": says_not_found}))
    assert r.not_found and "does not mention" in r.spoken


def test_report_simple_questions_are_answered(report):
    r = answer_question("What is this about?", report, ClauseIndex(report), None, ScriptedProvider({"cited_answer": says_not_found}))
    assert not r.not_found and r.sentences and r.sentences[0].label == "Section"


def test_unnumbered_report_paraphrased_question_reaches_the_model_with_the_whole_text(report):
    seen = {}

    def answer(system, user, schema):
        seen["user"] = user
        return {"not_found": False, "follow_up": None, "clarify": None, "claims": [
            {"text": "Workers would spend less time copying registers.", "source_clause": "6", "also_clauses": [], "calculation": None}]}
    r = answer_question("would it save the health workers any time?", report, ClauseIndex(report), None,
                        ScriptedProvider({"cited_answer": answer, "claim_verification": supported}))
    assert not r.not_found and r.sentences[0].clause == "6"
    assert "THE WHOLE DOCUMENT" in seen["user"] and "copying registers" in seen["user"]


def test_rejected_claims_are_retried_strictly_then_kept(rental, caplog):
    calls = []

    def answer(system, user, schema):
        calls.append(user)
        if len(calls) == 1:   # first try: a number the clause doesn't have
            return {"not_found": False, "follow_up": None, "clarify": None, "claims": [
                {"text": "The rent is Rs. 13,000.", "source_clause": "3.1", "also_clauses": [], "calculation": None}]}
        return {"not_found": False, "follow_up": None, "clarify": None, "claims": [
            {"text": "You pay a monthly rent of Rs. 12,500 by the 5th of every month.", "source_clause": "3.1",
             "also_clauses": [], "calculation": None}]}
    with caplog.at_level(logging.INFO, logger="saysure"):
        r = answer_question("rent?", rental, ClauseIndex(rental), None,
                            ScriptedProvider({"cited_answer": answer, "claim_verification": supported}))
    assert len(calls) == 2 and "COULD NOT BE CHECKED" in calls[1] and "13,000" in calls[1]
    assert not r.not_found and "12,500" in r.sentences[0].text and GROUNDED_NOTE not in r.notices
    assert any("retrying strictly" in m for m in caplog.messages)


def test_all_rejected_twice_falls_back_to_cited_document_words(loan, caplog):
    bad = {"not_found": False, "follow_up": None, "clarify": None,
           "claims": [{"text": "The EMI is Rs. 99,999.", "source_clause": "3.1", "also_clauses": [], "calculation": None}]}
    with caplog.at_level(logging.INFO, logger="saysure"):
        r = answer_question("What is the EMI?", loan, ClauseIndex(loan), None,
                            ScriptedProvider({"cited_answer": bad, "claim_verification": supported}))
    assert not r.not_found and "99,999" not in r.spoken
    assert r.sentences[0].clause == "3.1" and "18,076" in r.sentences[0].text
    assert any("answered from the document's own words" in m for m in caplog.messages)


def test_not_found_is_logged_with_the_clauses_searched(rental, caplog):
    with caplog.at_level(logging.INFO, logger="saysure"):
        answer_question("Can I keep a pet?", rental, ClauseIndex(rental), None, ScriptedProvider({"cited_answer": says_not_found}))
    assert any("not found" in m and "Can I keep a pet?" in m and "relevant clauses" in m for m in caplog.messages)


# ---------------------------------------------------------------- roles

def test_every_agreement_type_has_roles_and_reports_have_none():
    for t in DocumentType:
        assert len(roles_for(t)) >= 2, t
    assert roles_for(DocumentType.insurance)[0]["id"] == "policyholder"
    assert {r["id"] for r in roles_for(DocumentType.terms_of_service)} == {"user", "business"}
    assert roles_for(DocumentType.other, agreement=False) == []
    for role in {r for rs in ROLES.values() for r, _ in rs}:
        assert any(k[0] == role for k in ADJUST), f"no adjustments for {role}"


def test_ai_found_flags_are_rerated_for_the_role(rental):
    from app.analysis.rules import topic_keys
    c = rental.clause("6.2")
    ai_flag = RiskFlag(clause="6.2", page=2, severity="amber", reason="Six-month minimum stay.", source="ai",
                       rules=topic_keys(c.text))
    a = Analysis(document_type=DocumentType.rental, ai_used=True, flags=[ai_flag], top_risks=top_risks([ai_flag]))
    assert personalise(a, "tenant").flags[0].severity == "red"
    owner = personalise(a, "owner").flags[0]
    assert owner.severity == "green" and owner.personal and "protects you" in owner.reason


def test_role_changes_risks_briefing_and_answers_through_the_api():
    seen = []

    def answer(system, user, schema):
        seen.append(system)
        return {"not_found": False, "follow_up": None, "clarify": None, "claims": [
            {"text": "If you leave during the lock-in period, you lose two months' rent from the deposit.",
             "source_clause": "6.3", "also_clauses": ["6.2"], "calculation": None}]}
    from tests.e2e.stub_server import BRIEFING
    from tests.test_analysis import _rental_extraction
    set_provider(ScriptedProvider({"agreement_extraction": _rental_extraction(), "briefing": BRIEFING,
                                   "cited_answer": answer, "claim_verification": supported}))
    try:
        c = TestClient(app)
        with open(FIX / "rental_agreement.pdf", "rb") as fh:
            d = c.post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")}).json()
        sid = d["session_id"]
        assert [r["id"] for r in d["roles"]] == ["tenant", "owner"]
        base = c.post(f"/api/sessions/{sid}/analyze").json()
        assert base["mode"] == "ai" and not any(s["heading"] == "For you" for s in base["briefing"]["segments"])

        t = c.post(f"/api/sessions/{sid}/role", json={"role": "tenant"}).json()
        o = c.post(f"/api/sessions/{sid}/role", json={"role": "owner"}).json()
        sev = lambda p, cl: next(f["severity"] for f in p["analysis"]["flags"] if f["clause"] == cl)  # noqa: E731
        assert sev(t, "6.3") == "red" and sev(o, "6.3") == "green"           # same clause, other side
        for_you = [s for s in t["briefing"]["segments"] if s["heading"] == "For you"]
        assert for_you and for_you[0]["say"].startswith("You are the tenant.")
        assert t["spoken"].startswith("Got it.") and "the owner" in o["spoken"]
        assert [s["say"] for s in o["briefing"]["segments"] if s["heading"] == "For you"] != [x["say"] for x in for_you]

        c.post(f"/api/sessions/{sid}/role", json={"role": "tenant"})
        r = c.post(f"/api/sessions/{sid}/ask", json={"text": "What if I leave early?"}).json()
        assert r["mode"] == "ai" and r["sentences"][0]["clause"] == "6.3"
        assert "THE USER IS THE TENANT" in seen[-1] and "Answer from their side" in seen[-1]
        assert "(red)" in seen[-1]                                          # their risks, as rated for them
        c.post(f"/api/sessions/{sid}/role", json={"role": None})
        c.post(f"/api/sessions/{sid}/ask", json={"text": "What if I leave early?"})
        assert "THE USER IS" not in seen[-1]
    finally:
        set_provider(None)


def test_report_has_no_role_picker():
    c = TestClient(app)
    set_provider(None)
    with open(FIX / "unnumbered_report.pdf", "rb") as fh:
        d = c.post("/api/documents", files={"file": ("rep.pdf", fh, "application/pdf")}).json()
    assert d["roles"] == []
    assert c.post(f"/api/sessions/{d['session_id']}/role", json={"role": "user"}).status_code == 400


def test_insurance_policy_roles_work_in_basic_mode():
    text = ("HEALTH INSURANCE POLICY between SafeCover Insurance Ltd (the Insurer) and the Policyholder.\n"
            "1. Premium. The premium of Rs. 12,000 is payable every year.\n"
            "2. Renewal. This policy renews automatically each year and the premium is charged to your card.\n"
            "3. Changes. The Insurer may revise the premium at any time at its sole discretion.\n"
            "4. Disputes. Any dispute shall be referred to arbitration in Mumbai.\n"
            "5. Nominee. The Policyholder may name a nominee to receive the claim amount.")
    c = TestClient(app)
    set_provider(None)
    d = c.post("/api/documents", data={"text": text}).json()
    assert d["document_type"] == "insurance", d["document_type"]
    assert [r["id"] for r in d["roles"]] == ["policyholder", "nominee"]
    sid = d["session_id"]
    c.post(f"/api/sessions/{sid}/analyze")
    p = c.post(f"/api/sessions/{sid}/role", json={"role": "policyholder"}).json()
    flags = {f["clause"]: f for f in p["analysis"]["flags"]}
    assert flags["3"]["severity"] == "red" and flags["3"]["personal"]
    assert any(s["heading"] == "For you" for s in p["briefing"]["segments"])
