"""Format clauses as model context: every block is labelled with its clause id
and page so the model can cite it. Text is PII-masked before leaving."""
from __future__ import annotations

from app.models.schemas import Clause
from app.privacy.pii import mask


def label(c: Clause) -> str:
    if c.clause_id == "preamble":
        return f"[Clause preamble | page {c.page_start}]"
    title = f" {c.title}" if c.title else ""
    return f"[{c.label} {c.clause_id}{title} | page {c.page_start}]"


def clauses_context(clauses: list[Clause], max_chars: int = 60_000) -> str:
    out, used = [], 0
    for c in clauses:
        block = f"{label(c)}\n{c.text or '(heading only)'}"
        if used + len(block) > max_chars:
            out.append("[... document truncated ...]")
            break
        out.append(block)
        used += len(block)
    return mask("\n\n".join(out))
