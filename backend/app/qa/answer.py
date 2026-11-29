"""Cited Q&A: retrieve -> answer with mandatory citations -> verification pass."""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from app.analysis.assess import Analysis
from app.analysis.context import clauses_context
from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import Clause, IngestedDocument
from app.privacy.pii import mask
from app.qa.prompts import ANSWER_CONTRACT, DOC_SYSTEM_NOTE, RUNTIME_SYSTEM_PROMPT
from app.qa.retrieve import ClauseIndex
from app.qa.verify import Claim, verify_claims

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
             "both", "each", "all", "no", "only", "interest", "prepayment", "work", "money", "they"}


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
            first = text.split(" ", 1)[0].lower().strip(",")
            if first in _LOWER_OK:
                text = text[0].lower() + text[1:]
            text = f"According to {_spoken_ref(doc.clause(s.clause))}, {text}"
        parts.append(text)
        last = s.clause
    return parts


def needs_escalation(clause_ids: list[str], analysis: Optional[Analysis]) -> bool:
    if analysis is None:
        return False
    flagged = {f.clause: f for f in analysis.flags}
    return any(cid in flagged and (flagged[cid].escalate or flagged[cid].severity == "red") for cid in clause_ids)


def answer_question(question: str, doc: IngestedDocument, index: ClauseIndex,
                    analysis: Optional[Analysis], provider: Provider, lang: str = "en") -> AnswerResult:
    from app import i18n
    retrieved = index.retrieve(question, k=8, max_total=14)
    user = f"{document_context(doc, retrieved)}\n\nQUESTION: {mask(question)}"
    from app.analysis.genre import detect
    g = detect(doc)
    note = "" if g.is_agreement else "\n\n" + DOC_SYSTEM_NOTE.format(label=f"{g.label}" + (f": {g.title}" if g.title else ""))
    raw = provider.complete_json(f"{RUNTIME_SYSTEM_PROMPT}{note}\n\n{ANSWER_CONTRACT}\n{i18n.language_line(lang)}", user,
                                 strict_schema(_LLMAnswer), "cited_answer")
    out = _LLMAnswer.model_validate(raw)
    notices = [OCR_NOTE] if doc.used_ocr else []
    base = dict(question=question, retrieved=[c.clause_id for c in retrieved], notices=notices)

    if out.clarify is not None and 2 <= len(out.clarify.options) and not out.claims:
        c = Clarify(question=out.clarify.question.strip(), options=[o.strip() for o in out.clarify.options[:3]])
        return AnswerResult(**base, kind="clarify", clarify=c, spoken=c.question)

    if out.not_found or not out.claims:
        return AnswerResult(**base, not_found=True, spoken=not_found_text(doc, lang))

    kept, report = verify_claims(out.claims, doc.clauses, provider, mask(question))
    if not kept:
        return AnswerResult(**base, not_found=True, spoken=i18n.t("unverified", lang), verification=report)

    sentences = to_sentences(kept, doc)
    escalate = needs_escalation([s.clause for s in sentences], analysis)
    say = say_parts(sentences, doc, lang) + ([i18n.t("escalate", lang)] if escalate else []) + ([out.follow_up] if out.follow_up else [])
    spoken = " ".join(say)
    return AnswerResult(**base, sentences=sentences, spoken=spoken, say=say,
                        display_numbers=display_numbers([s.text for s in sentences]),
                        escalate=escalate, follow_up=out.follow_up, verification=report)
