"""Fix common speech-to-text mishearings of legal words before anything else
reads the text (Activity 2: "clothes 6" -> "clause 6", "lock in" -> "lock-in")."""
from __future__ import annotations

import re

_FIXES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:clothes|close|claws|cloth|clouse|klaus)\s+(?=(?:\d|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b))", re.I), "clause "),
    (re.compile(r"\block\s+in\b", re.I), "lock-in"),
    (re.compile(r"\blean\b", re.I), "lien"),
    (re.compile(r"\bhypo\s*thecation\b", re.I), "hypothecation"),
    (re.compile(r"\bfor\s*feit\b", re.I), "forfeit"),
    (re.compile(r"\be\.?\s*m\.?\s*i\.?s?\b", re.I), "EMI"),
    (re.compile(r"\brupees?\s+(\d[\d,]*)", re.I), r"Rs. \1"),         # "rupees 25000" -> "Rs. 25000"
]
_WORD_DIGITS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12"}
# "clause six point three" / "clause 6 point 3" -> "clause 6.3"
_SPOKEN_CLAUSE = re.compile(
    r"\b(clause|section)\s+(\w+)(?:\s+(?:point|dot)\s+(\w+))?", re.I)


def _num(w: str) -> str:
    return _WORD_DIGITS.get(w.lower(), w)


def normalize_transcript(text: str) -> str:
    t = " ".join(text.split())
    for pat, rep in _FIXES:
        t = pat.sub(rep, t)

    def clause_repl(m: re.Match) -> str:
        a, b = _num(m.group(2)), m.group(3)
        if not a.isdigit():
            return m.group(0)
        return f"{m.group(1)} {a}.{_num(b)}" if b and _num(b).isdigit() else f"{m.group(1)} {a}"
    return _SPOKEN_CLAUSE.sub(clause_repl, t)
