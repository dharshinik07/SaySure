"""G13: verbal and call-based agreements.

With everyone's consent, a conversation (a landlord or manager call) is recorded and transcribed
with timestamps. Each thing said becomes a citable part of the "document", stamped with the time
it was said, so the usual player, answers and citations work on it. The "what was promised"
summary quotes the exact words, never a paraphrase: a recording is evidence of what was said,
so SaySure doesn't put words in anyone's mouth.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app import i18n
from app.models.schemas import Clause, IngestedDocument, PageText
from app.qa.briefing import Briefing, Segment
from app.privacy.speech import speakable

MAX_UTTERANCES = 400
MAX_SECONDS = 60 * 60


@dataclass
class Utterance:
    start: float  # seconds from the start of the recording
    text: str


def stamp(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def clean(utterances: list[Utterance]) -> list[Utterance]:
    out = []
    for u in sorted(utterances, key=lambda x: x.start)[:MAX_UTTERANCES]:
        text = " ".join(str(u.text).split())[:1000]
        if text and 0 <= u.start <= MAX_SECONDS:
            out.append(Utterance(float(u.start), text))
    return out


def build_document(utterances: list[Utterance], filename: str = "Recorded conversation") -> IngestedDocument:
    """One part per utterance, its id the time it was said ('1:05')."""
    utterances = clean(utterances)
    if not utterances:
        raise ValueError("Nothing was heard in the recording. Try again closer to the speaker.")
    clauses, seen, last = [], set(), -1
    for u in utterances:
        sec = max(int(u.start), last + 1)  # two lines in the same second: the later one gets the next second
        last, cid = sec, stamp(sec)
        seen.add(cid)
        clauses.append(Clause(clause_id=cid, text=u.text, page_start=1, page_end=1, label="At"))
    transcript = "\n".join(f"[{c.clause_id}] {c.text}" for c in clauses)
    minutes = max(1, round(utterances[-1].start / 60))
    return IngestedDocument(
        filename=filename, page_count=1, pages=[PageText(page=1, text=transcript, source="speech")], clauses=clauses,
        warnings=[f"A recording of a conversation, about {minutes} minute{'s' if minutes != 1 else ''} long, "
                  "made with everyone's consent. A spoken promise is harder to prove than a signed one: ask for it in writing."],
    )


# What counts as a promise: money, a deadline or a commitment (English, plus romanised Hindi/Tamil cue words).
_MONEY = re.compile(r"(rs\.?|₹|rupees?|rupaye|rupay|ரூபாய்|रुपये|\b\d[\d,]*\s*(k|thousand|lakh|hazaar|hazar|ஆயிரம்|हज़ार|हजार)\b|\b\d{4,}\b|\d+,\d{3})", re.I)
_TIME = re.compile(r"\b(by|before|within|every|each|monthly|month|months|week|weeks|days?|year|tomorrow|next|date|"
                   r"tak|mahine|mahina|din|naal|maasam|maadham|varusham)\b|\d+(st|nd|rd|th)\b|महीने|महीना|दिन|மாதம்|நாள்", re.I)
_PROMISE = re.compile(r"\b(will|shall|i'?ll|we'?ll|promise|agree[ds]?|ok(ay)?|sure|must|have to|need to|going to|refund|return|"
                      r"give|pay|paid|payable|due|rent|fee|charge|kiraya|vaadagai|deposit|salary|increase|raise|notice|repair|fix|deduct|keep|bonus|leave|"
                      r"dunga|dungi|denge|karenge|karunga|tharen|tharom|kuduppen|kudukkiren|panren|pannuven)\b|"
                      r"दूँगा|दूंगा|देंगे|करेंगे|தருவேன்|தருகிறேன்|கொடுப்பேன்", re.I)


def promises(doc: IngestedDocument) -> list[dict]:
    """Lines that commit someone to money, a date or an action, in the order they were said."""
    out = []
    for c in doc.clauses:
        kinds = [k for k, rx in (("money", _MONEY), ("when", _TIME)) if rx.search(c.text)]
        # an amount said in a deal is a term; otherwise it needs a commitment word
        if "money" in kinds and len(c.text.split()) >= 3 or _PROMISE.search(c.text) and (kinds or len(c.text.split()) >= 4):
            out.append({"at": c.clause_id, "text": c.text, "kinds": kinds or ["action"]})
    return out


_HEADINGS = {"intro": {"en": "What this is", "ta": "இது என்ன", "hi": "यह क्या है", "kn": "ಇದು ಏನು", "te": "ಇది ఏమిటి", "ml": "ഇത് എന്താണ്"},
             "promised": {"en": "What was promised", "ta": "என்ன வாக்குறுதி கொடுக்கப்பட்டது", "hi": "क्या वादा किया गया", "kn": "ಏನು ಭರವಸೆ ನೀಡಲಾಗಿತ್ತು", "te": "ఏం వాగ్దానం చేశారు", "ml": "എന്ത് വാഗ്ദാനമാണ് നൽകിയത്"},
             "next": {"en": "Your turn", "ta": "இப்போது நீங்கள்", "hi": "अब आपकी बारी", "kn": "ಈಗ ನಿಮ್ಮ ಸರದಿ", "te": "ఇప్పుడు మీ వంతు", "ml": "ഇനി നിങ്ങളുടെ ഊഴം"}}
_SAY = {
    "intro": {"en": "This is a recording of a conversation, about {m} minute{s} long. Here is what was promised, with the time each was said.",
              "ta": "இது சுமார் {m} நிமிட உரையாடலின் பதிவு. என்ன வாக்குறுதி கொடுக்கப்பட்டது, எப்போது சொல்லப்பட்டது என்பது இதோ.",
              "hi": "यह लगभग {m} मिनट की बातचीत की रिकॉर्डिंग है। क्या वादा किया गया और कब कहा गया, यह सुनिए।", "kn": "ಇದು ಸುಮಾರು {m} ನಿಮಿಷದ ಸಂಭಾಷಣೆಯ ರೆಕಾರ್ಡಿಂಗ್ ಆಗಿದೆ. ಏನು ಭರವಸೆ ನೀಡಲಾಗಿತ್ತು ಮತ್ತು ಯಾವಾಗ ಹೇಳಲಾಗಿತ್ತು ಎಂಬುದು ಇಲ್ಲಿದೆ.", "te": "ఇది దాదాపు {m} నిమిషాల సంభాషణ రికార్డింగ్. ఏం వాగ్దానం చేశారు, ఎప్పుడు చెప్పారు అనేది ఇక్కడ ఉంది.", "ml": "ഇത് ഏകദേശം {m} മിനിറ്റ് നീളുന്ന സംഭാഷണത്തിന്റെ റെക്കോർഡിംഗ് ആണ്. എന്ത് വാഗ്ദാനം നൽകി, എപ്പോൾ പറഞ്ഞു എന്നത് ഇതാ."},
    "none": {"en": "I didn't hear a clear promise about money, dates or actions. Ask me about any part of the conversation.",
             "ta": "பணம், தேதி அல்லது செயல் பற்றிய தெளிவான வாக்குறுதி கேட்கவில்லை. உரையாடலின் எந்தப் பகுதியைப் பற்றியும் கேளுங்கள்.",
             "hi": "पैसे, तारीख़ या काम के बारे में कोई साफ़ वादा सुनाई नहीं दिया। बातचीत के किसी भी हिस्से के बारे में पूछिए।", "kn": "ಹಣ, ದಿನಾಂಕ ಅಥವಾ ಕೆಲಸದ ಬಗ್ಗೆ ಯಾವುದೇ ಸ್ಪಷ್ಟ ಭರವಸೆ ಕೇಳಿಸಲಿಲ್ಲ. ಸಂಭಾಷಣೆಯ ಯಾವುದೇ ಭಾಗದ ಬಗ್ಗೆ ನನ್ನನ್ನು ಕೇಳಿ.", "te": "డబ్బు, తేదీలు లేదా పనుల గురించి ఎలాంటి స్పష్టమైన వాగ్దానం వినిపించలేదు. సంభాషణలోని ఏ భాగం గురించైనా అడగండి.", "ml": "പണം, തീയതി അല്ലെങ്കിൽ കാര്യങ്ങൾ ചെയ്യുന്നതിനെക്കുറിച്ച് വ്യക്തമായ വാഗ്ദാനമൊന്നും കേട്ടില്ല. സംഭാഷണത്തിലെ ഏത് ഭാഗത്തെക്കുറിച്ചും ചോദിക്കാം."},
    "at": {"en": "At {t}, someone said: {x}", "ta": "{t} நேரத்தில் சொன்னது: {x}", "hi": "{t} पर कहा गया: {x}", "kn": "{t} ಸಮಯಕ್ಕೆ ಹೇಳಿದ್ದು: {x}", "te": "{t} సమయంలో చెప్పారు: {x}", "ml": "{t} സമയത്ത് പറഞ്ഞത്: {x}"},
    "next": {"en": "A spoken promise is hard to prove. Ask for these in writing, by message or email, before you rely on them. "
                   "Tap the mic to ask about anything that was said.",
             "ta": "வாய்மொழி வாக்குறுதியை நிரூபிப்பது கடினம். நம்புவதற்கு முன் இவற்றை மெசேஜ் அல்லது மின்னஞ்சலில் எழுத்தில் கேளுங்கள். "
                   "சொல்லப்பட்ட எதைப் பற்றியும் கேட்க மைக்கைத் தட்டுங்கள்.",
             "hi": "बोले गए वादे को साबित करना मुश्किल है। भरोसा करने से पहले इन्हें मैसेज या ईमेल पर लिखित में माँगिए। "
                   "कही गई किसी भी बात के बारे में पूछने के लिए माइक दबाइए।", "kn": "ಬಾಯ್ಮಾತಿನ ಭರವಸೆಯನ್ನು ಸಾಬೀತುಪಡಿಸುವುದು ಕಷ್ಟ. ಇವುಗಳನ್ನು ನಂಬುವ ಮೊದಲು ಮೆಸೇಜ್ ಅಥವಾ ಇಮೇಲ್ ಮೂಲಕ ಲಿಖಿತ ರೂಪದಲ್ಲಿ ಕೇಳಿ. ಹೇಳಿದ ಯಾವುದೇ ವಿಷಯದ ಬಗ್ಗೆ ಕೇಳಲು ಮೈಕ್ ಅನ್ನು ಒತ್ತಿ.", "te": "నోటి మాటగా ఇచ్చిన వాగ్దానాన్ని నిరూపించడం కష్టం. నమ్మే ముందు వీటిని మెసేజ్ లేదా ఈమెయిల్ ద్వారా రాతపూర్వకంగా అడగండి. మాట్లాడిన దేని గురించైనా అడగడానికి మైక్ నొక్కండి.", "ml": "വാക്കാലുള്ള വാഗ്ദാനം തെളിയിക്കാൻ പ്രയാസമാണ്. വിശ്വസിക്കുന്നതിന് മുൻപ് ഇവ മെസ്സേജ് വഴിയോ ഇമെയിൽ വഴിയോ രേഖാമൂലം ചോദിച്ചുവാങ്ങുക. പറഞ്ഞ ഏതൊരു കാര്യത്തെക്കുറിച്ചും ചോദിക്കാൻ മൈക്കിൽ തൊടുക."},
}


def verbal_briefing(doc: IngestedDocument, lang: str = "en") -> Briefing:
    lang = i18n.norm(lang)
    last = doc.clauses[-1].clause_id.split(".")[0]
    parts = [int(x) for x in last.split(":")]
    secs = parts[-1] + 60 * parts[-2] + (3600 * parts[0] if len(parts) == 3 else 0)
    m = max(1, round(secs / 60))
    intro = _SAY["intro"][lang].format(m=m, s="s" if m != 1 else "")
    segs = [Segment(heading=_HEADINGS["intro"][lang], say=intro, text=intro)]
    found = promises(doc)
    for p in found:
        c = doc.clause(p["at"])
        segs.append(Segment(heading=_HEADINGS["promised"][lang], say=_SAY["at"][lang].format(t=p["at"], x=speakable(p["text"])),
                            text=p["text"], clause=p["at"], page=1, citation=c.citation))
    if not found:
        segs.append(Segment(heading=_HEADINGS["promised"][lang], say=_SAY["none"][lang], text=_SAY["none"][lang]))
    segs.append(Segment(heading=_HEADINGS["next"][lang], say=_SAY["next"][lang], text=_SAY["next"][lang]))
    numbers = []
    for p in found:
        for mm in re.finditer(r"(?:Rs\.?\s?|₹\s?)\d[\d,]*", p["text"]):
            if mm.group(0) not in numbers:
                numbers.append(mm.group(0))
    return Briefing(segments=segs, sections=[], risks_spoken="", spoken=" ".join(s.say for s in segs),
                    display_numbers=numbers[:6])
