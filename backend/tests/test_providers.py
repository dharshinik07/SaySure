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
    assert names == ["openai", "gemini", "groq"]
    monkeypatch.setenv("PROVIDER_ORDER", "groq,gemini")
    ps = build_providers()
    assert [p.name for p in ps] == ["groq", "gemini", "openai"]
    groq = ps[0]
    assert groq.asr_model == "whisper-large-v3-turbo" and groq._base == "https://api.groq.com/openai/v1"
    assert ps[1]._base == "https://generativelanguage.googleapis.com/v1beta/openai" and ps[1].vision
