"""Step 6 tests: obligations timeline grouping, built from grounded extraction."""
from pathlib import Path

from app.analysis.assess import assess
from app.analysis.timeline import build_timeline
from app.ingest.pipeline import ingest
from tests.stub_provider import ScriptedProvider
from tests.test_analysis import _rental_extraction

FIX = Path(__file__).parent / "fixtures"


def test_timeline_groups_and_cites():
    doc = ingest("rental_agreement.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    raw = _rental_extraction()
    raw["obligations"] += [
        {"party": "Owner", "action": "Return the deposit", "amount": {"value": 50000, "currency": "INR", "raw_text": "Rs. 50,000"},
         "due_date_or_trigger": "within 30 days of the tenant leaving", "penalty": None, "source_clause": "4.1"},
        {"party": "Tenant", "action": "Agreement ends", "amount": None,
         "due_date_or_trigger": "30 April 2027", "penalty": None, "source_clause": "2.1"},
        {"party": "Tenant", "action": "Start of tenancy", "amount": None,
         "due_date_or_trigger": "2026-06-01", "penalty": None, "source_clause": "2.1"},
    ]
    a = assess(doc, ScriptedProvider({"agreement_extraction": raw}))
    tl = build_timeline(a.extraction, doc)
    assert [i.clause for i in tl.recurring] == ["5.1", "3.1"]                 # maintenance (obligation) + rent (payment term)
    assert [i.sort_date for i in tl.dated] == ["2026-06-01", "2027-04-30"]    # chronological
    assert [i.clause for i in tl.triggers] == ["4.1"]
    assert tl.triggers[0].amount == "Rs. 50,000" and tl.triggers[0].page == 2
    assert tl.recurring[0].amount is None  # wrong amount was removed by grounding, not shown


def test_no_timeline_without_ai():
    assert build_timeline(None, None) is None
