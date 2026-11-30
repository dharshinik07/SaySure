"""Rule-based red-flag checks (the "rules" half of "rules + LLM").

Each rule reads the actual clause text and cites it. Rules never decide
whether to sign; they point at clauses worth understanding.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.schemas import Clause, Severity

ESCALATE_MONEY_RS = 100_000  # "large money" -> suggest a lawyer


@dataclass(frozen=True)
class Rule:
    key: str
    pattern: re.Pattern
    severity: Severity
    reason: str
    escalate: bool = False


def _r(p: str) -> re.Pattern:
    return re.compile(p, re.IGNORECASE)


RULES: list[Rule] = [
    Rule("personal_guarantee", _r(r"personal(ly)?\s+guarant|guarantor"), Severity.red,
         "Someone becomes personally responsible for paying if the main party does not.", True),
    Rule("forfeit", _r(r"forfeit"), Severity.red,
         "Money you paid can be kept by the other side if a condition is not met."),
    Rule("liquidated_damages", _r(r"liquidated damages|service bond|bond amount"), Severity.red,
         "You may have to pay a fixed amount if you leave before a set period.", True),
    Rule("unilateral_change", _r(r"(may|can|reserves the right to)\s+(revise|change|modify|amend|increase)[^.]{0,60}\b(at any time|from time to time|sole discretion)"), Severity.red,
         "The other side can change an important term on its own."),
    Rule("ip_outside_hours", _r(r"(outside (office|working) hours|whether or not during working hours)"), Severity.red,
         "Things you create even in your own time may belong to them."),
    Rule("waiver", _r(r"waive[sd]?\b[^.]{0,40}\bright|class action waiver"), Severity.red,
         "You give up a right you would normally have.", True),
    Rule("property_transfer", _r(r"(transfer|assign|convey)[^.]{0,40}\b(title|ownership)[^.]{0,30}\b(property|land|flat|house)"), Severity.red,
         "This involves transferring ownership of property.", True),
    Rule("lock_in", _r(r"lock[- ]?in"), Severity.amber,
         "There is a minimum period; leaving earlier can cost you."),
    Rule("auto_renewal", _r(r"renew(s|ed)?\s+automatically|auto[- ]?renew"), Severity.amber,
         "It continues by itself unless someone gives notice in time."),
    Rule("late_fee", _r(r"late fee|penal interest|late payment charge|per day (after|of delay)"), Severity.amber,
         "Paying late adds extra charges."),
    Rule("increase", _r(r"(increase[sd]?|escalat\w+)\s+(by\s+)?\d+(\.\d+)?\s*%"), Severity.amber,
         "The amount goes up by a fixed percentage later."),
    Rule("prepayment", _r(r"prepayment[^.]{0,60}(charge|fee|penalt)"), Severity.amber,
         "Paying off early costs extra."),
    Rule("recovery", _r(r"\b(recover(ed|y)?|deduct(ed|ion)s?)\b"), Severity.amber,
         "Money can be recovered or deducted from what you are owed."),
    Rule("hypothecation", _r(r"hypothecat|mortgag|lien"), Severity.amber,
         "Your goods or property are pledged as security for the loan."),
    Rule("recall", _r(r"recall the (entire|whole|full)|accelerat\w+ the loan|entire (loan|amount) (shall )?become[s]? due"), Severity.red,
         "The whole amount can be demanded at once if you default.", True),
    Rule("arbitration", _r(r"arbitrat|exclusive jurisdiction|courts of [A-Z]\w+ alone"), Severity.amber,
         "Disputes must go through a specific process or place."),
    Rule("data_sharing", _r(r"(share|disclose|sell)[^.]{0,40}(personal (data|information)|your (data|information))"), Severity.amber,
         "Your personal information can be shared with others."),
    Rule("indemnity", _r(r"indemnif"), Severity.amber,
         "You may have to cover the other side's losses."),
]

_MONEY = re.compile(r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)


def parse_amounts(text: str) -> list[float]:
    out = []
    for m in _MONEY.finditer(text):
        try:
            out.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return out


_RANK = {Severity.red: 3, Severity.amber: 2, Severity.green: 1}


def check_clause(c: Clause) -> list[tuple[Rule, str]]:
    text = f"{c.title or ''} {c.text}"
    return [(rule, rule.reason) for rule in RULES if rule.pattern.search(text)]


# Topics a clause is about, for personalising flags the AI found (no rule fired, but the subject is known)
_TOPICS = {
    "lock_in": r"lock[- ]?in|minimum (?:period|term|stay)",
    "forfeit": r"forfeit|lose[sd]? (?:the|your|his|her)? ?deposit",
    "liquidated_damages": r"liquidated damages|service bond|bond amount|bond period",
    "unilateral_change": r"(?:revise|change|modify|amend|increase)[^.]{0,60}(?:at any time|sole discretion|without (?:notice|consent))",
    "ip_outside_hours": r"intellectual property|inventions?|outside (?:office|working) hours",
    "waiver": r"\bwaive",
    "auto_renewal": r"renew",
    "late_fee": r"late|overdue|penal interest|delay",
    "increase": r"increase|escalat",
    "prepayment": r"prepay|foreclos",
    "recovery": r"recover|deduct",
    "hypothecation": r"hypothecat|mortgag|lien|pledge",
    "recall": r"recall|accelerat|become[s]? (?:immediately )?due",
    "arbitration": r"arbitrat|jurisdiction|dispute",
    "data_sharing": r"personal (?:data|information)|share[^.]{0,30}(?:data|information)|privacy",
    "indemnity": r"indemnif|hold harmless",
    "personal_guarantee": r"guarant",
}


def topic_keys(text: str) -> list[str]:
    """Rule keys whose subject a clause is about (looser than the rules themselves)."""
    return [k for k, p in _TOPICS.items() if re.search(p, text or "", re.IGNORECASE)]


def rule_flags(clauses: list[Clause]) -> list[dict]:
    """One flag per clause (highest severity wins; reasons combined, max 2)."""
    flags = []
    for c in clauses:
        if not c.text.strip():  # heading-only clause; its sub-clauses carry the content
            continue
        hits = check_clause(c)
        if not hits:
            continue
        hits.sort(key=lambda h: _RANK[h[0].severity], reverse=True)
        sev = hits[0][0].severity
        reasons = [h[1] for h in hits if h[0].severity == sev][:2]
        escalate = any(h[0].escalate for h in hits) or any(a >= ESCALATE_MONEY_RS for a in parse_amounts(c.text))
        flags.append({
            "clause": c.clause_id, "page": c.page_start, "severity": sev.value,
            "reason": " ".join(reasons), "source": "rule", "escalate": escalate,
            "rules": [h[0].key for h in hits],
        })
    return flags
