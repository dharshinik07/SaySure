"""Documents without numbered clauses, non-agreement detection, document overview."""
from pathlib import Path

from app.analysis.assess import assess
from app.analysis.classify import classify_keywords, looks_like_agreement
from app.ingest.pipeline import ingest
from app.qa.basic import basic_answer, basic_briefing
from app.qa.retrieve import ClauseIndex

FIX = Path(__file__).parent / "fixtures"


def report():
    return ingest("unnumbered_report.pdf", (FIX / "unnumbered_report.pdf").read_bytes())


def test_unnumbered_document_is_split_into_titled_sections():
    d = report()
    assert d.clause("preamble").text == ("Literature Survey: Mobile Health Record Companion for ASHA Workers "
                                         "in Low-Internet Areas")
    assert [c.title for c in d.clauses[1:]] == ["Introduction", "Problem Statement", "Existing Solutions",
                                                "Research Gaps", "Proposed Approach", "Expected Impact", "Conclusion"]
    s2 = d.clause("2")
    assert s2.label == "Section" and s2.citation == "Section 2, page 1"
    assert d.clause("4").page_start == 2 and d.clause("7").page_start == 3
    assert "(cid:" not in d.clause("3").text and d.clause("3").text.startswith("•")
    assert any("split it into sections" in w for w in d.warnings)


def test_internet_is_not_an_internship():
    text = " ".join(p.text for p in report().pages)
    assert classify_keywords(text)[0].value == "other"


def test_agreement_detection():
    assert not looks_like_agreement(report())
    for name in ("rental_agreement.pdf", "internship_offer.pdf", "business_loan.pdf"):
        assert looks_like_agreement(ingest(name, (FIX / name).read_bytes()))


def test_report_overview_and_answers():
    d = report()
    a = assess(d, None)
    b = basic_briefing(d, a)
    assert b.segments[0].say.startswith("This looks like a report: Literature Survey: Mobile Health Record. It has 7 parts, covering Introduction, Problem Statement")
    assert [s.heading for s in b.segments][:3] == ["What this is", "The main point", "The main point"]
    assert any(s.heading == "Problem Statement" and s.say.startswith("Problem Statement. ASHA workers") for s in b.segments)
    assert any(s.heading == "Next steps" and "field pilot" in s.text for s in b.segments)
    assert "What you pay" not in b.spoken and a.flags == []      # a report gets no contract risk flags
    idx = ClauseIndex(d)
    assert basic_answer("What is the problem?", d, idx, a).sentences[0].citation == "Section 2, page 1"
    assert basic_answer("What is the next step?", d, idx, a).sentences[0].clause == "7"
    assert basic_answer("What does section 2 say?", d, idx, a).lead == "Section 2, Problem Statement:"
    assert basic_answer("What is the main point?", d, idx, a).sentences[0].clause == "1"
    r = basic_answer("Can I keep a pet?", d, idx, a)
    assert r.not_found and r.spoken == "This document does not mention that."


def test_section_voice_commands():
    from app.voice.commands import parse_command
    d = report()
    r = parse_command("read section 4 slowly", d, None, [])
    assert r["clause_id"] == "4" and r["spoken"].startswith("Section 4, Research Gaps.")
    assert parse_command("skip to the conclusion", d, None, [])["clause_id"] == "7"


def test_briefing_segments_are_spoken_sentence_by_sentence():
    d = report()
    b = basic_briefing(d, assess(d, None))
    heads = [s.heading for s in b.segments]
    assert heads[0] == "What this is" and heads[-1] == "Your turn"
    s3 = next(s for s in b.segments if s.clause == "3")
    assert "•" not in s3.text and "•" not in s3.say                 # bullets split into separate points
    assert b.spoken == " ".join(s.say for s in b.segments)
