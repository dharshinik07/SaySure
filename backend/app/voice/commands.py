"""Voice navigation for documents (G10). Works without AI.

  "skip to payment terms"   "go to the deposit section"   "what about termination?"
  "read clause 9 slowly"    "clause 6.3"                  "go back"   "next clause"
  "repeat that"             "slower"                      "stop"
"""
from __future__ import annotations

import re
from typing import Optional

from app.models.schemas import Clause, IngestedDocument

TOPICS: dict[str, list[str]] = {
    "payment": ["payment", "rent", "stipend", "salary", "repayment", "instalment", "installment", "fee", "premium", "emi"],
    "deposit": ["deposit", "security deposit", "advance"],
    "termination": ["termination", "terminate", "notice", "ending", "end", "cancel", "exit", "lock-in"],
    "lock-in": ["lock-in", "lock in", "minimum period"],
    "renewal": ["renewal", "renew", "term", "duration", "period"],
    "penalty": ["penalty", "penalties", "late fee", "penal", "forfeit", "damages", "default"],
    "interest": ["interest", "rate"],
    "dispute": ["dispute", "arbitration", "jurisdiction", "court"],
    "guarantee": ["guarantee", "guarantor"],
    "security": ["security", "hypothecation", "collateral"],
    "maintenance": ["maintenance", "repairs", "utilities", "electricity"],
    "confidentiality": ["confidentiality", "intellectual property", "ip", "ownership"],
    "privacy": ["privacy", "data", "personal information"],
    "prepayment": ["prepayment", "pay off early", "foreclosure"],
    "bond": ["bond", "service bond", "minimum service"],
    "premises": ["premises", "property", "room", "flat"],
    "position": ["position", "role", "job", "designation"],
}

_CLAUSE = re.compile(r"\b(?:clause|section|article|para(?:graph)?)\s+(\d{1,2}(?:\.\d{1,2}){0,3})\b", re.I)
_BARE_CLAUSE = re.compile(r"^(?:read\s+|go to\s+|open\s+|show\s+)?(?:clause|section)\s+(\d{1,2}(?:\.\d{1,2}){0,3})\s*[.?!]*$", re.I)
_SLOW = re.compile(r"\b(slow(ly)?|slower)\b", re.I)
_NAV = re.compile(r"^(?:please\s+)?(?:skip|go|jump|take me|move|navigate|show me|open|read)\s*(?:to|me)?\s+(?:the\s+)?(.+?)(?:\s+(?:terms?|section|part|clauses?|bit))?\s*[.?!]*$", re.I)
_WHAT_ABOUT = re.compile(r"^(?:and\s+)?what about\s+(?:the\s+)?(.+?)(?:\s+(?:terms?|section|part|clauses?))?\s*[?.!]*$", re.I)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip(" .?!,")


def find_topic_clause(phrase: str, doc: IngestedDocument) -> Optional[Clause]:
    phrase = _norm(phrase)
    words = set(TOPICS.get(phrase, []))
    for topic, syns in TOPICS.items():
        if phrase == topic or phrase in syns or any(s == phrase for s in syns):
            words |= set(syns) | {topic}
    if not words:
        words = {phrase}
    # 1) a clause title that names the topic (top-level preferred)
    for c in sorted(doc.clauses, key=lambda c: (c.parent_id is not None, doc.clauses.index(c))):
        t = (c.title or "").lower()
        if t and any(re.search(rf"\b{re.escape(w)}", t) for w in words):
            return c
    # 2) the first clause whose text uses the words
    for c in doc.clauses:
        if c.clause_id != "preamble" and any(re.search(rf"\b{re.escape(w)}", c.text.lower()) for w in words):
            return c
    return None


def clause_reading(c: Clause, doc: IngestedDocument, limit: int = 1200, lang: str = "en") -> str:
    """What to say when reading a clause aloud. Heading-only clauses read their sub-clauses."""
    from app import i18n
    from app.privacy.speech import speakable
    name = i18n.ref(c, lang) + (f", {c.title}" if c.title and c.clause_id not in ("preamble", "signatures") else "")
    body = c.text
    if not body:
        kids = [k for k in doc.clauses if k.parent_id == c.clause_id]
        body = " ".join(f"{i18n.ref(k, lang)}: {k.text}" for k in kids)
    return speakable(f"{name}. {body}")[:limit]


def parse_command(text: str, doc: IngestedDocument, current: Optional[str], history: list[str],
                  lang: str = "en") -> Optional[dict]:
    from app import i18n
    from app.voice.normalize import canonical_command
    t = _norm(canonical_command(text))
    slow = bool(_SLOW.search(t))

    if t in {"stop", "stop talking", "be quiet", "quiet", "pause", "shh"}:
        return {"kind": "control", "action": "stop"}
    if re.search(r"\b(quiz me|test me|check my understanding|ask me (some )?questions|comprehension check)\b", t):
        return {"kind": "control", "action": "quiz"}
    if re.search(r"\b(every|each|all(?: the)?) (clause|clauses|section|sections|part|parts|point|points)\b|\bwalk me through\b|"
                 r"\bgo through (?:it|everything|the whole|the entire|all)\b|\b(?:read|explain) (?:the )?(?:whole|entire|full) (?:thing|document|agreement)\b|"
                 r"\bexplain everything\b|\bdon'?t (?:skip|miss) anything\b", t):
        return {"kind": "control", "action": "walkthrough"}
    if t in {"repeat", "repeat that", "say that again", "again", "pardon", "what did you say"}:
        return {"kind": "control", "action": "repeat"}
    if t in {"slower", "slowly", "read slowly", "say it slowly", "slow down", "read that slowly", "more slowly"}:
        if current:
            c = doc.clause(current)
            return _nav(c, doc, read=True, slow=True, history=history, current=current, push=False, lang=lang)
        return {"kind": "control", "action": "repeat", "slow": True}
    if t in {"go back", "back", "previous", "previous clause", "go back please"}:
        if not history:
            return {"kind": "message", "spoken": i18n.t("nowhere_back", lang)}
        prev = history.pop()
        return _nav(doc.clause(prev), doc, read=True, slow=False, history=history, current=current, push=False, lang=lang)
    if t in {"next", "next clause", "go on", "continue", "next one"}:
        ids = [c.clause_id for c in doc.clauses]
        i = ids.index(current) + 1 if current in ids else 0
        if i >= len(ids):
            return {"kind": "message", "spoken": i18n.t("last_clause", lang)}
        return _nav(doc.clauses[i], doc, read=True, slow=slow, history=history, current=current, lang=lang)

    m = _BARE_CLAUSE.match(t) or (_CLAUSE.search(t) if re.match(r"^(read|go to|open|show|skip to|jump to)\b", t) else None)
    if m:
        c = doc.clause(m.group(1))
        if c is None:
            lbl = next((x.label for x in doc.clauses if x.clause_id not in ("preamble", "signatures")), "Clause")
            word = lbl.lower() if i18n.norm(lang) == "en" else i18n.label(lbl, lang)
            return {"kind": "message", "spoken": i18n.t("no_such_clause", lang, word=word, id=m.group(1))}
        return _nav(c, doc, read=True, slow=slow, history=history, current=current, lang=lang)

    for pat in (_NAV, _WHAT_ABOUT):
        m = pat.match(t)
        if m:
            phrase = _SLOW.sub("", m.group(1)).strip()
            phrase = re.sub(r"\b(the|section|part|terms?|clauses?)\b", "", phrase).strip()
            if not phrase:
                return None
            c = find_topic_clause(phrase, doc)
            if c is not None:
                return _nav(c, doc, read=True, slow=slow, history=history, current=current, lang=lang)
            if pat is _NAV:
                return {"kind": "message", "spoken": i18n.t("cant_find_part", lang, phrase=phrase)}
            return None  # "what about X?" with no matching clause -> normal Q&A
    return None


def _nav(c: Clause, doc: IngestedDocument, read: bool, slow: bool, history: list[str],
         current: Optional[str], push: bool = True, lang: str = "en") -> dict:
    if push and current and current != c.clause_id:
        history.append(current)
    return {"kind": "navigate", "clause_id": c.clause_id, "page": c.page_start, "read": read, "slow": slow,
            "spoken": clause_reading(c, doc, lang=lang), "citation": c.citation}
