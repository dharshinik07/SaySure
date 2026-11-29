"""G13: a conversation recorded with consent becomes a cited 'what was promised' summary."""
import json

import pytest
from starlette.testclient import TestClient

from app.llm import set_provider
from app.main import app
from app.verbal import Utterance, build_document, promises, stamp, verbal_briefing
from tests.stub_provider import ScriptedProvider

CALL = [
    {"start": 2.4, "text": "Hello, is this about the room on Gandhi Street?"},
    {"start": 9.0, "text": "Yes. Rent is 12,500 a month, payable by the 5th."},
    {"start": 21.7, "text": "And the deposit?"},
    {"start": 25.1, "text": "Deposit is Rs. 25,000. I will return it within 30 days after you leave."},
    {"start": 48.0, "text": "I will also fix the geyser before you move in."},
    {"start": 71.3, "text": "Okay, thank you."},
]


def doc():
    return build_document([Utterance(x["start"], x["text"]) for x in CALL])


def test_each_line_is_cited_by_time():
    d = doc()
    assert [c.clause_id for c in d.clauses] == ["0:02", "0:09", "0:21", "0:25", "0:48", "1:11"]
    assert d.clause("0:25").citation == "At 0:25 in the recording"
    assert stamp(3725) == "1:02:05"
    assert "made with everyone's consent" in d.warnings[0]


def test_promises_are_money_dates_and_actions_quoted_exactly():
    found = promises(doc())
    assert [p["at"] for p in found] == ["0:09", "0:25", "0:48"]
    assert found[1]["text"] == "Deposit is Rs. 25,000. I will return it within 30 days after you leave."
    assert set(found[1]["kinds"]) == {"money", "when"} and found[2]["kinds"] == ["when"]


def test_hindi_and_tamil_promises():
    d = build_document([Utterance(3, "deposit 25 hazaar hai, chhodne ke 30 din mein wapas dunga"),
                        Utterance(10, "அடுத்த மாதம் 5-ஆம் தேதிக்குள் சம்பளம் தருவேன்"),
                        Utterance(15, "theek hai")])
    assert [p["at"] for p in promises(d)] == ["0:03", "0:10"]


def test_briefing_quotes_with_time_and_asks_for_writing():
    b = verbal_briefing(doc())
    says = [s.say for s in b.segments]
    assert says[0] == "This is a recording of a conversation, about 1 minute long. Here is what was promised, with the time each was said."
    assert says[2] == "At 0:25, someone said: Deposit is Rs. 25,000. I will return it within 30 days after you leave."
    assert b.segments[2].citation == "At 0:25 in the recording" and "in writing" in says[-1]
    assert b.display_numbers == ["Rs. 25,000"]
    assert verbal_briefing(doc(), "hi").segments[2].say.startswith("0:25 पर कहा गया:")


def test_empty_recording_is_explained():
    with pytest.raises(ValueError, match="Nothing was heard"):
        build_document([Utterance(1, "   ")])


@pytest.fixture
def basic(monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    return TestClient(app)


def test_consent_is_required(basic):
    r = basic.post("/api/verbal", data={"utterances": json.dumps(CALL)})
    assert r.status_code == 400 and "consent" in r.json()["error"]


def test_live_captions_flow_without_a_key(basic):
    r = basic.post("/api/verbal", data={"consent": "all", "utterances": json.dumps(CALL), "language": "en"})
    body = r.json()
    assert r.status_code == 200 and len(body["promises"]) == 3 and body["clauses"][3]["label"] == "At"
    sid = body["session_id"]
    a = basic.post(f"/api/sessions/{sid}/analyze", json={}).json()
    assert a["briefing"]["segments"][1]["say"].startswith("At 0:09, someone said:")
    ans = basic.post(f"/api/sessions/{sid}/ask", json={"text": "When will I get the deposit back?"}).json()
    assert ans["sentences"][0]["clause"] == "0:25" and ans["spoken"].startswith("At 0:25, someone said:")
    assert "within 30 days" in ans["sentences"][0]["text"] and len(ans["sentences"]) == 1
    nav = basic.post(f"/api/sessions/{sid}/language", json={"language": "ta"}).json()
    assert nav["briefing"]["segments"][1]["say"].startswith("0:09 நேரத்தில் சொன்னது:")


def test_audio_is_transcribed_with_timestamps():
    p = ScriptedProvider({})
    p.timed = [(1.0, "Your salary will be 18,000 a month."), (6.5, "The bond is for two years.")]
    set_provider(p)
    try:
        c = TestClient(app)
        r = c.post("/api/verbal", data={"consent": "all", "language": "en"},
                   files={"audio": ("call.webm", b"\x1aE\xdf\xa3" + b"\x00" * 4000, "audio/webm")})
        assert r.status_code == 200 and [x["clause_id"] for x in r.json()["clauses"]] == ["0:01", "0:06"]
        assert p.calls[-1]["schema_name"] == "transcribe_timed"
    finally:
        set_provider(None)


def test_no_key_audio_upload_points_to_live_captions(basic):
    r = basic.post("/api/verbal", data={"consent": "all"}, files={"audio": ("c.webm", b"\x00" * 4000, "audio/webm")})
    assert r.status_code == 503 and "live captions" in r.json()["error"]
