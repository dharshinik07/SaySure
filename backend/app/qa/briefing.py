"""The 60-second briefing (Appendix B BRIEFING FORMAT), verified like answers.
Top risks come from the grounded risk assessment, not from a fresh guess."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.analysis.assess import Analysis
from app.analysis.context import clauses_context
from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import IngestedDocument
from typing import Callable

from app.qa.answer import CitedSentence, display_numbers, say_parts, speak_sentences, to_sentences
from app.qa.prompts import BRIEFING_CONTRACT, DOC_BRIEFING_CONTRACT, DOC_SYSTEM_NOTE, RUNTIME_SYSTEM_PROMPT
from app.qa.verify import Claim, verify_claims

DOC_SECTIONS = [
    ("what_it_is", "What this is"),
    ("main_point", "The main point"),
    ("key_points", "Key points"),
    ("numbers", "Key numbers"),
    ("next_steps", "Next steps"),
]
DOC_LIMITS = {"what_it_is": 2, "main_point": 2, "key_points": 8, "numbers": 3, "next_steps": 3}

SECTIONS = [
    ("what_it_is", "What this is"),
    ("pay", "What you pay"),
    ("must_do", "What you must do"),
    ("how_it_ends", "How it ends"),
]
SEVERITY_WORD = {"red": "Red", "amber": "Amber", "green": "Green"}
CLOSING = "Want me to go deeper on any part?"


class _LLMBriefing(BaseModel):
    what_it_is: list[Claim]
    pay: list[Claim]
    must_do: list[Claim]
    how_it_ends: list[Claim]


class _LLMDocBriefing(BaseModel):
    what_it_is: list[Claim]
    main_point: list[Claim]
    key_points: list[Claim]
    numbers: list[Claim]
    next_steps: list[Claim]


class BriefingSection(BaseModel):
    key: str
    heading: str
    sentences: list[CitedSentence] = Field(default_factory=list)


class Segment(BaseModel):
    """One spoken sentence of the briefing, with what to show while it plays."""
    heading: str
    say: str
    text: str
    clause: Optional[str] = None
    page: Optional[int] = None
    citation: Optional[str] = None
    severity: Optional[str] = None


class Briefing(BaseModel):
    segments: list[Segment] = Field(default_factory=list)
    sections: list[BriefingSection]
    risks_spoken: str
    spoken: str
    display_numbers: list[str] = Field(default_factory=list)
    dropped_claims: int = 0
    verification: list[dict] = Field(default_factory=list)


CLOSING_SEGMENT = Segment(heading="Your turn", say=f"{CLOSING} Tap the mic and ask, or try a quick check.",
                          text="Want me to go deeper on any part? Tap the mic and ask, or try a quick check.")


def build_segments(doc: IngestedDocument, sections: list[BriefingSection], intro: list[str],
                   analysis: Optional[Analysis], parts: Callable[[list[CitedSentence]], list[str]],
                   lang: str = "en", role: Optional[str] = None) -> list[Segment]:
    from app import i18n
    from app.privacy.speech import speakable
    h = lambda x: i18n.heading(x, lang)  # noqa: E731
    segs = [Segment(heading=h("Overview"), say=x, text=x) for x in intro]
    for sec in sections:
        for s, say in zip(sec.sentences, parts(sec.sentences)):
            segs.append(Segment(heading=h(sec.heading), say=speakable(say), text=s.text, clause=s.clause,
                                page=s.page, citation=s.citation))
    if analysis is not None and role:
        from app.analysis.personalise import role_summary
        line = role_summary(analysis, role, doc, lang)
        if line:
            top = analysis.top_risks[:1]
            c = doc.clause(top[0].clause) if top else None
            segs.append(Segment(heading=h("For you"), say=line, text=line, clause=c.clause_id if c else None,
                                page=c.page_start if c else None, citation=c.citation if c else None,
                                severity=top[0].severity if top else None))
    if analysis is not None:
        for f in analysis.top_risks[:3]:
            c = doc.clause(f.clause)
            why = watch_reason(f, doc, lang)
            segs.append(Segment(heading=h("Things to watch"), say=f"{i18n.severity(f.severity, lang)}, {c.ref if i18n.norm(lang) == 'en' else i18n.ref(c, lang)}: {why}",
                                text=why, clause=f.clause, page=f.page, citation=c.citation, severity=f.severity))
    closing = i18n.t("closing", lang)
    segs.append(Segment(heading=h("Your turn"), say=closing, text=closing))
    return segs


def risks_sentence(analysis: Analysis, n: int = 3, doc: Optional[IngestedDocument] = None, lang: str = "en") -> str:
    from app import i18n
    top = analysis.top_risks[:n]
    if not top:
        return "I did not find clauses that stand out as risky, but please still read the key terms."
    parts = []
    for f in top:
        c = doc.clause(f.clause) if doc is not None else None
        ref = (c.ref if i18n.norm(lang) == "en" else i18n.ref(c, lang)) if c is not None else f"clause {f.clause}"
        parts.append(f"{i18n.severity(f.severity, lang)}, {ref}: {watch_reason(f, doc, lang)}")
    return f"The top {len(top)} things to watch. " + " ".join(parts) if i18n.norm(lang) == "en" else " ".join(parts)


def make_briefing(doc: IngestedDocument, analysis: Analysis, provider: Provider, lang: str = "en") -> Briefing:
    from app import i18n
    from app.analysis.classify import looks_like_agreement
    agreement = looks_like_agreement(doc)
    from app.analysis.genre import detect
    g = detect(doc)
    model, contract, plan = ((_LLMBriefing, BRIEFING_CONTRACT, SECTIONS) if agreement
                             else (_LLMDocBriefing, DOC_BRIEFING_CONTRACT, DOC_SECTIONS))
    limits = (lambda k: 2) if agreement else (lambda k: DOC_LIMITS.get(k, 3))
    system = RUNTIME_SYSTEM_PROMPT if agreement else f"{RUNTIME_SYSTEM_PROMPT}\n\n{DOC_SYSTEM_NOTE.format(label=g.label)}"
    kind = analysis.document_type.value if agreement else f"{g.label} ({g.title})" if g.title else g.label
    user = (f"Document type: {kind}\n\n{contract}\n{i18n.language_line(lang)}\n\n"
            f"DOCUMENT:\n{clauses_context(doc.clauses, max_chars=90_000)}")
    raw = model.model_validate(provider.complete_json(system, user, strict_schema(model), "briefing"))

    all_claims = [c for key, _ in plan for c in getattr(raw, key)[:limits(key)]]
    kept, report = verify_claims(all_claims, doc.clauses, provider, trust_close=True)  # saves a request when it can
    kept_ids = {id(c) for c in kept}

    sections, spoken_parts, texts = [], [], []
    for key, heading in plan:
        claims = [c for c in getattr(raw, key)[:limits(key)] if id(c) in kept_ids]
        sents = to_sentences(claims, doc)
        sections.append(BriefingSection(key=key, heading=heading, sentences=sents))
        if sents:
            spoken_parts.append(speak_sentences(sents, doc, lang))
            texts += [s.text for s in sents]

    risks = risks_sentence(analysis, doc=doc, lang=lang) if agreement else ""
    segments = build_segments(doc, sections, [], analysis if agreement else None, lambda ss: say_parts(ss, doc, lang), lang)
    spoken = " ".join(s.say for s in segments)
    return Briefing(segments=segments, sections=sections, risks_spoken=risks, spoken=spoken,
                    display_numbers=display_numbers(texts),
                    dropped_claims=len(all_claims) - len(kept), verification=report)


def watch_reason(f, doc, lang) -> str:
    """Why a clause is risky, in the user's language. AI-found reasons arrive in English (seen live in a Tamil
    briefing): then use the translated rule reason for that clause, or a translated "read this carefully"."""
    from app import i18n
    why = i18n.reason(f.reason, lang)
    if i18n.norm(lang) == "en" or why != f.reason:
        return why
    c = doc.clause(f.clause) if doc is not None else None
    if c is not None:
        from app.analysis.rules import check_clause
        for _rule, text in check_clause(c):
            t = i18n.reason(text, lang)
            if t != text:
                return t
    return i18n.t("watch_generic", lang)
