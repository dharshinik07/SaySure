"""Understanding without an AI key.

Basic mode used to find the best sentence and read it out. This module works out what the question is
asking and what the document means for the person, using only the document's own words:

- facts():     every amount (and what it is for), every period (lock-in, notice, term, bond...), due days,
               dates and the parties, each tied to its clause.
- simplify():  legal wording into plain words ("shall" -> "must", "forfeits" -> "loses", the user's side -> "you").
- answer():    question types: summary, risks, what-if-I-leave (with the arithmetic), can-I / can-they,
               must-I, how much, how long, when, who, explain clause X, and what a legal word means.
               Every sentence is tied to the clause it came from; anything worked out is shown as a sum.
Returns None when the question is not one of these; the caller then uses plain retrieval.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.models.schemas import Clause, IngestedDocument

# --------------------------------------------------------------------------- numbers and periods

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "thirty": 30,
            "twenty-four": 24, "thirty-six": 36, "sixty": 60, "ninety": 90, "a": 1, "an": 1}
_NUM = r"(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|eighteen|twenty-four|thirty-six|twenty|thirty|sixty|ninety)"
DURATION = re.compile(_NUM + r"\s*(?:\(\d+\)\s*)?(day|week|month|year)s?'?(?!\w)", re.I)
MONEY = re.compile(r"(?:Rs\.?|INR|₹)\s?\d(?:[\d,]*\d)?(?:\.\d+)?(?:\s*(?:lakh|crore))?", re.I)
PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")
DAY_OF_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b(?:\s+(?:of|day of))?\s+(?:every|each|the)\s+month", re.I)
DATE = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:January|February|March|April|May|June|July|August|September|"
                  r"October|November|December)\s+\d{4}\b", re.I)
UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}


def num(x: str) -> float:
    x = x.lower()
    return float(WORD_NUM[x]) if x in WORD_NUM else float(x)


def to_months(n: float, unit: str) -> float:
    unit = unit.lower().rstrip("s")
    return n * {"day": 1 / 30, "week": 7 / 30, "month": 1, "year": 12}[unit]


def rupees(x: str) -> float:
    core = re.sub(r"^\s*(?:Rs\.?|INR|₹)\s*", "", x, flags=re.I)
    v = float(re.sub(r"[^\d.]", "", core.split("lakh")[0].split("crore")[0]) or 0)
    if "lakh" in x.lower():
        v *= 100_000
    if "crore" in x.lower():
        v *= 10_000_000
    return v


def fmt_rupees(v: float) -> str:
    """Indian grouping: 150000 -> Rs. 1,50,000."""
    n = int(round(v))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"Rs. {s}"


def period_text(n: float, unit: str) -> str:
    n_i = int(n) if float(n).is_integer() else n
    unit = unit.lower().rstrip("s")
    return f"{n_i} {unit}{'' if n_i == 1 else 's'}"


# --------------------------------------------------------------------------- sentences

def split_sentences(text: str) -> list[str]:
    from app.qa.basic import split_sentences as _split
    return _split(text)


@dataclass
class Sent:
    clause: Clause
    text: str


def sentences(doc: IngestedDocument, keep_metadata: bool = False) -> list[Sent]:
    from app.qa.noise import is_metadata
    out = []
    for c in doc.clauses:
        if c.clause_id == "signatures" or not c.text:
            continue
        for s in split_sentences(c.text):
            if keep_metadata or not is_metadata(s):
                out.append(Sent(c, s))
    return out


# --------------------------------------------------------------------------- plain language

_PLAIN = [
    (r"\bshall not\b", "must not"), (r"\bshall have\b", "will have"), (r"\bshall be entitled to\b", "can"),
    (r"\bshall be liable to\b", "must"), (r"\bshall be\b", "will be"), (r"\bshall\b", "must"),
    (r"\bis liable to pay\b", "must pay"), (r"\bis entitled to\b", "can"),
    (r"\bforfeits\b", "loses"), (r"\bforfeited\b", "lost"), (r"\bforfeit\b", "lose"), (r"\bforfeiture\b", "loss"),
    (r"\bin the event (?:that|of)\b", "if"), (r"\bprior to\b", "before"), (r"\bsubsequent to\b", "after"),
    (r"\bpursuant to\b|\bin accordance with\b", "under"), (r"\bnotwithstanding\b", "despite"),
    (r"\bhereinafter referred to as\b", "called"), (r"\bhereby\s+", ""), (r"\bherein\b", "in this agreement"),
    (r"\bthereof\b", "of it"), (r"\btherein\b", "in it"), (r"\bcommencement\b", "start"), (r"\bcommences?\b", "starts"),
    (r"\bterminates\b", "ends"), (r"\bterminated\b", "ended"), (r"\bterminate\b", "end"), (r"\btermination\b", "ending"),
    (r"\bremit\b", "pay"), (r"\bfurnish\b", "give"), (r"\butili[sz]e\b", "use"), (r"\bendeavour\b", "try"),
    (r"\bin lieu of\b", "instead of"), (r"\binter alia\b", "among other things"), (r"\bper annum\b", "per year"),
    (r"\bon or before\b", "by"), (r"\battracts a charge of\b", "comes with a charge of"), (r"\battracts\b", "comes with"),
    (r"\bis hypothecated to\b|\bare hypothecated to\b", "are pledged as security to"),
    (r"\bliquidated damages\b", "a fixed penalty (liquidated damages)"),
    (r"\bvacate\b", "move out of"), (r"\bthe premises\b", "the property"), (r"\bdemised premises\b", "property"),
    (r"\bwhereas\b", ""), (r"\baforesaid\b", "mentioned above"), (r"\bsaid\s+(?=[a-z])", "the "),
]

# party words that mean "you", by role
ROLE_WORDS = {
    "tenant": ["tenant", "lessee", "licensee"], "owner": ["owner", "landlord", "lessor", "licensor"],
    "student": ["intern", "candidate", "trainee", "employee"], "employee": ["employee", "candidate"],
    "borrower": ["borrower"], "guarantor": ["guarantor"],
}
_VERB_FIX = {"leaves": "leave", "pays": "pay", "loses": "lose", "has": "have", "is": "are", "agrees": "agree",
             "gives": "give", "fails": "fail", "wishes": "wish", "does": "do", "uses": "use", "receives": "receive",
             "defaults": "default", "remains": "remain", "accepts": "accept", "was": "were", "keeps": "keep",
             "vacates": "move out", "moves": "move", "wants": "want", "needs": "need", "owes": "owe", "joins": "join"}


def simplify(text: str, role: Optional[str] = None) -> str:
    t = " ".join(text.split())
    for pat, rep in _PLAIN:
        t = re.sub(pat, rep, t, flags=re.I)
    if role and role in ROLE_WORDS:
        for w in ROLE_WORDS[role]:
            t = re.sub(rf"\b(spouse|wife|husband|father|mother|family|guarantor|heir)s? of the {w}\b", r"your \1", t, flags=re.I)
            t = re.sub(rf"\bthe {w}'s\b", "your", t, flags=re.I)
            t = re.sub(rf"\bthe {w}\b", "you", t, flags=re.I)
        for a, b in _VERB_FIX.items():
            t = re.sub(rf"\byou {a}\b", f"you {b}", t, flags=re.I)
        t = re.sub(r"\byou must must\b", "you must", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return t[:1].upper() + t[1:] if t else t


# --------------------------------------------------------------------------- facts

MONEY_KINDS = [  # (kind, keywords) checked nearest-before the amount
    ("late fee", r"late fee|late payment|delay"), ("rent", r"\brent\b|rental"), ("deposit", r"deposit|advance"),
    ("maintenance", r"maintenance"), ("stipend", r"stipend"), ("salary", r"salary|ctc|pay of|remuneration"),
    ("loan amount", r"\blend\b|loan amount|loan of|sanction"), ("instalment", r"instal+ment|\bemi\b"),
    ("penalty", r"liquidated damages|penalt|damages|fine|compensation"), ("bonus", r"bonus|incentive"),
    ("fee", r"\bfees?\b|charge"), ("refund", r"refund"),
]
PERIOD_KINDS = [
    ("lock-in", r"lock[- ]?in|minimum (?:period|stay|term)"), ("bond", r"\bbond\b|serve the company|agree to serve|commit"),
    ("notice", r"notice"), ("probation", r"probation"), ("grace", r"grace"),
    ("refund time", r"return the deposit|refund"), ("term", r"agreement is for|\bterm\b|tenure|for a period|internship .* for|starting|renews?"),
    ("repayment", r"repay|instal+ments"),
]


@dataclass
class Fact:
    kind: str
    value: str          # as written ("Rs. 12,500", "6 months")
    clause: Clause
    sentence: str
    number: float = 0.0  # rupees, or months for periods
    unit: str = ""
    monthly: bool = False


@dataclass
class Facts:
    money: list[Fact] = field(default_factory=list)
    periods: list[Fact] = field(default_factory=list)
    rates: list[Fact] = field(default_factory=list)
    due_days: list[Fact] = field(default_factory=list)
    dates: list[Fact] = field(default_factory=list)
    parties: list[tuple[str, str]] = field(default_factory=list)   # (name, role word)
    party_clause: Optional[Clause] = None

    def first(self, kind: str, of: str = "money") -> Optional[Fact]:
        return next((f for f in getattr(self, of) if f.kind == kind), None)


def _kind_before(sentence: str, pos: int, kinds) -> Optional[str]:
    before = sentence[:pos].lower()
    best, best_at = None, -1
    for kind, pat in kinds:
        for m in re.finditer(pat, before):
            if m.start() > best_at:
                best, best_at = kind, m.start()
    if best is None:  # "Rs. 50,000 as deposit": look just after
        after = sentence[pos:pos + 60].lower()
        for kind, pat in kinds:
            if re.search(pat, after):
                return kind
    return best


_CACHE: dict[int, tuple[IngestedDocument, "Facts"]] = {}


def _kind_near(text: str, start: int, end: int, kinds, after_first: bool = False) -> Optional[str]:
    """What an amount or period is for: words right before it ('monthly rent of Rs. 12,500'),
    or right after it ('two months' written notice', 'Rs. 1,50,000 as liquidated damages')."""
    before = text[max(0, start - 45):start].lower()
    after = text[end:end + 28].lower()
    def first(chunk):
        for kind, pat in kinds:  # list order: specific kinds before generic ones
            if re.search(pat, chunk):
                return kind
        return None
    if after_first:
        return first(after) or first(before) or first(text[:start].lower())
    return first(before) or first(after) or first(text[:start].lower())


def facts(doc: IngestedDocument) -> Facts:
    hit = _CACHE.get(id(doc))
    if hit is not None and hit[0] is doc:
        return hit[1]
    f = Facts()
    for s in sentences(doc):
        low = s.text.lower()
        for m in MONEY.finditer(s.text):
            kind = _kind_near(s.text, m.start(), m.end(), MONEY_KINDS) or "amount"
            monthly = bool(re.search(r"per month|a month|monthly|every month|each month", low))
            f.money.append(Fact(kind, m.group(0).strip(), s.clause, s.text, rupees(m.group(0)), "Rs", monthly))
        for m in PERCENT.finditer(s.text):
            kind = "interest" if re.search(r"interest", low) else "increase" if re.search(r"increase|hike|escalat", low) else \
                "charge" if re.search(r"charge|fee|penal", low) else "rate"
            f.rates.append(Fact(kind, m.group(0), s.clause, s.text, float(re.sub(r"[^\d.]", "", m.group(0)))))
        for m in DURATION.finditer(s.text):
            if m.group(1).lower() in ("a", "an"):
                continue
            kind = _kind_near(s.text, m.start(), m.end(), PERIOD_KINDS, after_first=True) or \
                _kind_near(s.clause.title or "", len(s.clause.title or ""), len(s.clause.title or ""), PERIOD_KINDS) or "period"
            if re.search(r"rent|stipend|salary", low[max(0, m.start() - 3):m.end() + 8]) and "'" in m.group(0):
                kind = "months of rent"  # "two months' rent" is an amount, not a period
            n = num(m.group(1))
            f.periods.append(Fact(kind, m.group(0).rstrip("'"), s.clause, s.text, to_months(n, m.group(2)), m.group(2)))
        for m in DAY_OF_MONTH.finditer(s.text):
            f.due_days.append(Fact("due day", m.group(1), s.clause, s.text))
        for m in DATE.finditer(s.text):
            f.dates.append(Fact("date", m.group(0), s.clause, s.text))
    # parties: "between X (the Owner) and Y (the Tenant)", "To: X. From: Y"
    pre = doc.clause("preamble") or (doc.clauses[0] if doc.clauses else None)
    if pre is not None:
        text = pre.text
        for m in re.finditer(r"\(the ([A-Z][a-z]+)\)", text):
            chunk = text[:m.start()]
            cut = max(chunk.rfind(" between "), chunk.rfind(" and "), chunk.rfind(", and "))
            name = chunk[cut:].split(",")[0]
            name = re.sub(r"^\s*(?:,\s*)?(?:between|and)\s+", "", name).strip(" ,")
            if 2 < len(name) < 80:
                f.parties.append((name, m.group(1)))
        if not f.parties:
            for lab, pat in (("recipient", r"\bTo:\s*(.+?)(?:\.\s+From:|\.\s+[A-Z][a-z]+:|\n)"),
                             ("company", r"\bFrom:\s*(.+?(?:Pvt\. Ltd\.|Ltd\.|LLP|Inc\.|Limited)?)(?:,|\.\s|\n)")):
                m = re.search(pat, text)
                if m:
                    f.parties.append((m.group(1).strip(), lab))
        f.party_clause = pre
    if len(_CACHE) > 64:
        _CACHE.clear()
    _CACHE[id(doc)] = (doc, f)
    return f


# --------------------------------------------------------------------------- answers

@dataclass
class Line:
    text: str                       # plain-language sentence (shown and spoken)
    clause: Optional[Clause] = None
    calculation: Optional[str] = None


@dataclass
class Understood:
    intent: str
    lines: list[Line]
    lead: Optional[str] = None      # the direct answer, in our words (no clause of its own)
    brief: bool = False             # the user asked for just this ("only the date", "in one sentence")


GENERIC = set("""what whats is are the a an i me my do does did can could would should will may might of to in on for
with about this that it its be am was were have has had any if and or how much many when where who which why there
here tell please explain say says said agreement document clause section contract letter offer get go give need want
happen happens after before within during by from at as your you we they them their our us so then than also just
does doesn kya hai""".split())


def _role_words(role: Optional[str]) -> list[str]:
    return ROLE_WORDS.get(role or "", [])


def _q_period(q: str) -> Optional[tuple[float, str, str]]:
    """'after 4 months' -> (4 months as months, unit, text)."""
    m = re.search(r"(?:after|in|within|at|before)\s+(?:about\s+|just\s+)?" + _NUM + r"\s*(day|week|month|year)s?", q, re.I) \
        or re.search(_NUM + r"\s*(day|week|month|year)s?", q, re.I)
    if not m or m.group(1).lower() in ("a", "an"):
        return None
    n = num(m.group(1))
    return to_months(n, m.group(2)), m.group(2), period_text(n, m.group(2))


_ANAPHOR = re.compile(r"^\s*(?:(?:if|in case|where)\b.*\b(?:that|this|such|then|the same)\b|(?:this|such|these|it|they)\b)", re.I)


def _plain(s: Sent, role) -> Line:
    """Plain words; a sentence that points back ("If you leave before that...") keeps the one it points to."""
    text = s.text
    if s.clause.label == "At":  # a line said in a recorded call: quote all of it
        return Line(simplify(s.clause.text, role), s.clause)
    if _ANAPHOR.match(text):
        parts = split_sentences(s.clause.text or "")
        if text in parts and parts.index(text) > 0:
            text = f"{parts[parts.index(text) - 1]} {text}"
    return Line(simplify(text, role), s.clause)


def _rank(sents: list[Sent], words: set[str]) -> list[Sent]:
    def score(s: Sent):
        low = s.text.lower() + " " + (s.clause.title or "").lower()
        return sum(1 for w in words if re.search(rf"\b{re.escape(w)}", low))
    scored = [(score(s), i, s) for i, s in enumerate(sents)]
    return [s for sc, i, s in sorted(scored, key=lambda x: (-x[0], x[1])) if sc > 0]


_LEAVE = r"\b(leave|leaves|leaving|left|quit|vacate|move out|moving out|exit|resign|terminate|end (?:this|the)|break|cancel|close (?:the )?loan|prepay|pre-pay|foreclose|repay early|pay off)"
_CONSEQ = r"forfeit|lose|loses|pay|charge|penalt|damages|deduct|recover|keep|return|refund|attracts|liable"


def _window(s: Sent, f: Facts, doc) -> Optional[tuple[float, str, Optional[Clause]]]:
    """The period a consequence applies within: 'during the lock-in', 'within the first 12 months', 'before that'."""
    low = s.text.lower()
    m = re.search(r"(?:within|during|in) the first\s+" + _NUM + r"\s*(day|week|month|year)s?", low) or \
        re.search(r"before\s+" + _NUM + r"\s*(day|week|month|year)s?", low)
    if m:
        n = num(m.group(1))
        return to_months(n, m.group(2)), f"first {period_text(n, m.group(2))}", s.clause
    if re.search(r"lock[- ]?in", low):
        lock = f.first("lock-in", "periods")
        if lock:
            return lock.number, f"{lock.value} lock-in", lock.clause
    if re.search(r"before (?:that|then|completing|the end)", low):
        same = [p for p in f.periods if p.clause is s.clause and p.kind not in ("notice", "months of rent")]
        if same:
            return same[0].number, f"{same[0].value} {'bond ' if same[0].kind == 'bond' else ''}period", s.clause
    return None


def _months_of_rent_calc(text: str, f: Facts) -> Optional[tuple[str, str]]:
    """'two months' rent' with a monthly rent of Rs. 12,500 -> ('Rs. 25,000', '2 x 12,500 = 25,000')."""
    m = re.search(_NUM + r"\s*months?'?\s+(?:of\s+)?(rent|stipend|salary)", text, re.I)
    if not m:
        return None
    base = f.first(m.group(2).lower())
    if not base:
        return None
    k = num(m.group(1))
    total = k * base.number
    return fmt_rupees(total), f"{int(k) if k.is_integer() else k} x {base.value.replace('Rs.', '').strip()} = {fmt_rupees(total)[4:]}"


def _previous(s: Sent) -> Optional[str]:
    parts = split_sentences(s.clause.text or "")
    try:
        i = parts.index(s.text)
    except ValueError:
        return None
    return parts[i - 1] if i > 0 else None


def what_if_leave(q: str, doc, f: Facts, role) -> Optional[Understood]:
    sents = sentences(doc)
    conseq = [s for s in sents if re.search(_LEAVE, s.text, re.I) and re.search(_CONSEQ, s.text, re.I)]
    prepay_q = re.search(r"prepay|pre-pay|foreclos|close (?:the )?loan|repay early|pay off", q, re.I)
    if prepay_q:
        conseq = [s for s in sents if re.search(r"prepay|pre-pay|foreclos|repay.*early", s.text, re.I)] or conseq
    notice = [p for p in f.periods if p.kind == "notice" and not re.search(r"interest|revise|renew", p.sentence, re.I)]
    refund = [s for s in sents if re.search(r"return (?:the|your) deposit|refund (?:of|the|your)", s.text, re.I)]
    if not conseq and not notice:
        return None
    asked = _q_period(q)
    lines: list[Line] = []
    lead = None
    applied = False
    for s in conseq[:3]:
        win = _window(s, f, doc)
        line = _plain(s, role)
        conditional = False
        if re.match(r"\s*(?:if|in case)\b.*\b(?:that|this|such|then|the same)\b", s.text, re.I):
            prev = _previous(s)
            if prev is not None:  # "If you leave before that..." needs the sentence it refers to
                line = Line(f"{simplify(prev, role)} {line.text}", s.clause)
                conditional = bool(re.match(r"\s*(?:if|in case|where|should)\b", prev, re.I))
        calc = _months_of_rent_calc(s.text, f)
        if win and asked:
            inside = asked[0] < win[0] - 1e-9
            if inside:
                applied = True
                if lead is None:
                    opener = "Yes, you can, but it costs you." if prepay_q else ("It can cost you, if that condition applies."
                                                                                 if conditional else "Yes, it costs you.")
                    lead = f"{opener} {asked[2].capitalize()} is inside the {win[1]}"
                    lead += f" ({win[2].name})." if win[2] is not None and win[2] is not s.clause else "."
                if calc:
                    line = Line(f"{line.text} That is {calc[0]}.", s.clause, calc[1])
                lines.insert(sum(1 for l in lines if getattr(l, "_applies", False)), line)
                line._applies = True
            else:
                lines.append(Line(f"This applies only within the {win[1]}, and {asked[2]} is after that, so it does not apply to you: "
                                  f"{line.text[0].lower() + line.text[1:]}", s.clause))
        else:
            if calc:
                line = Line(f"{line.text} That is {calc[0]}.", s.clause, calc[1])
            lines.append(line)
    if asked and conseq and not applied and lead is None and any(_window(s, f, doc) for s in conseq[:3]):
        lead = f"At {asked[2]}, the early-leaving penalty does not apply to you."
    if notice and not prepay_q:
        n = notice[0]
        if not any(l.clause is n.clause for l in lines):
            lines.append(Line(f"You must also give notice: {simplify(n.sentence, role)[0].lower() + simplify(n.sentence, role)[1:]}", n.clause))
    if refund and not prepay_q and not any(l.clause is refund[0].clause for l in lines):
        lines.append(_plain(refund[0], role))
    if lead is None and asked is None and conseq:
        lead = "Here is what happens if you leave or end it early."
    return Understood("leave", lines[:5], lead)


def consequences(q, doc, f: Facts, role) -> Optional[Understood]:
    from app.qa.retrieve import tokens
    words = set(tokens(q, expand=True)) - {"happen", "what", "if", "i", "do", "will"}
    cond = [s for s in sentences(doc) if re.search(r"\b(if|in case|unless|in the event|on default|overdue|late|missed|fails?|after)\b", s.text, re.I)]
    def score(s):
        toks = set(tokens(s.text + " " + (s.clause.title or "")))
        return len(words & toks)
    ranked = sorted([(score(s), i, s) for i, s in enumerate(cond)], key=lambda x: (-x[0], x[1]))
    best = [s for sc, i, s in ranked if sc >= 1 and sc == ranked[0][0]] if ranked else []
    if not best:
        return None
    lines = []
    for s in best[:3]:
        line = _plain(s, role)
        calc = _months_of_rent_calc(s.text, f)
        lines.append(Line(f"{line.text} That is {calc[0]}.", s.clause, calc[1]) if calc else line)
        for ref in s.clause.references[:1]:  # "enforce Section 5": say what that section is
            rc = doc.clause(ref)
            if rc is not None and rc.text and len(lines) < 4:
                lines.append(Line(f"{rc.name} says: {simplify(split_sentences(rc.text)[0], role)}", rc))
    return Understood("consequence", lines, "Here is what the document says would happen.")


_PROHIBIT = r"\b(shall not|must not|may not|cannot|can not|not (?:be )?(?:allowed|permitted)|prohibited|no\s+\w+\s+(?:is|are)\s+allowed|without (?:the )?(?:prior )?(?:written )?(?:consent|permission|approval))"
_ALLOW = r"\b(may|can|is allowed|are allowed|is permitted|are permitted|is entitled|are entitled|has the right|have the right)\b"


# words that mean the same thing in agreements (question word stem -> document words)
_SAME = {
    "chang": ["revis", "modif", "alter", "vary", "amend", "increas"], "increas": ["rais", "hike", "escalat", "revis"],
    "rais": ["increas", "hike", "revis"], "end": ["terminat", "cancel"], "leav": ["vacat", "exit", "terminat"],
    "sublet": ["sub-let", "subleas", "sub-leas"], "pet": ["animal", "dog", "cat"], "guest": ["visitor"],
    "repair": ["maintain", "fix", "damage"], "share": ["disclos"], "quit": ["resign", "leav", "terminat"],
    "fire": ["terminat", "dismiss"], "late": ["delay", "overdu"], "salari": ["stipend", "pay", "ctc"],
    "money": ["amount", "rs"], "close": ["prepay", "foreclos"], "cancel": ["terminat", "end"],
}


def permission(q: str, doc, f: Facts, role) -> Optional[Understood]:
    sents = sentences(doc)
    words = {w for w in re.findall(r"[a-z]+", q.lower()) if w not in GENERIC and len(w) > 2}
    words -= {"allowed", "permitted", "possible", "okay", "landlord", "owner", "tenant", "company", "bank", "lender",
              "borrower", "employer", "them", "they", "allow", "keep", "have", "get", "take", "make", "put", "bring", "own"}
    if not words:
        return None
    from app.qa.retrieve import _stem
    stems = {_stem(w) for w in words}
    alts = {st: [st] + _SAME.get(st, []) for st in stems}
    def has(text, st):
        return any(re.search(rf"\b{re.escape(a)}", text) for a in alts[st])
    hits = [s for s in sents if any(has(s.text.lower(), st) for st in stems)]
    def sc(x):
        low = x.text.lower()
        return sum(1 for st in stems if has(low, st))
    hits = sorted(hits, key=lambda x: -sc(x))
    hits = [h for h in hits if sc(h) == len(stems)]  # every topic word must be there ("pet", not just "keep")
    if not hits:
        return None  # nothing about it: plain retrieval decides, usually "this agreement does not mention that"
    s = hits[0]
    line = _plain(s, role)
    if re.search(_PROHIBIT, s.text, re.I):
        cond = re.search(r"without (?:the )?(?:prior )?(?:written )?(?:consent|permission|approval)[^.,;]*", s.text, re.I)
        lead = f"Only with permission: not {cond.group(0).lower()}." if cond else "No, the agreement does not allow it."
    elif re.search(_ALLOW, s.text, re.I):
        lead = "Yes, the agreement allows it, with these terms."
    else:
        lead = "It doesn't give a plain yes or no, but this is what it says."
    return Understood("permission", [line] + [_plain(x, role) for x in hits[1:2]], lead)


_CANT_Q = re.compile(r"can'?t|cannot|not allowed|shouldn'?t|must not|prohibit|restrict|forbidden|not permitted", re.I)
_CANT = re.compile(r"\b(shall not|must not|will not|may not|cannot|is not (?:allowed|permitted)|are not (?:allowed|permitted)|"
                   r"not (?:to|be) (?:allowed|permitted)|without (?:the )?(?:prior )?(?:written )?(?:consent|permission|approval)|"
                   r"only (?:for|as|with)|prohibited|not allowed|no (?:pets|smoking|subletting|guests))\b", re.I)


def obligations(q, doc, f, role) -> Optional[Understood]:
    if _CANT_Q.search(q):  # "What can't I do?": the restrictions, not every duty
        nots = [s for s in sentences(doc) if _CANT.search(s.text)]
        mine = [s for s in nots if any(re.search(rf"\b{w}\b", s.text, re.I) for w in _role_words(role))] or nots
        if mine:
            return Understood("obligations", [_plain(s, role) for s in mine[:4]], "Here is what you may not do, or may do only with permission.")
    sents = [s for s in sentences(doc) if re.search(r"\b(shall|must|agrees? to|is required to|is responsible|will pay|has to)\b", s.text, re.I)]
    mine = [s for s in sents if any(re.search(rf"\b{w}\b", s.text, re.I) for w in _role_words(role))] or \
        [s for s in sents if re.search(r"\byou\b", s.text, re.I)] or sents
    if not mine:
        return None
    return Understood("obligations", [_plain(s, role) for s in mine[:6]],
                      "Here is what you must do under this document." if role or mine is not sents
                      else "Here is what each side must do.")


def money(q, doc, f: Facts, role) -> Optional[Understood]:
    low = q.lower()
    kinds = [k for k, pat in MONEY_KINDS if re.search(pat, low)]
    if re.search(r"\bemi\b|instal", low):
        kinds.insert(0, "instalment")
    pool = [m for m in f.money if m.kind in kinds] if kinds else []
    rates = [r for r in f.rates if (r.kind == "interest" and "interest" in low) or (kinds and r.kind == "charge" and any(k in r.sentence.lower() for k in kinds))]
    every = re.search(r"\b(all|every|total|list|each)\b|fees and charges|what (?:do|will) i (?:have to )?pay|costs?\b", low)
    if not pool and not rates:
        if not every:
            return None
        pool = f.money
    if every and set(kinds) <= {"fee"}:
        kinds, pool = [], f.money
    seen, lines = set(), []
    for m in pool + rates:
        key = (m.clause.clause_id, m.sentence)
        if key in seen:
            continue
        seen.add(key)
        lines.append(_plain(Sent(m.clause, m.sentence), role))
    if re.search(r"\b(return|refund|back|wapas|varum|aagum)\b", low):
        for s2 in sentences(doc):
            if re.search(r"return|refund", s2.text, re.I) and any(k in s2.text.lower() for k in kinds or ["deposit"]) \
                    and (s2.clause.clause_id, s2.text) not in seen:
                seen.add((s2.clause.clause_id, s2.text))
                lines.append(_plain(s2, role))
    if not lines:
        return None
    first = (pool or rates)[0]
    if every and not kinds:
        lead = f"There are {len(lines)} amounts in this document." if len(lines) > 1 else None
    else:
        label = first.kind if first.kind not in ("amount", "fee") else "amount"
        lead = f"The {label} is {first.value}{' a month' if first.monthly and 'month' not in first.value.lower() else ''}."
        if first in rates:
            per = re.search(re.escape(first.value) + r"\s*(per (?:year|annum|month|day)|a year|a month)", first.sentence, re.I)
            name = "interest rate" if first.kind == "interest" else first.kind
            lead = f"The {name} is {first.value}{' ' + simplify(per.group(1)).lower() if per else ''}."
    return Understood("money", lines[:7], lead)


def periods(q, doc, f: Facts, role) -> Optional[Understood]:
    low = q.lower()
    kinds = [k for k, pat in PERIOD_KINDS if re.search(pat, low)]
    if re.search(r"how long|duration|period|tenure|valid|last", low) and not kinds:
        kinds = ["term", "lock-in", "notice", "bond", "probation", "repayment"]
    pool = [p for p in f.periods if p.kind in kinds]
    if not pool:
        return None
    lines, seen = [], set()
    for p in pool:
        if p.sentence in seen:
            continue
        seen.add(p.sentence)
        lines.append(_plain(Sent(p.clause, p.sentence), role))
    p = pool[0]
    label = {"notice": "notice period", "lock-in": "lock-in period", "bond": "bond period", "probation": "probation period",
             "grace": "grace period", "refund time": "time to get your money back", "repayment": "repayment period"}.get(p.kind)
    lead = f"The {label} is {p.value}." if label else f"It runs for {p.value}."
    return Understood("period", lines[:4], lead)


def dates(q, doc, f: Facts, role) -> Optional[Understood]:
    from app.qa.retrieve import tokens
    words = set(tokens(q, expand=True)) - {"when", "due", "date", "pay", "deadlin"}
    if words:
        due = [d for d in f.due_days if words & set(tokens(d.sentence))]
        if due:
            d = due[0]
            m = re.search(r"(?:on or before|by|on|before)\s+the\s+" + re.escape(d.value) + r"\w*[^.,;]*", d.sentence, re.I)
            what = next((x for x in f.money if x.sentence == d.sentence), None)
            lead = (f"The {what.kind} of {what.value} is due {simplify(m.group(0))[0].lower() + simplify(m.group(0))[1:]}."
                    if what and m else None)
            return Understood("dates", [_plain(Sent(d.clause, d.sentence), role)], lead)
        timed = [s for s in sentences(doc) if (DURATION.search(s.text) or DAY_OF_MONTH.search(s.text) or DATE.search(s.text))]
        ranked = sorted([(len(words & set(tokens(s.text + " " + (s.clause.title or "")))), i, s) for i, s in enumerate(timed)],
                        key=lambda x: (-x[0], x[1]))
        if ranked and ranked[0][0] >= max(1, min(2, len(words))):
            best = [s for sc, i, s in ranked if sc == ranked[0][0]][:2]
            return Understood("dates", [_plain(s, role) for s in best], None)
        return None
    pool = f.due_days + f.dates
    pool += [p for p in f.periods if p.kind in ("notice", "refund time", "grace")]
    if not pool:
        return None
    lines, seen = [], set()
    for d in sorted(pool, key=lambda d: [c.clause_id for c in doc.clauses].index(d.clause.clause_id)):
        if d.sentence in seen:
            continue
        seen.add(d.sentence)
        lines.append(_plain(Sent(d.clause, d.sentence), role))
    return Understood("dates", lines[:6], "These are the dates and deadlines in it.")


def overview(q, doc, f: Facts, analysis, role) -> Understood:
    from app.analysis.classify import looks_like_agreement
    type_names = {"rental": "a rental agreement", "employment": "an employment or offer letter", "loan": "a loan agreement",
                  "insurance": "an insurance policy", "tos": "terms of service"}
    kind = type_names.get(getattr(analysis, "document_type", "other") if analysis else "other",
                          "an agreement" if looks_like_agreement(doc) else "a document")
    lines: list[Line] = []
    if f.parties and f.party_clause is not None:
        who = " and ".join(f"{n} ({r.lower()})" for n, r in f.parties[:2])
        lines.append(Line(f"This is {kind} between {who}.", f.party_clause))
    elif doc.clauses:
        lines.append(Line(f"This is {kind}. {simplify(split_sentences(doc.clauses[0].text or doc.clauses[0].title or '')[0] if doc.clauses[0].text else '', role)}".strip(), doc.clauses[0]))
    priority = ["rent", "stipend", "salary", "loan amount", "instalment", "deposit", "maintenance", "fee", "penalty"]
    used = set()
    for k in priority:
        m = f.first(k)
        if m and m.sentence not in used and len(lines) < 4:
            used.add(m.sentence)
            lines.append(_plain(Sent(m.clause, m.sentence), role))
    for k in ("term", "lock-in", "bond", "notice"):
        p = f.first(k, "periods")
        if p and p.sentence not in used and len(lines) < 6:
            used.add(p.sentence)
            lines.append(_plain(Sent(p.clause, p.sentence), role))
    if analysis and analysis.top_risks:
        r = analysis.top_risks[0]
        c = doc.clause(r.clause)
        n = len(analysis.top_risks)
        lines.append(Line(f"There {'is 1 thing' if n == 1 else f'are {n} things'} to watch. The most serious: {r.reason}", c))
    if len(lines) < 3:  # a report or letter: its first points
        for s in sentences(doc)[1:6]:
            if s.text not in used and len(lines) < 5:
                lines.append(_plain(s, role))
    out: list[Line] = []
    for l in lines:
        if l.clause is None or any(l.text in o.text or o.text in l.text for o in out):
            continue
        out.append(l)
    return Understood("overview", out, None)


def risks(q, doc, analysis, role) -> Optional[Understood]:
    if analysis is None:
        return None
    if not analysis.top_risks:
        return Understood("risks", [], "I didn't find any clause matching the common risk checks. That doesn't mean it is safe: read the clauses, and ask if anything is unclear.")
    lines = []
    for r in analysis.top_risks:
        c = doc.clause(r.clause)
        if c is None:
            continue
        sev = {"red": "Serious", "amber": "Check this", "green": "Fine"}.get(r.severity, "")
        lines.append(Line(f"{sev}: {r.reason}", c))
    reds = sum(1 for r in analysis.top_risks if r.severity == "red")
    lead = (f"I found {len(lines)} things to watch, {reds} of them serious." if reds else f"I found {len(lines)} things to check.")
    return Understood("risks", lines, lead)


def explain_clause(q, doc, analysis, role) -> Optional[Understood]:
    m = re.search(r"\b(?:clause|section|para(?:graph)?|point)\s+(\d{1,2}(?:\.\d{1,2})*)", q, re.I)
    if not m:
        return None
    c = doc.clause(m.group(1))
    if c is None:
        return None
    parts = [c] + [x for x in doc.clauses if x.parent_id == c.clause_id]
    lines = []
    for p in parts:
        for s in split_sentences(p.text or "")[:3]:
            lines.append(Line(simplify(s, role), p))
    if not lines and c.title:
        lines.append(Line(f"This is the heading '{c.title}'.", c))
    flag = next((r for r in (analysis.flags if analysis else []) if r.clause in [p.clause_id for p in parts]), None)
    if flag:
        lines.append(Line(f"Why it matters: {flag.reason}", doc.clause(flag.clause)))
    for term, meaning in GLOSSARY.items():
        if re.search(rf"\b{term}", " ".join(p.text or "" for p in parts), re.I) and len(lines) < 7:
            lines.append(Line(f"'{term.capitalize()}' means {meaning}", c))
            break
    return Understood("explain", lines[:7], f"{c.name} in simple words:")


def who(q, doc, f: Facts, role) -> Optional[Understood]:
    if not f.parties:
        return None
    low = q.lower()
    for name, r in f.parties:
        if r.lower() in low:
            return Understood("who", [Line(f"The {r.lower()} is {name.rstrip('.')}.", f.party_clause)], None)
    if re.search(r"\b(parties|who (?:is|are) (?:involved|in it|signing))\b", low):
        return Understood("who", [Line(" and ".join(f"{n} ({r.lower()})" for n, r in f.parties), f.party_clause)], "The parties are:")
    return None


GLOSSARY = {
    "lock-in": "a minimum period you must stay; leaving earlier usually costs money.",
    "forfeit": "to lose money or a right as a penalty.",
    "security deposit": "money held by the other side to cover unpaid dues or damage, returned at the end minus deductions.",
    "arbitration": "settling a dispute through a private decision-maker instead of a court; the decision is usually final.",
    "jurisdiction": "which courts can hear a dispute.",
    "indemnify": "to pay for the other side's losses if something goes wrong because of you.",
    "indemnity": "a promise to pay for the other side's losses.",
    "liquidated damages": "a fixed amount you agree in advance to pay if you break a promise.",
    "hypothecat": "pledging goods (like stock or a vehicle) as security for a loan while you keep using them; the lender can take them if you default.",
    "guarantor": "a person who promises to repay if the borrower doesn't. The guarantor can be asked for the full amount.",
    "personal guarantee": "a promise by a person to repay the loan from their own money if the borrower doesn't.",
    "penal interest": "extra interest charged on late payments.",
    "prepayment": "paying back a loan earlier than planned. Some lenders charge a fee for it.",
    "foreclos": "closing a loan fully before the end of its term.",
    "reducing balance": "interest is charged only on the amount still owed, so it falls as you repay.",
    "instalment": "a fixed amount paid at regular times until a loan is repaid.",
    "notice period": "how much warning you must give before ending the agreement.",
    "sublet": "renting the place, or part of it, to someone else.",
    "renewal": "continuing the agreement for another term.",
    "escalation": "a planned increase, usually in rent, at set times.",
    "stamp duty": "a government tax paid to make an agreement legally valid.",
    "notari": "signed in front of a notary, who confirms who signed.",
    "breach": "breaking a promise in the agreement.",
    "default": "failing to pay or do what the agreement requires.",
    "recall the": "the lender demanding the whole loan back at once.",
    "outstanding": "the amount still owed.",
    "collateral": "something of value pledged as security for a loan.",
    "waive": "to give up a right or a charge.",
    "force majeure": "events outside anyone's control (floods, war, pandemics) that excuse delays.",
    "confidential": "information you must not share with others.",
    "intellectual property": "ownership of ideas, code, designs and other creative work.",
    "non-compete": "a promise not to work for competitors for some time.",
    "probation": "a trial period at the start of a job, often with shorter notice.",
    "stipend": "a fixed payment to an intern or trainee.",
    "bond": "a promise to stay for a minimum time, with money to pay if you leave early.",
    "liable": "legally responsible to pay or make good.",
    "lien": "a right to keep someone's property until a debt is paid.",
    "encumbrance": "a claim or charge on a property, like a loan against it.",
    "maintenance charge": "money for upkeep of the building or shared areas.",
    "ctc": "cost to company: the total yearly cost of employing you, not the same as take-home pay.",
    "tds": "tax deducted at source: tax taken out before you are paid.",
    "deduction": "money taken out of an amount before it is paid to you.",
}


def define(q, doc, role) -> Optional[Understood]:
    low = q.lower()
    if not re.search(r"\b(mean|meaning|means|define|definition|what is|what's|what are)\b", low):
        return None
    for term, meaning in sorted(GLOSSARY.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(term.split()[0])}", low) and (len(term.split()) == 1 or term in low):
            shown = re.search(rf"\b{re.escape(term.split()[0])}[\w-]*(?:\s+\w+)?" if len(term.split()) > 1 else rf"\b{re.escape(term)}[\w-]*", low)
            name = shown.group(0) if shown else term
            lines = [Line(f"In general, '{name}' means {meaning}", None)]
            use = next((s for s in sentences(doc) if re.search(rf"\b{re.escape(term)}", s.text, re.I)), None)
            if use:
                lines.append(Line(f"In this document: {simplify(use.text, role)}", use.clause))
            return Understood("define", lines, None)
    return None


INTENTS = [
    ("explain", r"\b(explain|meaning of|mean|simple words|simplify|in simple)\b.*\b(clause|section|para(?:graph)?|point)\s+\d|\b(clause|section)\s+\d+(?:\.\d+)*\b.*\b(mean|explain|simple)"),
    ("overview", r"\bsummar|\b(overview|what is this|what's this|about this|what does (?:this|it|the (?:document|agreement|contract|paper)) say|what is (?:it|this document|this agreement) about|main points|key points|tell me about (?:this|it|the (?:document|agreement|contract|paper|report|letter|policy))\b|explain (?:this|it|everything|the (?:document|agreement|contract|paper|report|letter|policy))\b|in short|gist|tl;?dr|what kind of)\b"),
    ("risks", r"\b(risks?|risky|worry|worried|worries|catch|catches|hidden|unfair|red flags?|danger\w*|careful|watch out|problems?|traps?|bad clauses?|should i sign|safe to sign|anything wrong|concerns?)\b"),
    ("leave", _LEAVE + r"|\bearly exit\b|\bbreak the (?:lease|agreement)\b"),
    ("define", r"(\bmean|\bmeaning\b|\bdefin|\bwhat(?: is|'s) an? )\b.*\b(" + "|".join(re.escape(k.split()[0]) for k in GLOSSARY) + r")"
               r"|\b(" + "|".join(re.escape(k.split()[0]) for k in GLOSSARY) + r")\w*\b.*\bmean"),
    ("who", r"^\s*who\b|\bparties\b"),
    ("consequence", r"\bwhat (?:happens|will happen|if)\b|\bif (?:i|we|the|my)\b.*\?$|\bif (?:i|we) (?:miss|don't|do not|fail|pay late|default|break|delay)"),
    ("permission", r"^\s*(can|could|may|am|is|are)\s+(i|we|my|the|they|he|she|it)\b.*|\ballowed\b|\bpermitted\b"),
    ("obligations", r"\b(must i|do i have to|have to|am i required|my (?:duties|responsibilit|obligations)|what (?:do|should) i (?:need to )?do|obligation|rules?|conditions|dos and don'?ts|not allowed|what am i (?:not )?allowed|(?:can'?t|cannot|shouldn'?t|must not) i\b|what (?:can'?t|cannot|shouldn'?t) i|prohibit|restrict)"),
    ("dates", r"^\s*when\b|\bdue date|\bdeadline|\bby when\b|\bwhen (?:is|do|should|must)\b"),
    ("money", r"\b(how much|amount|amounts|total|cost|costs|price|fee|fees|charge|charges|rent|deposit|salary|stipend|emi|instal|interest|penalt|fine|pay)\b"),
    ("period", r"\b(how long|period|lock[- ]?in|notice|duration|tenure|term|bond|probation|valid)\b"),
    ("dates", r"\b(when|date|dates|deadline|due|by when|last day)\b"),
]


def detect(q: str) -> list[str]:
    seen, out = set(), []
    for name, pat in INTENTS:
        if name not in seen and re.search(pat, q, re.I):
            seen.add(name)
            out.append(name)
    return out


_DOC_OVERVIEW = re.compile(r"\bsummar|\b(overview|what is this|what's this|about this|what does (?:this|it) say|"
                          r"key points?|tell me about|explain (?:this|the|it|everything)|in short|gist|tl;?dr|what kind of|"
                          r"what is it about|main idea|purpose of (?:this|the) (?:document|report|paper))\b", re.I)
_DOC_MAIN = re.compile(r"\b(main (?:point|idea|message|argument|conclusion)|central idea|bottom line|takeaway|key message|"
                       r"what does it conclude|conclusion)\b", re.I)


def doc_answer(q: str, doc: IngestedDocument, analysis, role: Optional[str]) -> Optional[Understood]:
    """Questions about a report, plan, letter...: summary, main point, the section a question is about."""
    from app.qa import explain as ex
    from app.analysis.genre import detect
    intents = [n for n, pat in INTENTS if re.search(pat, q, re.I)]
    if "explain" in intents:
        r = explain_clause(q, doc, analysis, role)
        if r:
            return r
    if "define" in intents:
        r = define(q, doc, role)
        if r:
            return r
    sec = re.search(r"\b(?:section|part|chapter|clause|point)\s+(\d+(?:\.\d+)*)\b", q, re.I)
    if sec and doc.clause(sec.group(1)) is not None:
        c = doc.clause(sec.group(1))
        part = next((p for p in ex.model(doc).parts if p.head is c), None) or \
            ex.Part(c, [c], [x for x in ex.model(doc).sents if x.clause is c or x.clause.parent_id == c.clause_id])
        rows = ex.rows(part)
        lines = ([Line(ex.table_summary(rows), rows[0].clause)] if rows else []) + \
            [Line(simplify(x.text, role), x.clause) for x in (rows[:8] if rows else ex.key_sentences(part, 4))]
        if lines:
            return Understood("section", lines, f"{c.name}{', ' + (c.title.title() if c.title and c.title.isupper() else c.title) if c.title else ''}:")
    if re.search(r"\b(next steps?|happen next|what next|what's next|what (?:should|do) (?:i|we) do|action items?|recommend\w*|"
                 r"way forward|what (?:is|are) (?:being )?asked|to do next)\b", q, re.I):
        acts = [p for p in ex.explain_points(doc) if p.heading in ("Next steps", "What it asks you to do") and p.clause is not None]
        if acts:
            return Understood("next_steps", [Line(p.text, p.clause) for p in acts], "Here is what it says to do next.")
    if _DOC_MAIN.search(q):
        pts = ex.main_point(doc, 2)
        if pts:
            return Understood("main_point", [Line(simplify(x.text, role), x.clause) for x in pts], "The main point is this.")
    if _DOC_OVERVIEW.search(q):
        g = detect(doc)
        pts = [p for p in ex.explain_points(doc) if p.clause is not None][1:9]
        lead = f"This is {g.label}{': ' + g.title if g.title else ''}."
        return Understood("overview", [Line(p.text if p.say is None else p.say, p.clause) for p in pts], lead)
    part = ex.section_for(q, doc)
    if part is not None:
        rows = ex.rows(part)
        lines: list[Line] = []
        extra = ex.extra_words(q, part)
        focused = ex.relevant(q, doc, 3, within=part, need=extra) if extra else []
        if focused:
            title = part.title or part.head.name
            return Understood("section", [Line(simplify(x.text, role), x.clause) for x in focused],
                              f"{part.head.name}, {title}, covers this.")
        if rows:
            lines.append(Line(ex.table_summary(rows), rows[0].clause))
            lines += [Line(simplify(x.text, role), x.clause) for x in rows[:8]]
        else:
            lines += [Line(simplify(x.text, role), x.clause) for x in ex.key_sentences(part, 4)]
        if lines:
            title = part.title or part.head.name
            return Understood("section", lines, f"{part.head.name}, {title}, covers this.")
    for intent in intents:
        if intent in ("money", "dates", "period", "who"):
            f = facts(doc)
            fn = {"money": money, "dates": dates, "period": periods, "who": who}[intent]
            r = fn(q, doc, f, role)
            if r is not None:
                return r
    best = ex.relevant(q, doc, 3)
    if best:
        return Understood("relevant", [Line(simplify(x.text, role), x.clause) for x in best], None)
    return None


def answer(q: str, doc: IngestedDocument, analysis, role: Optional[str] = None) -> Optional[Understood]:
    from app.voice.normalize import normalize_transcript, translate_terms
    from app.analysis.genre import is_agreement
    q = translate_terms(normalize_transcript(q))  # "kiraya kitna hai" -> rent how much; "four" -> 4
    one = focused(q, doc, role)
    if one is not None:
        return one
    brief = bool(BRIEF.search(q))
    if not is_agreement(doc):
        out = doc_answer(q, doc, analysis, role)
        return shorten(out) if out is not None and brief else out
    f = facts(doc)
    for intent in detect(q):
        fn = {
            "explain": lambda: explain_clause(q, doc, analysis, role),
            "overview": lambda: overview(q, doc, f, analysis, role),
            "risks": lambda: risks(q, doc, analysis, role),
            "leave": lambda: what_if_leave(q, doc, f, role),
            "define": lambda: define(q, doc, role),
            "who": lambda: who(q, doc, f, role),
            "permission": lambda: permission(q, doc, f, role),
            "consequence": lambda: consequences(q, doc, f, role),
            "obligations": lambda: obligations(q, doc, f, role),
            "money": lambda: money(q, doc, f, role),
            "period": lambda: periods(q, doc, f, role),
            "dates": lambda: dates(q, doc, f, role),
        }[intent]
        out = fn()
        if out is not None:
            return shorten(out) if brief else out
    return None



# --------------------------------------------------------------------------- one specific fact
# "Tell me on which day the report is done. Only the date." -> "Nov 28, 2026." with its line, nothing else.

BRIEF = re.compile(r"\b(only|just)\b(?!\s+(?:if|when|because))|\bin (?:one|a single|1) (?:sentence|line|word)\b|\bone[- ]word\b|"
                   r"\bbriefly\b|\bin short\b|\bshort answer\b|\byes or no\b|\bno need to explain\b|\bnothing else\b", re.I)
_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
ANY_DATE = re.compile(
    rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b"                      # Nov 28, 2026
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTHS}\.?,?\s+\d{{4}}\b"             # 28 November 2026
    r"|\b\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})\b|\b\d{4}-\d{2}-\d{2}\b"               # 28/11/2026, 2026-11-28
    rf"|\b{_MONTHS},?\s+\d{{4}}\b",                                                       # NOVEMBER 2026
    re.I)
_WHEN_Q = re.compile(r"\b(when|date|dated|day|which day|what day|deadline|due|submitted on|completed on|year|month)\b", re.I)
_WHO_Q = re.compile(r"\b(who (?:wrote|made|prepared|submitted|did|authored|created)|author|written by|submitted by|"
                    r"prepared by|whose|name of the (?:student|author|candidate)|by whom)\b", re.I)
_DATE_LABEL = re.compile(r"\b(date|dated|submitted|submission|completed|completion|done|finished|issued|prepared|"
                         r"published|effective|signed|commenc\w*|start\w*|made on|executed)\b", re.I)
_BY_LINE = re.compile(r"^\s*(?:submitted|prepared|written|presented|compiled|done|authored|created)\s+by\b[:\s]*(.*)$", re.I)


def _date_kind(q: str) -> bool:
    return bool(_WHEN_Q.search(q)) and not re.search(r"\b(how long|how many days|period|duration)\b", q, re.I)


def focused(q: str, doc: IngestedDocument, role: Optional[str] = None) -> Optional[Understood]:
    """Answer a question that wants one fact (a date, who made it) with just that fact and its line."""
    from app.analysis.genre import is_agreement
    from app.qa.noise import asks_about_file, is_metadata
    from app.qa.retrieve import tokens
    brief = bool(BRIEF.search(q))
    agreement = is_agreement(doc)
    if agreement and not brief:
        return None                       # agreements: the dates/money/... intents answer with their context
    about_file = asks_about_file(q)
    lines = sentences(doc, keep_metadata=True)
    qwords = set(tokens(q)) - {"date", "day", "when", "which", "tell", "onli", "only", "just", "report", "document"}

    if _WHO_Q.search(q):
        for i, x in enumerate(lines):
            m = _BY_LINE.match(x.text)
            if m:
                name = m.group(1).strip() or (lines[i + 1].text.strip() if i + 1 < len(lines) and lines[i + 1].clause is x.clause else "")
                name = re.split(r"\s+(?:Department|Dept\.?|Roll|Reg(?:ister)?\.?|Under the guidance|Guided by)\b", name)[0].strip(" ,.")
                if name:
                    lead = f"{name}." if brief else f"It was {x.text.split(' by')[0].strip().lower()} by {name}."
                    return Understood("who", [Line(x.text if m.group(1).strip() else f"{x.text} {name}", x.clause)], lead, brief)

    if _date_kind(q):
        best, best_score = None, -99.0
        for i, x in enumerate(lines):
            for m in ANY_DATE.finditer(x.text):
                sc = 0.0
                if _DATE_LABEL.search(x.text):
                    sc += 3
                sc += 2 * len(qwords & set(tokens(x.text)))
                if re.search(r"\b\d{1,2}\b", m.group(0)) and re.search(r"\d{4}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2}", m.group(0)):
                    sc += 1.5                      # a full date beats "NOVEMBER 2026"
                if is_metadata(x.text) and not about_file:
                    sc -= 6                        # file creation/modified dates are not the document's date
                if x.clause.clause_id == "preamble":
                    sc += 0.5                      # title pages carry the document's own date
                sc -= i * 0.001                    # earlier wins a tie
                if sc > best_score:
                    best, best_score = (x, m.group(0)), sc
        if best is not None and best_score > -1:
            x, value = best
            label = (re.match(r"^\s*([A-Za-z][A-Za-z ]{2,40}?)\s*:", x.text) or [None, ""])[1].lower()
            verb = next((v for k, v in (("submi", "submitted"), ("complet", "completed"), ("issu", "issued"),
                                        ("publish", "published"), ("sign", "signed"), ("effective", "effective from"),
                                        ("prepar", "prepared")) if k in label or k in x.text.lower()[:40]), None)
            lead = f"{value}." if brief else (f"It was {verb} on {value}." if verb and verb != "effective from"
                                              else f"It is effective from {value}." if verb else f"It is dated {value}.")
            return Understood("dates", [Line(x.text, x.clause)], lead, brief)
    return None


def shorten(u: Understood) -> Understood:
    """The user asked for a short answer: the lead, or the single best line."""
    u.brief = True
    u.lines = u.lines[:1]
    return u

# --------------------------------------------------------------------------- Tamil / Hindi wording
_KIND_TR = {
    "rent": ("வாடகை", "किराया", "ಬಾಡಿಗೆ", "అద్దె", "വാടക"), "deposit": ("வைப்புத்தொகை", "जमा राशि", "ಡೆಪಾಸಿಟ್", "డిపాజిట్", "ഡെപ്പോസിറ്റ്"), "stipend": ("உதவித்தொகை", "स्टाइपेंड", "ಸ್ಟೈಫಂಡ್", "స్టైపెండ్", "സ്റ്റൈപ്പൻഡ്"),
    "salary": ("சம்பளம்", "वेतन", "ಸಂಬಳ", "జీతం", "ശമ്പളം"), "instalment": ("தவணை", "किस्त", "ಕಂತು", "వాయిదా", "തവണ"), "loan amount": ("கடன் தொகை", "लोन राशि", "ಸಾಲದ ಮೊತ್ತ", "లోన్ మొత్తం", "ലോൺ തുക"),
    "maintenance": ("பராமரிப்புக் கட்டணம்", "मेंटेनेंस शुल्क", "ಮೇಂಟೆನೆನ್ಸ್ ಶುಲ್ಕ", "మెయింటెనెన్స్ ఛార్జీ", "മെയിന്റനൻസ് ചാർജ്"), "late fee": ("தாமதக் கட்டணம்", "देरी शुल्क", "ವಿಳಂಬ ಶುಲ್ಕ", "ఆలస్య రుసుము", "ലേറ്റ് ഫീ"),
    "penalty": ("அபராதம்", "जुर्माना", "ದಂಡ", "జరిమానా", "പിഴ"), "interest rate": ("வட்டி விகிதம்", "ब्याज दर", "ಬಡ್ಡಿ ದರ", "వడ్డీ రేటు", "പലിശ നിരക്ക്"), "amount": ("தொகை", "राशि", "ಮೊತ್ತ", "మొత్తం", "തുക"),
    "notice period": ("அறிவிப்புக் காலம்", "नोटिस अवधि", "ನೋಟಿಸ್ ಅವಧಿ", "నోటీస్ వ్యవధి", "നോട്ടീസ് കാലാവധി"), "lock-in period": ("லாக்-இன் காலம்", "लॉक-इन अवधि", "ಲಾಕ್-ಇನ್ ಅವಧಿ", "లాక్-ఇన్ వ్యవధి", "ലോക്ക്-ഇൻ കാലാവധി"),
    "bond period": ("பத்திரக் காலம்", "बॉन्ड अवधि", "ಬಾಂಡ್ ಅವಧಿ", "బాండ్ వ్యవధి", "ബോണ്ട് കാലാവധി"), "probation period": ("தகுதிகாண் காலம்", "प्रोबेशन अवधि", "ಪ್ರೊಬೇಷನ್ ಅವಧಿ", "ప్రొబేషన్ వ్యవధి", "പ്രൊബേഷൻ കാലാവധി"),
    "owner": ("உரிமையாளர்", "मालिक", "ಮಾಲೀಕರು", "యజమాని", "ഉടമസ്ഥൻ"), "tenant": ("வாடகைதாரர்", "किरायेदार", "ಬಾಡಿಗೆದಾರರು", "అద్దెదారు", "വാടകക്കാരൻ"), "lender": ("கடன் கொடுப்பவர்", "कर्ज़ देने वाला", "ಸಾಲ ನೀಡುವವರು", "అప్పు ఇచ్చేవారు", "വായ്പ നൽകുന്നയാൾ"),
    "borrower": ("கடன் வாங்குபவர்", "कर्ज़दार", "ಸಾಲ ಪಡೆಯುವವರು", "అప్పు తీసుకునేవారు", "വായ്പ എടുക്കുന്നയാൾ"),
}
_LEADS = [
    (r"^It was submitted on (.+?)\.$", "இது {0} அன்று சமர்ப்பிக்கப்பட்டது.", "यह {0} को जमा किया गया।", "ಇದನ್ನು {0} ರಂದು ಸಲ್ಲಿಸಲಾಗಿದೆ.", "ఇది {0}న సమర్పించబడింది.", "ഇത് {0}-ൽ സമർപ്പിച്ചു."),
    (r"^It was completed on (.+?)\.$", "இது {0} அன்று முடிக்கப்பட்டது.", "यह {0} को पूरा हुआ।", "ಇದು {0} ರಂದು ಪೂರ್ಣಗೊಂಡಿತು.", "ఇది {0}న పూర్తయింది.", "ഇത് {0}-ൽ പൂർത്തിയായി."),
    (r"^It was issued on (.+?)\.$", "இது {0} அன்று வழங்கப்பட்டது.", "यह {0} को जारी किया गया।", "ಇದನ್ನು {0} ರಂದು ನೀಡಲಾಯಿತು.", "ఇది {0}న జారీ చేయబడింది.", "ഇത് {0}-ൽ നൽകി."),
    (r"^It was published on (.+?)\.$", "இது {0} அன்று வெளியிடப்பட்டது.", "यह {0} को प्रकाशित हुआ।", "ಇದು {0} ರಂದು ಪ್ರಕಟವಾಯಿತು.", "ఇది {0}న ప్రచురించబడింది.", "ഇത് {0}-ൽ പ്രസിദ്ധീകരിച്ചു."),
    (r"^It was signed on (.+?)\.$", "இது {0} அன்று கையெழுத்திடப்பட்டது.", "इस पर {0} को हस्ताक्षर हुए।", "ಇದಕ್ಕೆ {0} ರಂದು ಸಹಿ ಮಾಡಲಾಗಿದೆ.", "దీనిపై {0}న సంతకం చేయబడింది.", "ഇതിൽ {0}-ൽ ഒപ്പുവെച്ചു."),
    (r"^It was prepared on (.+?)\.$", "இது {0} அன்று தயாரிக்கப்பட்டது.", "यह {0} को तैयार किया गया।", "ಇದನ್ನು {0} ರಂದು ಸಿದ್ಧಪಡಿಸಲಾಗಿದೆ.", "ఇది {0}న సిద్ధం చేయబడింది.", "ഇത് {0}-ൽ തയ്യാറാക്കി."),
    (r"^It is effective from (.+?)\.$", "இது {0} முதல் நடைமுறைக்கு வருகிறது.", "यह {0} से लागू है।", "ಇದು {0} ರಿಂದ ಜಾರಿಗೆ ಬರುತ್ತದೆ.", "ఇది {0} నుండి అమలులోకి వస్తుంది.", "ഇത് {0} മുതൽ പ്രാബല്യത്തിൽ വരും."),
    (r"^It is dated (.+?)\.$", "இதன் தேதி {0}.", "इसकी तारीख {0} है।", "ಇದರ ದಿನಾಂಕ {0}.", "దీని తేదీ {0}.", "ഇതിന്റെ തീയതി {0} ആണ്."),
    (r"^It was (?:submitted|prepared|written|presented|compiled|done|authored|created) by (.+?)\.$", "இதைச் சமர்ப்பித்தவர் {0}.", "इसे {0} ने जमा किया।", "ಇದನ್ನು {0} ಸಲ್ಲಿಸಿದ್ದಾರೆ.", "దీనిని {0} సమర్పించారు.", "ഇത് സമർപ്പിച്ചത് {0} ആണ്."),
    (r"^Yes, it costs you\. (.+?) is inside the (.+?)\.$", "ஆம், இதற்குச் செலவாகும். {0} என்பது {1} காலத்துக்குள் வருகிறது.", "हाँ, इसकी कीमत चुकानी होगी। {0}, {1} के अंदर है।", "ಹೌದು, ಇದಕ್ಕೆ ಖರ್ಚಾಗುತ್ತದೆ. {0}, {1} ಒಳಗೆ ಬರುತ್ತದೆ.", "అవును, దీనికి ఖర్చు అవుతుంది. {0}, {1} లోపల ఉంది.", "അതെ, ഇതിന് പണച്ചെലവുണ്ടാകും. {0}, {1}-ന്റെ ഉള്ളിലാണ്."),
    (r"^Yes, you can, but it costs you\. (.+?) is inside the (.+?)\.$", "முடியும், ஆனால் செலவாகும். {0} என்பது {1} காலத்துக்குள் வருகிறது.", "हाँ, कर सकते हैं, पर कीमत लगेगी। {0}, {1} के अंदर है।", "ಹೌದು, ಮಾಡಬಹುದು, ಆದರೆ ಖರ್ಚಾಗುತ್ತದೆ. {0}, {1} ಒಳಗೆ ಬರುತ್ತದೆ.", "అవును, చేయవచ్చు, కానీ ఖర్చు అవుతుంది. {0}, {1} లోపల ఉంది.", "അതെ, ചെയ്യാം, പക്ഷേ പണച്ചെലവുണ്ടാകും. {0}, {1}-ന്റെ ഉള്ളിലാണ്."),
    (r"^It can cost you, if that condition applies\. (.+?) is inside the (.+?)\.$", "அந்த நிபந்தனை பொருந்தினால் செலவாகும். {0} என்பது {1} காலத்துக்குள் வருகிறது.", "वह शर्त लागू हो तो कीमत लगेगी। {0}, {1} के अंदर है।", "ಆ ಷರತ್ತು ಅನ್ವಯವಾದರೆ ಖರ್ಚಾಗುತ್ತದೆ. {0}, {1} ಒಳಗೆ ಬರುತ್ತದೆ.", "ఆ షరతు వర్తిస్తే ఖర్చు అవుతుంది. {0}, {1} లోపల ఉంది.", "ആ നിബന്ധന ബാധകമാണെങ്കിൽ പണച്ചെലവുണ്ടാകും. {0}, {1}-ന്റെ ഉള്ളിലാണ്."),
    (r"^At (.+?), the early-leaving penalty does not apply to you\.$", "{0} கழித்து, சீக்கிரம் வெளியேறும் அபராதம் உங்களுக்குப் பொருந்தாது.", "{0} पर, जल्दी छोड़ने का जुर्माना आप पर लागू नहीं होता।", "{0} ನಂತರ, ಬೇಗನೆ ಹೊರಡುವ ದಂಡ ನಿಮಗೆ ಅನ್ವಯಿಸುವುದಿಲ್ಲ.", "{0} తర్వాత, త్వరగా నిష్క్రమించే జరిమానా మీకు వర్తించదు.", "{0} കഴിഞ്ഞാൽ, നേരത്തെ ഒഴിയുന്നതിനുള്ള പിഴ നിങ്ങൾക്ക് ബാധകമല്ല."),
    (r"^The (.+?) of (.+?) is due (.+?)\.$", "{0} {1}, {2} செலுத்த வேண்டும்.", "{0} {1}, {2} तक देना है।", "{0} {1}, {2} ರೊಳಗೆ ಪಾವತಿಸಬೇಕು.", "{0} {1}, {2} లోగా చెల్లించాలి.", "{0} {1}, {2}-നകം നൽകണം."),
    (r"^The (.+?) is (.+?)\.$", "{0}: {1}.", "{0}: {1}।"),
    (r"^It runs for (.+?)\.$", "இது {0} நீடிக்கும்.", "यह {0} तक चलता है।", "ಇದು {0} ವರೆಗೆ ಇರುತ್ತದೆ.", "ఇది {0} వరకు ఉంటుంది.", "ഇത് {0} വരെ ഉണ്ടാകും."),
    (r"^There are (\d+) amounts in this document\.$", "இந்த ஆவணத்தில் {0} தொகைகள் உள்ளன.", "इस दस्तावेज़ में {0} रकम हैं।", "ಈ ದಾಖಲೆಯಲ್ಲಿ {0} ಮೊತ್ತಗಳಿವೆ.", "ఈ డాక్యుమెంట్‌లో {0} మొత్తాలు ఉన్నాయి.", "ഈ രേഖയിൽ {0} തുകകൾ ഉണ്ട്."),
    (r"^I found (\d+) things to watch, (\d+) of them serious\.$", "கவனிக்க வேண்டியவை {0}, அவற்றில் {1} முக்கியமானவை.", "ध्यान देने लायक {0} बातें मिलीं, इनमें {1} गंभीर हैं।", "ಗಮನಿಸಬೇಕಾದ {0} ವಿಷಯಗಳು ಕಂಡುಬಂದಿವೆ, ಇವುಗಳಲ್ಲಿ {1} ಗಂಭೀರವಾದವು.", "గమనించాల్సినవి {0} ఉన్నాయి, వీటిలో {1} తీవ్రమైనవి.", "ശ്രദ്ധിക്കേണ്ട {0} കാര്യങ്ങൾ കണ്ടു, ഇതിൽ {1} എണ്ണം ഗൗരവമുള്ളതാണ്."),
    (r"^I found (\d+) things to check\.$", "சரிபார்க்க வேண்டியவை {0}.", "जाँचने लायक {0} बातें मिलीं।", "ಪರಿಶೀಲಿಸಬೇಕಾದ {0} ವಿಷಯಗಳು ಕಂಡುಬಂದಿವೆ.", "సరిచూసుకోవాల్సినవి {0} ఉన్నాయి.", "പരിശോധിക്കേണ്ട {0} കാര്യങ്ങൾ കണ്ടു."),
    (r"^(.+?) in simple words:$", "{0}, எளிய சொற்களில்:", "{0}, आसान शब्दों में:", "{0}, ಸರಳ ಮಾತುಗಳಲ್ಲಿ:", "{0}, సులభమైన మాటల్లో:", "{0}, ലളിതമായ വാക്കുകളിൽ:"),
]
_FIXED = {
    "Here is what happens if you leave or end it early.": ("சீக்கிரம் வெளியேறினால் அல்லது முடித்தால் என்ன ஆகும்:", "जल्दी छोड़ने या खत्म करने पर क्या होगा:", "ಬೇಗನೆ ಬಿಟ್ಟರೆ ಅಥವಾ ಕೊನೆಗೊಳಿಸಿದರೆ ಏನಾಗುತ್ತದೆ:", "త్వరగా వదిలేసినా లేదా ముగించినా ఏమవుతుంది:", "നേരത്തെ ഒഴിവാകുകയോ അവസാനിപ്പിക്കുകയോ ചെയ്താൽ എന്തു സംഭവിക്കും:"),
    "Here is what the document says would happen.": ("ஆவணம் சொல்வது இதுதான்:", "दस्तावेज़ के अनुसार यह होगा:", "ದಾಖಲೆಯ ಪ್ರಕಾರ ಹೀಗಾಗುತ್ತದೆ:", "డాక్యుమెంట్ ప్రకారం ఇది జరుగుతుంది:", "രേഖ അനുസരിച്ച് ഇതാണ് സംഭവിക്കുക:"),
    "Here is what you must do under this document.": ("இந்த ஆவணப்படி நீங்கள் செய்ய வேண்டியவை:", "इस दस्तावेज़ के अनुसार आपको यह करना है:", "ಈ ದಾಖಲೆಯ ಪ್ರಕಾರ ನೀವು ಮಾಡಬೇಕಾದದ್ದು:", "ఈ డాక్యుమెంట్ ప్రకారం మీరు చేయాల్సినవి:", "ഈ രേഖ പ്രകാരം നിങ്ങൾ ചെയ്യേണ്ട കാര്യങ്ങൾ:"),
    "Here is what you may not do, or may do only with permission.": ("நீங்கள் செய்யக்கூடாதவை, அல்லது அனுமதியுடன் மட்டுமே செய்யக்கூடியவை:", "आप क्या नहीं कर सकते, या केवल अनुमति से कर सकते हैं:", "ನೀವು ಏನು ಮಾಡಬಾರದು, ಅಥವಾ ಅನುಮತಿಯೊಂದಿಗೆ ಮಾತ್ರ ಏನು ಮಾಡಬಹುದು:", "మీరు ఏం చేయకూడదు, లేదా అనుమతితో మాత్రమే ఏం చేయవచ్చు:", "നിങ്ങൾ ചെയ്യാൻ പാടില്ലാത്തതോ, അനുമതിയോടെ മാത്രം ചെയ്യാവുന്നതോ ആയ കാര്യങ്ങൾ:"),
    "Here is what each side must do.": ("ஒவ்வொரு தரப்பும் செய்ய வேண்டியவை:", "हर पक्ष को यह करना है:", "ಪ್ರತಿ ಪಕ್ಷದವರು ಮಾಡಬೇಕಾದದ್ದು:", "ఇరువైపులా చేయాల్సినవి:", "ഓരോ കക്ഷിയും ചെയ്യേണ്ട കാര്യങ്ങൾ:"),
    "These are the dates and deadlines in it.": ("இதிலுள்ள தேதிகளும் கெடுகளும்:", "इसकी तारीख़ें और समय-सीमाएँ:", "ಇದರಲ್ಲಿರುವ ದಿನಾಂಕಗಳು ಮತ್ತು ಗಡುವುಗಳು:", "ఇందులోని తేదీలు మరియు గడువులు:", "ഇതിലെ തീയതികളും സമയപരിധികളും:"),
    "No, the agreement does not allow it.": ("இல்லை, ஒப்பந்தம் இதை அனுமதிக்கவில்லை.", "नहीं, अनुबंध इसकी अनुमति नहीं देता।", "ಇಲ್ಲ, ಒಪ್ಪಂದವು ಇದಕ್ಕೆ ಅನುಮತಿ ನೀಡುವುದಿಲ್ಲ.", "లేదు, అగ్రిమెంట్ దీనికి అనుమతించదు.", "ഇല്ല, കരാർ ഇതിന് അനുവാദം നൽകുന്നില്ല."),
    "Yes, the agreement allows it, with these terms.": ("ஆம், இந்த நிபந்தனைகளுடன் அனுமதிக்கிறது.", "हाँ, इन शर्तों के साथ अनुमति है।", "ಹೌದು, ಈ ಷರತ್ತುಗಳೊಂದಿಗೆ ಅನುಮತಿ ಇದೆ.", "అవును, ఈ షరతులతో అనుమతి ఉంది.", "അതെ, ഈ വ്യവസ്ഥകളോടെ അനുവാദമുണ്ട്."),
    "It doesn't give a plain yes or no, but this is what it says.": ("நேரடியாக ஆம்/இல்லை சொல்லவில்லை, ஆனால் இதைச் சொல்கிறது:", "सीधे हाँ या ना नहीं कहता, पर यह लिखा है:", "ನೇರವಾಗಿ ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಹೇಳುವುದಿಲ್ಲ, ಆದರೆ ಹೀಗೆ ಬರೆಯಲಾಗಿದೆ:", "నేరుగా అవును లేదా కాదు అని చెప్పలేదు, కానీ ఇలా ఉంది:", "നേരിട്ട് അതെ എന്നോ അല്ല എന്നോ പറയുന്നില്ല, പക്ഷെ ഇതാണ് പറയുന്നത്:"),
    "The parties are:": ("தரப்பினர்:", "पक्ष हैं:", "ಪಕ್ಷಗಳು:", "పక్షాలు:", "കക്ഷികൾ:"),
}
_PREFIX = {
    "You must also give notice: ": ("நீங்கள் அறிவிப்பும் கொடுக்க வேண்டும்: ", "आपको नोटिस भी देना होगा: ", "ನೀವು ನೋಟಿಸ್ ಕೂಡ ನೀಡಬೇಕು: ", "మీరు నోటీసు కూడా ఇవ్వాలి: ", "നിങ്ങൾ നോട്ടീസും നൽകണം: "),
    "Why it matters: ": ("ஏன் முக்கியம்: ", "क्यों ज़रूरी है: ", "ಏಕೆ ಮುಖ್ಯ: ", "ఎందుకు ముఖ్యం: ", "എന്തുകൊണ്ട് പ്രധാനം: "),
    "Serious: ": ("முக்கியம்: ", "गंभीर: ", "ಗಂಭೀರ: ", "తీవ్రమైనది: ", "ഗൗരവമുള്ളത്: "), "Check this: ": ("சரிபாருங்கள்: ", "जाँचें: ", "ಪರಿಶೀಲಿಸಿ: ", "సరిచూడండి: ", "പരിശോധിക്കുക: "),
    "In this document: ": ("இந்த ஆவணத்தில்: ", "इस दस्तावेज़ में: ", "ಈ ದಾಖಲೆಯಲ್ಲಿ: ", "ఈ డాక్యుమెంట్‌లో: ", "ഈ രേഖയിൽ: "),
}


def tr(text: Optional[str], lang: str) -> Optional[str]:
    """Our own sentences in Tamil/Hindi; the document's words stay as written."""
    from app.i18n import INDEX
    if not text or lang not in INDEX:
        return text
    i = INDEX[lang]
    if text in _FIXED:
        return _FIXED[text][i]
    for pat, *said in _LEADS:
        m = re.match(pat, text)
        if m:
            parts = [(_KIND_TR.get(g.lower(), (g,) * 5)[i] if g else "") for g in m.groups()]
            return said[i].format(*parts)
    for en, pair in _PREFIX.items():
        if text.startswith(en):
            text = pair[i] + text[len(en):]
            break
    from app import i18n
    for reason in i18n.REASONS:
        if reason in text:
            text = text.replace(reason, i18n.reason(reason, lang))
    return text


def glance(doc: IngestedDocument, lang: str = "en") -> Optional[str]:
    """One sentence with the key numbers: 'In short: rent Rs. 12,500 a month, deposit Rs. 50,000, ...'."""
    f = facts(doc)
    from app.i18n import INDEX
    i = INDEX.get(lang)
    name = lambda k: k if i is None else _KIND_TR.get(k, (k,) * 5)[i]  # noqa: E731
    month = {"en": "a month", "ta": "மாதம்", "hi": "हर महीने", "kn": "ಪ್ರತಿ ತಿಂಗಳು", "te": "ప్రతి నెలా", "ml": "ഓരോ മാസവും"}.get(lang, "a month")
    bits = []
    for k in ("rent", "stipend", "salary", "loan amount", "instalment", "deposit", "maintenance"):
        m = f.first(k)
        if m:
            bits.append(f"{name(k)} {m.value}" + (f" {month}" if m.monthly else ""))
    for k, label in (("lock-in", "lock-in period"), ("bond", "bond period"), ("notice", "notice period")):
        p = next((x for x in f.periods if x.kind == k and not re.search(r"interest|revise|renew", x.sentence, re.I)), None)
        if p:
            bits.append(f"{name(label)} {p.value}")
    if len(bits) < 2:
        return None
    head = {"en": "In short:", "ta": "சுருக்கமாக:", "hi": "संक्षेप में:", "kn": "ಸಂಕ್ಷಿಪ್ತವಾಗಿ:", "te": "క్లుప్తంగా:", "ml": "ചുരുക്കത്തിൽ:"}.get(lang, "In short:")
    return f"{head} " + ", ".join(bits[:6]) + "."
