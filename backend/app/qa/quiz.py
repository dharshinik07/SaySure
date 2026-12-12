"""G11 Comprehension check: two or three quick questions after the briefing,
with a gentle re-explanation (the clause itself) when an answer is wrong.

Basic mode builds fill-the-gap questions from the document's own sentences
(amounts, periods, percentages); for documents without numbers it asks which
section says something. AI mode asks the model for questions, then checks each
one against its clause and falls back to the basic questions if they fail.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

from app.analysis.assess import Analysis
from app.analysis.context import clauses_context
from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import Clause, IngestedDocument
from app.qa.verify import numbers_in_text
from app.voice.numbers import indian_format

LETTERS = ["A", "B", "C"]

_MONEY = re.compile(r"(?:Rs\.?|INR|₹)\s?\d(?:[\d,]*\d)?(?:\.\d+)?", re.I)
_DURATION = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(days?|weeks?|months?|years?)\b('?)", re.I)
_PERCENT = re.compile(r"\b\d+(?:\.\d+)?\s?%")
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12}


class Question(BaseModel):
    id: int
    prompt: str           # short instruction shown above the question
    text: str             # the question (or sentence with a gap)
    options: list[str]
    answer: int
    clause: str
    page: int
    citation: str
    explain: str          # spoken/shown when the answer is wrong
    say: str              # how the question is spoken


def _sentences(text: str) -> list[str]:
    from app.qa.basic import split_sentences
    return split_sentences(text)


def _money_value(s: str) -> float:
    return float(re.sub(r"[^\d.]", "", s.split(maxsplit=1)[-1]) or 0)


def _alt_money(v: str) -> list[str]:
    n = _money_value(v)
    prefix = re.match(r"(?:Rs\.?|INR|₹)\s?", v).group(0)
    alts = [n * 2, n / 2, n * 1.5]
    return [f"{prefix}{indian_format(round(a))}" for a in alts if round(a) != round(n) and a >= 1]


def _alt_duration(m: re.Match) -> list[str]:
    raw_n, unit = m.group(1).lower(), m.group(2)
    n = _WORDS.get(raw_n, int(raw_n) if raw_n.isdigit() else 1)
    base = unit.rstrip("s")
    out = []
    for k in (n * 2, n + 1, max(1, n - 1), n + 3):
        if k != n:
            word = next((w for w, v in _WORDS.items() if v == k), str(k)) if not raw_n.isdigit() else str(k)
            out.append(f"{word} {base}{'' if k == 1 else 's'}")
    return out


def _alt_percent(v: str) -> list[str]:
    n = float(v.replace("%", "").strip())
    return [f"{x:g}%" for x in (n * 2, n / 2, n + 5) if x != n]


def _options(correct: str, doc_values: list[str], alts: list[str], seed: int) -> tuple[list[str], int]:
    pool = [v for v in doc_values if v.lower() != correct.lower()] + alts
    wrong: list[str] = []
    for v in pool:
        if v.lower() != correct.lower() and v.lower() not in [w.lower() for w in wrong]:
            wrong.append(v)
        if len(wrong) == 2:
            break
    if len(wrong) < 2:
        return [], -1
    pos = seed % 3                     # deterministic position, varies by question
    opts = wrong[:]
    opts.insert(pos, correct)
    return opts, pos


def _ref(c: Clause) -> str:
    return "The opening section" if c.clause_id == "preamble" else c.name


def _say(prompt_ref: str, text: str, options: list[str], gap: bool, lang: str = "en") -> str:
    from app import i18n
    choices = "; ".join(f"{LETTERS[i]}, {o}" for i, o in enumerate(options))
    body = text.replace("____", i18n.t("blank", lang)) if gap else text
    return f"{prompt_ref}: {body} {i18n.t('quiz_is_it', lang, choices=choices)}"


def _priority_clauses(doc: IngestedDocument, analysis: Optional[Analysis]) -> list[Clause]:
    order: list[str] = []
    if analysis is not None:
        order += [f.clause for f in analysis.top_risks]
    order += [c.clause_id for c in doc.clauses]
    seen, out = set(), []
    for cid in order:
        c = doc.clause(cid)
        if c is not None and c.text and cid not in seen and cid != "preamble":
            seen.add(cid)
            out.append(c)
    return out


def basic_quiz(doc: IngestedDocument, analysis: Optional[Analysis], n: int = 3, lang: str = "en") -> list[Question]:
    from app import i18n
    from app.qa.basic import speak_quotes  # noqa: F401  (kept for parity)
    all_text = " ".join(c.text for c in doc.clauses)
    money_vals = list(dict.fromkeys(m.group(0) for m in _MONEY.finditer(all_text)))
    pct_vals = list(dict.fromkeys(m.group(0) for m in _PERCENT.finditer(all_text)))
    dur_vals = list(dict.fromkeys(m.group(0).rstrip("'") for m in _DURATION.finditer(all_text)))
    qs: list[Question] = []
    used_values: set[str] = set()
    for c in _priority_clauses(doc, analysis):
        for s in _sentences(c.text):
            found = None
            for kind, pat in (("dur", _DURATION), ("money", _MONEY), ("pct", _PERCENT)):
                m = pat.search(s)
                if m and m.group(0).lower() not in used_values:
                    found = (kind, m)
                    break
            if not found:
                continue
            kind, m = found
            correct = m.group(0).rstrip("'")
            alts = (_alt_money(correct) if kind == "money" else _alt_duration(m) if kind == "dur" else _alt_percent(correct))
            pool = money_vals if kind == "money" else dur_vals if kind == "dur" else pct_vals
            opts, ans = _options(correct, pool, alts, seed=len(qs) + len(c.clause_id))
            if ans < 0:
                continue
            gap = s[:m.start()] + "____" + s[m.start() + len(correct):].lstrip("'")
            says = i18n.t("says", lang, ref=i18n.ref(c, lang))
            qs.append(Question(id=len(qs), prompt=i18n.t("fill_gap", lang, cite=c.citation), text=gap, options=opts,
                               answer=ans, clause=c.clause_id, page=c.page_start, citation=c.citation,
                               explain=f"{says} {s}", say=_say(says.rstrip(":"), gap, opts, gap=True, lang=lang)))
            used_values.add(correct.lower())
            break
        if len(qs) >= n:
            return qs
    # Documents without many numbers (reports, notices): "Which section says this?"
    titled = [c for c in doc.clauses if c.title and c.text and c.clause_id != "preamble"]
    for c in titled:
        if len(qs) >= n or len(titled) < 3:
            break
        first = re.sub(r"^\s*[•▪●]\s*", "", re.split(r"\s+[•▪●]\s+", _sentences(c.text)[0])[0])
        others = [t.title for t in titled if t.clause_id != c.clause_id][:2]
        pos = (len(qs) * 2 + 1) % 3
        opts = others[:]
        opts.insert(pos, c.title)
        qs.append(Question(id=len(qs), prompt=i18n.t("which_section", lang), text=f"“{first}”", options=opts,
                           answer=pos, clause=c.clause_id, page=c.page_start, citation=c.citation,
                           explain=f"That's from {c.name}, {c.title}.",
                           say=f"{i18n.t('which_section', lang).rstrip('?')}: {first} " +
                               i18n.t("quiz_is_it", lang, choices="; ".join(f"{LETTERS[i]}, {o}" for i, o in enumerate(opts)))))
    return qs[:n]


# ---------------------------------------------------------------- AI questions

class _AIQ(BaseModel):
    question: str
    options: list[str]
    correct_index: int
    source_clause: str


class _AIQuiz(BaseModel):
    questions: list[_AIQ]


QUIZ_PROMPT = """Write 3 short multiple-choice questions that check whether an ordinary person understood the
most important parts of this document (money, deadlines, penalties, how it ends).
Each question: exactly 3 options, one correct, the correct answer stated in the cited clause, simple words,
and source_clause exactly as in the [Clause X | page N] labels. Amounts exactly as written. {lang}"""


def ai_quiz(doc: IngestedDocument, provider: Provider, language_line: str = "") -> list[Question]:
    raw = _AIQuiz.model_validate(provider.complete_json(
        QUIZ_PROMPT.format(lang=language_line), clauses_context(doc.clauses), strict_schema(_AIQuiz), "comprehension_quiz"))
    out: list[Question] = []
    for q in raw.questions:
        c = doc.clause(q.source_clause)
        if c is None or len(q.options) != 3 or not 0 <= q.correct_index < 3:
            continue
        if not numbers_in_text(q.options[q.correct_index], f"{c.title or ''} {c.text}"):
            continue  # a correct answer must be backed by its clause
        ref = _ref(c)
        out.append(Question(id=len(out), prompt=f"From {c.citation}", text=q.question, options=q.options,
                            answer=q.correct_index, clause=c.clause_id, page=c.page_start, citation=c.citation,
                            explain=f"{ref} says: {_sentences(c.text)[0] if c.text else ''}",
                            say=_say(q.question.rstrip('?'), "", q.options, gap=False).replace(": ", "? ", 1)))
    return out


# ---------------------------------------------------------------- answering by voice

_ORDINAL = {"a": 0, "ay": 0, "first": 0, "one": 0, "1": 0, "option a": 0,
            "b": 1, "bee": 1, "be": 1, "second": 1, "two": 1, "2": 1, "option b": 1,
            "c": 2, "see": 2, "sea": 2, "third": 2, "three": 2, "3": 2, "option c": 2}
# Tamil, Hindi, Kannada, Telugu and Malayalam, romanised and in script ("mudhal", "doosra wala", "மூணாவது", "पहला",
# "ಎರಡನೇ", "మొదటి", "മൂന്നാമത്തെ")
for _i, _words in enumerate([
        "mudhal mudhalavadhu mudhalaavadhu onnu ondru pehla pehli pahla pahli ek முதல் முதலாவது ஒன்று ஒண்ணு पहला पहली एक "
        "modalu modalane modalaneya ಮೊದಲ ಮೊದಲನೇ ಮೊದಲನೆಯದು ಒಂದು modati okati మొదటి మొదటిది ఒకటి "
        "onnamathe onnaamathe ഒന്ന് ഒന്നാമത്തെ ഒന്നാമത്തേത്",
        "irandu rendu randavadhu irandaavadhu rendaavadhu doosra doosri dusra dusri do இரண்டு ரெண்டு இரண்டாவது ரெண்டாவது दूसरा दूसरी दो "
        "eradu eradane eradaneya ಎರಡು ಎರಡನೇ ಎರಡನೆಯದು rendava రెండు రెండవ రెండవది "
        "randu randaamathe രണ്ട് രണ്ടാമത്തെ രണ്ടാമത്തേത്",
        "moonu moondru moonavadhu moonraavadhu teesra teesri tisra tisri teen மூணு மூன்று மூன்றாவது மூணாவது तीसरा तीसरी तीन "
        "mooru mooraneya ಮೂರು ಮೂರನೇ ಮೂರನೆಯದು moodu moodava మూడు మూడవ మూడవది "
        "moonnu moonnaamathe മൂന്ന് മൂന്നാമത്തെ മൂന്നാമത്തേത്"]):
    for _w in _words.split():
        _ORDINAL.setdefault(_w, _i)
_FILLER = r"(wala|wali|waala|waali|vaala|vala|वाला|वाली|valadhu|வது|தான்|thaan|dhaan|hai|है)"


def match_choice(text: str, options: list[str]) -> Optional[int]:
    # keep Indian-script vowel signs (they are not \w in Python's regex)
    t = re.sub(r"[^\w\s.,%₹\u0900-\u097F\u0B80-\u0D7F]", "", text.lower()).strip()
    t = re.sub(r"\s+" + _FILLER + r"$", "", t).strip()
    t = re.sub(r"^(it'?s|it is|answer is|the answer is|i think|option|the)\s+", "", t).strip()
    t = re.sub(r"\s+(one|option)$", "", t).strip()
    if t in _ORDINAL:
        return _ORDINAL[t]
    words = t.split()
    if words and words[0] in _ORDINAL and len(words) <= 2:
        return _ORDINAL[words[0]]
    digits = re.sub(r"[^\d]", "", t)
    for i, o in enumerate(options):
        od = re.sub(r"[^\d]", "", o)
        if digits and od and digits == od:
            return i
        if o.lower().strip("“”\" ") in t or t in o.lower():
            return i
    return None
