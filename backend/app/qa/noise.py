"""Text that is in the file but is not what the document says: PDF properties pasted onto the first
page, cover-page furniture, certificates, acknowledgements and tables of contents.

- is_metadata(): file properties ("File Type & Size: APPLICATION/PDF", "Software used to create the
  file"). Never quoted or explained unless the user asks about the file itself.
- is_boilerplate(): certificate, declaration, acknowledgement, contents lines. Left out of briefings
  and explanations; still searchable when a question is about them ("who is the supervisor?").
A labelled date such as "Submission Date: Nov 28, 2026" is neither: it is a fact people ask about.
"""
from __future__ import annotations

import re

_META = re.compile(
    r"^\s*(?:document properties|file (?:type|size|name|format)|file type\s*&\s*size|software used|"
    r"(?:pdf )?producer|creator(?: tool)?|application|pdf version|page count|pages?\s*:\s*\d+\s*$|"
    r"encrypted|tagged pdf|page size|fast web view|creation date|modification date|modified\s*:|"
    r"created (?:on|with|by)\s*:|keywords\s*:|subject\s*:)"
    r"|application/pdf|\bpdf-?\d\.\d\b|\b\d+(?:\.\d+)?\s*(?:kb|mb)\b.*\bpdf\b|\bpdf\b.*\b\d+(?:\.\d+)?\s*(?:kb|mb)\b",
    re.I)

_BOILER = re.compile(
    r"^\s*(?:bona\s?fide certificate|certificate|declaration|acknowledge?ments?|table of contents|contents|"
    r"list of (?:figures|tables|abbreviations)|this is to certify|certified that|i (?:hereby )?declare|"
    r"we (?:hereby )?declare|i (?:would like to )?thank|we (?:would like to )?thank|signature(?: of)?|"
    r"head of the department|internal examiner|external examiner|submitted for the (?:viva|university)|"
    r"place\s*:|date\s*:\s*$)"
    r"|\.{4,}\s*\d+\s*$",            # "Introduction ........ 3" (contents line)
    re.I)

_FILE_Q = re.compile(r"\b(file|pdf|metadata|properties|software|file size|size of the file|format|created with|"
                     r"producer|how many pages|page count)\b", re.I)


def is_metadata(s: str) -> bool:
    return bool(_META.search(s or ""))


def is_boilerplate(s: str) -> bool:
    return bool(_BOILER.search(s or ""))


def is_noise(s: str) -> bool:
    return is_metadata(s) or is_boilerplate(s)


def asks_about_file(question: str) -> bool:
    return bool(_FILE_Q.search(question or ""))
