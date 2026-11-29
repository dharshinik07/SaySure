"""V2: compare two versions of an agreement and say what changed.

Clauses are matched by number (or by section title for unnumbered documents).
For a changed clause, changed amounts and periods are paired up so SaySure can
say "Rs. 12,500 became Rs. 14,000" instead of only "the wording changed".
Risk flags are re-checked on the new version, so a clause that became risky
is called out.
"""
from __future__ import annotations

import difflib
import re
from typing import Optional

from pydantic import BaseModel, Field

from app.analysis.rules import rule_flags
from app.models.schemas import Clause, IngestedDocument

_VALUE = re.compile(
    r"(?:Rs\.?|INR|₹)\s?\d(?:[\d,]*\d)?(?:\.\d+)?"
    r"|\b\d+(?:\.\d+)?\s?%"
    r"|\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?:days?|weeks?|months?|years?)\b",
    re.I)


class Change(BaseModel):
    kind: str                                # changed | added | removed
    clause: str
    title: Optional[str] = None
    label: str = "Clause"
    old_text: Optional[str] = None
    new_text: Optional[str] = None
    old_page: Optional[int] = None
    new_page: Optional[int] = None
    values: list[tuple[str, str]] = Field(default_factory=list)   # (old, new)
    new_risk: Optional[str] = None           # severity if the new clause is flagged
    say: str


class Comparison(BaseModel):
    old_name: str
    new_name: str
    changes: list[Change]
    say: list[str]


def _key(c: Clause) -> str:
    return c.clause_id if c.label == "Clause" else (c.title or c.clause_id).lower()


def _values(text: str) -> list[str]:
    return [m.group(0) for m in _VALUE.finditer(text)]


def _name(c: Clause) -> str:
    return c.name if c.clause_id != "preamble" else "The opening section"


def compare(old: IngestedDocument, new: IngestedDocument) -> Comparison:
    olds = {_key(c): c for c in old.clauses if c.text}
    news = {_key(c): c for c in new.clauses if c.text}
    new_flags = {f["clause"]: f for f in rule_flags(new.clauses)}
    old_flags = {f["clause"]: f for f in rule_flags(old.clauses)}
    changes: list[Change] = []
    order = [_key(c) for c in new.clauses if c.text] + [k for k in olds if k not in news]
    for k in order:
        o, n = olds.get(k), news.get(k)
        if o and n:
            if " ".join(o.text.split()) == " ".join(n.text.split()):
                continue
            if difflib.SequenceMatcher(None, o.text, n.text).ratio() > 0.995:
                continue
            ov, nv = _values(o.text), _values(n.text)
            gone = [v for v in ov if v not in nv]
            came = [v for v in nv if v not in ov]
            pairs = list(zip(gone, came))
            if pairs:
                say = f"{_name(n)}: " + "; ".join(f"{a} became {b}" for a, b in pairs) + "."
            else:
                say = f"{_name(n)}: the wording changed."
            risk = None
            if n.clause_id in new_flags and (n.clause_id not in old_flags or
                                             new_flags[n.clause_id]["severity"] != old_flags[n.clause_id]["severity"]):
                risk = new_flags[n.clause_id]["severity"]
            changes.append(Change(kind="changed", clause=n.clause_id, title=n.title, label=n.label, old_text=o.text,
                                  new_text=n.text, old_page=o.page_start, new_page=n.page_start, values=pairs,
                                  new_risk=risk, say=say))
        elif n:
            first = n.text.split(". ")[0].rstrip(".") + "."
            risk = new_flags.get(n.clause_id, {}).get("severity")
            changes.append(Change(kind="added", clause=n.clause_id, title=n.title, label=n.label, new_text=n.text,
                                  new_page=n.page_start, new_risk=risk, say=f"New {_name(n).lower()}: {first}"))
        elif o:
            changes.append(Change(kind="removed", clause=o.clause_id, title=o.title, label=o.label, old_text=o.text,
                                  old_page=o.page_start, say=f"{_name(o)} was removed. It said: {o.text.split('. ')[0].rstrip('.')}."))
    if not changes:
        say = ["I didn't find any changes between the two versions."]
    else:
        n = len(changes)
        say = [f"{n} thing{'s' if n != 1 else ''} changed in the new version."] + [c.say for c in changes]
        risky = [c for c in changes if c.new_risk == "red"]
        if risky:
            say.append("Look carefully at " + ", ".join(f"{c.label.lower()} {c.clause}" for c in risky) +
                       ": the new wording is marked red.")
    return Comparison(old_name=old.filename, new_name=new.filename, changes=changes, say=say)
