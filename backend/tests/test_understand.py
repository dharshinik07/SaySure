"""Basic mode understands questions: it works out what is asked, applies the clauses to the person's
situation (with the arithmetic shown) and explains in plain words. No AI key involved."""
from pathlib import Path

import pytest

from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.qa import understand as u
from app.qa.basic import basic_answer
from app.qa.retrieve import ClauseIndex
from app.qa.verify import check_calculation, numbers_in_text
from app.qa.walkthrough import build as walkthrough

FIX = Path(__file__).parent / "fixtures"
_cache = {}


def load(name):
    if name not in _cache:
        d = ingest(name, (FIX / name).read_bytes())
        _cache[name] = (d, assess(d, None), ClauseIndex(d))
    return _cache[name]


def ask(name, q, role=None, lang="en"):
    d, a, idx = load(name)
    return basic_answer(q, d, idx, a, lang, role)


R, I, L = "rental_agreement.pdf", "internship_offer.pdf", "business_loan.pdf"


def test_leaving_inside_the_lock_in_costs_two_months_rent():
    r = ask(R, "If I leave after four months, what do I pay?", "tenant")
    assert r.intent == "leave" and r.lead == "Yes, it costs you. 4 months is inside the 6 months lock-in (Clause 6.2)."
    first = r.sentences[0]
    assert first.clause == "6.3" and first.calculation == "2 x 12,500 = 25,000"
    assert first.text == "If you leave during the lock-in period, you lose two months' rent from the deposit. That is Rs. 25,000."
    assert {"6.1", "4.2"} <= {s.clause for s in r.sentences}  # notice to give, and when the rest comes back


def test_leaving_after_the_lock_in_does_not_cost():
    r = ask(R, "What happens if I leave after 8 months?", "tenant")
    assert r.lead == "At 8 months, the early-leaving penalty does not apply to you."
    assert any("does not apply to you" in s.text and s.clause == "6.3" for s in r.sentences)


def test_bond_keeps_its_condition():
    r = ask(I, "If I leave after 6 months what happens?", "student")
    assert r.lead.startswith("It can cost you, if that condition applies.")
    assert r.sentences[0].text.startswith("If you accept a full-time offer, you agree to serve the Company for 24 months.")


def test_prepaying_inside_the_window():
    r = ask(L, "Can I prepay the loan after 6 months?", "borrower")
    assert r.lead == "Yes, you can, but it costs you. 6 months is inside the first 12 months."
    assert r.sentences[0].clause == "4"


@pytest.mark.parametrize("name,q,lead,clause", [
    (R, "How much is the deposit?", "The deposit is Rs. 50,000.", "4.1"),
    (R, "kiraya kitna hai", "The rent is Rs. 12,500 a month.", "3.1"),
    (R, "When is rent due?", "The rent of Rs. 12,500 is due by the 5th of every month.", "3.1"),
    (R, "What is the lock-in period?", "The lock-in period is 6 months.", "6.2"),
    (R, "How long is the notice period?", "The notice period is two months.", "6.1"),
    (I, "What is my stipend?", "The stipend is Rs. 25,000 a month.", "2"),
    (L, "What is the EMI?", "The instalment is Rs. 18,076 a month.", "3.1"),
    (L, "What is the interest rate?", "The interest rate is 18% per year.", "2.1"),
    (L, "Can the lender change the interest rate?", "Yes, the agreement allows it, with these terms.", "2.2"),
    (L, "What happens if I miss two instalments?", "Here is what the document says would happen.", "7"),
])
def test_question_types(name, q, lead, clause):
    r = ask(name, q)
    assert r.lead == lead and r.sentences[0].clause == clause


def test_all_charges_are_listed():
    r = ask(R, "What are all the charges?")
    assert r.lead == "There are 4 amounts in this document." and [s.clause for s in r.sentences] == ["3.1", "3.2", "4.1", "5.1"]


def test_summary_covers_parties_money_periods_and_risks():
    r = ask(R, "Summarize this")
    assert r.intent == "overview"
    texts = " ".join(s.text for s in r.sentences)
    assert "Mr. R. Senthil Kumar (owner) and Ms. Priya Raman (tenant)" in texts
    for must in ("Rs. 12,500", "Rs. 50,000", "6 months", "things to watch"):
        assert must in texts


def test_risks_explained():
    r = ask(R, "Is there anything I should worry about?")
    assert r.lead == "I found 5 things to watch, 1 of them serious." and r.sentences[0].clause == "6.3"


def test_explain_a_clause_in_simple_words():
    r = ask(R, "Explain clause 6.3", "tenant")
    assert r.lead == "Clause 6.3 in simple words:"
    assert r.sentences[0].text == "If you leave during the lock-in period, you lose two months' rent from the deposit."
    assert any(s.text.startswith("Why it matters:") for s in r.sentences)


def test_legal_word_meaning_is_marked_general():
    r = ask(L, "What does hypothecation mean?")
    assert r.general[0].startswith("In general, 'hypothecation' means pledging goods")
    assert r.sentences[0].clause == "6"


def test_who():
    assert ask(L, "Who is the lender?").sentences[0].text == "The lender is Sri Lakshmi Finance Ltd."


@pytest.mark.parametrize("name,q", [(R, "Can I keep a pet?"), (L, "How much is the stipend?"), (I, "When do I get my deposit back?")])
def test_not_mentioned_stays_not_found(name, q):
    assert ask(name, q).not_found


@pytest.mark.parametrize("name", [R, I, L])
def test_nothing_invented_in_any_answer(name):
    d, a, idx = load(name)
    qs = ["summarize", "what are all the charges", "anything risky", "if I leave after 3 months", "what must I do",
          "how long is it", "when is it due", "explain clause 3", "who are the parties"]
    for q in qs:
        r = basic_answer(q, d, idx, a, "en", None)
        for s in r.sentences:
            calc = check_calculation(s.calculation)
            assert calc is not None
            src = d.clause(s.clause)
            assert numbers_in_text(s.text, f"{src.title or ''} {src.text} " + " ".join(f.reason for f in a.flags), tuple(calc)), (q, s.text)


def test_plain_words_and_you():
    assert u.simplify("The Tenant shall not sublet the premises prior to the commencement.", "tenant") == \
        "You must not sublet the property before the start."
    assert u.simplify("Mrs. M. Selvi, spouse of the Borrower, guarantees.", "borrower") == "Mrs. M. Selvi, your spouse, guarantees."


def test_tamil_and_hindi_leads():
    assert ask(R, "If I leave after 4 months, what do I pay?", "tenant", "hi").lead == \
        "हाँ, इसकी कीमत चुकानी होगी। 4 months, 6 months lock-in (Clause 6.2) के अंदर है।"
    assert ask(R, "What is the rent?", None, "ta").lead == "வாடகை: Rs. 12,500 a month."


def test_glance_sums_up_the_key_numbers():
    d, _, _ = load(R)
    assert u.glance(d) == ("In short: rent Rs. 12,500 a month, deposit Rs. 50,000, maintenance Rs. 1,000 a month, "
                           "lock-in period 6 months, notice period two months.")


@pytest.mark.parametrize("name", [R, I, L])
def test_every_clause_walkthrough_misses_nothing(name):
    d, a, _ = load(name)
    w = walkthrough(d, a, "en", None)
    covered = {s.clause for s in w.segments if s.clause}
    with_text = {c.clause_id for c in d.clauses if c.text and c.clause_id != "signatures"}
    assert with_text <= covered
    reds = {f.clause for f in a.flags if f.severity == "red"}
    assert reds <= {s.clause for s in w.segments if s.severity == "red"}


def test_walkthrough_api_and_voice_command():
    from starlette.testclient import TestClient
    from app.main import app
    import app.main as m
    old = m.get_provider
    m.get_provider = lambda: None
    try:
        c = TestClient(app)
        sid = c.post("/api/documents", files={"file": ("r.pdf", (FIX / R).read_bytes(), "application/pdf")}).json()["session_id"]
        c.post(f"/api/sessions/{sid}/analyze", json={})
        w = c.post(f"/api/sessions/{sid}/walkthrough", json={"language": "en"}).json()["briefing"]
        assert w["segments"][0]["say"].startswith("Here is every part of the document")
        assert c.post(f"/api/sessions/{sid}/ask", json={"text": "explain every clause"}).json()["action"] == "walkthrough"
    finally:
        m.get_provider = old
