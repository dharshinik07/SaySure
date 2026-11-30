"""Risk assessment: rule-based checks + LLM reasoning, merged per clause."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.analysis.classify import classify
from app.analysis.extract import extract
from app.analysis.rules import ESCALATE_MONEY_RS, parse_amounts, rule_flags
from app.llm import Provider
from app.models.schemas import DocumentType, Extraction, IngestedDocument

_RANK = {"red": 3, "amber": 2, "green": 1}
TOP_N = 5


class RiskFlag(BaseModel):
    clause: str
    page: int
    clause_title: Optional[str] = None
    severity: str
    reason: str
    source: str = Field(..., description="rule | ai | rule+ai")
    escalate: bool = False  # show the "talk to a lawyer" prompt
    rules: list[str] = Field(default_factory=list)  # rule keys that found this (for personalisation)
    personal: bool = False  # reason rewritten for the user's role
    ask: list[str] = Field(default_factory=list)  # questions the user could ask the other party


class Analysis(BaseModel):
    document_type: DocumentType
    ai_used: bool
    extraction: Optional[Extraction] = None
    flags: list[RiskFlag] = Field(default_factory=list)       # all flags, document order
    top_risks: list[RiskFlag] = Field(default_factory=list)   # top 5 by severity
    warnings: list[str] = Field(default_factory=list)


def merge_flags(doc: IngestedDocument, rules: list[dict], ex: Optional[Extraction]) -> list[RiskFlag]:
    by_clause: dict[str, RiskFlag] = {}
    clause = {c.clause_id: c for c in doc.clauses}
    for f in rules:
        by_clause[f["clause"]] = RiskFlag(
            clause=f["clause"], page=f["page"], clause_title=clause[f["clause"]].title,
            severity=f["severity"], reason=f["reason"], source="rule", escalate=f["escalate"],
            rules=f["rules"],
        )
    if ex is not None:
        for f in ex.red_flags:
            c = clause[f.clause]
            esc = any(a >= ESCALATE_MONEY_RS for a in parse_amounts(c.text))
            if f.clause in by_clause:
                cur = by_clause[f.clause]
                cur.source = "rule+ai"
                cur.reason = f.reason  # model reason is clause-specific; rule tagged it too
                if _RANK[f.severity.value] > _RANK[cur.severity]:
                    cur.severity = f.severity.value
                cur.escalate = cur.escalate or esc
            else:
                from app.analysis.rules import topic_keys
                by_clause[f.clause] = RiskFlag(
                    clause=f.clause, page=c.page_start, clause_title=c.title,
                    severity=f.severity.value, reason=f.reason, source="ai", escalate=esc,
                    rules=topic_keys(f"{c.title or ''} {c.text} {f.reason}"),  # so a role can re-rate it
                )
    from app.analysis.ask_questions import questions_for
    for f in by_clause.values():
        f.ask = questions_for(f.rules)
    order = {c.clause_id: i for i, c in enumerate(doc.clauses)}
    return sorted(by_clause.values(), key=lambda f: order[f.clause])


def top_risks(flags: list[RiskFlag], n: int = TOP_N) -> list[RiskFlag]:
    risky = [f for f in flags if f.severity != "green"]
    return sorted(risky, key=lambda f: -_RANK[f.severity])[:n]  # stable: keeps document order within a severity


def assess(doc: IngestedDocument, provider: Optional[Provider]) -> Analysis:
    from app.analysis.genre import is_agreement
    agreement = is_agreement(doc)
    # Keywords only: with AI on, the extraction below returns the type anyway, so no separate call is
    # spent on it (free tiers allow only a few requests a minute).
    dtype = classify(doc, None)
    rules = rule_flags(doc.clauses) if agreement else []   # contract risk checks only make sense on agreements
    ex, warnings = None, []
    if provider is not None and agreement:
        ex, warnings = extract(doc, dtype, provider)
        dtype = ex.document_type if ex.document_type != DocumentType.other else dtype
    flags = merge_flags(doc, rules, ex)
    return Analysis(document_type=dtype, ai_used=ex is not None, extraction=ex,
                    flags=flags, top_risks=top_risks(flags), warnings=warnings)
