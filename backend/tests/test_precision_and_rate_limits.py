"""Answer exactly what was asked; explain documents without reading out PDF properties; survive
per-minute rate limits without dropping the session to basic mode.

The fixture is a project report whose first page has PDF properties pasted in without full stops
("Document Properties File Type & Size: APPLICATION/PDF ... Submission Date: Nov 28, 2026 ...") above a
title page (title, "Submitted by", name, department, college, "NOVEMBER 2026").
"""
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.analysis.genre import detect
from app.ingest.pipeline import ingest
from app.llm import Failover, set_provider
from app.llm.base import ProviderError
from app.llm.openai_provider import OpenAICompatible
from app.main import app
from app.qa.answer import answer_question
from app.qa.basic import basic_answer, basic_briefing, split_sentences
from app.qa.noise import is_metadata
from app.qa.retrieve import ClauseIndex
from app.qa.walkthrough import build_document
from tests.stub_provider import ScriptedProvider

QUESTION = "Tell me on which day the report is done. Only the date."


def _report_pdf(path):
    c = canvas.Canvas(str(path), pagesize=A4)

    def page(lines):
        y = 800
        for text, size, bold in lines:
            c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
            c.drawString(60, y, text)
            y -= size + 8
        c.showPage()
    page([("Document Properties", 11, True), ("File Type & Size: APPLICATION/PDF 412 KB", 10, False),
          ("Software used to create the file: Microsoft Word for Microsoft 365", 10, False),
          ("Submission Date: Nov 28, 2026", 10, False), ("Pages: 4", 10, False),
          ("SMART IRRIGATION USING IOT SENSORS", 16, True), ("A Project Report", 12, False), ("Submitted by", 11, False),
          ("Naveen N", 11, True), ("Department of Information Technology", 11, False),
          ("Sri Venkateswara College of Engineering", 11, False), ("Chennai 602117", 11, False), ("NOVEMBER 2026", 12, True)])
    page([("1. Introduction", 13, True),
          ("Farmers in Tamil Nadu often water fields on a fixed schedule, which wastes water when the soil is", 10, False),
          ("already moist. This project measures soil moisture and switches the pump only when needed.", 10, False),
          ("2. Problem Statement", 13, True),
          ("Manual irrigation uses about 30 percent more water than the crop needs. Pumps are left running", 10, False),
          ("and electricity bills rise during the dry season.", 10, False),
          ("3. Proposed System", 13, True),
          ("Soil moisture sensors send readings every 10 minutes to an ESP32 controller. The controller turns", 10, False),
          ("the pump on below 35 percent moisture and off above 60 percent. A mobile app shows the readings.", 10, False)])
    page([("4. Results", 13, True),
          ("In a four week trial on a half acre plot, water use fell by 28 percent and the crop yield stayed", 10, False),
          ("the same. The total hardware cost was Rs. 4,200 per plot.", 10, False),
          ("5. Conclusion", 13, True),
          ("Sensor based irrigation saves water and power at a low cost. A larger trial across three villages", 10, False),
          ("is planned for the next season.", 10, False)])
    c.save()


@pytest.fixture(scope="module")
def pdf_bytes(tmp_path_factory):
    p = tmp_path_factory.mktemp("rep") / "irrigation_report.pdf"
    _report_pdf(p)
    return p.read_bytes()


@pytest.fixture(scope="module")
def report(pdf_bytes):
    return ingest("irrigation_report.pdf", pdf_bytes)


def basic(doc, q):
    return basic_answer(q, doc, ClauseIndex(doc), assess(doc, None), "en", None)


# ---------------------------------------------------------------- one fact, not a dump

def test_only_the_date_gets_only_the_date(report):
    r = basic(report, QUESTION)
    assert not r.not_found and r.spoken == "Nov 28, 2026."
    assert len(r.sentences) == 1 and r.sentences[0].text == "Submission Date: Nov 28, 2026"
    assert r.sentences[0].clause == "preamble"
    for junk in ("Document Properties", "APPLICATION/PDF", "Department", "Farmers", "Section"):
        assert junk not in r.spoken


def test_the_api_gives_the_short_answer_too(pdf_bytes):
    set_provider(None)
    c = TestClient(app)
    sid = c.post("/api/documents", files={"file": ("rep.pdf", pdf_bytes, "application/pdf")}).json()["session_id"]
    c.post(f"/api/sessions/{sid}/analyze")
    r = c.post(f"/api/sessions/{sid}/ask", json={"text": QUESTION}).json()
    assert r["spoken"] == "Nov 28, 2026." and r["say"] == ["Nov 28, 2026."]
    assert len(r["sentences"]) == 1 and r["sentences"][0]["citation"].startswith("Opening section")


@pytest.mark.parametrize("question,spoken", [
    ("When was the report submitted?", "It was submitted on Nov 28, 2026."),
    ("Who submitted the report?", "It was submitted by Naveen N."),
    ("Who wrote it? Just the name.", "Naveen N."),
])
def test_other_specific_facts_are_short_and_natural(report, question, spoken):
    r = basic(report, question)
    assert r.spoken.startswith(spoken) and len(r.sentences) == 1


def test_in_one_sentence_means_one_sentence(report):
    r = basic(report, "What were the results, in one sentence?")
    assert len(r.sentences) == 1 and "28 percent" in r.spoken and r.spoken.count(". ") == 0


def test_file_properties_only_when_asked(report):
    r = basic(report, "What software was used to create the file?")
    assert "Microsoft Word" in r.spoken
    assert "APPLICATION/PDF" not in basic(report, "What problem does it solve?").spoken


# ---------------------------------------------------------------- splitting text without full stops

def test_run_on_title_page_is_split_into_fields():
    t = ("Document Properties File Type & Size: APPLICATION/PDF 412 KB Software used to create the file: "
         "Microsoft Word for Microsoft 365 Submission Date: Nov 28, 2026 Pages: 4 SMART IRRIGATION USING IOT SENSORS "
         "A Project Report Submitted by Naveen N")
    parts = split_sentences(t)
    assert "Submission Date: Nov 28, 2026" in parts and "Pages: 4" in parts
    assert "Software used to create the file: Microsoft Word for Microsoft 365" in parts
    assert all(len(p) <= 220 for p in split_sentences("word " * 200))
    assert split_sentences("Rent is Rs. 12,500. Mr. R. Kumar agrees.") == ["Rent is Rs. 12,500.", "Mr. R. Kumar agrees."]


def test_title_page_lines_keep_their_breaks(report):
    pre = report.clause("preamble").text
    assert "Submission Date: Nov 28, 2026\nPages: 4" in pre
    assert "\n" not in report.clause("1").text            # wrapped prose is still one paragraph


def test_metadata_detection():
    assert is_metadata("File Type & Size: APPLICATION/PDF 412 KB")
    assert is_metadata("Software used to create the file: Microsoft Word")
    assert not is_metadata("Submission Date: Nov 28, 2026")
    assert not is_metadata("The total hardware cost was Rs. 4,200 per plot.")


# ---------------------------------------------------------------- explaining, not reading out

def test_briefing_explains_the_content_not_the_cover(report):
    assert detect(report).title == "SMART IRRIGATION USING IOT SENSORS"
    b = basic_briefing(report, assess(report, None), "en")
    said = " ".join(s.say for s in b.segments)
    for junk in ("Document Properties", "APPLICATION/PDF", "Software used", "Department of Information"):
        assert junk not in said
    assert "soil moisture" in said and "28 percent" in said


def test_every_section_walkthrough_skips_file_properties(report):
    said = " ".join(s.say for s in build_document(report, "en").segments)
    assert "APPLICATION/PDF" not in said and "Software used" not in said and "Proposed System" in said


def test_tamil_briefing_still_skips_the_cover(report):
    said = " ".join(s.say for s in basic_briefing(report, assess(report, None), "ta").segments)
    assert "APPLICATION/PDF" not in said and "Document Properties" not in said


# ---------------------------------------------------------------- the AI path respects the format

def test_ai_answer_respects_only_the_date(report):
    seen = {}

    def answer(system, user, schema):
        seen["system"], seen["user"] = system, user
        return {"not_found": False, "follow_up": "Want the whole timeline?", "clarify": None, "claims": [
            {"text": "The report was submitted on Nov 28, 2026.", "source_clause": "preamble", "also_clauses": [], "calculation": None},
            {"text": "It is from the Department of Information Technology.", "source_clause": "preamble", "also_clauses": [], "calculation": None},
            {"text": "It is about smart irrigation.", "source_clause": "preamble", "also_clauses": [], "calculation": None}]}
    p = ScriptedProvider({"cited_answer": answer, "claim_verification": lambda s, u, sc: {
        "verdicts": [{"index": i, "supported": True, "reason": "ok"} for i in range(u.count("CLAIM:"))]}})
    r = answer_question(QUESTION, report, ClauseIndex(report), None, p)
    assert r.spoken == "The report was submitted on Nov 28, 2026." and len(r.sentences) == 1 and r.follow_up is None
    assert "FORMAT THE USER ASKED FOR" in seen["user"] and "Only the date" in seen["system"]
    assert "Ignore file properties" in seen["system"]


# ---------------------------------------------------------------- rate limits

class Fake(BaseHTTPRequestHandler):
    script: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        status, body, headers = Fake.script.pop(0) if len(Fake.script) > 1 else Fake.script[0]
        data = json.dumps(body).encode()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


GEMINI_RPM = (429, [{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.",
                               "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                                   {"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
                                   {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "3s"}]}}], {})
OPENAI_BILLING = (429, {"error": {"message": "You exceeded your current quota, please check your plan and billing details.",
                                  "type": "insufficient_quota"}}, {})
SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}


def _svc(server):
    return OpenAICompatible("gemini", server, "k", ["m"], ["s"], label="Gemini")


def test_per_minute_limit_is_a_short_rest_not_a_quota(server):
    Fake.script = [GEMINI_RPM]
    with pytest.raises(ProviderError) as e:
        _svc(server).complete_json("s", "u", SCHEMA, "x")
    assert e.value.kind == "rate" and e.value.retry_after == 3.0
    Fake.script = [OPENAI_BILLING]
    with pytest.raises(ProviderError) as e:
        _svc(server).complete_json("s", "u", SCHEMA, "x")
    assert e.value.kind == "quota"
    Fake.script = [(429, {"error": {"message": "Too Many Requests"}}, {"Retry-After": "2"})]
    with pytest.raises(ProviderError) as e:
        _svc(server).complete_json("s", "u", SCHEMA, "x")
    assert e.value.kind == "rate" and e.value.retry_after == 2.0


def test_failover_rests_a_rate_limited_service_only_as_long_as_asked(server):
    import time
    Fake.script = [GEMINI_RPM]
    f = Failover([_svc(server)])
    with pytest.raises(ProviderError):
        f.complete_json("s", "u", SCHEMA, "x")
    assert 1 < f.rest_until["gemini:chat"] - time.time() <= 3.5        # not the 10-minute quota rest
    Fake.script = [(200, {"choices": [{"message": {"content": '{"a": "ok"}'}}]}, {})]
    f.rest_until.clear()
    assert f.complete_json("s", "u", SCHEMA, "x") == {"a": "ok"} and f.available()


class RateLimited(ScriptedProvider):
    """Raises a per-minute rate limit for the next `n` calls, then answers."""
    def __init__(self, responses, n=0):
        super().__init__(responses)
        self.n = n

    def complete_json(self, system, user, schema, schema_name, small=False):
        if self.n > 0:
            self.n -= 1
            self.calls.append({"schema_name": schema_name, "rate_limited": True})
            e = ProviderError("Gemini is busy (requests per minute limit); retry in 2 s.")
            e.kind, e.retry_after = "rate", None
            raise e
        return super().complete_json(system, user, schema, schema_name, small)


def _rental_session(c, provider):
    from pathlib import Path
    set_provider(provider)
    with open(Path(__file__).parent / "fixtures" / "rental_agreement.pdf", "rb") as fh:
        sid = c.post("/api/documents", files={"file": ("r.pdf", fh, "application/pdf")}).json()["session_id"]
    return sid


def _responses():
    from tests.e2e.stub_server import BRIEFING, answer, verify
    from tests.test_analysis import _rental_extraction
    return {"agreement_extraction": _rental_extraction(), "briefing": BRIEFING, "cited_answer": answer,
            "claim_verification": verify}


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr("app.main.RATE_RETRY_DELAYS", (0.0, 0.0))


def test_ask_retries_through_a_rate_limit_and_stays_in_ai_mode(no_wait, caplog):
    from app.sessions import store
    p = RateLimited(_responses())
    c = TestClient(app)
    try:
        sid = _session = _rental_session(c, p)
        assert c.post(f"/api/sessions/{sid}/analyze").json()["mode"] == "ai"
        p.n = 2                                                  # the next two calls hit the per-minute limit
        with caplog.at_level(logging.INFO, logger="saysure"):
            r = c.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()
        assert r["mode"] == "ai" and r["sentences"][0]["clause"] == "6.3"
        assert sum(1 for x in p.calls if x.get("rate_limited")) == 2
        assert store.get(_session).ai_down is None
        assert any("retrying in" in m for m in caplog.messages)
    finally:
        set_provider(None)


def test_a_lasting_rate_limit_falls_back_for_one_answer_only(no_wait):
    from app.sessions import store
    p = RateLimited(_responses())
    c = TestClient(app)
    try:
        sid = _rental_session(c, p)
        c.post(f"/api/sessions/{sid}/analyze")
        p.n = 10                                                 # still limited after every retry
        r = c.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()
        assert r["mode"] == "basic" and r["notices"][0].startswith("The AI service is busy for a moment")
        assert not r["notices"][0].startswith("AI explanations are unavailable")   # the app stays in AI mode
        assert store.get(sid).ai_down is None
        p.n = 0                                                  # the minute passes
        r = c.post(f"/api/sessions/{sid}/ask", json={"text": "What happens if I leave early?"}).json()
        assert r["mode"] == "ai"
    finally:
        set_provider(None)


def test_analyze_waits_out_a_rate_limit_instead_of_going_basic(no_wait):
    p = RateLimited(_responses(), n=1)
    c = TestClient(app)
    try:
        sid = _rental_session(c, p)
        assert c.post(f"/api/sessions/{sid}/analyze").json()["mode"] == "ai"
    finally:
        set_provider(None)


def test_analyze_does_not_spend_a_call_on_classification(report):
    from pathlib import Path
    rental = ingest("r.pdf", (Path(__file__).parent / "fixtures" / "rental_agreement.pdf").read_bytes())
    p = ScriptedProvider(_responses())
    assess(rental, p)
    assert [x["schema_name"] for x in p.calls] == ["agreement_extraction"]
    p2 = ScriptedProvider(_responses())
    assess(report, p2)                                       # not an agreement: no contract extraction either
    assert p2.calls == []
