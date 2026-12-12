"""Language support (English, Tamil, Hindi, Kannada, Telugu, Malayalam) and code-mixed speech tests."""
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app import i18n
from app.analysis.assess import assess
from app.ingest.pipeline import ingest
from app.llm import set_provider
from app.main import app
from app.qa.answer import answer_question
from app.qa.basic import basic_answer, basic_briefing
from app.qa.retrieve import ClauseIndex
from app.voice.commands import parse_command
from app.voice.numbers import readback
from tests.stub_provider import ScriptedProvider

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def rental():
    d = ingest("r.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    return d, assess(d, None), ClauseIndex(d)


# --- every fixed phrase exists in all languages ------------------------------------

def test_all_phrases_translated():
    six, five = {"en", "ta", "hi", "kn", "te", "ml"}, {"ta", "hi", "kn", "te", "ml"}
    for key, entry in i18n._P.items():
        assert set(entry) == six, key
    for h, tr in i18n.HEADINGS.items():
        assert set(tr) == five, h
    for r, tr in i18n.REASONS.items():
        assert set(tr) == five, r
    from app.analysis.personalise import ADJUST
    from app.analysis.rules import RULES
    for text in [r.reason for r in RULES] + [v[1] for v in ADJUST.values()]:
        assert text in i18n.REASONS, f"missing translation: {text}"


# --- code-mixed voice commands (Tanglish, Hinglish, and native script) --------------

@pytest.mark.parametrize("said,clause,slow", [
    ("clause 6.3 medhuva padi", "6.3", True),          # Tamil-English, romanised
    ("பிரிவு 6.3 படி", "6.3", False),                    # Tamil script
    ("क्लॉज़ 6.3 धीरे से पढ़ो", "6.3", True),             # Hindi script
    ("clause 6.3 dheere se padho", "6.3", True),        # Hinglish
    ("payment terms-ku po", "3", False),
    ("vaadagai-ku po", "3", False),                     # "go to rent" in Tamil
    ("किराया वाला हिस्सा दिखाओ", "3", False),             # "show the rent part" in Hindi
    ("deposit pe jao", "4", False),
])
def test_code_mixed_navigation(rental, said, clause, slow):
    d, _, _ = rental
    r = parse_command(said, d, None, [], "ta")
    assert r["kind"] == "navigate" and r["clause_id"] == clause and r["slow"] == slow


def test_code_mixed_controls(rental):
    d, _, _ = rental
    hist = ["3.1"]
    assert parse_command("wapas jao", d, "6.3", hist, "hi")["clause_id"] == "3.1"
    assert parse_command("niruthu", d, None, [], "ta")["action"] == "stop"
    assert parse_command("बस", d, None, [], "hi")["action"] == "stop"
    assert parse_command("phir se", d, None, [], "hi")["action"] == "repeat"
    assert parse_command("agla", d, "3.1", [], "hi")["clause_id"] == "3.2"


def test_spoken_clause_names_follow_language(rental):
    d, _, _ = rental
    assert parse_command("read clause 6.3", d, None, [], "ta")["spoken"].startswith("பிரிவு 6.3.")
    assert parse_command("read clause 6.3", d, None, [], "hi")["spoken"].startswith("क्लॉज़ 6.3.")
    assert parse_command("read clause 12", d, None, [], "hi")["spoken"] == "इस दस्तावेज़ में क्लॉज़ 12 नहीं है।"


# --- code-mixed questions find the right clause (no API key) ------------------------

@pytest.mark.parametrize("question,clause", [
    ("Deposit evlo return aagum?", "4.2"),
    ("lock-in ke baad notice kitna hai?", "6.1"),
    ("kiraya kitna hai?", "3.1"),
    ("வாடகை எவ்வளவு?", "3.1"),
    ("जमा कब वापस मिलेगा?", "4.1"),
])
def test_code_mixed_questions(rental, question, clause):
    d, a, idx = rental
    r = basic_answer(question, d, idx, a, "hi")
    assert not r.not_found and clause in [s.clause for s in r.sentences], [s.clause for s in r.sentences]


# --- read-back in each language -----------------------------------------------------

def test_readback_languages():
    assert readback("25 hazaar rupaye deposit", "hi")["prompt"] == "मैंने सुना: 25,000 रुपये। क्या यह सही है?"
    assert readback("25 hazaar rupaye deposit", "ta")["prompt"] == "நான் கேட்டது: 25,000 ரூபாய். சரியா?"
    assert readback("agar main 4 mahine baad chhodun", "hi")["prompt"] == "मैंने सुना: 4 महीने। क्या यह सही है?"
    assert readback("If I leave after 4 months", "en")["prompt"] == "I heard 4 months. Is that right?"


# --- briefing and answers in Tamil / Hindi ------------------------------------------

def test_basic_briefing_framing_in_tamil(rental):
    d, a, _ = rental
    b = basic_briefing(d, a, "ta")
    assert b.segments[0].say == "இது ஒரு வாடகை ஒப்பந்தம் போலத் தெரிகிறது."
    pay = next(s for s in b.segments if s.clause == "3.1")
    assert pay.heading == "நீங்கள் செலுத்த வேண்டியது" and pay.say.startswith("பிரிவு 3.1 படி, the Tenant must pay")
    assert b.segments[1].say.startswith("சுருக்கமாக: வாடகை Rs. 12,500 மாதம், வைப்புத்தொகை Rs. 50,000")
    risk = next(s for s in b.segments if s.severity == "red")
    assert risk.say.startswith("சிவப்பு, பிரிவு 6.3:") and risk.text == i18n.reason(
        "Money you paid can be kept by the other side if a condition is not met.", "ta")


def test_not_found_in_hindi(rental):
    d, a, idx = rental
    assert basic_answer("Can I keep a pet?", d, idx, a, "hi").spoken.startswith("इस अनुबंध में इसके बारे में कुछ नहीं लिखा है।")


def test_ai_prompts_ask_for_the_language(rental):
    d, a, idx = rental
    p = ScriptedProvider({
        "cited_answer": {"not_found": False, "follow_up": None, "clarify": None,
                         "claims": [{"text": "மாத வாடகை Rs. 12,500, ஒவ்வொரு மாதமும் 5-ஆம் தேதிக்குள்.", "source_clause": "3.1"}]},
        "claim_verification": {"verdicts": [{"index": 0, "supported": True, "reason": "stated"}]},
    })
    r = answer_question("வாடகை எவ்வளவு?", d, idx, a, p, "ta")
    assert "Tamil (தமிழ்)" in p.calls[0]["system"]
    assert r.say[0].startswith("பிரிவு 3.1 படி, மாத வாடகை Rs. 12,500")


def test_whisper_gets_language_and_switching_language(monkeypatch):
    p = ScriptedProvider({}, transcript="vaadagai evlo?")
    set_provider(p)
    try:
        c = TestClient(app)
        with open(FIX / "rental_agreement.pdf", "rb") as f:
            sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
        c.post("/api/transcribe", data={"session_id": sid, "language": "ta"},
               files={"audio": ("s.webm", b"\x1aE\xdf\xa3" + b"\x00" * 4000, "audio/webm")})
        assert p.calls[-1]["language"] == "ta"
    finally:
        set_provider(None)
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
    a = c.post(f"/api/sessions/{sid}/analyze", json={"language": "hi"}).json()
    assert a["language"] == "hi" and a["briefing"]["segments"][0]["say"] == "यह एक किराया अनुबंध लगता है।"
    b = c.post(f"/api/sessions/{sid}/language", json={"language": "ta"}).json()
    assert b["briefing"]["segments"][0]["say"] == "இது ஒரு வாடகை ஒப்பந்தம் போலத் தெரிகிறது."
    r = c.post(f"/api/sessions/{sid}/ask", json={"text": "I'm the tenant"}).json()
    assert r["spoken"] == "சரி. வாடகைதாரர் என்ற முறையில் உங்களுக்கான அபாயங்களை மாற்றியுள்ளேன்."


def test_speech_never_reads_ids_aloud():
    from app.privacy.speech import speakable
    out = speakable("Contact Mr. Kumar on 98765 43210, PAN ABCDE1234F. Rent Rs. 12,500.")
    assert "98765" not in out and "ABCDE1234F" not in out and "a phone number" in out and "Rs. 12,500" in out


@pytest.mark.parametrize("said,idx", [
    ("doosra wala", 1), ("पहला", 0), ("மூணாவது", 2), ("rendu", 1), ("teesra hai", 2),
    ("दूसरा वाला", 1), ("mudhal", 0), ("the 25,000 one", 1),
])
def test_quiz_answers_in_tamil_and_hindi(said, idx):
    from app.qa.quiz import match_choice
    assert match_choice(said, ["Rs. 12,500", "Rs. 25,000", "Rs. 5,000"]) == idx


def test_ai_risk_reasons_are_not_left_in_english_in_a_tamil_briefing():
    """Live Gemini run, 30 Nov 2026: 'Things to watch' lines in a Tamil briefing were the AI's English reasons."""
    from pathlib import Path
    from app.analysis.assess import RiskFlag
    from app.ingest.pipeline import ingest
    from app.qa.briefing import watch_reason
    pdf = Path(__file__).resolve().parents[2] / "frontend" / "samples" / "rental_agreement.pdf"
    doc = ingest(pdf.name, pdf.read_bytes())
    c = doc.clause("6.3")
    f = RiskFlag(clause="6.3", page=c.page_start, clause_title=c.title, severity="red", source="rule+ai",
                 reason="Leaving during the lock-in period results in forfeiting two months' rent from the deposit.")
    for lang in ("ta", "hi"):
        why = watch_reason(f, doc, lang)
        assert not any(w in why for w in ("Leaving", "lock-in period results")), why
    assert watch_reason(f, doc, "en") == f.reason
