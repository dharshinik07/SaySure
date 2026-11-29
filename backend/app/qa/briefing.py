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
from app.qa.answer import CitedSentence, display_numbers, speak_sentences, to_sentences
from app.qa.prompts import BRIEFING_CONTRACT, RUNTIME_SYSTEM_PROMPT
from app.qa.verify import Claim, verify_claims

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


class BriefingSection(BaseModel):
    key: str
    heading: str
    sentences: list[CitedSentence] = Field(default_factory=list)


class Briefing(BaseModel):
    sections: list[BriefingSection]
    risks_spoken: str
    spoken: str
    display_numbers: list[str] = Field(default_factory=list)
    dropped_claims: int = 0
    verification: list[dict] = Field(default_factory=list)


def risks_sentence(analysis: Analysis, n: int = 3) -> str:
    top = analysis.top_risks[:n]
    if not top:
        return "I did not find clauses that stand out as risky, but please still read the key terms."
    parts = []
    for f in top:
        ref = "the opening section" if f.clause == "preamble" else f"clause {f.clause}"
        parts.append(f"{SEVERITY_WORD[f.severity]}, {ref}: {f.reason}")
    return f"The top {len(top)} things to watch. " + " ".join(parts)


def make_briefing(doc: IngestedDocument, analysis: Analysis, provider: Provider) -> Briefing:
    user = (f"Document type: {analysis.document_type.value}\n\n{BRIEFING_CONTRACT}\n\n"
            f"DOCUMENT:\n{clauses_context(doc.clauses)}")
    raw = _LLMBriefing.model_validate(provider.complete_json(
        RUNTIME_SYSTEM_PROMPT, user, strict_schema(_LLMBriefing), "briefing"))

    all_claims = [c for key, _ in SECTIONS for c in getattr(raw, key)[:2]]
    kept, report = verify_claims(all_claims, doc.clauses, provider)
    kept_ids = {id(c) for c in kept}

    sections, spoken_parts, texts = [], [], []
    for key, heading in SECTIONS:
        claims = [c for c in getattr(raw, key)[:2] if id(c) in kept_ids]
        sents = to_sentences(claims, doc)
        sections.append(BriefingSection(key=key, heading=heading, sentences=sents))
        if sents:
            spoken_parts.append(speak_sentences(sents, doc))
            texts += [s.text for s in sents]

    risks = risks_sentence(analysis)
    spoken = " ".join(spoken_parts + [risks, CLOSING])
    return Briefing(sections=sections, risks_spoken=risks, spoken=spoken,
                    display_numbers=display_numbers(texts),
                    dropped_claims=len(all_claims) - len(kept), verification=report)
