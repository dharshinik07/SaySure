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


# ---------------------------------------------------------------------------
# Code-mixed speech (Tamil-English, Hindi-English), romanised or in script.
# ---------------------------------------------------------------------------

# Everyday words -> the English words agreements use (also used by retrieval)
TERMS: dict[str, str] = {
    # Hindi (romanised + Devanagari)
    "kiraya": "rent", "kiraaya": "rent", "kiraye": "rent", "किराया": "rent", "किराये": "rent", "किराए": "rent",
    "jama": "deposit", "jama rashi": "deposit", "जमा": "deposit", "zamanat": "deposit", "जमानत": "guarantee",
    "bhugtan": "payment", "भुगतान": "payment", "byaj": "interest", "ब्याज": "interest", "kisht": "instalment",
    "किस्त": "instalment", "क़िस्त": "instalment", "jurmana": "penalty", "जुर्माना": "penalty", "chhodna": "leave",
    "chhod": "leave", "छोड़ना": "leave", "छोड़": "leave", "नोटिस": "notice", "लॉक-इन": "lock-in", "डिपॉज़िट": "deposit",
    "डिपॉजिट": "deposit", "नौकरी": "job", "वेतन": "salary", "तनख्वाह": "salary", "बीमा": "insurance",
    # Tamil (romanised + script)
    "vaadagai": "rent", "vadagai": "rent", "வாடகை": "rent", "munpanam": "deposit", "முன்பணம்": "deposit",
    "டெபாசிட்": "deposit", "kattanam": "payment", "கட்டணம்": "payment", "vatti": "interest", "வட்டி": "interest",
    "thavanai": "instalment", "தவணை": "instalment", "abaradham": "penalty", "abaratham": "penalty", "அபராதம்": "penalty",
    "நோட்டீஸ்": "notice", "லாக்-இன்": "lock-in", "kaali": "vacate", "காலி": "vacate", "sambalam": "salary",
    "சம்பளம்": "salary", "kaappeedu": "insurance", "காப்பீடு": "insurance", "jaamin": "guarantee", "ஜாமீன்": "guarantee",
    # money words
    "rupaye": "rupees", "rupay": "rupees", "rupaiye": "rupees", "रुपये": "rupees", "रुपए": "rupees", "ரூபாய்": "rupees",
    "hazaar": "thousand", "hazar": "thousand", "हज़ार": "thousand", "हजार": "thousand", "aayiram": "thousand", "ஆயிரம்": "thousand",
    "mahine": "months", "mahina": "month", "महीने": "months", "महीना": "month", "maasam": "months", "மாசம்": "months", "மாதம்": "months",
    # clause words
    "क्लॉज़": "clause", "क्लॉज": "clause", "धारा": "clause", "பிரிவு": "clause", "हिस्सा": "section", "பகுதி": "section",
}
_TERM_RE = re.compile(r"(?<![\wऀ-ॿ஀-௿])(" + "|".join(
    re.escape(k) for k in sorted(TERMS, key=len, reverse=True)) + r")(?![\wऀ-ॿ஀-௿])", re.I)


def translate_terms(text: str) -> str:
    return _TERM_RE.sub(lambda m: TERMS.get(m.group(1).lower(), TERMS.get(m.group(1), m.group(1))), text)


def _alt(*words: str) -> str:
    return "(?:" + "|".join(words) + ")"


_SCRIPT_B = r"(?<![\wऀ-ॿ஀-௿])"
_SCRIPT_E = r"(?![\wऀ-ॿ஀-௿])"
_READ = _alt("padi", "padinga", "padiyunga", "padichu kaattu", "padho", "padhiye", "padhna", "padh do", "sunao",
             "suna do", "சொல்லு", "படி", "படிங்க", "படியுங்கள்", "पढ़ो", "पढ़िए", "पढ़ें", "सुनाओ", "सुनाइए")
_SLOW = _alt("medhuva", "medhuvaa", "methuva", "mella", "dheere se", "dheere", "aaram se", "மெதுவாக", "மெதுவா",
             "மெல்ல", "धीरे से", "धीरे")
_BACK = _alt("thirumba po", "pinnaadi po", "pinnadi po", "wapas jao", "wapas chalo", "peeche jao", "piche jao",
             "திரும்ப போ", "பின்னாடி போ", "वापस जाओ", "वापस चलो", "पीछे जाओ")
_NEXT = _alt("adutha clause", "aduthathu", "adutha", "agla clause", "agla", "அடுத்தது", "அடுத்த", "अगला")
_STOP = _alt("niruthu", "nirutthu", "niruththu", "podhum", "ruk jao", "ruko", "band karo", "bas", "நிறுத்து",
             "போதும்", "रुक जाओ", "रुको", "बंद करो", "बस")
_REPEAT = _alt("thirumba sollu", "marubadiyum", "innoru thadava", "phir se bolo", "phir se", "dobara", "dubara",
               "திரும்ப சொல்லு", "மறுபடியும்", "फिर से", "दोबारा")
_GOTO = re.compile(r"^(.+?)\s*(?:-?\s*(?:ku|kku|க்கு)\s+(?:po|போ|poonga|போங்க)"
                   r"|\s+(?:pe|par|पे|पर)\s+(?:jao|chalo|जाओ|चलो)"
                   r"|\s+(?:wala|wale|वाला|वाले)\s+(?:part|hissa|हिस्सा|section)\s*(?:dikhao|दिखाओ|batao|बताओ)?)\s*[.?!]*$", re.I)


def _has(pat: str, t: str) -> bool:
    return re.search(_SCRIPT_B + pat + _SCRIPT_E, t, re.I) is not None


def canonical_command(text: str) -> str:
    """'clause 6.3 medhuva padi' -> 'read clause 6.3 slowly'; 'payment terms-ku po' -> 'skip to payment terms'.
    Returns the text unchanged when no Tamil/Hindi command words are present."""
    t = translate_terms(" ".join(text.split()))
    low = t.lower().strip(" .?!")
    num = re.search(r"\b(?:clause|section)\s+(\d{1,2}(?:\.\d{1,2})*)\b", low)
    read, slow = _has(_READ, low), _has(_SLOW, low)
    if re.fullmatch(_STOP, low, re.I):
        return "stop"
    if re.fullmatch(_REPEAT + r"(?:\s+(?:sollu|bolo|बोलो|சொல்லு))?", low, re.I):
        return "repeat"
    if _has(_BACK, low):
        return "go back"
    if _has(_NEXT, low) and not num:
        return "next clause"
    if num and (read or slow):
        word = "section" if "section" in low else "clause"
        return f"read {word} {num.group(1)}" + (" slowly" if slow else "")
    m = _GOTO.match(low)
    if m:
        return f"skip to {m.group(1).strip()}"
    if slow and not num and len(low.split()) <= 3:
        return "slower"
    return text
