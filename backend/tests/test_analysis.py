"""Step 3 tests: classification, rule flags, PII masking, strict schema,
LLM extraction grounding, and merged risk assessment."""
from pathlib import Path

import pytest

from app.analysis.assess import assess, top_risks
from app.analysis.classify import classify
from app.analysis.extract import money_matches_clause
from app.analysis.rules import rule_flags
from app.ingest.pipeline import ingest
from app.llm.schema import strict_schema
from app.models.schemas import Extraction, Money
from app.privacy.pii import mask
from tests.stub_provider import ScriptedProvider, assert_strict

FIX = Path(__file__).parent / "fixtures"


def load(name):
    p = FIX / name
    if not p.exists():
        pytest.skip("run make_samples.py")
    return ingest(name, p.read_bytes())


# --- Classification ---------------------------------------------------------

@pytest.mark.parametrize("name,expected", [
    ("rental_agreement.pdf", "rental"),
    ("internship_offer.pdf", "employment"),
    ("business_loan.pdf", "loan"),
])
def test_classify_samples(name, expected):
    assert classify(load(name)).value == expected


# --- Rule flags --------------------------------------------------------------

def test_rule_flags_rental():
    flags = {f["clause"]: f for f in rule_flags(load("rental_agreement.pdf").clauses)}
    assert flags["6.3"]["severity"] == "red"           # forfeits deposit
    assert flags["2.2"]["severity"] == "amber"         # auto-renewal
    assert "6" not in flags                            # heading-only clause not flagged


def test_rule_flags_loan_escalation():
    flags = {f["clause"]: f for f in rule_flags(load("business_loan.pdf").clauses)}
    assert flags["5"]["severity"] == "red" and flags["5"]["escalate"]   # personal guarantee
    assert flags["2.2"]["severity"] == "red"                            # rate changed at any time


def test_large_amount_triggers_escalation():
    flags = {f["clause"]: f for f in rule_flags(load("internship_offer.pdf").clauses)}
    assert flags["3"]["escalate"]  # Rs. 1,50,000 bond


# --- Privacy -------------------------------------------------------------------

def test_pii_masking_keeps_money():
    out = mask("PAN ABCDE1234F, phone +91 9876543210, Aadhaar 1234 5678 9012, rent Rs. 1,50,000, pin 600042.")
    assert "ABCDE1234F" not in out and "9876543210" not in out and "1234 5678 9012" not in out
    assert "Rs. 1,50,000" in out and "600042" in out


# --- Strict schema ---------------------------------------------------------------

def test_extraction_schema_is_strict():
    s = strict_schema(Extraction)
    assert_strict(s)
    assert set(s["properties"]) == {
        "document_type", "parties", "effective_date", "term", "payment_terms", "obligations",
        "termination_and_renewal", "lock_in", "penalties", "data_and_privacy",
        "dispute_resolution", "red_flags",
    }


# --- Money grounding (G7) -------------------------------------------------------

def test_money_must_match_clause():
    text = "The Tenant shall pay a monthly rent of Rs. 12,500 on or before the 5th."
    assert money_matches_clause(Money(value=12500, raw_text="Rs. 12,500"), text)
    assert not money_matches_clause(Money(value=15000, raw_text="Rs. 12,500"), text)   # wrong value
    assert not money_matches_clause(Money(value=25000, raw_text="Rs. 25,000"), text)   # not in clause


# --- Extraction via provider + grounding ------------------------------------------

def _rental_extraction():
    return {
        "document_type": "rental",
        "parties": [
            {"name": "Mr. R. Senthil Kumar", "role": "owner", "source_clause": "preamble"},
            {"name": "Ms. Priya Raman", "role": "tenant", "source_clause": "preamble"},
        ],
        "effective_date": "2026-06-01",
        "term": {"summary": "11 months from 1 June 2026", "source_clause": "2.1"},
        "payment_terms": [
            {"description": "Monthly rent", "amount": {"value": 12500, "currency": "INR", "raw_text": "Rs. 12,500"},
             "frequency_or_due": "by the 5th of each month", "source_clause": "3.1"},
            {"description": "Invented fee", "amount": {"value": 9999, "currency": "INR", "raw_text": "Rs. 9,999"},
             "frequency_or_due": None, "source_clause": "3.9"},
        ],
        "obligations": [
            {"party": "Tenant", "action": "Pay maintenance", "amount": {"value": 2000, "currency": "INR", "raw_text": "Rs. 1,000"},
             "due_date_or_trigger": "monthly", "penalty": None, "source_clause": "5.1"},
        ],
        "termination_and_renewal": {"summary": "Two months' notice; renews automatically", "source_clause": "6.1"},
        "lock_in": {"summary": "6 months", "source_clause": "6.2"},
        "penalties": [{"description": "Late fee per day", "amount": {"value": 200, "currency": "INR", "raw_text": "Rs. 200"}, "source_clause": "3.2"}],
        "data_and_privacy": None,
        "dispute_resolution": {"summary": "Arbitration in Chennai", "source_clause": "7.1"},
        "red_flags": [
            {"clause": "6.3", "severity": "red", "reason": "Leaving in the first 6 months costs two months' rent from your deposit."},
            {"clause": "1.1", "severity": "green", "reason": "The room is clearly described."},
            {"clause": "12", "severity": "red", "reason": "Made-up clause."},
        ],
    }


def test_extraction_grounding_drops_unsupported_items():
    doc = load("rental_agreement.pdf")
    provider = ScriptedProvider({"agreement_extraction": _rental_extraction()})
    a = assess(doc, provider)
    ex = a.extraction
    assert a.ai_used
    assert [p.source_clause for p in ex.payment_terms] == ["3.1"]          # invented clause 3.9 dropped
    assert ex.obligations[0].amount is None                                 # Rs. 1,000 given value 2000 -> removed
    assert ex.penalties[0].amount.value == 200
    assert {f.clause for f in ex.red_flags} == {"6.3", "1.1"}              # clause 12 dropped
    assert any("3.9" in w for w in a.warnings) and any("'12'" in w for w in a.warnings)


def test_extraction_prompt_contains_checklist_and_no_pii():
    doc = load("rental_agreement.pdf")
    provider = ScriptedProvider({"agreement_extraction": _rental_extraction()})
    assess(doc, provider)
    call = next(c for c in provider.calls if c["schema_name"] == "agreement_extraction")
    assert "lock-in period" in call["user"]                     # rental checklist loaded
    assert "[Clause 6.3 | page 2]" in call["user"]              # clause + page labels
    assert_strict(call["schema"])


def test_merge_rule_and_ai_flags():
    doc = load("rental_agreement.pdf")
    a = assess(doc, ScriptedProvider({"agreement_extraction": _rental_extraction()}))
    flags = {f.clause: f for f in a.flags}
    assert flags["6.3"].source == "rule+ai" and flags["6.3"].severity == "red"
    assert flags["6.3"].reason.startswith("Leaving in the first 6 months")
    assert flags["1.1"].source == "ai" and flags["1.1"].severity == "green"
    assert len(a.top_risks) == 5
    assert a.top_risks[0].clause == "6.3"
    assert all(f.severity != "green" for f in a.top_risks)


def test_assess_without_provider_uses_rules_only():
    a = assess(load("business_loan.pdf"), None)
    assert not a.ai_used and a.extraction is None
    assert a.document_type.value == "loan"
    assert [(f.clause, f.severity) for f in a.top_risks[:3]] == [("2.2", "red"), ("5", "red"), ("7", "red")]
