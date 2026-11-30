"""Any document is explained, not read out: type detection, tables, running headers, the explainer,
questions routed to the right section, the full walkthrough, and the AI prompts for documents."""
import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.analysis.assess import assess
from app.analysis.genre import detect
from app.ingest.pipeline import ingest
from app.qa.basic import basic_answer, basic_briefing
from app.qa.retrieve import ClauseIndex
from app.qa.walkthrough import build as walkthrough


def plan_pdf() -> bytes:
    st = getSampleStyleSheet()
    buf = io.BytesIO()

    def header(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(40, 815, "GreenRoute Delivery Pilot - Project Plan")
        canvas.drawString(270, 20, f"Page {doc.page} of 3")

    def table(rows):
        t = Table(rows, colWidths=[160, 300])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "black")]))
        return t
    P = lambda t, s="BodyText": Paragraph(t, st[s])  # noqa: E731
    story = [
        P("GreenRoute Delivery Pilot", "Title"),
        P("1. Executive Summary", "Heading2"),
        P("GreenRoute will replace diesel delivery vans with electric cargo bikes in two city zones. "
          "The pilot aims to cut delivery emissions by 40% while keeping on-time delivery above 95%."),
        P("2. Problem", "Heading2"),
        P("Diesel vans cause congestion and pollution in narrow market streets. "
          "Fuel costs have risen by 18% in the last year, and many deliveries arrive late."),
        P("3. Features", "Heading2"),
        P("Riders get route planning that avoids crowded streets. Customers receive live tracking by SMS. "
          "Battery swap stations are placed every two kilometres."),
        PageBreak(),
        P("4. Risks and Mitigations", "Heading2"),
        table([["Risk", "Mitigation"], ["Battery theft", "Locked swap stations with CCTV"],
               ["Rain delays", "Covered cargo boxes and weather-aware routing"],
               ["Rider safety", "Helmets, training and night-time limits"]]),
        P("5. Roadmap", "Heading2"),
        table([["Phase", "Deliverable"], ["Month 1", "Hire and train 20 riders"], ["Month 2", "Launch zone A"],
               ["Month 3", "Launch zone B and review results"]]),
        PageBreak(),
        P("6. Budget", "Heading2"),
        P("The pilot budget is Rs. 45,00,000, of which Rs. 30,00,000 is for bikes and batteries."),
        P("7. Next Steps", "Heading2"),
        P("The board should approve the budget by 15 January 2027. Operations will then sign the bike supplier contract."),
    ]
    SimpleDocTemplate(buf, pagesize=A4, topMargin=60).build(story, onFirstPage=header, onLaterPages=header)
    return buf.getvalue()


@pytest.fixture(scope="module")
def plan():
    d = ingest("greenroute_plan.pdf", plan_pdf())
    return d, assess(d, None), ClauseIndex(d)


def ask(plan, q, lang="en"):
    d, a, idx = plan
    return basic_answer(q, d, idx, a, lang)


def test_it_is_a_plan_not_an_agreement(plan):
    d, a, _ = plan
    g = detect(d)
    assert not g.is_agreement and g.kind == "proposal" and g.title == "GreenRoute Delivery Pilot"
    assert a.flags == [] and a.document_type.value == "other"
    assert all(c.label == "Section" for c in d.clauses if c.clause_id != "preamble")


def test_tables_and_running_headers(plan):
    d, _, _ = plan
    text = "\n".join(p.text for p in d.pages)
    assert "Risk: Battery theft; Mitigation: Locked swap stations with CCTV." in text
    assert "GreenRoute Delivery Pilot - Project Plan" not in text and "Page 2 of 3" not in text


def test_briefing_explains(plan):
    d, a, _ = plan
    b = basic_briefing(d, a)
    say = [s.say for s in b.segments]
    assert say[0].startswith("This looks like a proposal or plan: GreenRoute Delivery Pilot. It has 7 parts, covering "
                             "Executive Summary, Problem, Features, Risks and Mitigations, Roadmap, Budget, and 1 more.")
    assert any(s.heading == "The main point" and "40%" in s.text for s in b.segments)
    assert any(x.startswith("Risks and Mitigations. It covers 3 items by risk: Battery theft, Rain delays and Rider safety. "
                            "For each, it gives the mitigation.") for x in say)
    assert any(s.heading == "Next steps" and "15 January 2027" in s.text for s in b.segments)


@pytest.mark.parametrize("q,lead,clause,contains", [
    ("What is this document about?", "This is a proposal or plan: GreenRoute Delivery Pilot.", None, "electric cargo bikes"),
    ("What is the main point?", "The main point is this.", "1", "40%"),
    ("What are the main features?", "Section 3, Features, covers this.", "3", "route planning"),
    ("What are the risks?", "Section 4, Risks and Mitigations, covers this.", "4", "It covers 3 items by risk"),
    ("How will rain delays be handled?", None, "4", "weather-aware routing"),
    ("What is the roadmap?", "Section 5, Roadmap, covers this.", "5", "Month 1"),
    ("What does section 2 say?", "Section 2, Problem:", "2", "Diesel vans"),
    ("What should happen next?", "Here is what it says to do next.", "7", "approve the budget"),
    ("Why is this needed?", "Section 2, Problem, covers this.", "2", "pollution"),
])
def test_questions_go_to_the_right_place(plan, q, lead, clause, contains):
    r = ask(plan, q)
    assert not r.not_found
    if lead:
        assert r.lead == lead
    if clause:
        assert r.sentences[0].clause == clause
    assert contains in " ".join(s.text for s in r.sentences)


def test_unrelated_question_is_not_answered(plan):
    assert ask(plan, "Can I keep a pet?").not_found


def test_tamil_framing(plan):
    d, a, _ = plan
    assert basic_briefing(d, a, "ta").segments[0].say.startswith("இது ஒரு திட்ட முன்மொழிவு போலத் தெரிகிறது")


def test_every_section_walkthrough(plan):
    d, a, _ = plan
    w = walkthrough(d, a, "en")
    covered = {s.clause for s in w.segments if s.clause}
    assert {"1", "2", "3", "4", "5", "6", "7"} <= covered
    assert any("Rider safety" in s.text for s in w.segments)   # every table row is in the walkthrough


def test_ai_prompts_treat_it_as_a_document(plan):
    from app.qa.answer import answer_question
    from app.qa.briefing import make_briefing
    from tests.stub_provider import ScriptedProvider
    d, a, idx = plan
    claim = {"text": "It plans to replace diesel vans with electric cargo bikes.", "source_clause": "1",
             "also_clauses": [], "calculation": None}
    p = ScriptedProvider({
        "briefing": {"what_it_is": [claim], "main_point": [], "key_points": [], "numbers": [], "next_steps": []},
        "cited_answer": {"not_found": False, "follow_up": None, "clarify": None, "claims": [claim]},
        "claim_verification": {"verdicts": [{"index": 0, "supported": True, "reason": "stated"}]},
    })
    b = make_briefing(d, a, p, "en")
    assert "EXPLAIN it" in p.calls[0]["user"] and "not an agreement" in p.calls[0]["system"]
    assert b.sections[0].sentences[0].citation == "Section 1, page 1"
    answer_question("What is the plan?", d, idx, a, p, "en")
    assert "THIS DOCUMENT: a proposal or plan: GreenRoute Delivery Pilot" in p.calls[-2]["system"]


def test_a_document_is_what_its_cover_calls_it():
    """'A Project Report' on the cover wins over heading counts (Results, Conclusion read like a paper)."""
    from pathlib import Path
    sample = Path(__file__).resolve().parents[2] / "frontend" / "samples" / "project_report.pdf"
    doc = ingest(sample.name, sample.read_bytes())
    g = detect(doc)
    assert not g.is_agreement
    assert g.kind == "report", (g.kind, g.reasons)
    assert any("calls itself" in r for r in g.reasons)
    assert "SMART IRRIGATION" in g.title


def test_cover_words_never_make_an_agreement_a_report():
    from app.analysis.genre import _SELF_NAMED
    report = dict(_SELF_NAMED)["report"]
    assert report.search("A Project Report") and report.search("ANNUAL REPORT")
    assert not report.search("The Tenant shall report any damage to the Owner within 7 days.")
