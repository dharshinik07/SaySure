"""Cited Q&A: retrieve -> answer with mandatory citations -> verification pass."""
from __future__ import annotations

import logging
import re
from typing import Optional

from pydantic import BaseModel, Field

from app.analysis.assess import Analysis
from app.analysis.context import clauses_context
from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import Clause, IngestedDocument
from app.privacy.pii import mask
from app.qa.prompts import ANSWER_CONTRACT, DOC_SYSTEM_NOTE, ROLE_NOTE, RUNTIME_SYSTEM_PROMPT, STRICT_RETRY
from app.qa.retrieve import ClauseIndex
from app.qa.verify import Claim, verify_claims

log = logging.getLogger("saysure")

NOT_FOUND = "This agreement does not mention that. You could ask the other party, or a lawyer, to be sure."
NOT_FOUND_DOC = "This document does not mention that."


FULL_DOC_CHARS = 90_000  # about 22k tokens: most agreements fit whole


def document_context(doc: IngestedDocument, retrieved: list[Clause]) -> str:
    """The whole document when it fits (so nothing is missed), most relevant clauses named first.
    Very long documents: the relevant clauses plus everything they refer to, their parents and children."""
    ids = [c.clause_id for c in retrieved]
    head = f"MOST RELEVANT CLAUSES (check the rest too): {', '.join(ids) or 'none found by search'}\n\n"
    total = sum(len(c.text or "") + len(c.title or "") + 40 for c in doc.clauses)
    if total <= FULL_DOC_CHARS:
        return head + "THE WHOLE DOCUMENT:\n" + clauses_context(doc.clauses, max_chars=FULL_DOC_CHARS + 5_000)
    wanted = set(ids)
    for c in retrieved:
        wanted.update(c.references)
        if c.parent_id:
            wanted.add(c.parent_id)
        wanted.update(x.clause_id for x in doc.clauses if x.parent_id == c.clause_id)
    wanted.update(x.clause_id for x in doc.clauses if x.clause_id in ("preamble",) or (x.title and re.search(
        r"definition|interpretation", x.title, re.I)))
    picked = [c for c in doc.clauses if c.clause_id in wanted]
    return head + "RELEVANT PARTS OF A LONG DOCUMENT:\n" + clauses_context(picked, max_chars=FULL_DOC_CHARS)


def not_found_text(doc: IngestedDocument, lang: str = "en") -> str:
    from app import i18n
    from app.analysis.classify import looks_like_agreement
    return i18n.t("not_found" if looks_like_agreement(doc) else "not_found_doc", lang)
UNVERIFIED = ("I couldn't confirm an answer from the agreement's own words, so I won't guess. "
              "Try asking another way, or check with the other party or a lawyer.")
ESCALATE = "This is important. Consider speaking to a lawyer or a trusted advisor before agreeing."
OCR_NOTE = "This document was read from a scan or photo, so please check the numbers on screen."
GROUNDED_NOTE = "Here is what the document itself says about this, with the clause for each line."


class Clarify(BaseModel):
    question: str
    options: list[str]


class _LLMAnswer(BaseModel):
    not_found: bool
    claims: list[Claim]
    follow_up: Optional[str]
    clarify: Optional[Clarify] = None  # still required in the strict schema sent to OpenAI


class CitedSentence(BaseModel):
    text: str
    clause: str
    page: int
    citation: str
    clause_title: Optional[str] = None
    label: str = "Clause"
    also: list[str] = Field(default_factory=list)   # other clauses the sentence relies on
    calculation: Optional[str] = None


class AnswerResult(BaseModel):
    kind: str = "answer"
    question: str
    not_found: bool = False
    sentences: list[CitedSentence] = Field(default_factory=list)
    spoken: str
    say: list[str] = Field(default_factory=list)  # spoken line per sentence (+ any closing lines), for highlighting
    display_numbers: list[str] = Field(default_factory=list)
    escalate: bool = False
    notices: list[str] = Field(default_factory=list)
    follow_up: Optional[str] = None
    clarify: Optional[Clarify] = None   # ambiguous question -> ask, with tappable options
    retrieved: list[str] = Field(default_factory=list)
    verification: list[dict] = Field(default_factory=list)
    intent: Optional[str] = None        # basic mode: what kind of question it understood
    lead: Optional[str] = None          # the direct answer, before the cited detail
    general: list[str] = Field(default_factory=list)  # general explanations not from the document (word meanings)


_NUMBER_DISPLAY = re.compile(
    r"(?:Rs\.?|INR|₹)\s?\d(?:[\d,]*\d)?(?:\.\d+)?(?:\s*(?:lakh|crore))?"
    r"|\d+(?:\.\d+)?\s?%"
    r"|\b\d+\s+(?:days?|weeks?|months?|years?|instalments?|installments?)\b"
    r"|\b\d{1,2}(?:st|nd|rd|th)\b",
    re.IGNORECASE,
)
_LOWER_OK = {"the", "you", "your", "if", "there", "it", "this", "either", "a", "an", "rent", "any",
             "both", "each", "all", "no", "only", "interest", "prepayment", "work", "money", "they",
             # seen live from Gemini: "According to clause 6.2, Four months is inside..."
             "since", "because", "after", "before", "when", "during", "within", "unless", "until", "once",
             "these", "those", "its", "their", "every", "most", "some", "late", "early", "notice", "yes",
             "that", "so", "and", "but", "then", "here", "which", "what", "how", "leaving", "paying"}
_NUMBER_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                 "half", "twenty", "thirty", "forty", "fifty", "hundred"}


def display_numbers(texts: list[str]) -> list[str]:
    out: list[str] = []
    for t in texts:
        for m in _NUMBER_DISPLAY.findall(t):
            m = m.strip()
            if m not in out:
                out.append(m)
    return out


def _spoken_ref(c: Clause) -> str:
    return c.ref


def to_sentences(claims: list[Claim], doc: IngestedDocument) -> list[CitedSentence]:
    out = []
    for cl in claims:
        c = doc.clause(cl.source_clause)
        also = [x for x in getattr(cl, "also_clauses", []) if doc.clause(x) is not None]
        citation = c.citation + (f" (with {', '.join(doc.clause(x).name for x in also)})" if also else "")
        out.append(CitedSentence(text=cl.text.strip(), clause=c.clause_id, page=c.page_start,
                                 citation=citation, clause_title=c.title, label=c.label, also=also,
                                 calculation=getattr(cl, "calculation", None)))
    return out


def speak_sentences(sentences: list[CitedSentence], doc: IngestedDocument, lang: str = "en") -> str:
    return " ".join(say_parts(sentences, doc, lang))


def say_parts(sentences: list[CitedSentence], doc: IngestedDocument, lang: str = "en") -> list[str]:
    """One spoken line per sentence; the first sentence from each clause names it."""
    from app import i18n
    if any(doc.clause(s.clause) and doc.clause(s.clause).label == "At" for s in sentences):  # G13 recording
        out, last = [], None
        for s in sentences:
            out.append(s.text if s.clause == last else f"{i18n.t('said_at', lang, id=s.clause)} {s.text}")
            last = s.clause
        return out
    if i18n.norm(lang) != "en":
        out, last = [], None
        for s in sentences:
            out.append(s.text if s.clause == last else
                       i18n.t("according", lang, ref=i18n.ref(doc.clause(s.clause), lang), text=s.text))
            last = s.clause
        return out
    parts, last = [], None
    for s in sentences:
        text = s.text
        if s.clause != last:
            if _starts_with_common_word(text, doc):
                text = text[0].lower() + text[1:]
            text = f"According to {_spoken_ref(doc.clause(s.clause))}, {text}"
        parts.append(text)
        last = s.clause
    return parts


def _starts_with_common_word(text: str, doc: IngestedDocument) -> bool:
    """After "According to clause 3," the sentence goes on in lower case - unless its first word is a name, an
    acronym or a defined term ("Tenant", "Owner", "EMI"): words the document itself capitalises mid-sentence."""
    word = text.split(" ", 1)[0].strip(",.;:")
    low = word.lower()
    if low in _LOWER_OK or low in _NUMBER_WORDS or (low.endswith("ing") and len(low) > 4):
        return True
    if not word[:1].isupper() or not word[1:].islower():
        return False   # "EMI", "Rs.", "iPhone", digits: leave alone
    body = " ".join(f"{c.title or ''} {c.text}" for c in doc.clauses)
    return not re.search(r"[a-z,;(]\s+" + re.escape(word) + r"\b", body)


def needs_escalation(clause_ids: list[str], analysis: Optional[Analysis]) -> bool:
    if analysis is None:
        return False
    flagged = {f.clause: f for f in analysis.flags}
    return any(cid in flagged and (flagged[cid].escalate or flagged[cid].severity == "red") for cid in clause_ids)


def role_note(role: Optional[str], analysis: Optional[Analysis], doc: IngestedDocument) -> str:
    """Tell the model who is asking, and the risks as rated for them (G6)."""
    if not role:
        return ""
    from app.analysis.personalise import role_name
    risks = []
    for f in (analysis.top_risks if analysis else [])[:5]:
        c = doc.clause(f.clause)
        risks.append(f"- {c.name if c else f.clause} ({f.severity}): {f.reason}")
    return ROLE_NOTE.format(role=role_name(role).upper(), risks="\n".join(risks) or "- none flagged")


def _foreign_scripts(lang: str):
    from app.i18n import SCRIPTS
    return re.compile("[" + "".join(r for k, r in SCRIPTS.items() if k != lang) + "]")


# letters of another Indian script inside an answer (e.g. Devanagari inside Tamil)
_SCRIPTS = {k: _foreign_scripts(k) for k in ("ta", "hi", "kn", "te", "ml")}


def wrong_script(text: str, lang: str) -> bool:
    """Seen live (Gemini, Tamil): 'லாக்-इन' - Hindi letters inside a Tamil sentence. Such a claim is asked again."""
    pat = _SCRIPTS.get((lang or "en")[:2])
    return bool(pat and pat.search(text))


def _grounded_fallback(question: str, doc: IngestedDocument, index: ClauseIndex, analysis: Optional[Analysis],
                       lang: str, role: Optional[str], need_intent: bool) -> Optional["AnswerResult"]:
    """The document's own sentences for this question, when the model's answer could not be used.
    need_intent: only when the question is clearly understood (an amount, a date, the parties...)."""
    from app.qa.basic import basic_answer
    r = basic_answer(question, doc, index, analysis, lang, role)
    if r.not_found or not r.sentences or (need_intent and not r.intent):
        return None
    r.notices = ([OCR_NOTE] if doc.used_ocr else []) + [GROUNDED_NOTE]
    return r


def _ask_model(provider: Provider, system: str, user: str) -> "_LLMAnswer":
    return _LLMAnswer.model_validate(provider.complete_json(system, user, strict_schema(_LLMAnswer), "cited_answer"))


def answer_question(question: str, doc: IngestedDocument, index: ClauseIndex,
                    analysis: Optional[Analysis], provider: Provider, lang: str = "en",
                    role: Optional[str] = None) -> AnswerResult:
    from app import i18n
    relevant = index.relevant(question, k=8, max_total=14)
    from app.qa.understand import BRIEF
    brief = bool(BRIEF.search(question))
    fmt = ("\nFORMAT THE USER ASKED FOR: keep to exactly what they asked (" + BRIEF.search(question).group(0) +
           "): one short claim, no follow_up." if brief else "")
    user = f"{document_context(doc, relevant)}\n\nQUESTION: {mask(question)}{fmt}"
    from app.analysis.genre import detect
    g = detect(doc)
    note = "" if g.is_agreement else "\n\n" + DOC_SYSTEM_NOTE.format(label=f"{g.label}" + (f": {g.title}" if g.title else ""))
    who = role_note(role, analysis, doc) if g.is_agreement else ""
    system = f"{RUNTIME_SYSTEM_PROMPT}{note}" + (f"\n\n{who}" if who else "") + f"\n\n{ANSWER_CONTRACT}\n{i18n.language_line(lang)}"
    out = _ask_model(provider, system, user)
    notices = [OCR_NOTE] if doc.used_ocr else []
    base = dict(question=question, retrieved=[c.clause_id for c in relevant], notices=notices)
    ids = base["retrieved"]

    if out.clarify is not None and 2 <= len(out.clarify.options) and not out.claims:
        c = Clarify(question=out.clarify.question.strip(), options=[o.strip() for o in out.clarify.options[:3]])
        return AnswerResult(**base, kind="clarify", clarify=c, spoken=c.question)

    if out.not_found or not out.claims:
        # The model can miss a plainly stated fact. If the question is clearly understood (an amount, a
        # date, the parties...) and the document's own words answer it, give those, cited.
        rescued = _grounded_fallback(question, doc, index, analysis, lang, role, need_intent=True)
        if rescued is not None:
            log.info("model said not found; answered from the document's own words (intent %s, clauses %s): %r",
                     rescued.intent, [x.clause for x in rescued.sentences], question[:120])
            rescued.retrieved = ids
            return rescued
        log.info("not found: %r (relevant clauses %s)", question[:120], ids)
        return AnswerResult(**base, not_found=True, spoken=not_found_text(doc, lang))

    mixed = [c for c in out.claims if wrong_script(c.text, lang)]
    out.claims = [c for c in out.claims if not wrong_script(c.text, lang)]
    kept, report = verify_claims(out.claims, doc.clauses, provider, mask(question))
    report += [{"claim": c.text, "clause": c.source_clause, "supported": False,
                "reason": "letters from another language's script; write it in the user's language"} for c in mixed]
    if not kept:
        # One careful retry: closer to the clause's own words, numbers copied exactly.
        reasons = "\n".join(f"- \"{r['claim'][:140]}\" (clause {r['clause']}): {r['reason']}" for r in report)
        log.info("all claims rejected, retrying strictly: %r (relevant %s)\n%s", question[:120], ids, reasons)
        retry = _ask_model(provider, system, f"{user}\n\n{STRICT_RETRY.format(reasons=reasons)}")
        if retry.claims and not retry.not_found:
            out = retry
            kept, report2 = verify_claims(retry.claims, doc.clauses, provider, mask(question))
            report = report + report2
    if not kept:
        rescued = _grounded_fallback(question, doc, index, analysis, lang, role, need_intent=False)
        if rescued is not None and set(x.clause for x in rescued.sentences) & (set(ids) | {r["clause"] for r in report}):
            log.info("unverified; answered from the document's own words (clauses %s): %r",
                     [x.clause for x in rescued.sentences], question[:120])
            rescued.retrieved, rescued.verification = ids, report
            return rescued
        log.info("unverified: %r (relevant %s) reasons: %s", question[:120], ids,
                 "; ".join(f"{r['clause']}: {r['reason']}" for r in report))
        return AnswerResult(**base, not_found=True, spoken=i18n.t("unverified", lang), verification=report)

    if brief:  # "only the date", "in one sentence", "yes or no": exactly that, nothing more
        kept, out.follow_up = kept[:1], None
    sentences = to_sentences(kept, doc)
    escalate = needs_escalation([s.clause for s in sentences], analysis)
    if brief:  # spoken plainly, without "according to clause X," in front of a one-line answer
        say = [sentences[0].text] + ([i18n.t("escalate", lang)] if escalate else [])
    else:
        # The model's follow-up offer is shown as a tappable suggestion, not read out after every answer
        say = say_parts(sentences, doc, lang) + ([i18n.t("escalate", lang)] if escalate else [])
    spoken = " ".join(say)
    return AnswerResult(**base, sentences=sentences, spoken=spoken, say=say,
                        display_numbers=display_numbers([s.text for s in sentences]),
                        escalate=escalate, follow_up=out.follow_up, verification=report)
