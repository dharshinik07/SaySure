"""Clause segmentation with numbering and a cross-reference graph.

Recognises headings like:
    7. PAYMENT OF RENT        7.2 The Tenant shall ...      7) Deposit
    Clause 7 - Payment        Section 12: Termination      ARTICLE 3
Numbered lists inside a clause ("1. Aadhaar copy  2. PAN copy") are kept as
part of that clause: a new heading must move the numbering forward.
"""
from __future__ import annotations

import re
from typing import Optional

from app.models.schemas import Clause, PageText

NUM = r"\d{1,2}(?:\.\d{1,2}){0,3}"

# "Clause 7", "Section 7.2:", "ARTICLE 3 - Title"
_KEYWORD_HEADING = re.compile(
    rf"^(?:clause|section|article)\s+({NUM})\s*[.:)\-–—]?\s*(.*)$", re.IGNORECASE
)
# "7.2 Text" / "7.2. Text" (multi-level, separator optional)
_MULTI_HEADING = re.compile(rf"^(\d{{1,2}}(?:\.\d{{1,2}}){{1,3}})\.?\s+(\S.*)$")
# "7. Text" / "7) Text" (single level needs '.' or ')')
_SINGLE_HEADING = re.compile(r"^(\d{1,2})[.)]\s+(\S.*)$")

_PAGE_FURNITURE = re.compile(r"^\s*(page\s+\d+(\s+of\s+\d+)?|\d+\s*/\s*\d+|-\s*\d+\s*-)\s*$", re.IGNORECASE)

_REF = re.compile(
    rf"\b(?:clause|section|article|para(?:graph)?)s?\s+"
    rf"((?:{NUM})(?:\s*(?:,|and|or|&|to)\s*(?:{NUM}))*)",
    re.IGNORECASE,
)
_REF_NUM = re.compile(NUM)

MAX_TOP_LEVEL_JUMP = 3


def _key(clause_id: str) -> tuple[int, ...]:
    return tuple(int(p) for p in clause_id.split("."))


def _split_title(rest: str) -> tuple[Optional[str], str]:
    """'PAYMENT OF RENT' -> title. 'Payment: The tenant...' -> (Payment, body).
    'The Tenant shall pay...' -> body only."""
    rest = rest.strip()
    if not rest:
        return None, ""
    if ":" in rest:
        head, body = rest.split(":", 1)
        if 0 < len(head.split()) <= 6:
            return head.strip(), body.strip()
    letters = [ch for ch in rest if ch.isalpha()]
    if letters and all(ch.isupper() for ch in letters) and len(rest.split()) <= 10:
        return rest, ""
    if len(rest.split()) <= 6 and not rest.endswith((".", ";", ",")):
        return rest, ""
    return None, rest


_KEYWORD_SEPARATOR = re.compile(rf"^(?:clause|section|article)\s+{NUM}\s*[.:)\-–—]", re.IGNORECASE)


def _match_heading(line: str) -> Optional[tuple[str, str]]:
    m = _KEYWORD_HEADING.match(line)
    if m:
        rest = m.group(2)
        # "Clause 5 - Title" / "Clause 5" / "CLAUSE 5 PAYMENT" are headings;
        # "Clause 5 and Clause 6.3." on a wrapped line is a reference.
        if _KEYWORD_SEPARATOR.match(line) or not rest or rest[0].isupper():
            return m.group(1), rest
        return None
    for pat in (_MULTI_HEADING, _SINGLE_HEADING):
        m = pat.match(line)
        # Headings start with a capital ("7.2 The Tenant..."); a wrapped line
        # such as "6.1 of this agreement" does not.
        if m and m.group(2)[0].isupper():
            return m.group(1), m.group(2)
    return None


def _plausible_next(new: tuple[int, ...], last: Optional[tuple[int, ...]], seen: set) -> bool:
    if new in seen:
        return False
    if last is None:
        return new[0] <= 1 + MAX_TOP_LEVEL_JUMP
    if new <= last:
        return False
    return new[0] - last[0] <= MAX_TOP_LEVEL_JUMP


def find_references(text: str) -> list[str]:
    refs: list[str] = []
    for m in _REF.finditer(text):
        for num in _REF_NUM.findall(m.group(1)):
            if num not in refs:
                refs.append(num)
    return refs


def segment(pages: list[PageText]) -> list[Clause]:
    raw: list[dict] = []
    current = {"clause_id": "preamble", "title": None, "lines": [], "page_start": None, "page_end": None}
    last_key: Optional[tuple[int, ...]] = None
    seen: set = set()

    for page in pages:
        for line in page.text.splitlines():
            line = line.strip()
            if not line or _PAGE_FURNITURE.match(line):
                continue
            heading = _match_heading(line)
            if heading:
                cid, rest = heading
                k = _key(cid)
                if _plausible_next(k, last_key, seen):
                    raw.append(current)
                    title, body = _split_title(rest)
                    current = {
                        "clause_id": cid, "title": title,
                        "lines": [body] if body else [],
                        "page_start": page.page, "page_end": page.page,
                    }
                    last_key = k
                    seen.add(k)
                    continue
            current["lines"].append(line)
            if current["page_start"] is None:
                current["page_start"] = page.page
            current["page_end"] = page.page
    raw.append(current)

    clauses: list[Clause] = []
    ids: set[str] = set()
    for r in raw:
        text = " ".join(r["lines"]).strip()
        if r["clause_id"] == "preamble" and not text:
            continue
        start = r["page_start"] or 1
        clauses.append(Clause(
            clause_id=r["clause_id"], title=r["title"], text=text,
            page_start=start, page_end=r["page_end"] or start,
        ))
        ids.add(r["clause_id"])

    for c in clauses:
        if c.clause_id != "preamble":
            parts = c.clause_id.split(".")
            for n in range(len(parts) - 1, 0, -1):
                candidate = ".".join(parts[:n])
                if candidate in ids:
                    c.parent_id = candidate
                    break
        own_lineage = {c.clause_id} | {".".join(c.clause_id.split(".")[:n]) for n in range(1, len(c.clause_id.split(".")))}
        for ref in find_references(f"{c.title or ''} {c.text}"):
            if ref in own_lineage:
                continue
            (c.references if ref in ids else c.unresolved_references).append(ref)

    return clauses
