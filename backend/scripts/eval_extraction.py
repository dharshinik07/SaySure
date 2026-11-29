"""Evaluate extraction + risk flags against hand-labelled gold files.

Usage (from backend/):
    python scripts/eval_extraction.py            # rules only, or rules + OpenAI if OPENAI_API_KEY is set
    python scripts/eval_extraction.py --rules-only

Metrics (blueprint section 9):
- red-flag clause precision / recall / F1   (target F1 >= 0.85)
- document type accuracy
- amount exact-match: gold (clause, value) pairs found in the extraction (target >= 99%)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis.assess import assess  # noqa: E402
from app.ingest.pipeline import ingest  # noqa: E402
from app.llm import get_provider  # noqa: E402

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def extracted_amounts(ex) -> set[tuple[str, float]]:
    out = set()
    if ex is None:
        return out
    for group in (ex.payment_terms, ex.obligations, ex.penalties):
        for item in group:
            if item.amount is not None:
                out.add((item.source_clause, round(float(item.amount.value), 2)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules-only", action="store_true")
    args = ap.parse_args()
    provider = None if args.rules_only else get_provider()
    print(f"Mode: {'rules + ' + provider.name if provider else 'rules only'}\n")

    tp = fp = fn = 0
    type_ok = 0
    amt_hit = amt_total = 0
    gold_files = sorted((FIX / "gold").glob("*.json"))
    for gf in gold_files:
        gold = json.loads(gf.read_text())
        pdf = FIX / f"{gf.stem}.pdf"
        doc = ingest(pdf.name, pdf.read_bytes())
        a = assess(doc, provider)
        pred = {f.clause for f in a.flags if f.severity in ("red", "amber")}
        want = set(gold["risk_clauses"])
        tp += len(pred & want); fp += len(pred - want); fn += len(want - pred)
        type_ok += a.document_type.value == gold["document_type"]
        if a.extraction is not None:
            got = extracted_amounts(a.extraction)
            for cid, val in gold["amounts"]:
                amt_total += 1
                amt_hit += (cid, round(float(val), 2)) in got
        print(f"{gf.stem}: type={a.document_type.value} (gold {gold['document_type']})")
        print(f"  flagged={sorted(pred)}  missed={sorted(want - pred)}  extra={sorted(pred - want)}")
        for w in a.warnings:
            print(f"  warning: {w}")

    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    print(f"\nRed-flag clauses: precision={p:.2f} recall={r:.2f} F1={f1:.2f} (target >= 0.85)")
    print(f"Document type accuracy: {type_ok}/{len(gold_files)}")
    if amt_total:
        print(f"Amount exact-match: {amt_hit}/{amt_total} = {amt_hit / amt_total:.0%} (target >= 99%)")
    else:
        print("Amount exact-match: not measured (needs OPENAI_API_KEY for extraction)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
