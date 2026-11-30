"""AI answers read the whole document, may combine clauses and apply them to the user's situation, and any
arithmetic is re-checked before it is spoken."""
from pathlib import Path

from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.qa.answer import answer_question
from app.qa.retrieve import ClauseIndex
from app.qa.verify import check_calculation
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


def setup():
    d = ingest("r.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    return d, assess(d, None), ClauseIndex(d)


def provider(claims, verdicts=None):
    verdicts = verdicts or [{"index": i, "supported": True, "reason": "ok"} for i in range(len(claims))]
    return ScriptedProvider({
        "cited_answer": {"not_found": False, "follow_up": None, "clarify": None, "claims": claims},
        "claim_verification": {"verdicts": verdicts},
    })


def test_model_sees_the_whole_document_with_relevant_clauses_first():
    d, a, idx = setup()
    p = provider([{"text": "You pay Rs. 12,500 a month.", "source_clause": "3.1", "also_clauses": [], "calculation": None}])
    answer_question("How much is rent?", d, idx, a, p, "en")
    user = p.calls[0]["user"]
    first_line = user.split("\n")[0]
    assert first_line.startswith("MOST RELEVANT CLAUSES (check the rest too):") and "3.1" in first_line
    assert "THE WHOLE DOCUMENT:" in user
    for c in d.clauses:
        assert f"[{c.label} {c.clause_id}" in user or c.clause_id == "preamble"   # nothing left out


def test_reasoning_across_clauses_with_checked_sum():
    d, a, idx = setup()
    p = provider([
        {"text": "Four months is inside your 6-month lock-in, so you would lose two months' rent, Rs. 25,000, from the deposit.",
         "source_clause": "6.3", "also_clauses": ["6.2", "3.1"], "calculation": "2 x 12,500 = 25,000"},
        {"text": "You would get back Rs. 25,000 of your Rs. 50,000 deposit, minus other deductions.",
         "source_clause": "4.2", "also_clauses": ["4.1"], "calculation": "50,000 - 25,000 = 25,000"},
    ])
    r = answer_question("If I leave after 4 months, how much deposit do I get back?", d, idx, a, p, "en")
    assert len(r.sentences) == 2 and r.sentences[0].also == ["6.2", "3.1"]
    assert r.sentences[0].calculation == "2 x 12,500 = 25,000"
    assert "(with Clause 6.2, Clause 3.1)" in r.sentences[0].citation
    # the verifier was given the user's facts and the combined clause text
    v = p.calls[-1]["user"]
    assert "USER'S QUESTION" in v and "[Clause 6.2]" in v and "CALCULATION (already checked)" in v


def test_wrong_arithmetic_is_dropped_before_it_is_spoken():
    d, a, idx = setup()
    p = provider([{"text": "You would lose Rs. 30,000.", "source_clause": "6.3", "also_clauses": ["3.1"],
                   "calculation": "2 x 12,500 = 30,000"}])
    r = answer_question("If I leave after 4 months what do I lose?", d, idx, a, p, "en")
    assert "does not add up" in r.verification[0]["reason"]
    # the wrong sum is never said; the answer falls back to the document's own words, worked out correctly
    assert "30,000" not in r.spoken and not any("30,000" in s.text for s in r.sentences)
    assert not r.not_found and "6.3" in {s.clause for s in r.sentences} and "25,000" in r.lead + " ".join(s.calculation or "" for s in r.sentences)


def test_number_not_in_any_cited_clause_is_dropped():
    d, a, idx = setup()
    p = provider([{"text": "The rent is Rs. 15,000.", "source_clause": "3.1", "also_clauses": [], "calculation": None}])
    r = answer_question("rent?", d, idx, a, p, "en")
    assert "15,000" not in r.spoken                               # the invented number is never said
    assert r.sentences[0].clause == "3.1" and "12,500" in r.sentences[0].text   # the clause's own figure instead


def test_calculator_rejects_anything_but_arithmetic():
    assert check_calculation("__import__('os').system('x') = 0") is None
    assert check_calculation("2 x 12,500 = 25,000") is not None
    assert check_calculation("18% of 1,00,000 = 18,000") is not None
    assert check_calculation("50000 - 25000 = 25000; 11 - 4 = 7") is not None
    assert check_calculation("10 / 3 = 3.33") is not None and check_calculation("10 / 3 = 4") is None
