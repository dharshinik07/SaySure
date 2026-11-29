"""Verification pass: every generated claim is checked against its cited text.

1. Deterministic: the cited clause must be one of the clauses given to the
   model, and every amount-like number in the claim must appear in that clause.
2. Model check (small model): each claim vs. its cited text, supported or not.
Unsupported claims are dropped.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import Clause
from app.privacy.pii import mask
from app.qa.prompts import VERIFY_SYSTEM


class Claim(BaseModel):
    text: str
    source_clause: str


class _Verdict(BaseModel):
    index: int
    supported: bool
    reason: str


class _Verdicts(BaseModel):
    verdicts: list[_Verdict]


# amounts / long numbers: "12,500", "1,50,000", "18076", "18%", "2.5"
_AMOUNT = re.compile(r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d{3,}(?:\.\d+)?|\d+(?:\.\d+)?\s*%")


def numbers_in_text(claim: str, clause_text: str) -> bool:
    plain = clause_text.replace(",", "")
    for n in _AMOUNT.findall(claim):
        key = n.replace(",", "").replace(" ", "")
        if key not in plain.replace(" ", ""):
            return False
    return True


def verify_claims(claims: list[Claim], allowed: list[Clause], provider: Optional[Provider]) -> tuple[list[Claim], list[dict]]:
    by_id = {c.clause_id: c for c in allowed}
    report: list[dict] = []
    kept: list[Claim] = []
    pending: list[Claim] = []
    for cl in claims:
        c = by_id.get(cl.source_clause)
        if c is None:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "cited clause was not in the retrieved text"})
        elif not numbers_in_text(cl.text, f"{c.title or ''} {c.text}"):
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "a number in the claim is not in the cited clause"})
        else:
            pending.append(cl)
    if not pending:
        return kept, report
    if provider is None:  # nothing else to check with
        for cl in pending:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": True, "reason": "deterministic checks only"})
        return pending, report

    items = "\n\n".join(
        f"#{i} CLAIM: {cl.text}\nCITED [Clause {cl.source_clause}]: {by_id[cl.source_clause].title or ''} {by_id[cl.source_clause].text}"
        for i, cl in enumerate(pending)
    )
    out = _Verdicts.model_validate(provider.complete_json(
        VERIFY_SYSTEM, mask(items), strict_schema(_Verdicts), "claim_verification", small=True,
    ))
    verdict = {v.index: v for v in out.verdicts}
    for i, cl in enumerate(pending):
        v = verdict.get(i)
        ok = bool(v and v.supported)
        report.append({"claim": cl.text, "clause": cl.source_clause, "supported": ok,
                       "reason": v.reason if v else "no verdict returned"})
        if ok:
            kept.append(cl)
    return kept, report
