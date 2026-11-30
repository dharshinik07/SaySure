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
# small numbers that matter because of their unit: "2 months", "15 days", "6-month", "36 instalments"
_COUNTED = re.compile(r"(\d+(?:\.\d+)?)\s*-?\s*(?:months?|days?|years?|weeks?|instal+ments?|hours?)\b", re.I)
_ANY_NUMBER = re.compile(r"\d+(?:\.\d+)?")

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if i >= 2}
_SCALES = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "crore": 10_000_000, "crores": 10_000_000}
_NUM_WORD = "|".join(list(_UNITS) + list(_TENS) + list(_SCALES))
_WORD_RUN = re.compile(rf"\b(?:{_NUM_WORD})(?:(?:\s+and\s+|[\s-]+)(?:{_NUM_WORD}))*\b", re.I)


def _words_value(run: str) -> Optional[int]:
    total, current = 0, 0
    for w in re.split(r"[\s-]+", run.lower()):
        if w == "and" or not w:
            continue
        if w in _UNITS:
            current += _UNITS[w]
        elif w in _TENS:
            current += _TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w in _SCALES:
            total += (current or 1) * _SCALES[w]
            current = 0
        else:
            return None
    return total + current


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.4f}".rstrip("0").rstrip(".")


def normalize_numbers(text: str) -> str:
    """Write numbers one way so a correct paraphrase isn't rejected: "two months" -> "2 months",
    "Rs. 1.5 lakh" -> "150000", "18 per cent" -> "18%", "25,000.00" -> "25000", "12,500/-" -> "12500"."""
    t = re.sub(r"(?<=\d),(?=\d)", "", text)                                # Indian and western commas
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr)\b",
               lambda m: _fmt(float(m.group(1)) * (100_000 if m.group(2).lower().startswith("la") else 10_000_000)), t, flags=re.I)
    t = _WORD_RUN.sub(lambda m: _fmt(v) if (v := _words_value(m.group(0))) is not None else m.group(0), t)
    t = re.sub(r"(\d+)\.0+\b", r"\1", t)                                    # 25000.00 -> 25000
    t = re.sub(r"\s*per\s*-?\s*cent\b|\s*percent\b", "%", t, flags=re.I)
    return t


def _numbers(text: str) -> set[str]:
    return {_fmt(float(n)) for n in _ANY_NUMBER.findall(text)}


def _with_derived(have: set[str]) -> set[str]:
    derived = set()
    for n in have:  # the same period said another way: 1 year = 12 months, 2 weeks = 14 days
        x = float(n)
        derived |= {_fmt(x * 12), _fmt(x * 7)}
        if x % 12 == 0:
            derived.add(_fmt(x / 12))
        if x % 7 == 0:
            derived.add(_fmt(x / 7))
    return have | derived


def numbers_in_text(claim: str, clause_text: str, extra: tuple[str, ...] = (), context: str = "") -> bool:
    """Amounts and percentages in the claim must be in the cited text (or the question, or a checked
    calculation). Counted periods ("6 months", "15 days") must be in the cited text or, when given,
    elsewhere in the document (a claim often names the lock-in from the clause next door).
    Numbers are compared by value, however they are written ("two" = "2", "1.5 lakh" = "1,50,000")."""
    have = _with_derived(_numbers(normalize_numbers(clause_text)) | _numbers(normalize_numbers(" ".join(extra))))
    near = have | _with_derived(_numbers(normalize_numbers(context))) if context else have
    c = normalize_numbers(claim)
    return (all(_fmt(float(n.rstrip("%").strip())) in have for n in _AMOUNT.findall(c))
            and all(_fmt(float(n)) in near for n in _COUNTED.findall(c)))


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


_NEG = re.compile(r"\b(not|no|never|without|cannot|can't|won't|don't|doesn't|nor|unless|except)\b", re.I)


def close_to_text(claim: str, cited: str) -> bool:
    """The claim restates the cited text: nearly all its content words are there, and it doesn't add or drop
    a negation or an exception. Such a claim needs no model to confirm it."""
    from app.qa.retrieve import tokens
    words = set(tokens(claim))
    if len(words) < 3:
        return False
    have = set(tokens(cited))
    if len(words & have) / len(words) < 0.85:
        return False
    return bool(_NEG.search(claim)) == bool(_NEG.search(cited))


_REF_PREFIX = re.compile(r"^\s*(?:\[|\()?\s*(?:clause|cl\.?|section|sec\.?|para(?:graph)?|article|art\.?|§|at)\s*", re.I)


def clause_ref(raw: Optional[str], by_id: dict) -> Optional[str]:
    """The clause id a model meant. Real models (seen with Gemini, 30 Nov 2026) cite "Clause 6.2", "§6.2",
    "6.2(a)" or "Section 2" where the schema asks for "6.2"; a correct claim must not be dropped for that."""
    if raw is None:
        return None
    ref = str(raw).strip()
    if ref in by_id:
        return ref
    low = ref.lower().strip(" .:;,[]()")
    for word in ("preamble", "signatures"):
        if word in by_id and (low == word or low in ("opening", "opening section", "the opening") and word == "preamble"):
            return word
    ref = _REF_PREFIX.sub("", ref).strip(" .:;,[]")
    ref = re.sub(r",?\s*(?:p\.|page)\s*\d+.*$", "", ref, flags=re.I).strip(" .:;,[]")
    if ref in by_id:
        return ref
    base = re.sub(r"\s*\([a-z0-9]{1,3}\)\s*$", "", ref, flags=re.I)   # 6.2(a) -> 6.2
    if base in by_id:
        return base
    return str(raw)


def verify_claims(claims: list[Claim], allowed: list[Clause], provider: Optional[Provider],
                  question: str = "", trust_close: bool = False) -> tuple[list[Claim], list[dict]]:
    """trust_close: accept claims that closely restate their clause without asking the model (used for the
    briefing, to save a request on free tiers). Answers to questions are always checked in full."""
    by_id = {c.clause_id: c for c in allowed}
    report: list[dict] = []
    kept: list[Claim] = []
    pending: list[Claim] = []
    asked = tuple(re.findall(r"\d[\d,]*(?:\.\d+)?", normalize_numbers(question)))
    doc_text = " ".join(f"{c.title or ''} {c.text}" for c in allowed)
    for cl in claims:
        cl.source_clause = clause_ref(cl.source_clause, by_id)
        cl.also_clauses = [clause_ref(x, by_id) for x in cl.also_clauses]
        cl.also_clauses = [x for x in cl.also_clauses if x in by_id and x != cl.source_clause][:3]
        c = by_id.get(cl.source_clause)
        calc = check_calculation(cl.calculation)
        if c is None:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "cited clause is not in the document"})
        elif calc is None:
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": f"the calculation does not add up: {cl.calculation}"})
        elif not numbers_in_text(cl.text, " ".join(f"{by_id[i].title or ''} {by_id[i].text}" for i in cl.cited() if i in by_id),
                                 asked + tuple(calc), doc_text):
            report.append({"claim": cl.text, "clause": cl.source_clause, "supported": False, "reason": "a number in the claim is not in the cited clauses"})
        else:
            pending.append(cl)
    if trust_close and pending:
        rest = []
        for cl in pending:
            if not cl.calculation and close_to_text(cl.text, _cited_text(cl, by_id)):
                kept.append(cl)
                report.append({"claim": cl.text, "clause": cl.source_clause, "supported": True,
                               "reason": "restates the cited text"})
            else:
                rest.append(cl)
        pending = rest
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
