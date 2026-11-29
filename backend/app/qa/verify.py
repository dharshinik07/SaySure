"""Verification pass: every generated claim is checked against its cited text.

1. Deterministic: every cited clause must exist; any calculation is re-done here in Python; every
   amount-like number in the claim must appear in a cited clause, in the user's question, or as the
   checked result of the calculation.
2. Model check (small model): each claim vs. its cited text: stated there, or a correct application
   of it to facts the user gave. Unsupported claims are dropped.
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
    also_clauses: list[str] = []          # other clauses the claim combines (e.g. lock-in + forfeiture)
    calculation: Optional[str] = None     # e.g. "12,500 x 2 = 25,000"; re-checked before it is spoken

    def cited(self) -> list[str]:
        return [self.source_clause] + [c for c in self.also_clauses if c != self.source_clause][:3]


class _Verdict(BaseModel):
    index: int
    supported: bool
    reason: str


class _Verdicts(BaseModel):
    verdicts: list[_Verdict]


# amounts / long numbers: "12,500", "1,50,000", "18076", "18%", "2.5"
_AMOUNT = re.compile(r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d{3,}(?:\.\d+)?|\d+(?:\.\d+)?\s*%")


def numbers_in_text(claim: str, clause_text: str, extra: tuple[str, ...] = ()) -> bool:
    plain = clause_text.replace(",", "").replace(" ", "")
    ok = {e.replace(",", "") for e in extra}
    for n in _AMOUNT.findall(claim):
        key = n.replace(",", "").replace(" ", "")
        if key not in plain and key not in ok and key.rstrip("%") not in ok:
            return False
    return True


_CALC_OK = re.compile(r"^[\d\s,.+\-*/()x×÷%]+$")


def check_calculation(calc: Optional[str]) -> Optional[list[str]]:
    """Re-do 'expression = result' in Python. Returns the checked numbers, or None if it is wrong.
    Several steps may be separated by ';'."""
    if not calc or not calc.strip():
        return []
    numbers: list[str] = []
    for step in re.split(r";|\n", calc):
        step = step.strip()
        if not step:
            continue
        if step.count("=") != 1:
            return None
        left, right = (x.strip() for x in step.split("="))
        expr = left.lower().replace(" of ", " * ").replace("×", "*").replace("x", "*").replace("÷", "/").replace(",", "")
        expr = re.sub(r"(rs\.?|inr|₹|rupees?|months?|days?|years?|weeks?)", "", expr).strip()
        want_txt = re.sub(r"[^\d.]", "", right.replace(",", ""))
        if not want_txt or not _CALC_OK.match(expr) or "**" in expr:
            return None
        expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)
        try:
            got = eval(expr, {"__builtins__": {}}, {})  # only digits and + - * / ( ) reach here
            want = float(want_txt)
        except Exception:
            return None
        if abs(float(got) - want) > max(0.01, abs(want) * 0.005):
            return None
        numbers += re.findall(r"\d+(?:\.\d+)?", expr) + [want_txt, want_txt.rstrip("0").rstrip(".") if "." in want_txt else want_txt]
    return numbers


def _cited_text(cl: Claim, by_id: dict) -> str:
    return "\n".join(f"[Clause {i}] {by_id[i].title or ''} {by_id[i].text}" for i in cl.cited() if i in by_id)


def verify_claims(claims: list[Claim], allowed: list[Clause], provider: Optional[Provider],
                  question: str = "") -> tuple[list[Claim], list[dict]]:
    by_id = {c.clause_id: c for c in allowed}
    report: list[dict] = []
    kept: list[Claim] = []
    pending: list[Claim] = []
    asked = tuple(re.findall(r"\d[\d,]*(?:\.\d+)?", question))
    for cl in claims:
        cl.also_clauses = [x for x in cl.also_clauses if x in by_id and x != cl.source_clause][:3]
        c = by_id.get(cl.source_clause)
        calc = check_calculation(cl.calculation)
        if c is None:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "cited clause is not in the document"})
        elif calc is None:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": f"the calculation does not add up: {cl.calculation}"})
        elif not numbers_in_text(cl.text, " ".join(f"{by_id[i].title or ''} {by_id[i].text}" for i in cl.cited() if i in by_id),
                                 asked + tuple(calc)):
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "a number in the claim is not in the cited clauses"})
        else:
            pending.append(cl)
    if not pending:
        return kept, report
    if provider is None:  # nothing else to check with
        for cl in pending:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": True, "reason": "deterministic checks only"})
        return pending, report

    items = (f"USER'S QUESTION (facts the user gave may be applied): {question}\n\n" if question else "") + "\n\n".join(
        f"#{i} CLAIM: {cl.text}" + (f"\nCALCULATION (already checked): {cl.calculation}" if cl.calculation else "")
        + f"\nCITED TEXT:\n{_cited_text(cl, by_id)}"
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
