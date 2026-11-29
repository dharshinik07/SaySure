"""Obligations timeline (Step 6): what each party must do, grouped as
recurring, fixed dates, and 'if something happens'. Built only from grounded
extraction items, each with its clause. (Reminder/calendar export is outside
the hackathon cut.)"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from app.models.schemas import Extraction, IngestedDocument

_RECURRING = re.compile(r"\b(every|each|monthly|per (month|year|week|day)|annual(ly)?|yearly|weekly|daily|instalments?)\b", re.I)
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(\d{4})\b", re.I)


class TimelineItem(BaseModel):
    who: str
    what: str
    when: Optional[str] = None
    amount: Optional[str] = None
    penalty: Optional[str] = None
    clause: str
    page: int
    sort_date: Optional[str] = None


class Timeline(BaseModel):
    recurring: list[TimelineItem] = Field(default_factory=list)
    dated: list[TimelineItem] = Field(default_factory=list)
    triggers: list[TimelineItem] = Field(default_factory=list)


def _parse_date(s: str) -> Optional[date]:
    m = _ISO.search(s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _DMY.search(s)
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).lower()[:3]], int(m.group(1)))
        except ValueError:
            return None
    return None


def build_timeline(ex: Optional[Extraction], doc: IngestedDocument) -> Optional[Timeline]:
    if ex is None:
        return None
    page = {c.clause_id: c.page_start for c in doc.clauses}
    items: list[TimelineItem] = []
    seen: set[tuple[str, str]] = set()

    for o in ex.obligations:
        items.append(TimelineItem(who=o.party, what=o.action, when=o.due_date_or_trigger,
                                  amount=o.amount.raw_text if o.amount else None, penalty=o.penalty,
                                  clause=o.source_clause, page=page[o.source_clause]))
        seen.add((o.source_clause, (o.amount.raw_text if o.amount else "")))
    for p in ex.payment_terms:  # payments not already listed as obligations
        key = (p.source_clause, p.amount.raw_text if p.amount else "")
        if key in seen:
            continue
        items.append(TimelineItem(who="You", what=p.description, when=p.frequency_or_due,
                                  amount=p.amount.raw_text if p.amount else None,
                                  clause=p.source_clause, page=page[p.source_clause]))

    return group(items)


def group(items: list[TimelineItem]) -> Timeline:
    tl = Timeline()
    for it in items:
        when = it.when or ""
        d = _parse_date(when)
        if _RECURRING.search(when) or _RECURRING.search(it.what):
            tl.recurring.append(it)
        elif d is not None:
            it.sort_date = d.isoformat()
            tl.dated.append(it)
        else:
            tl.triggers.append(it)
    tl.dated.sort(key=lambda i: i.sort_date or "")
    return tl


# ---- Basic mode (no API key): obligations taken from the agreement's own sentences ----
_MONEY = re.compile(r"(?:rs\.?|inr|₹)\s*\d(?:[\d,]*\d)?(?:\.\d+)?", re.I)
_OBLIG = re.compile(r"\b(shall|must|will|agrees? to|is required to)\b[^.]*\b(pay|repay|return|refund|recover|serve|give|hand over|deduct|forfeit)", re.I)
_WHEN = re.compile(r"(on or before the \d+\w*[^,.;]*|by the \d+\w* of [^,.;]*|every month|each month|per month|monthly|per day[^,.;]*|within \d+ days[^,.;]*|\d+ monthly instalments|on the last working day[^,.;]*|due on the \d+\w*[^,.;]*)", re.I)


def build_basic_timeline(doc: IngestedDocument) -> Timeline:
    from app.qa.basic import split_sentences  # local import avoids a cycle
    items: list[TimelineItem] = []
    for c in doc.clauses:
        if not c.text or c.clause_id == "preamble":
            continue
        for s in split_sentences(c.text):
            money = _MONEY.search(s)
            if not (_OBLIG.search(s) or (money and re.search(r"\b(pay|rent|stipend|instalment|charge|fee)", s, re.I))):
                continue
            when = _WHEN.search(s)
            # The sentence itself names who must act, so nothing is guessed here.
            items.append(TimelineItem(who="", what=s,
                                      when=when.group(1).strip() if when else None,
                                      amount=money.group(0) if money else None,
                                      clause=c.clause_id, page=c.page_start))
    return group(items)
