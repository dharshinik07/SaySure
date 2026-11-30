"""Structured extraction with the Appendix A schema, then grounding checks.

The model's output is never trusted blindly:
- every source_clause must exist in the document, otherwise the item is dropped;
- every amount's raw_text must appear in its cited clause and its value must
  match the number written there (G7), otherwise the amount is removed.
"""
from __future__ import annotations

import re
from typing import Optional

from app.analysis.classify import CHECKLISTS
from app.analysis.context import clauses_context
from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import DocumentType, Extraction, IngestedDocument, Money

SYSTEM = """You extract facts from ONE agreement for SaySure, a tool that explains agreements to ordinary people in India.
Rules:
- Use ONLY the document text provided. Never use outside knowledge to state what the document says.
- Every source_clause / clause value must be a clause id exactly as shown in the [Clause X | page N] labels (for example "6.3" or "preamble").
- For amounts, copy raw_text exactly as written in that clause (for example "Rs. 1,50,000") and give its numeric value (150000). Currency INR unless stated.
- If something is not in the document, use null or an empty list. Never guess or invent clauses, numbers or dates.
- effective_date as YYYY-MM-DD only if the document states it, else null.
- red_flags: clauses an ordinary signer should understand before agreeing (penalties, lock-in, auto-renewal, forfeiture, guarantees, one-sided changes, data sharing, waivers). severity red = could cost a lot or remove a right; amber = worth knowing; green = protects the user or is standard. reason: one short plain-English line, no legal jargon, no advice to sign or not sign.
- Text like [PHONE_1] is masked personal data; keep it masked."""


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _digits(s: str) -> str:
    return re.sub(r"[^\d.]", "", s)


def money_matches_clause(m: Money, clause_text: str) -> bool:
    """raw_text appears in the clause, and value equals the number written."""
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    if norm(m.raw_text) not in norm(clause_text):
        # tolerate "Rs." vs "Rs" vs "₹" differences: compare the number itself
        nums_in_raw = _NUM.findall(m.raw_text)
        if not nums_in_raw or nums_in_raw[0] not in clause_text:
            return False
    nums = _NUM.findall(m.raw_text)
    if not nums:
        return False
    try:
        return abs(float(nums[0].replace(",", "")) - float(m.value)) < 0.005
    except ValueError:
        return False


def ground(ex: Extraction, doc: IngestedDocument) -> tuple[Extraction, list[str]]:
    warnings: list[str] = []
    ids = {c.clause_id for c in doc.clauses}
    text_of = {c.clause_id: f"{c.title or ''} {c.text}" for c in doc.clauses}

    def ok_clause(cid: Optional[str], what: str) -> bool:
        if cid in ids:
            return True
        warnings.append(f"Removed {what}: it cited clause '{cid}', which is not in the document.")
        return False

    def fix_money(m: Optional[Money], cid: str, what: str) -> Optional[Money]:
        if m is None:
            return None
        if money_matches_clause(m, text_of.get(cid, "")):
            return m
        warnings.append(f"Removed an amount for {what}: '{m.raw_text}' could not be confirmed in Clause {cid}.")
        return None

    ex.parties = [p for p in ex.parties if ok_clause(p.source_clause, f"party {p.name}")]
    for p in ex.payment_terms:
        if p.source_clause in ids:
            p.amount = fix_money(p.amount, p.source_clause, p.description)
    ex.payment_terms = [p for p in ex.payment_terms if ok_clause(p.source_clause, "a payment term")]
    for o in ex.obligations:
        if o.source_clause in ids:
            o.amount = fix_money(o.amount, o.source_clause, o.action)
    ex.obligations = [o for o in ex.obligations if ok_clause(o.source_clause, "an obligation")]
    for p in ex.penalties:
        if p.source_clause in ids:
            p.amount = fix_money(p.amount, p.source_clause, p.description)
    ex.penalties = [p for p in ex.penalties if ok_clause(p.source_clause, "a penalty")]
    for field in ("term", "termination_and_renewal", "lock_in", "data_and_privacy", "dispute_resolution"):
        v = getattr(ex, field)
        if v is not None and not ok_clause(v.source_clause, field.replace("_", " ")):
            setattr(ex, field, None)
    ex.red_flags = [f for f in ex.red_flags if ok_clause(f.clause, "a risk flag")]
    return ex, warnings


def _clause_refs(obj, by_id: dict):
    """Models write "Clause 6.3" where the schema asks for "6.3": map every clause field to a real id."""
    from app.qa.verify import clause_ref
    if isinstance(obj, dict):
        return {k: (clause_ref(v, by_id) if k in ("clause", "source_clause", "clause_id") and isinstance(v, str)
                    else _clause_refs(v, by_id)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clause_refs(x, by_id) for x in obj]
    return obj


def extract(doc: IngestedDocument, dtype: DocumentType, provider: Provider) -> tuple[Extraction, list[str]]:
    checklist = "\n".join(f"- {item}" for item in CHECKLISTS[dtype])
    user = (
        f"Detected document type: {dtype.value}\n"
        f"Important clauses to look for in this type of document:\n{checklist}\n\n"
        f"DOCUMENT:\n{clauses_context(doc.clauses)}"
    )
    raw = provider.complete_json(SYSTEM, user, strict_schema(Extraction), "agreement_extraction")
    ex = Extraction.model_validate(_clause_refs(raw, {c.clause_id: c for c in doc.clauses}))
    return ground(ex, doc)
