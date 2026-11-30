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

# Signature / execution block: kept apart so it isn't glued onto the last clause (G9)
_SIGNATURE = re.compile(r"^(signed\b|in witness|witness(es)?\b|signature|executed\b|accepted and agreed|please sign)", re.I)

_PAGE_FURNITURE = re.compile(r"^\s*(page\s+\d+(\s+of\s+\d+)?|\d+\s*/\s*\d+|-\s*\d+\s*-)\s*$", re.IGNORECASE)

_REF = re.compile(
    rf"\b(?:clause|section|article|para(?:graph)?)s?\s+"
    rf"((?:{NUM})(?:\s*(?:,|and|or|&|to)\s*(?:{NUM}))*)",
    re.IGNORECASE,
)
_REF_NUM = re.compile(NUM)

MAX_TOP_LEVEL_JUMP = 3



def join_lines(lines: list[str]) -> str:
    """Join a clause's lines. Wrapped prose joins with spaces; a short line that ends without punctuation
    and is followed by a new item (a title-page line, "Submission Date: Nov 28, 2026", a name) keeps its
    line break, so it can be read and quoted on its own instead of running into one giant sentence."""
    out = ""
    for i, ln in enumerate(lines):
        ln = ln.strip()
        if not ln:
            continue
        if out:
            prev = out.rstrip()
            hard = (len(prev.split("\n")[-1]) <= 70 and not re.search(r"[.,;:?!(\-–—&/]$", prev)
                    and re.match(r"[A-Z0-9\u0B80-\u0BFF\u0900-\u097F(\[\"“]", ln) is not None)
            out += ("\n" if hard else " ") + ln
        else:
            out = ln
    return out.strip()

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
            if _SIGNATURE.match(line) and current["clause_id"] not in ("preamble", "signatures"):
                raw.append(current)
                current = {"clause_id": "signatures", "title": "Signatures", "lines": [line],
                           "page_start": page.page, "page_end": page.page}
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
        text = join_lines(r["lines"])
        if r["clause_id"] == "preamble" and not text:
            continue
        start = r["page_start"] or 1
        clauses.append(Clause(
            clause_id=r["clause_id"], title=r["title"], text=text,
            page_start=start, page_end=r["page_end"] or start,
        ))
        ids.add(r["clause_id"])

    if not any(c.clause_id != "preamble" for c in clauses):
        parts = segment_parts(pages)
        if len([c for c in parts if c.clause_id != "preamble"]) >= 2:
            return parts

    for c in clauses:
        if c.clause_id not in ("preamble", "signatures"):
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


# ---------------------------------------------------------------------------
# Documents without numbered clauses (reports, notices, policies written as prose):
# split by headings ("Problem Statement", "RESEARCH GAPS:", "Introduction"), or
# into ~120-word passages when there are no headings. Each part is a citable
# "Section N" with its title and page.
# ---------------------------------------------------------------------------

_BULLET = re.compile(r"^[•●▪\-\*–•·]\s*")
_HEAD_COLON = re.compile(r"^([A-Z][\w&/()' -]{2,60}?):\s*(.*)$")
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "vs", "with"}
MAX_PART_WORDS = 220
_SECTION_WORD = re.compile(r"^(abstract|introduction|background|overview|summary|problem|objectives?|scope|"
                           r"method(s|ology)?|approach|results?|findings|discussion|existing|related|literature|"
                           r"research|proposed|solution|impact|benefits?|conclusions?|recommendations?|"
                           r"references|appendix|purpose|eligibility|terms|definitions|contact)\b", re.I)


def _is_heading(line: str) -> bool:
    if _BULLET.match(line) or len(line) > 80:
        return False
    words = line.rstrip(":").split()
    if not 1 <= len(words) <= 9 or line.endswith((".", ",", ";")):
        return False
    letters = [ch for ch in line if ch.isalpha()]
    if not letters or not line[0].isupper():
        return False
    if all(ch.isupper() for ch in letters):
        return True
    caps = [w for w in words if w.lower() not in _SMALL]
    title_case = caps and sum(w[0].isupper() or not w[0].isalpha() for w in caps) / len(caps) >= 0.75
    return bool(title_case or line.endswith(":"))


def _chunk(words: list[str], size: int = MAX_PART_WORDS) -> list[str]:
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= size * 0.6 and w.endswith((".", "?", "!")):
            out.append(" ".join(cur)); cur = []
        elif len(cur) >= size * 1.4:
            out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def segment_parts(pages: list[PageText]) -> list[Clause]:
    blocks: list[dict] = []          # {"title", "lines", "page_start", "page_end"}
    cur = {"title": None, "lines": [], "page_start": None, "page_end": None}

    def start(title, page):
        nonlocal cur
        blocks.append(cur)
        cur = {"title": title, "lines": [], "page_start": page, "page_end": page}

    for page in pages:
        for line in page.text.splitlines():
            line = line.strip()
            if not line or _PAGE_FURNITURE.match(line):
                continue
            m = _HEAD_COLON.match(line)
            if m and len(m.group(1).split()) <= 5 and _is_heading(m.group(1)):
                start(m.group(1).strip(), page.page)
                if m.group(2):
                    cur["lines"].append(m.group(2))
                continue
            if (_is_heading(line) and cur["title"] and len(cur["lines"]) == 1 and not blocks[1:]
                    and len(cur["lines"][0].split()) <= 14 and not cur["lines"][0].endswith((".", ";"))
                    and not _SECTION_WORD.match(line)):
                cur["lines"][0] += " " + line  # "Survey: Mobile Health Record" + "Companion for ..." (wrapped title)
                continue
            if _is_heading(line):
                # A title that wraps onto a second line continues the same heading,
                # unless the line is a standard section name ("Introduction").
                if cur["title"] and not cur["lines"] and not _SECTION_WORD.match(line):
                    cur["title"] = f"{cur['title']} {line.rstrip(':').strip()}"
                    continue
                start(line.rstrip(":").strip(), page.page)
                continue
            cur["lines"].append(line)
            cur["page_start"] = cur["page_start"] or page.page
            cur["page_end"] = page.page
    blocks.append(cur)
    blocks = [b for b in blocks if b["lines"] or b["title"]]

    clauses: list[Clause] = []
    # The first short block (usually the document's title) is the opening, not a section.
    if len(blocks) > 1:
        first = blocks[0]
        body = join_lines(first["lines"])
        if len(f"{first['title'] or ''} {body}".split()) < 30:
            blocks.pop(0)
            text = f"{first['title']}: {body}" if first["title"] and body else (first["title"] or body)
            ps = first["page_start"] or 1
            clauses.append(Clause(clause_id="preamble", title=None, text=text, page_start=ps, page_end=ps))
    n = 0
    for b in blocks:
        text = join_lines(b["lines"])
        if not text:
            continue
        pieces = _chunk(text.split()) if len(text.split()) > MAX_PART_WORDS * 1.4 else [text]
        for i, piece in enumerate(pieces):
            n += 1
            title = b["title"] if i == 0 or not b["title"] else f"{b['title']} (continued)"
            ps = b["page_start"] or 1
            clauses.append(Clause(clause_id=str(n), title=title, text=piece, page_start=ps,
                                  page_end=b["page_end"] or ps, label="Section"))
    return clauses
