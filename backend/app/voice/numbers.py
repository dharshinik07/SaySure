"""Read-back confirmation for numbers, money, dates and durations heard in
speech (G7: 'I heard 25,000 rupees, is that right?')."""
from __future__ import annotations

import re

_WORDNUM = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty)"
_UNIT = r"(?:days?|weeks?|months?|years?|instalments?|installments?|emis?)"
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

_PATTERNS = [
    ("money", re.compile(r"(?:₹|rs\.?|inr|rupees)\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?|k|thousand)?", re.I)),
    ("money", re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?|k|thousand)?\s*(?:rupees|rs\b|inr)", re.I)),
    ("money", re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?)\b", re.I)),
    ("percent", re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", re.I)),
    ("date", re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\b(?:\s+(\d{{4}}))?", re.I)),
    ("date", re.compile(rf"\b({_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)),
    ("date", re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b")),
    ("duration", re.compile(rf"\b(\d+|{_WORDNUM})\s+({_UNIT})\b", re.I)),
]
_MULT = {"lakh": 100_000, "lakhs": 100_000, "crore": 10_000_000, "crores": 10_000_000, "k": 1_000, "thousand": 1_000}


def indian_format(n: float) -> str:
    whole = int(round(n))
    s = str(whole)
    if len(s) <= 3:
        out = s
    else:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        out = ",".join(groups + [tail])
    frac = n - whole
    return out if abs(frac) < 1e-9 else f"{out}{f'{frac:.2f}'[1:]}"


def find_values(text: str) -> list[dict]:
    """Return heard values with a clear spoken form, in order of appearance."""
    taken: list[tuple[int, int]] = []
    found: list[tuple[int, dict]] = []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for kind, pat in _PATTERNS:
        for m in pat.finditer(text):
            if not free(m.start(), m.end()):
                continue
            # "clause 6.3" / "section 5" are references, not values
            if re.search(r"(clause|section|article)\s*$", text[: m.start()], re.I):
                continue
            raw = m.group(0).strip()
            if kind == "money":
                num = float(m.group(1).replace(",", ""))
                mult = _MULT.get((m.group(2) or "").lower(), 1)
                spoken = f"{indian_format(num * mult)} rupees"
            elif kind == "percent":
                spoken = f"{m.group(1)} percent"
            else:
                spoken = raw
            taken.append((m.start(), m.end()))
            found.append((m.start(), {"kind": kind, "heard": raw, "spoken": spoken}))
    return [v for _, v in sorted(found, key=lambda x: x[0])]


def readback(text: str) -> dict:
    values = find_values(text)
    if not values:
        return {"needed": False, "values": [], "prompt": None}
    spoken = [v["spoken"] for v in values]
    joined = spoken[0] if len(spoken) == 1 else ", ".join(spoken[:-1]) + " and " + spoken[-1]
    return {"needed": True, "values": values, "prompt": f"I heard {joined}. Is that right?"}
