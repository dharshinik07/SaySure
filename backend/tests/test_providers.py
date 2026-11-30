"""Several AI services with automatic failover, tested against a local fake OpenAI-compatible server:
quota on the first service moves on to the next; a service that rejects JSON-schema output is asked in
JSON mode; a retired model name moves on to the next model; fenced or incomplete JSON is handled."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.llm import Failover, build_providers
from app.llm.base import ProviderError
from app.llm.openai_provider import OpenAICompatible

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}


class Fake(BaseHTTPRequestHandler):
    script: dict = {}   # path prefix -> list of (status, body) served in order, last one repeats
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            req = json.loads(body)
        except Exception:
            req = {"raw": len(body)}
        prefix = self.path.split("/")[1]
        Fake.seen.append((prefix, self.path, req))
        steps = Fake.script[prefix]
        status, out = steps.pop(0) if len(steps) > 1 else steps[0]
        if callable(out):
            out = out(req)
        data = json.dumps(out).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def chat(content):
    return {"choices": [{"message": {"content": content}}]}


def svc(server, name, **kw):
    return OpenAICompatible(name, f"{server}/{name}", "k", kw.pop("models", ["m1"]), kw.pop("small", ["s1"]), label=name, **kw)


def test_quota_moves_to_the_next_service(server):
    Fake.seen = []
    Fake.script = {"a": [(429, {"error": {"message": "You exceeded your current quota"}})],
                   "b": [(200, chat('{"answer": "from b"}'))]}
    f = Failover([svc(server, "a"), svc(server, "b")])
    assert f.complete_json("sys", "q", SCHEMA, "x") == {"answer": "from b"}
    assert f.active == "b" and f.rest_until.get("a", 0) > 0
    Fake.seen = []
    f.complete_json("sys", "q", SCHEMA, "x")      # the exhausted one is rested, not retried
    assert [p for p, *_ in Fake.seen] == ["b"]


def test_json_schema_rejected_falls_back_to_json_mode(server):
    Fake.seen = []
    Fake.script = {"c": [(400, {"error": {"message": "This model does not support response format `json_schema`"}}),
                         (200, chat('```json\n{"answer": "ok"}\n```'))]}
    p = svc(server, "c")
    assert p.complete_json("sys", "q", SCHEMA, "x") == {"answer": "ok"}
    second = Fake.seen[-1][2]
    assert second["response_format"] == {"type": "json_object"} and '"required": ["answer"]' in second["messages"][0]["content"]
    assert p._json_schema is False   # remembered for next time


def test_missing_keys_are_asked_for_again(server):
    Fake.script = {"d": [(400, {"error": {"message": "response_format json_schema unsupported"}}),
                         (200, chat('{"wrong": 1}')), (200, chat('{"answer": "fixed"}'))]}
    assert svc(server, "d").complete_json("sys", "q", SCHEMA, "x") == {"answer": "fixed"}


def test_retired_model_moves_to_the_next_model(server):
    Fake.seen = []
    Fake.script = {"e": [(404, {"error": {"message": "models/old is not found"}}), (200, chat('{"answer": "new"}'))]}
    p = svc(server, "e", models=["old", "new"])
    assert p.complete_json("sys", "q", SCHEMA, "x") == {"answer": "new"}
    assert [r["model"] for _, _, r in Fake.seen] == ["old", "new"] and p._models[0] == "new"


def test_capabilities_go_to_a_service_that_has_them(server):
    Fake.seen = []
    Fake.script = {"g": [(200, chat("x"))], "h": [(200, {"text": "kiraya kitna hai"})]}
    f = Failover([svc(server, "g", vision=True), svc(server, "h", asr_model="whisper-large-v3-turbo")])
    assert f.transcribe(b"\x00" * 2000, "a.webm", None, "hi") == "kiraya kitna hai"
    assert Fake.seen[-1][0] == "h" and f.has("asr") and f.has("vision") and not f.has("tts")
    with pytest.raises(ProviderError):
        f.speak("hello")


def test_all_failing_explains(server):
    Fake.script = {"i": [(500, {"error": {"message": "boom"}})], "j": [(401, {"error": {"message": "bad key"}})]}
    with pytest.raises(ProviderError, match="All AI services failed"):
        Failover([svc(server, "i"), svc(server, "j")]).complete_json("s", "q", SCHEMA, "x")


def test_configuration_from_environment(monkeypatch):
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_MODEL", "PROVIDER_ORDER"):
        monkeypatch.delenv(k, raising=False)
    assert build_providers() == []
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "q")
    monkeypatch.setenv("OPENAI_API_KEY", "o")
    names = [p.name for p in build_providers()]
    assert names == ["groq", "gemini", "openai"]          # default: the free services first
    monkeypatch.setenv("PROVIDER_ORDER", "openai,gemini")
    assert [p.name for p in build_providers()] == ["openai", "gemini", "groq"]   # a chosen order wins
    monkeypatch.setenv("PROVIDER_ORDER", "groq,gemini")
    ps = build_providers()
    assert [p.name for p in ps] == ["groq", "gemini", "openai"]
    groq = ps[0]
    assert groq.asr_model == "whisper-large-v3-turbo" and groq._base == "https://api.groq.com/openai/v1"
    assert ps[1]._base == "https://generativelanguage.googleapis.com/v1beta/openai" and ps[1].vision


def test_overloaded_model_moves_to_the_next_model(server):
    """Seen live on 30 Nov 2026: Gemini answered, then returned 503 'model is overloaded' for gemini-2.5-flash."""
    Fake.seen = []
    Fake.script = {"k": [(503, {"error": {"message": "The model is overloaded. Please try again later."}}),
                         (200, chat('{"answer": "ok"}'))]}
    p = svc(server, "k", models=["busy", "spare"])
    assert p.complete_json("sys", "q", SCHEMA, "x") == {"answer": "ok"}
    assert [r["model"] for _, _, r in Fake.seen] == ["busy", "spare"]
    # the busy model is set aside for a while (not dropped): the next request goes straight to its sibling
    assert "busy" in p._busy and p._models == ["busy", "spare"]
    Fake.seen = []
    Fake.script = {"k": [(200, chat('{"answer": "again"}'))]}
    assert p.complete_json("sys", "q", SCHEMA, "x") == {"answer": "again"}
    assert [r["model"] for _, _, r in Fake.seen] == ["spare"]


def test_a_hanging_model_is_skipped_like_an_overloaded_one():
    from app.llm.openai_provider import _error
    p = OpenAICompatible("z", "http://127.0.0.1:9", "k", ["slow", "quick"], ["s"], label="z")
    calls = []

    def post(path, body, ctype, base=None, headers=None):
        model = json.loads(body)["model"]
        calls.append(model)
        if model == "slow":
            raise _error("z", "network", "Could not reach z: The read operation timed out")
        return json.dumps(chat('{"answer": "fast"}')).encode()
    p._post = post
    assert p.complete_json("s", "q", SCHEMA, "x") == {"answer": "fast"} and calls == ["slow", "quick"]


def test_all_failing_reports_the_failure_that_will_clear(server):
    """OpenAI out of quota, Gemini overloaded, Groq with a bad key: the session should hear 'overloaded'
    (kind 'server', back in seconds), not 'rejected the key' from the last service in the list."""
    Fake.script = {"l": [(429, {"error": {"message": "You exceeded your current quota"}})],
                   "m": [(503, {"error": {"message": "The model is overloaded."}})],
                   "n": [(401, {"error": {"message": "Invalid API Key"}})]}
    f = Failover([svc(server, "l"), svc(server, "m"), svc(server, "n")])
    with pytest.raises(ProviderError) as ei:
        f.complete_json("s", "q", SCHEMA, "x")
    assert ei.value.kind == "server" and "m is having problems (503)" in str(ei.value)
    # the overloaded service rests briefly; the bad key rests for a day
    import time as _t
    assert f.rest_until["m"] - _t.time() <= 21 and f.rest_until["n"] - _t.time() > 3600


def test_model_clause_references_are_understood():
    """Gemini, live: claims cited "Clause 6.2" and were all dropped as 'cited clause is not in the document'."""
    from app.qa.verify import clause_ref
    ids = {k: None for k in ("preamble", "3.1", "6.2", "6.3", "2", "signatures")}
    for raw, want in [("Clause 6.2", "6.2"), ("clause 6.3.", "6.3"), ("§6.2", "6.2"), ("6.2(a)", "6.2"),
                      ("Section 2", "2"), ("Clause 3.1, p. 1", "3.1"), ("Opening", "preamble"), ("6.3", "6.3"),
                      ("[Clause 6.3]", "6.3"), ("Clause 9.9", "Clause 9.9")]:
        assert clause_ref(raw, ids) == want, raw


def test_verification_keeps_a_claim_that_cites_clause_with_the_word_clause():
    from app.models.schemas import Clause
    from app.qa.verify import verify_claims
    from app.qa.verify import Claim
    c = Clause(clause_id="6.3", label="Clause", title=None, text="If the Tenant leaves during the lock-in period, the Tenant forfeits two months' rent from the deposit.", page_start=2, page_end=2)
    claim = Claim(text="If you leave during the lock-in period, you forfeit two months' rent from the deposit.", source_clause="Clause 6.3")
    kept, report = verify_claims([claim], [c], None, trust_close=True)
    assert kept and kept[0].source_clause == "6.3", report


def test_spoken_answer_reads_naturally_after_the_clause_name():
    """Gemini, live: 'According to clause 6.2, Four months is inside ...' (capital after the comma)."""
    from pathlib import Path
    from app.ingest.pipeline import ingest
    from app.qa.answer import CitedSentence, say_parts
    pdf = Path(__file__).resolve().parents[2] / "frontend" / "samples" / "rental_agreement.pdf"
    doc = ingest(pdf.name, pdf.read_bytes())
    s = [CitedSentence(text="Four months is inside your six-month lock-in period.", clause="6.2", page=2, citation="Clause 6.2, p. 2"),
         CitedSentence(text="Leaving early costs two months' rent.", clause="6.3", page=2, citation="Clause 6.3, p. 2")]
    parts = say_parts(s, doc)
    assert ", four months is inside" in parts[0] and ", leaving early costs" in parts[1]


def test_gemini_limit_on_one_model_moves_to_its_sibling(server):
    """Gemini counts limits per model: one model at its limit must not rest the whole service for an hour."""
    Fake.seen = []
    Fake.script = {"gemini": [(429, {"error": {"code": 429, "message": "You exceeded your current quota. "
                                               "Quota exceeded for metric: generate_content_free_tier_requests, model: m1"}}),
                              (200, chat('{"answer": "from m2"}'))]}
    p = svc(server, "gemini", models=["m1", "m2"])
    f = Failover([p])
    assert f.complete_json("s", "q", SCHEMA, "x") == {"answer": "from m2"}
    assert [r["model"] for _, _, r in Fake.seen] == ["m1", "m2"] and "m1" in p._busy and not f.rest_until


def test_openai_quota_still_rests_the_service(server):
    """OpenAI's quota is per account: no model hopping; the service rests and failover moves on."""
    Fake.seen = []
    Fake.script = {"o": [(429, {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota"}})]}
    p = svc(server, "o", models=["a", "b"])
    with pytest.raises(ProviderError) as ei:
        p.complete_json("s", "q", SCHEMA, "x")
    assert ei.value.kind == "quota" and [r["model"] for _, _, r in Fake.seen] == ["a"]


def test_ocr_status_names_the_vision_service_that_is_free():
    """Live: health said 'OpenAI' reads photos while OpenAI was out of quota and Gemini did the reading."""
    import time as _t
    from app.ingest import ocr
    from app.llm import set_provider
    a = OpenAICompatible("openai", "http://127.0.0.1:9", "k", ["m"], ["m"], vision=True, label="OpenAI")
    g = OpenAICompatible("gemini", "http://127.0.0.1:9", "k", ["m"], ["m"], vision=True, label="Gemini")
    f = Failover([a, g])
    f.rest_until["openai"] = _t.time() + 600
    set_provider(f)
    try:
        assert ocr._vision_service() == "Gemini"
    finally:
        set_provider(None)


def test_requests_carry_a_real_user_agent_and_a_firewall_block_is_not_a_bad_key(server):
    """Live, 30 Nov 2026: Groq's Cloudflare answered Python's default User-Agent with '403 error code: 1010',
    which SaySure reported as 'Groq rejected the API key' and rested Groq for a day."""
    Fake.script = {"ua": [(200, chat('{"answer": "ok"}'))]}
    import urllib.request as _u
    captured = {}
    real = _u.urlopen

    def spy(req, timeout=None):
        captured.update(dict(req.header_items()))
        return real(req, timeout=timeout)
    _u.urlopen = spy
    try:
        svc(server, "ua").complete_json("s", "q", SCHEMA, "x")
    finally:
        _u.urlopen = real
    assert captured.get("User-agent", "").startswith("SaySure/")
    Fake.script = {"cf": [(403, "error code: 1010")]}
    with pytest.raises(ProviderError) as ei:
        svc(server, "cf").complete_json("s", "q", SCHEMA, "x")
    assert ei.value.kind == "network" and "rejected the API key" not in str(ei.value)


def test_default_order_puts_the_free_services_first(monkeypatch):
    for k, v in {"OPENAI_API_KEY": "o", "GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "PROVIDER_ORDER": ""}.items():
        monkeypatch.setenv(k, v)
    assert [p.name for p in build_providers()] == ["groq", "gemini", "openai"]
    f = Failover(build_providers())
    assert f.asr_engine() == "Groq Whisper" and f.has("tts")   # voice still goes to the service that has it


def test_an_account_with_no_credit_rests_for_an_hour(server):
    """Live: 'You have no credits remaining' (credit_balance_exhausted) cost 2 s on every request every 10 minutes."""
    import time as _t
    Fake.script = {"nc": [(429, {"error": {"message": "You have no credits remaining.", "type": "insufficient_quota",
                                           "code": "credit_balance_exhausted"}})],
                   "ok": [(200, chat('{"answer": "fine"}'))]}
    f = Failover([svc(server, "nc"), svc(server, "ok")])
    assert f.complete_json("s", "q", SCHEMA, "x") == {"answer": "fine"}
    assert f.rest_until["nc"] - _t.time() > 3000


def test_tamil_answer_with_hindi_letters_is_asked_again():
    from app.qa.answer import wrong_script
    assert wrong_script("பிரிவு 6.2 படி, லாக்-इन காலம் 6 மாதங்கள்.", "ta")
    assert not wrong_script("பிரிவு 6.2 படி, lock-in காலம் 6 மாதங்கள்.", "ta")
    assert wrong_script("धारा 3 के अनुसार, किराया வாடகை है", "hi") and not wrong_script("Rent is due.", "en")


def test_groq_chat_limit_does_not_stop_its_whisper(server):
    """Live: Groq's chat hit its tokens-per-minute limit, Failover rested all of Groq, and voice went to Gemini."""
    Fake.script = {"gq": [(429, {"error": {"message": "Rate limit reached for model `big` on tokens per minute (TPM)",
                                           "type": "tokens"}})]}
    g = svc(server, "gq", models=["big"], asr_model="whisper-large-v3-turbo")
    other = svc(server, "ok2")
    Fake.script["ok2"] = [(200, chat('{"answer": "from the other"}'))]
    f = Failover([g, other])
    assert f.complete_json("s", "q", SCHEMA, "x") == {"answer": "from the other"}
    assert "gq:chat" in f.rest_until and "gq" not in f.rest_until
    assert f.available("asr") and f.asr_engine() == "gq Whisper"


def test_groq_limit_on_one_model_moves_to_its_sibling(server):
    Fake.seen = []
    Fake.script = {"groq": [(429, {"error": {"message": "Rate limit reached for model `openai/gpt-oss-120b`", "type": "tokens"}}),
                            (200, chat('{"answer": "from llama"}'))]}
    p = svc(server, "groq", models=["openai/gpt-oss-120b", "llama-3.3-70b-versatile"])
    assert p.complete_json("s", "q", SCHEMA, "x") == {"answer": "from llama"}
    assert [r["model"] for _, _, r in Fake.seen] == ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]


def test_sentence_after_the_clause_name_keeps_names_and_defined_terms_only():
    from pathlib import Path
    from app.ingest.pipeline import ingest
    from app.qa.answer import CitedSentence, say_parts
    root = Path(__file__).resolve().parents[2] / "frontend" / "samples"
    rep = ingest("project_report.pdf", (root / "project_report.pdf").read_bytes())
    rent = ingest("rental_agreement.pdf", (root / "rental_agreement.pdf").read_bytes())
    cs = lambda t, c: CitedSentence(text=t, clause=c, page=1, citation="x")  # noqa: E731
    assert ", sensors send readings" in say_parts([cs("Sensors send readings every 10 minutes.", "3")], rep)[0]   # live
    assert ", Tenant must pay" in say_parts([cs("Tenant must pay rent.", "3.1")], rent)[0]   # defined term stays
    assert ", EMI is" in say_parts([cs("EMI is due monthly.", "3.1")], rent)[0]
