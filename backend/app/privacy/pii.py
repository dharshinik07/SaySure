"""Mask personal identifiers before any text is sent to an external model (G8).

Masked: Aadhaar, PAN, Indian phone numbers, email, IFSC, long account/card
numbers. Money amounts like "Rs. 1,50,000" and dates are NOT masked, because
the explanation depends on them.
"""
from __future__ import annotations

import re

# Number boundaries: not touching another digit, and not part of "1,50,000"/"3.5"
# (a separator is only allowed at the edge when no digit is on its other side).
_B = r"(?<!\d)(?<!\d[,.])"
_E = r"(?!\d)(?![,.]\d)"

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("AADHAAR", re.compile(rf"{_B}\d{{4}}[ -]\d{{4}}[ -]\d{{4}}{_E}|{_B}\d{{12}}{_E}")),
    ("PHONE", re.compile(rf"(?:\+91[ -]?|{_B}0?)[6-9]\d{{4}}[ -]?\d{{5}}{_E}")),
    ("ACCOUNT", re.compile(rf"{_B}\d{{9,18}}{_E}")),
]


def mask(text: str) -> str:
    counters: dict[str, int] = {}
    seen: dict[str, str] = {}

    def repl_for(label: str):
        def repl(m: re.Match) -> str:
            val = m.group(0)
            if val not in seen:
                counters[label] = counters.get(label, 0) + 1
                seen[val] = f"[{label}_{counters[label]}]"
            return seen[val]
        return repl

    for label, pat in _PATTERNS:
        text = pat.sub(repl_for(label), text)
    return text
