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
from app.qa.prompts import BRIEFING_CONTRACT, DOC_BRIEFING_CONTRACT, RUNTIME_SYSTEM_PROMPT
from app.qa.verify import Claim, verify_claims

DOC_SECTIONS = [
    ("what_it_is", "What this is"),
    ("key_points", "Key points"),
    ("conclusions", "What it concludes"),
]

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
    key_points: list[Claim]
    conclusions: list[Claim]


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


CLOSING_SEGMENT = Segment(heading="Your turn", say=f"{CLOSING} Tap the mic and ask.",
                          text="Want me to go deeper on any part? Tap the mic and ask.")


def build_segments(doc: IngestedDocument, sections: list[BriefingSection], intro: list[str],
                   analysis: Optional[Analysis], parts: Callable[[list[CitedSentence]], list[str]]) -> list[Segment]:
    segs = [Segment(heading="Overview", say=x, text=x) for x in intro]
    for sec in sections:
        for s, say in zip(sec.sentences, parts(sec.sentences)):
            segs.append(Segment(heading=sec.heading, say=say, text=s.text, clause=s.clause,
                                page=s.page, citation=s.citation))
    if analysis is not None:
        for f in analysis.top_risks[:3]:
            c = doc.clause(f.clause)
            segs.append(Segment(heading="Things to watch", say=f"{SEVERITY_WORD[f.severity]}, {c.ref}: {f.reason}",
                                text=f.reason, clause=f.clause, page=f.page, citation=c.citation, severity=f.severity))
    segs.append(CLOSING_SEGMENT)
    return segs


def risks_sentence(analysis: Analysis, n: int = 3, doc: Optional[IngestedDocument] = None) -> str:
    top = analysis.top_risks[:n]
    if not top:
        return "I did not find clauses that stand out as risky, but please still read the key terms."
    parts = []
    for f in top:
        c = doc.clause(f.clause) if doc is not None else None
        ref = c.ref if c is not None else ("the opening section" if f.clause == "preamble" else f"clause {f.clause}")
        parts.append(f"{SEVERITY_WORD[f.severity]}, {ref}: {f.reason}")
    return f"The top {len(top)} things to watch. " + " ".join(parts)


def make_briefing(doc: IngestedDocument, analysis: Analysis, provider: Provider) -> Briefing:
    from app.analysis.classify import looks_like_agreement
    agreement = looks_like_agreement(doc)
    model, contract, plan, limit = ((_LLMBriefing, BRIEFING_CONTRACT, SECTIONS, 2) if agreement
                                    else (_LLMDocBriefing, DOC_BRIEFING_CONTRACT, DOC_SECTIONS, 4))
    user = (f"Document type: {analysis.document_type.value}\n\n{contract}\n\n"
            f"DOCUMENT:\n{clauses_context(doc.clauses)}")
    raw = model.model_validate(provider.complete_json(
        RUNTIME_SYSTEM_PROMPT, user, strict_schema(model), "briefing"))

    all_claims = [c for key, _ in plan for c in getattr(raw, key)[:limit]]
    kept, report = verify_claims(all_claims, doc.clauses, provider)
    kept_ids = {id(c) for c in kept}

    sections, spoken_parts, texts = [], [], []
    for key, heading in plan:
        claims = [c for c in getattr(raw, key)[:limit] if id(c) in kept_ids]
        sents = to_sentences(claims, doc)
        sections.append(BriefingSection(key=key, heading=heading, sentences=sents))
        if sents:
            spoken_parts.append(speak_sentences(sents, doc))
            texts += [s.text for s in sents]

    risks = risks_sentence(analysis, doc=doc) if agreement else ""
    segments = build_segments(doc, sections, [], analysis if agreement else None, lambda ss: say_parts(ss, doc))
    spoken = " ".join(s.say for s in segments)
    return Briefing(segments=segments, sections=sections, risks_spoken=risks, spoken=spoken,
                    display_numbers=display_numbers(texts),
                    dropped_claims=len(all_claims) - len(kept), verification=report)
