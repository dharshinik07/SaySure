"""Capture -> extract text -> segment clauses. Later steps plug in after this."""
from __future__ import annotations

from app.ingest.extract import extract
from app.ingest.segment import segment
from app.models.schemas import IngestedDocument


def ingest(filename: str, data: bytes) -> IngestedDocument:
    pages, warnings = extract(filename, data)
    return ingest_pages(filename, pages, warnings)


def ingest_pages(filename: str, pages, warnings=None) -> IngestedDocument:
    """Shared by files, pasted text and links."""
    warnings = list(warnings or [])
    clauses = segment(pages)
    numbered = [c for c in clauses if c.clause_id != "preamble"]
    if not numbered:
        warnings.append("No numbered clauses found. Answers will cite page numbers only.")
    elif all(c.label == "Section" for c in numbered):
        warnings.append("This document has no numbered clauses, so SaySure split it into sections by its headings.")
    doc = IngestedDocument(
        filename=filename,
        page_count=len(pages),
        pages=pages,
        clauses=clauses,
        used_ocr=any(p.source == "ocr" for p in pages),
        warnings=warnings,
    )
    from app.analysis.genre import detect
    if detect(doc).is_agreement:
        for c in clauses:
            for ref in c.unresolved_references:
                doc.warnings.append(f"Clause {c.clause_id} mentions Clause {ref}, which is not in this document.")
    else:  # a report, letter, plan...: its parts are sections, not contract clauses
        for c in clauses:
            if c.label == "Clause":
                c.label = "Section"
    return doc
