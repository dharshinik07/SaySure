"""SaySure data models.

The extraction schema mirrors Appendix A, hard requirement 3, field for field:
document_type, parties, effective_date, term, payment_terms[],
obligations[{party, action, amount, due_date_or_trigger, penalty, source_clause}],
termination_and_renewal, lock_in, penalties[], data_and_privacy,
dispute_resolution, red_flags[{clause, severity: green|amber|red, reason}].
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Ingestion: pages, clauses, cross-reference graph
# ---------------------------------------------------------------------------

class PageText(BaseModel):
    page: int = Field(..., ge=1, description="1-based page number")
    text: str
    source: str = Field("text", description="'text' (embedded PDF text) or 'ocr'")


class Clause(BaseModel):
    clause_id: str = Field(..., description="Clause number as written, e.g. '7.2', or 'preamble'")
    title: Optional[str] = None
    text: str
    page_start: int
    page_end: int
    parent_id: Optional[str] = Field(None, description="'7' is the parent of '7.2'")
    references: list[str] = Field(default_factory=list, description="Clause ids this clause cites, e.g. 'subject to Clause 14'")
    unresolved_references: list[str] = Field(default_factory=list, description="Cited ids not found in the document")
    label: str = Field("Clause", description="'Clause' for numbered agreements, 'Section' for documents split by headings")

    @property
    def name(self) -> str:
        """'Clause 7.2' / 'Section 3' / 'The opening section'."""
        if self.clause_id == "signatures":
            return "The signature section"
        return "The opening section" if self.clause_id == "preamble" else f"{self.label} {self.clause_id}"

    @property
    def ref(self) -> str:
        """Mid-sentence form for speech: 'clause 7.2' / 'section 3' / 'the opening section'."""
        if self.clause_id == "signatures":
            return "the signature section"
        return "the opening section" if self.clause_id == "preamble" else f"{self.label.lower()} {self.clause_id}"

    @property
    def citation(self) -> str:
        """Human citation used on screen and in speech: 'Clause 7.2, page 4'."""
        if self.clause_id == "preamble":
            return f"Opening section, page {self.page_start}"
        if self.clause_id == "signatures":
            return f"Signatures, page {self.page_start}"
        if self.label == "At":  # G13: a line in a recorded conversation
            return f"At {self.clause_id} in the recording"
        return f"{self.label} {self.clause_id}, page {self.page_start}"


class IngestedDocument(BaseModel):
    filename: str
    page_count: int
    pages: list[PageText]
    clauses: list[Clause]
    used_ocr: bool = False
    warnings: list[str] = Field(default_factory=list)

    def clause(self, clause_id: str) -> Optional[Clause]:
        return next((c for c in self.clauses if c.clause_id == clause_id), None)

    def with_references(self, clause_id: str) -> list[Clause]:
        """A clause plus every clause it cites (one hop), so 'subject to
        Clause 14' pulls Clause 14 into the answer (G9)."""
        root = self.clause(clause_id)
        if root is None:
            return []
        out = [root]
        for ref in root.references:
            c = self.clause(ref)
            if c is not None and c not in out:
                out.append(c)
        return out


# ---------------------------------------------------------------------------
# Extraction schema (Appendix A, hard requirement 3)
# ---------------------------------------------------------------------------

class DocumentType(str, Enum):
    rental = "rental"
    employment = "employment"
    loan = "loan"
    insurance = "insurance"
    terms_of_service = "terms_of_service"
    other = "other"


class Severity(str, Enum):
    green = "green"
    amber = "amber"
    red = "red"


class Money(BaseModel):
    """Normalised amount (G7): numbers are stored structured, never only as prose."""
    value: float
    currency: str = "INR"
    raw_text: str = Field(..., description="Exactly as written in the document")


class Party(BaseModel):
    name: str
    role: str = Field(..., description="e.g. tenant, owner, employer, borrower")
    source_clause: str


class PaymentTerm(BaseModel):
    description: str
    amount: Optional[Money] = None
    frequency_or_due: Optional[str] = None
    source_clause: str


class Obligation(BaseModel):
    party: str
    action: str
    amount: Optional[Money] = None
    due_date_or_trigger: Optional[str] = None
    penalty: Optional[str] = None
    source_clause: str


class Penalty(BaseModel):
    description: str
    amount: Optional[Money] = None
    source_clause: str


class CitedText(BaseModel):
    summary: str
    source_clause: str


class RedFlag(BaseModel):
    clause: str
    severity: Severity
    reason: str = Field(..., description="One-line reason")


class Extraction(BaseModel):
    document_type: DocumentType
    parties: list[Party] = Field(default_factory=list)
    effective_date: Optional[str] = Field(None, description="ISO date YYYY-MM-DD when known")
    term: Optional[CitedText] = None
    payment_terms: list[PaymentTerm] = Field(default_factory=list)
    obligations: list[Obligation] = Field(default_factory=list)
    termination_and_renewal: Optional[CitedText] = None
    lock_in: Optional[CitedText] = None
    penalties: list[Penalty] = Field(default_factory=list)
    data_and_privacy: Optional[CitedText] = None
    dispute_resolution: Optional[CitedText] = None
    red_flags: list[RedFlag] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Q&A logging ("Log every answer with its source clauses")
# ---------------------------------------------------------------------------

class AnswerClaim(BaseModel):
    text: str
    source_clause: str
    page: int
    verified: bool = False


class Answer(BaseModel):
    question: str
    claims: list[AnswerClaim] = Field(default_factory=list)
    not_found: bool = Field(False, description="True -> 'This agreement does not mention that.'")
