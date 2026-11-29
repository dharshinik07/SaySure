"""Document-type detection + the type-specific checklist of important clauses.

Keyword scoring first (instant, offline). If it is unsure and a model is
configured, the small model decides (the blueprint's "smaller model for
classification").
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

from app.llm import Provider
from app.llm.schema import strict_schema
from app.models.schemas import DocumentType, IngestedDocument
from app.privacy.pii import mask

_KEYWORDS: dict[DocumentType, list[str]] = {
    DocumentType.rental: ["tenant", "landlord", "owner", "rent", "lease", "leave and licen", "licensee", "premises", "security deposit", "lock-in", "pg"],
    DocumentType.employment: ["employee", "employer", "intern", "stipend", "salary", "offer letter", "probation", "notice period", "service bond", "designation", "ctc"],
    DocumentType.loan: ["borrower", "lender", "loan", "emi", "instalment", "installment", "interest rate", "repayment", "guarantor", "hypothecat", "prepayment"],
    DocumentType.insurance: ["insured", "insurer", "policyholder", "premium", "sum assured", "claim", "nominee", "exclusion", "deductible", "policy period"],
    DocumentType.terms_of_service: ["terms of service", "terms of use", "privacy policy", "user account", "cookies", "subscription", "auto-renew", "we may share", "personal data", "you agree"],
}

CHECKLISTS: dict[DocumentType, list[str]] = {
    DocumentType.rental: ["rent amount and due date", "security deposit and refund timeline", "deposit deductions", "lock-in period", "notice period", "auto-renewal and rent increase", "maintenance and utility charges", "late fees", "who pays for repairs", "dispute resolution"],
    DocumentType.employment: ["salary or stipend and pay date", "start date and duration", "service bond or minimum service period", "notice period and recovery", "IP and confidentiality", "non-compete", "probation", "termination grounds"],
    DocumentType.loan: ["loan amount", "interest rate and whether it can change", "EMI amount, count and due date", "penal / late interest", "prepayment charges", "guarantors", "security / hypothecation", "default and recall"],
    DocumentType.insurance: ["premium and due date", "sum assured", "coverage", "exclusions", "waiting periods", "claim process and deadlines", "renewal and lapse", "cancellation / free-look"],
    DocumentType.terms_of_service: ["fees and auto-renewal", "cancellation and refunds", "data collection and sharing", "content ownership / licence", "account termination", "liability limits", "arbitration and class-action waiver", "changes to terms"],
    DocumentType.other: ["parties", "payments", "obligations", "duration", "termination", "penalties", "dispute resolution"],
}


class _TypeOut(BaseModel):
    document_type: DocumentType


def classify_keywords(text: str) -> tuple[DocumentType, float]:
    low = text.lower()
    # word boundary at the start: "intern" must not match "internet", "pg" not "upgrade"
    scores = {t: sum(len(re.findall(rf"\b{re.escape(k)}", low)) for k in kws) for t, kws in _KEYWORDS.items()}
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] < 3:
        return DocumentType.other, 0.0
    return best, scores[best] / total


_AGREEMENT_TERMS = re.compile(r"\b(agree(s|d|ment)?|part(y|ies)|shall|hereby|terms|undertake|signed|sign|binding|offer|accept\w*|lessor|lessee|borrower|lender|employer|insured|policyholder)\b", re.I)


def looks_like_agreement(doc: IngestedDocument) -> bool:
    return len(_AGREEMENT_TERMS.findall(" ".join(p.text for p in doc.pages))) >= 4


def classify(doc: IngestedDocument, provider: Optional[Provider] = None) -> DocumentType:
    text = " ".join(p.text for p in doc.pages)
    dtype, confidence = classify_keywords(text)
    if confidence >= 0.6 or provider is None:
        return dtype
    out = provider.complete_json(
        system="Classify the agreement. Answer with one document_type.",
        user=mask(text[:6000]),
        schema=strict_schema(_TypeOut), schema_name="document_type", small=True,
    )
    return _TypeOut.model_validate(out).document_type
