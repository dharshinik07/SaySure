"""The whole system working together: five AI services failing over per capability, rate limits
waited out inside the failover, fewer requests per analysis, focused no-AI answers, explanations that
summarise, roles in every explanation, and server speech that falls back to the browser quietly.
Everything runs against local fakes: no network, no keys.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import app.llm as llm
from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.llm import Failover, build_providers, set_provider
from app.llm.base import ProviderError
from app.llm.openai_provider import OpenAICompatible
from app.main import app, with_rate_retry
from app.qa.basic import MAX_LINES, basic_answer
from app.qa.briefing import make_briefing
from app.qa.retrieve import ClauseIndex
from app.qa.verify import close_to_text
from app.qa.walkthrough import build, build_document, key_lines
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"
SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}
OK = (200, {"choices": [{"message": {"content": '{"a": "ok"}'}}]})
RATE = (429, {"error": {"message": "Rate limit reached for requests per minute (RPM)."}})
QUOTA = (429, {"error": {"message": "You exceeded your current quota, please check your plan and billing details.",
                         "type": "insufficient_quota"}})


@pytest.fixture(scope="module")
def rental():
    return ingest("rental_agreement.pdf", (FIX / "rental_agreement.pdf").read_bytes())


@pytest.fixture(scope="module")
def report():
    return ingest("unnumbered_report.pdf", (FIX / "unnumbered_report.pdf").read_bytes())


# ---------------------------------------------------------------- five services, per capability

class Fake(BaseHTTPRequestHandler):
    script: dict = {}     # service name -> list of (status, body); the last one repeats
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        name = self.path.split("/")[1]
        Fake.seen.append((name, self.path))
        steps = Fake.script.get(name, [OK])
        status, body = steps.pop(0) if len(steps) > 1 else steps[0]
        data = json.dumps(body).encode()
        self.send_response(status)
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


def five(server):
    """Like build_providers() with every key set, pointed at the fake server."""
    mk = lambda name, label, **kw: OpenAICompatible(name, f"{server}/{name}", "k", ["m"], ["s"], label=label, **kw)  # noqa: E731
    return Failover([
        mk("openai", "OpenAI", asr_model="whisper-1", tts_model="tts-1", vision=True),
        mk("gemini", "Gemini", vision=True, audio_chat=True, native_base=f"{server}/gemaudio"),
        mk("groq", "Groq", asr_model="whisper-large-v3-turbo"),
        mk("openrouter", "OpenRouter"),
        mk("ollama", "Ollama (local)", vision=True),
    ])


def test_chat_fails_over_through_all_five_without_waiting(server, _no_rate_limit_waits):
    Fake.seen = []
    Fake.script = {"openai": [QUOTA], "gemini": [RATE], "groq": [(500, {"error": {"message": "boom"}})],
                   "openrouter": [(503, {"error": {"message": "down"}})], "ollama": [OK]}
    f = five(server)
    assert f.complete_json("s", "u", SCHEMA, "x") == {"a": "ok"}
    assert [n for n, _ in Fake.seen] == ["openai", "gemini", "groq", "openrouter", "ollama"]
    assert _no_rate_limit_waits == []             # another service was free: no waiting on Gemini's limit
    assert f.active == "ollama" and f.chat_engine() == "Ollama (local)"
    assert set(f.rest_until) == {"openai", "gemini:chat", "groq", "openrouter"}   # a rate limit rests only chat


def test_vision_skips_services_that_cannot_see(server):
    Fake.seen = []
    Fake.script = {"openai": [QUOTA], "gemini": [(200, {"choices": [{"message": {"content": "Clause 1. Rent."}}]})]}
    assert five(server).read_image(b"\xff\xd8jpeg", "image/jpeg") == "Clause 1. Rent."
    assert [n for n, _ in Fake.seen] == ["openai", "gemini"]


def test_speech_to_text_prefers_whisper_then_gemini_listening(server):
    Fake.seen = []
    Fake.script = {"openai": [QUOTA], "groq": [RATE],
                   "gemaudio": [(200, {"candidates": [{"content": {"parts": [{"text": "When is rent due?"}]}}]})]}
    f = five(server)
    assert f.transcribe(b"\x1aE\xdf\xa3" + b"\0" * 2000, "q.webm", None, "en") == "When is rent due?"
    assert [n for n, _ in Fake.seen] == ["openai", "groq", "gemaudio"]   # Whisper services first
    assert f.asr_engine() == "Gemini audio"


def test_every_key_builds_the_right_capabilities(monkeypatch):
    for k, v in {"OPENAI_API_KEY": "o", "GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "OPENROUTER_API_KEY": "r",
                 "OPENROUTER_MODEL": "meta/llama", "OLLAMA_MODEL": "llama3.2-vision", "OLLAMA_VISION": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PROVIDER_ORDER", raising=False)
    status = {s["name"]: s for s in Failover(build_providers()).status()}
    assert list(status) == ["groq", "gemini", "openai", "openrouter", "ollama"]
    assert [n for n, s in status.items() if s["speech_to_text"]] == ["groq", "gemini", "openai"]
    f = Failover(build_providers())
    assert [p.name for p in f._capable("vision")] == ["gemini", "openai", "ollama"]
    assert [p.name for p in f._capable("asr")] == ["groq", "openai", "gemini"]   # Whisper services before listening
    assert [p.name for p in f._capable("tts")] == ["gemini", "openai"]   # Gemini speech covers all six languages


# ---------------------------------------------------------------- rate limits inside the failover

def test_last_service_rate_limited_is_waited_out_and_retried(server, _no_rate_limit_waits):
    Fake.seen = []
    Fake.script = {"gemini": [RATE, OK]}
    f = Failover([OpenAICompatible("gemini", f"{server}/gemini", "k", ["m"], ["s"], label="Gemini")])
    assert f.complete_json("s", "u", SCHEMA, "x") == {"a": "ok"}
    assert _no_rate_limit_waits == [2.0] and "gemini" not in f.rest_until
    assert f.available() and f.chat_engine() == "Gemini"


def test_rate_limit_that_outlasts_the_retries_rests_briefly_and_is_not_retried_twice(server, _no_rate_limit_waits):
    Fake.script = {"gemini": [RATE]}
    f = Failover([OpenAICompatible("gemini", f"{server}/gemini", "k", ["m"], ["s"], label="Gemini")])
    calls = []

    def ask():
        calls.append(1)
        return f.complete_json("s", "u", SCHEMA, "x")
    with pytest.raises(ProviderError) as e:
        with_rate_retry(ask)
    assert e.value.kind == "rate" and e.value.retried
    assert len(calls) == 1                       # the route didn't add its own retries on top
    assert _no_rate_limit_waits == [2.0, 4.0]    # 6 s at most
    assert 0 < f.retry_in() <= 10                # a short rest, then AI again


def test_speech_is_never_held_up_by_a_rate_limit(server, _no_rate_limit_waits):
    Fake.script = {"groq": [RATE]}
    f = Failover([OpenAICompatible("groq", f"{server}/groq", "k", ["m"], ["s"], asr_model="w", label="Groq")])
    with pytest.raises(ProviderError):
        f.transcribe(b"\x1aE\xdf\xa3" + b"\0" * 2000, "q.webm", None, "en")
    assert _no_rate_limit_waits == []            # the browser's transcript takes over instead


# ---------------------------------------------------------------- fewer requests per analysis

def _claim(text, clause):
    return {"text": text, "source_clause": clause}


def test_briefing_that_restates_its_clauses_needs_no_verification_call(rental):
    p = ScriptedProvider({"briefing": {
        "what_it_is": [_claim("This agreement is for 11 months starting 1 June 2026 and ending 30 April 2027.", "2.1")],
        "pay": [_claim("The Tenant shall pay a monthly rent of Rs. 12,500 on or before the 5th of every month.", "3.1")],
        "must_do": [], "how_it_ends": []}})
    b = make_briefing(rental, assess(rental, None), p)
    assert [c["schema_name"] for c in p.calls] == ["briefing"]          # one request, not two
    assert len(b.verification) == 2 and all(v["supported"] for v in b.verification)


def test_a_real_paraphrase_is_still_checked_by_the_model(rental):
    p = ScriptedProvider({"briefing": {"what_it_is": [], "pay": [_claim("Your housing cost comes due early in each calendar month.", "3.1")],
                                       "must_do": [], "how_it_ends": []},
                          "claim_verification": {"verdicts": [{"index": 0, "supported": True, "reason": "same"}]}})
    make_briefing(rental, assess(rental, None), p)
    assert [c["schema_name"] for c in p.calls] == ["briefing", "claim_verification"]


def test_close_restatement_rules():
    clause = "The Tenant shall not sublet the room without the Owner's written consent."
    assert close_to_text("The Tenant shall not sublet the room without written consent.", clause)
    assert not close_to_text("The Tenant shall sublet the room with the Owner's written consent.", clause)   # negation dropped
    assert not close_to_text("You can rent it out.", clause)


def test_analyze_spends_two_requests_on_an_agreement_and_one_on_a_report(rental, report):
    from tests.e2e.stub_server import BRIEFING
    from tests.test_analysis import _rental_extraction
    p = ScriptedProvider({"agreement_extraction": _rental_extraction(), "briefing": BRIEFING,
                          "claim_verification": lambda s, u, sc: {"verdicts": [{"index": i, "supported": True, "reason": "ok"}
                                                                                for i in range(u.count("CLAIM:"))]}})
    make_briefing(rental, assess(rental, p), p)
    big = [c["schema_name"] for c in p.calls if not c.get("small")]
    assert big == ["agreement_extraction", "briefing"]                 # no classification call
    p.calls.clear()
    p.responses["briefing"] = {"what_it_is": [], "main_point": [], "key_points": [], "numbers": [], "next_steps": []}
    make_briefing(report, assess(report, p), p)
    assert [c["schema_name"] for c in p.calls if not c.get("small")] == ["briefing"]   # no contract extraction


# ---------------------------------------------------------------- focused answers without AI

@pytest.mark.parametrize("question,intent,must", [
    ("What are the risks?", "risks", "Serious"),
    ("What can't I do?", "obligations", "only for residence"),
    ("Tell me about the deposit", "money", "50,000"),
])
def test_basic_answers_are_focused(rental, question, intent, must):
    r = basic_answer(question, rental, ClauseIndex(rental), assess(rental, None), "en", "tenant")
    assert r.intent == intent and must in r.spoken
    assert len(r.sentences) <= MAX_LINES.get(intent, 3)


def test_focused_question_never_returns_a_long_dump(rental, report):
    for doc, q in ((rental, "When is rent due?"), (rental, "How long is the notice period?"),
                   (report, "What are the gaps?"), (rental, "What happens if I leave early?")):
        r = basic_answer(q, doc, ClauseIndex(doc), assess(doc, None), "en", None)
        assert not r.not_found and len(r.sentences) <= 4 and len(r.spoken) < 700, (q, len(r.spoken))


def test_tamil_and_hindi_short_answers(tmp_path):
    from tests.test_precision_and_rate_limits import QUESTION, _report_pdf
    p = tmp_path / "r.pdf"
    _report_pdf(p)
    doc = ingest("r.pdf", p.read_bytes())
    for lang, word in (("ta", "சமர்ப்பிக்கப்பட்டது"), ("hi", "जमा किया गया")):
        r = basic_answer("When was the report submitted?", doc, ClauseIndex(doc), None, lang, None)
        assert word in r.spoken and "Nov 28, 2026" in r.spoken
    assert basic_answer(QUESTION, doc, ClauseIndex(doc), None, "ta", None).spoken == "Nov 28, 2026."


# ---------------------------------------------------------------- explanations summarise

def test_every_clause_keeps_the_sentences_that_matter():
    s = ["This clause is about the room.", "The Tenant shall pay Rs. 12,500 within 5 days.",
         "The parties note the weather.", "The Owner must not enter without 24 hours notice."]
    assert key_lines(s) == [s[1], s[3]]
    assert key_lines(s[:2]) == s[:2]


def test_basic_walkthrough_is_at_most_two_lines_per_clause(rental):
    segs = build(rental, assess(rental, None), "en").segments
    per = {}
    for x in segs:
        if x.clause and not x.severity:
            per[x.clause] = per.get(x.clause, 0) + 1
    assert per and max(per.values()) <= 2


def test_ai_walkthrough_for_a_report_uses_plain_words(report):
    """Regression: a NameError in the report path was swallowed, so the AI pass silently never ran."""
    sid = next(c.clause_id for c in report.clauses if c.text and c.clause_id != "preamble")
    p = ScriptedProvider({"plain_clauses": {"items": [{"clause": sid, "plain": ["In short: health workers lose time copying records."]}]}})
    said = " ".join(x.say for x in build_document(report, "en", p).segments)
    assert "In short: health workers lose time copying records." in said


def test_ai_walkthrough_takes_the_users_side(rental):
    p = ScriptedProvider({"plain_clauses": {"items": []}})
    build(rental, assess(rental, None), "en", "tenant", p)
    assert "The reader is the tenant" in p.calls[0]["system"]


# ---------------------------------------------------------------- speech and status

def test_server_voice_failure_hands_over_to_the_browser_quietly():
    class NoVoice(ScriptedProvider):
        def speak(self, text, slow=False):
            e = ProviderError("OpenAI speech is resting.")
            e.kind = "resting"
            raise e
    set_provider(NoVoice({}))
    try:
        r = TestClient(app).post("/api/tts", json={"text": "Hello", "language": "ta"})
        assert r.status_code == 503 and r.json()["fallback"] == "browser"
    finally:
        set_provider(None)


def test_health_names_who_answers_and_who_listens(server):
    Fake.script = {}
    f = five(server)
    set_provider(f)
    try:
        caps = TestClient(app).get("/api/health").json()["capabilities"]
        assert caps["chat_engine"] == "OpenAI" and caps["asr_engine"] == "OpenAI Whisper" and caps["chat"]
        f.rest_until["openai"] = 9e12
        caps = TestClient(app).get("/api/health").json()["capabilities"]
        assert caps["chat_engine"] == "Gemini" and caps["asr_engine"] == "Groq Whisper"
    finally:
        set_provider(None)
