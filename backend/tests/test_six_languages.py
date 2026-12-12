"""Six languages end to end: every fixed phrase, spoken audio in the chosen language, and the
language-specific pieces (read-back units, quiz answers, script checks) for Kannada, Telugu and Malayalam."""
import ast
import base64
import io
import json
import re
import wave
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app import i18n
from app.llm import ProviderError, set_provider
from app.llm.openai_provider import OpenAICompatible
from app.main import app
import app.main as main_mod

APP = Path(__file__).resolve().parents[1] / "app"
LANGS = ["ta", "hi", "kn", "te", "ml"]
SCRIPT = {k: re.compile("[" + r + "]") for k, r in i18n.SCRIPTS.items()}


def test_languages_are_six_and_codes_line_up():
    assert list(i18n.LANGUAGES) == ["en", "ta", "hi", "kn", "te", "ml"]
    for table in (i18n.NATIVE, i18n.SPEECH_CODES, i18n.WHISPER_CODES):
        assert set(table) == set(i18n.LANGUAGES)
    assert i18n.SPEECH_CODES["kn"] == "kn-IN" and i18n.SPEECH_CODES["ml"] == "ml-IN"
    for code in ("kn", "te", "ml"):
        assert i18n.norm(code) == code
    assert i18n.norm("fr") == "en"


@pytest.mark.parametrize("path", ["i18n.py", "qa/explain.py", "qa/understand.py", "qa/walkthrough.py", "verbal.py"])
def test_every_tamil_hindi_phrase_also_has_kannada_telugu_malayalam(path):
    """Any phrase table that has Tamil and Hindi must have the three new languages too, in their own script."""
    tree = ast.parse((APP / path).read_text(encoding="utf-8"))
    checked = 0
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            keys = [k.value if isinstance(k, ast.Constant) else None for k in n.keys]
            ta = n.values[keys.index("ta")] if "ta" in keys else None
            is_phrase = isinstance(ta, ast.Constant) and isinstance(ta.value, str) and SCRIPT["ta"].search(ta.value) \
                or isinstance(ta, ast.JoinedStr)   # not a table of codes or English names
            if is_phrase and "hi" in keys and all(isinstance(v, (ast.Constant, ast.JoinedStr)) for v in n.values):
                for code in ("kn", "te", "ml"):
                    assert code in keys, f"{path}:{n.lineno} has no {code}"
                    v = n.values[keys.index(code)]
                    if isinstance(v, ast.Constant):
                        assert SCRIPT[code].search(v.value), f"{path}:{n.lineno} {code} is not in its script: {v.value!r}"
                checked += 1
        if isinstance(n, ast.Tuple) and n.elts and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in n.elts):
            texts = [e.value for e in n.elts]
            if any(SCRIPT["ta"].search(t) for t in texts) and any(SCRIPT["hi"].search(t) for t in texts):
                assert SCRIPT["kn"].search(texts[-3]) and SCRIPT["te"].search(texts[-2]) and SCRIPT["ml"].search(texts[-1]), \
                    f"{path}:{n.lineno} tuple lacks Kannada/Telugu/Malayalam"
                checked += 1
    assert checked


def test_placeholders_survive_translation():
    for key, entry in i18n._P.items():
        want = set(re.findall(r"\{\w+\}", entry["en"]))
        for code in LANGS:
            assert set(re.findall(r"\{\w+\}", entry[code])) == want, (key, code)


@pytest.mark.parametrize("code", ["kn", "te", "ml"])
def test_fixed_phrases_come_out_in_the_new_language(code):
    said = i18n.t("not_found", code)
    assert SCRIPT[code].search(said) and said != i18n.t("not_found", "en")
    assert SCRIPT[code].search(i18n.heading("What you pay", code))
    assert SCRIPT[code].search(i18n.severity("red", code))
    assert SCRIPT[code].search(i18n.ref_id("preamble", "Clause", code))


def test_language_prompt_names_the_new_languages():
    assert "Kannada (ಕನ್ನಡ)" in i18n.language_line("kn")
    assert "Telugu (తెలుగు)" in i18n.language_line("te")
    assert "Malayalam (മലയാളം)" in i18n.language_line("ml")


@pytest.mark.parametrize("code,word", [("kn", "ತಿಂಗಳು"), ("te", "నెలలు"), ("ml", "മാസം")])
def test_readback_units_in_new_languages(code, word):
    from app.voice.numbers import readback
    r = readback("what if I leave after 4 months", code)
    assert r["needed"] and word in r["prompt"]


@pytest.mark.parametrize("said,want", [("ಎರಡನೇ", 1), ("మొదటి", 0), ("മൂന്നാമത്തെ", 2), ("modati", 0), ("randu", 1)])
def test_quiz_answers_spoken_in_new_languages(said, want):
    from app.qa.quiz import match_choice
    assert match_choice(said, ["one", "two", "three"]) == want


def test_wrong_script_check_covers_every_language():
    from app.qa.answer import wrong_script
    assert wrong_script("ಬಾಡಿಗೆ லாக்-இன்", "kn")          # Tamil letters inside Kannada
    assert wrong_script("అద్దె ലോക്ക്", "te")               # Malayalam inside Telugu
    assert not wrong_script("ಬಾಡಿಗೆ Rs. 12,500 lock-in", "kn")   # English words and digits are fine
    assert not wrong_script("വാടക Rs. 12,500", "ml")


# --- spoken audio in the chosen language ---------------------------------------------------

class VoiceStub:
    """Records what /api/tts asks for; returns a short WAV."""
    def __init__(self):
        self.calls = []

    def speak(self, text, slow=False, language="en"):
        self.calls.append((text, language))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\x00\x00" * 800)
        return buf.getvalue(), "audio/wav"


@pytest.fixture
def voice():
    main_mod._TTS_CACHE.clear()
    v = VoiceStub()
    set_provider(v)
    yield v
    set_provider(None)
    main_mod._TTS_CACHE.clear()


@pytest.mark.parametrize("code", ["en", "ta", "hi", "kn", "te", "ml"])
def test_tts_passes_the_language_through(voice, code):
    r = TestClient(app).post("/api/tts", json={"text": "ಬಾಡಿಗೆ ಪ್ರತಿ ತಿಂಗಳು", "language": code})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert voice.calls[-1][1] == code


def test_tts_replay_is_served_from_cache_not_resynthesised(voice):
    c = TestClient(app)
    first = c.post("/api/tts", json={"text": "ನಿಮ್ಮ ಬಾಡಿಗೆ", "language": "kn"})
    again = c.post("/api/tts", json={"text": "ನಿಮ್ಮ  ಬಾಡಿಗೆ ", "language": "kn"})   # same words, other spacing
    other = c.post("/api/tts", json={"text": "ನಿಮ್ಮ ಬಾಡಿಗೆ", "language": "te"})
    assert first.headers["x-saysure-voice"] == "server" and again.headers["x-saysure-voice"] == "cache"
    assert again.content == first.content
    assert other.headers["x-saysure-voice"] == "server"          # another language is its own audio
    assert len(voice.calls) == 2


def test_tts_cache_is_bounded(voice, monkeypatch):
    monkeypatch.setattr(main_mod, "_TTS_CACHE_MAX_BYTES", 5000)
    c = TestClient(app)
    for i in range(10):
        c.post("/api/tts", json={"text": f"sentence {i}", "language": "en"})
    assert sum(len(a) for a, _ in main_mod._TTS_CACHE.values()) <= 5000 or len(main_mod._TTS_CACHE) == 1


def test_tts_rate_limit_tells_the_page_how_long_to_wait():
    class Limited:
        def speak(self, text, slow=False, language="en"):
            e = ProviderError("Gemini is busy (requests per minute limit)")
            e.kind, e.retry_after = "rate", 7
            raise e
    main_mod._TTS_CACHE.clear()
    set_provider(Limited())
    try:
        r = TestClient(app).post("/api/tts", json={"text": "ನಮಸ್ಕಾರ", "language": "kn"})
        assert r.status_code == 503 and r.json()["fallback"] == "browser" and r.json()["retry_s"] == 7
    finally:
        set_provider(None)


def _gemini(responses):
    """A Gemini provider whose HTTP layer returns scripted results per model."""
    g = OpenAICompatible("gemini", "https://x/v1beta/openai", "k", ["m"], ["m"], vision=True, label="Gemini",
                         native_base="https://x/v1beta", speech_models=["tts-lite", "tts-full"])
    seen = []

    def post(path, body, ctype, base=None, headers=None, **kw):
        model = path.split("/")[2].split(":")[0]
        seen.append((model, json.loads(body)))
        out = responses[model]
        if isinstance(out, Exception):
            raise out
        return out
    g._post = post
    return g, seen


def _audio_reply(pcm=b"\x01\x00" * 2400, mime="audio/L16;codec=pcm;rate=24000"):
    return json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": mime,
                                                                              "data": base64.b64encode(pcm).decode()}}]}}]}).encode()


def test_gemini_speech_turns_raw_pcm_into_wav():
    g, seen = _gemini({"tts-lite": _audio_reply()})
    audio, mime = g.speak("ನಿಮ್ಮ ಬಾಡಿಗೆ", language="kn")
    assert mime == "audio/wav"
    with wave.open(io.BytesIO(audio)) as w:
        assert w.getframerate() == 24000 and w.getnchannels() == 1 and w.getnframes() == 2400
    body = seen[0][1]
    assert body["contents"][0]["parts"][0]["text"] == "ನಿಮ್ಮ ಬಾಡಿಗೆ"          # the text itself, no instructions
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]


def test_gemini_speech_hands_over_to_the_other_model_when_one_is_rate_limited():
    from app.llm.openai_provider import _error
    limited = _error("gemini", "rate", "per minute limit")
    limited.retry_after = 3
    g, seen = _gemini({"tts-lite": limited, "tts-full": _audio_reply(mime="audio/wav")})
    audio, mime = g.speak("hello")
    assert [m for m, _ in seen] == ["tts-lite", "tts-full"] and mime == "audio/wav"


def test_gemini_is_listed_as_a_voice_when_speech_models_are_set():
    from app.llm import Failover
    g, _ = _gemini({})
    f = Failover([g])
    assert f.available("tts")


def test_one_model_out_for_the_day_does_not_silence_the_voice_for_an_hour():
    """Seen live 12 Dec 2026: flash-tts used its 10 a day while flash-lite-tts was only at its 3 a minute. The voice
    must report the short wait, so the page retries in seconds instead of the service resting for an hour."""
    from app.llm.openai_provider import _error
    busy = _error("gemini", "rate", "per minute limit")
    busy.retry_after = 4
    daily = _error("gemini", "quota", "per day limit")
    daily.retry_after = 68490
    g, _ = _gemini({"tts-lite": busy, "tts-full": daily})
    with pytest.raises(ProviderError) as e:
        g.speak("hello")
    assert e.value.kind == "rate" and e.value.retry_after == 4
    import time
    assert g._busy["tts-full"] - time.time() > 3600     # the day-limited model is skipped until it resets


# --- risk reasons in the chosen language ------------------------------------------------------

def _rental_session(lang):
    from app.analysis.assess import RiskFlag, assess
    from app.ingest.pipeline import ingest
    from app.qa.retrieve import ClauseIndex
    from app.sessions import Session
    d = ingest("r.pdf", (Path(__file__).parent / "fixtures" / "rental_agreement.pdf").read_bytes())
    a = assess(d, None)
    # one reason as the AI writes it: clause-specific English, no hand-made translation
    a.flags.append(RiskFlag(clause="3.2", page=1, severity="amber", reason="Late payment costs Rs. 200 a day.", source="ai"))
    return Session(id="t", doc=d, index=ClauseIndex(d), analysis=a, language=lang)


class Translator:
    def __init__(self, items):
        self.items, self.calls = items, 0

    def complete_json(self, system, user, schema, name):
        self.calls += 1
        assert name == "translate_reasons" and "Malayalam" in system
        return {"items": self.items}


def test_ai_risk_reasons_are_translated_once_and_keep_their_numbers():
    from app.qa.reasons import shown_reasons, translate_reasons
    s = _rental_session("ml")
    before = shown_reasons(s)["Late payment costs Rs. 200 a day."]
    assert SCRIPT["ml"].search(before)                                   # never English, even before the AI call
    t = Translator(["വൈകി അടച്ചാൽ ദിവസം Rs. 200 നൽകണം."])
    translate_reasons(s, t)
    translate_reasons(s, t)                                              # cached: one call per language
    assert t.calls == 1
    assert shown_reasons(s)["Late payment costs Rs. 200 a day."] == "വൈകി അടച്ചാൽ ദിവസം Rs. 200 നൽകണം."
    for en, shown in shown_reasons(s).items():                            # rule reasons use the hand translations
        assert SCRIPT["ml"].search(shown), en


def test_a_translation_that_changes_a_number_is_not_used():
    from app.qa.reasons import shown_reasons, translate_reasons
    s = _rental_session("ml")
    translate_reasons(s, Translator(["വൈകി അടച്ചാൽ ദിവസം Rs. 300 നൽകണം."]))
    assert "300" not in shown_reasons(s)["Late payment costs Rs. 200 a day."]


def test_english_session_shows_reasons_as_written():
    from app.qa.reasons import shown_reasons
    assert shown_reasons(_rental_session("en")) == {}


def test_a_failed_reason_translation_never_breaks_the_page():
    from app.qa.reasons import shown_reasons, translate_reasons

    class Broken:
        def complete_json(self, *a, **k):
            raise KeyError("translate_reasons")
    s = _rental_session("ml")
    translate_reasons(s, Broken())                       # no exception
    assert SCRIPT["ml"].search(shown_reasons(s)["Late payment costs Rs. 200 a day."])
