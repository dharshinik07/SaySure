"""Explaining any document (report, plan, letter, notice, resume...) without an AI key.

Reading a document out is not explaining it. This works out:
- what it is (type and title) and how it is organised;
- its main point (from a summary/abstract/introduction if it has one, else its most central sentences);
- the key point of every section, chosen by how central each sentence is to its section and to the
  whole document (TF-IDF similarity), skipping fragments, headings and list debris;
- tables summarised as "N items, for example ...";
- key numbers and the actions or next steps it asks for.
It also routes a question to the section it is about ("what are the risks?" -> "Risks and Mitigations").
Everything is the document's own sentences in plain words, each tied to its section.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Optional

from app.models.schemas import Clause, IngestedDocument

_CACHE: dict[int, tuple[IngestedDocument, "Model"]] = {}

_SUMMARY_TITLE = re.compile(r"\b(executive summary|summary|abstract|overview|introduction|purpose|about|background|preface|tl;?dr)\b", re.I)
_ACTION_TITLE = re.compile(r"\b(next steps?|recommendations?|conclusions?|action items?|way forward|call to action|what to do|instructions)\b", re.I)
_ACTION = re.compile(r"\b(should|must|need to|needs to|recommend\w*|we propose|next step|please|deadline|by \d{1,2}(?:st|nd|rd|th)?\b|submit|apply|register|contact)\b", re.I)
_NUMBER = re.compile(r"(\d+(?:\.\d+)?\s?%|(?:Rs\.?|₹|INR|\$)\s?\d[\d,]*|\b\d[\d,]*(?:\.\d+)?\s?(?:crore|lakh|million|billion|thousand|users|people|students|households|per cent|percent)\b)", re.I)
_ROW = re.compile(r"^[^:;]{1,45}: [^;]+;\s*[^:;]{1,45}: ", re.S)

# question words -> words that appear in section titles about that topic
TOPICS = {
    "feature": ["feature", "capabilit", "functionalit", "tier", "mvp", "what it does", "product"],
    "stack": ["architecture", "stack", "technolog", "tool", "system", "technical", "implementation"],
    "tech": ["architecture", "stack", "technolog", "technical"],
    "problem": ["problem", "challenge", "issue", "pain", "need", "motivation"],
    "gap": ["gap", "drawback", "limitation", "shortcoming", "weakness"],
    "risk": ["risk", "mitigation", "threat", "challenge", "limitation", "concern"],
    "cost": ["cost", "pricing", "price", "budget", "monetis", "monetiz", "revenue", "fee"],
    "money": ["monetis", "monetiz", "revenue", "pricing", "business model", "budget"],
    "plan": ["roadmap", "plan", "timeline", "phase", "milestone", "schedule", "next step"],
    "timeline": ["roadmap", "timeline", "phase", "milestone", "schedule"],
    "result": ["result", "finding", "evaluation", "outcome", "conclusion", "impact"],
    "conclus": ["conclusion", "summary", "recommendation", "next step"],
    "recommend": ["recommendation", "next step", "suggestion", "way forward"],
    "user": ["persona", "user", "audience", "customer", "who", "beneficiar", "stakeholder"],
    "who": ["persona", "user", "audience", "who", "team", "author"],
    "competitor": ["existing", "landscape", "competitor", "alternative", "comparison", "related work", "market"],
    "compar": ["comparison", "differentiator", "existing", "vs", "versus"],
    "different": ["differentiator", "unique", "comparison", "advantage"],
    "evaluat": ["evaluation", "metric", "measure", "testing", "result"],
    "measur": ["evaluation", "metric", "measure", "kpi"],
    "privacy": ["privacy", "security", "consent"],
    "memory": ["memory", "storage", "data"],
    "method": ["method", "methodology", "approach", "how"],
    "goal": ["objective", "goal", "aim", "purpose", "vision"],
    "purpose": ["purpose", "objective", "introduction", "summary", "overview", "about"],
    "step": ["next step", "step", "procedure", "instruction", "how to"],
    "skill": ["skill", "competenc", "expertise"],
    "experi": ["experience", "employment", "work history"],
    "educat": ["education", "qualification", "academic"],
    "pitch": ["pitch", "elevator", "tagline"],
    "how long": ["roadmap", "timeline", "schedule", "phase", "duration", "milestone"],
    "when": ["roadmap", "timeline", "schedule", "date", "milestone"],
    "why": ["problem", "motivation", "background", "introduction", "need", "purpose", "rationale"],
    "need": ["problem", "motivation", "background", "need", "rationale"],
    "persona": ["persona", "user"],
}


@dataclass
class Sent:
    clause: Clause
    text: str
    idx: int          # position in the document
    vec: dict
    score: float = 0.0


@dataclass
class Part:
    """A top-level section with its sub-sections."""
    head: Clause
    clauses: list[Clause]
    sents: list[Sent]

    @property
    def title(self) -> str:
        t = self.head.title or ""
        return t.title() if t.isupper() else t


@dataclass
class Model:
    parts: list[Part]
    sents: list[Sent]
    doc_vec: dict


_ROW_START = re.compile(r"(?:^|(?<=[.!?])\s+)([A-Z#][^:;.\n]{0,44}): [^;]{1,400};")


def _pieces(text: str) -> list[str]:
    """Split a clause's text into table rows ('Risk: ...; Mitigation: ...') and ordinary prose, even when the
    rows were joined into one paragraph."""
    keys = Counter(m.group(1) for m in _ROW_START.finditer(text))
    starters = [k for k, n in keys.items() if n >= 2] or [k for k, n in keys.items() if n >= 1 and len(keys) == 1]
    if not starters:
        return [text]
    pat = re.compile(r"(?:^|(?<=[.!?])\s+)(?=(?:" + "|".join(re.escape(k) for k in starters) + r"): )")
    return [x.strip() for x in pat.split(text) if x and x.strip()]


def _good(s: str) -> bool:
    from app.qa.noise import is_noise
    if is_noise(s):
        return False
    words = s.split()
    if len(words) < 6 or len(words) > 70:
        return False
    alpha = sum(1 for w in words if re.search(r"[A-Za-z]{2,}", w))
    if alpha / len(words) < 0.6:
        return False
    caps = sum(1 for w in words if w[:1].isupper())
    if caps / len(words) > 0.65 and not _ROW.match(s):  # headings run together, name lists
        return False
    if re.match(r"^(page \d+|\d+\s*$|copyright|©)", s, re.I):
        return False
    return True


def _cos(a: dict, b: dict) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _centroid(vecs: list[dict]) -> dict:
    c: Counter = Counter()
    for v in vecs:
        c.update(v)
    n = max(1, len(vecs))
    return {k: v / n for k, v in c.items()}


def _top_parent(doc: IngestedDocument, c: Clause) -> Clause:
    seen = 0
    while c.parent_id and seen < 6:
        p = doc.clause(c.parent_id)
        if p is None:
            break
        c, seen = p, seen + 1
    return c


def model(doc: IngestedDocument) -> Model:
    hit = _CACHE.get(id(doc))
    if hit is not None and hit[0] is doc:
        return hit[1]
    from app.qa.retrieve import tokens
    from app.qa.understand import split_sentences
    raw: list[tuple[Clause, str]] = []
    for c in doc.clauses:
        if c.clause_id == "signatures" or not c.text:
            continue
        for line in [piece for ln in re.split(r"\n|\s+•\s+|^•\s+", c.text) for piece in _pieces(ln)]:
            for s in split_sentences(line) if not _ROW.match(line.strip()) else [line.strip()]:
                s = " ".join(s.split())
                if _good(s):
                    raw.append((c, s))
    toks = [tokens(s) for _, s in raw]
    df: Counter = Counter()
    for t in toks:
        df.update(set(t))
    n = max(1, len(raw))
    sents = []
    for i, ((c, s), t) in enumerate(zip(raw, toks)):
        tf = Counter(t)
        vec = {k: (1 + math.log(v)) * math.log((n + 1) / (df[k] + 0.5)) for k, v in tf.items()}
        sents.append(Sent(c, s, i, vec))
    doc_vec = _centroid([x.vec for x in sents])
    # group into top-level parts, in document order
    order: list[str] = []
    groups: dict[str, list[Clause]] = {}
    for c in doc.clauses:
        if c.clause_id == "signatures":
            continue
        top = _top_parent(doc, c)
        if top.clause_id not in groups:
            order.append(top.clause_id)
            groups[top.clause_id] = []
        groups[top.clause_id].append(c)
    parts = []
    for cid in order:
        members = groups[cid]
        ids = {m.clause_id for m in members}
        ps = [x for x in sents if x.clause.clause_id in ids]
        if not ps:
            continue
        cen = _centroid([x.vec for x in ps])
        first_of: dict[str, int] = {}
        for x in ps:
            first_of.setdefault(x.clause.clause_id, x.idx)
        for x in ps:
            words = len(x.text.split())
            x.score = (_cos(x.vec, cen) + 0.6 * _cos(x.vec, doc_vec)
                       + (0.12 if first_of[x.clause.clause_id] == x.idx else 0.0)
                       + (0.05 if 10 <= words <= 35 else -0.05 if words > 50 else 0.0)
                       - (0.15 if x.text.rstrip().endswith(":") else 0.0))
        parts.append(Part(doc.clause(cid), members, ps))
    m = Model(parts, sents, doc_vec)
    if len(_CACHE) > 32:
        _CACHE.clear()
    _CACHE[id(doc)] = (doc, m)
    return m


def key_sentences(part: Part, k: int, exclude: set = frozenset()) -> list[Sent]:
    pool = [x for x in part.sents if x.text not in exclude and not _ROW.match(x.text)]
    best = sorted(pool, key=lambda x: -x.score)[:k]
    return sorted(best, key=lambda x: x.idx)


def rows(part: Part) -> list[Sent]:
    return [x for x in part.sents if _ROW.match(x.text)]


def table_summary(rs: list[Sent], lang: str = "en") -> str:
    """'It covers 5 items by Risk: wrong clause explanation, mis-heard numbers, ... For each, it gives the mitigation.'"""
    cells = [[kv.split(": ", 1) for kv in r.text.rstrip(".").split("; ") if ": " in kv] for r in rs]
    cells = [c for c in cells if c]
    if not cells:
        return ""
    head = [k for k, _ in cells[0]]
    firsts = [c[0][1].strip().rstrip(".") for c in cells]
    firsts = [f if len(f) <= 60 else f[:57].rsplit(" ", 1)[0] + "..." for f in firsts]
    names = firsts[:8]
    listed = (", ".join(names) + _t("more", lang, n=len(firsts) - 8)) if len(firsts) > 8 else _join(names, lang)
    rest = [h.lower() for h in head[1:]]
    tail = _t("each", lang, cols=_join(rest, lang)) if rest else ""
    return _t("table", lang, n=len(firsts), key=head[0].lower(), list=listed) + tail


def main_point(doc: IngestedDocument, k: int = 2) -> list[Sent]:
    m = model(doc)
    for p in m.parts:
        if _SUMMARY_TITLE.search(p.head.title or "") or _SUMMARY_TITLE.search(" ".join(c.title or "" for c in p.clauses[:2])):
            got = key_sentences(p, k)
            if got:
                return got
    best = sorted(m.sents, key=lambda x: -_cos(x.vec, m.doc_vec))[:k]
    return sorted(best, key=lambda x: x.idx)


LABELS = {  # genre labels in Tamil / Hindi
    "an agreement": ("ஒரு ஒப்பந்தம்", "एक अनुबंध", "ಒಂದು ಒಪ್ಪಂದ", "ఒక ఒప్పందం", "ഒരു കരാർ"), "a report": ("ஒரு அறிக்கை", "एक रिपोर्ट", "ಒಂದು ವರದಿ", "ఒక రిపోర్ట్", "ഒരു റിപ്പോർട്ട്"),
    "a research paper": ("ஒரு ஆய்வுக் கட்டுரை", "एक शोध पत्र", "ಒಂದು ಸಂಶೋಧನಾ ಪ್ರಬಂಧ", "ఒక పరిశోధనా పత్రం", "ഒരു ഗവേഷണ പ്രബന്ധം"), "a proposal or plan": ("ஒரு திட்ட முன்மொழிவு", "एक प्रस्ताव या योजना", "ಒಂದು ಪ್ರಸ್ತಾವನೆ ಅಥವಾ ಯೋಜನೆ", "ఒక ప్రతిపాదన లేదా ప్లాన్", "ഒരു പ്രൊപ്പോസൽ അല്ലെങ്കിൽ പ്ലാൻ"),
    "a resume": ("ஒரு சுயவிவரம்", "एक बायोडाटा", "ಒಂದು ಬಯೋಡೇಟಾ", "ఒక బయోడేటా", "ഒരു ബയോഡാറ്റ"), "a letter": ("ஒரு கடிதம்", "एक पत्र", "ಒಂದು ಪತ್ರ", "ఒక ఉత్తరం", "ഒരു കത്ത്"),
    "a notice or circular": ("ஒரு அறிவிப்பு", "एक सूचना या परिपत्र", "ಒಂದು ನೋಟಿಸ್ ಅಥವಾ ಸುತ್ತೋಲೆ", "ఒక నోటీసు లేదా సర్క్యులర్", "ഒരു നോട്ടീസ് അല്ലെങ്കിൽ സർക്കുലർ"), "an invoice or bill": ("ஒரு பில்", "एक बिल", "ಒಂದು ಬಿಲ್", "ఒక బిల్లు", "ഒരു ബില്ല്"),
    "an account statement": ("ஒரு கணக்கு அறிக்கை", "एक खाता विवरण", "ಒಂದು ಖಾತೆಯ ವಿವರ", "ఒక ఖాతా వివరాలు", "ഒരു അക്കൗണ്ട് സ്റ്റേറ്റ്മെന്റ്"), "a medical document": ("ஒரு மருத்துவ ஆவணம்", "एक मेडिकल दस्तावेज़", "ಒಂದು ಮೆಡಿಕಲ್ ದಾಖಲೆ", "ఒక మెడికల్ డాక్యుమెంట్", "ഒരു മെഡിക്കൽ രേഖ"),
    "a guide or manual": ("ஒரு வழிகாட்டி", "एक गाइड", "ಒಂದು ಗೈಡ್", "ఒక గైడ్", "ഒരു ഗൈഡ്"), "meeting minutes": ("கூட்டக் குறிப்புகள்", "बैठक का विवरण", "ಮೀಟಿಂಗ್ ವಿವರಗಳು", "మీటింగ్ వివరాలు", "മീറ്റിംഗ് വിവരങ്ങൾ"),
    "a policy document": ("ஒரு கொள்கை ஆவணம்", "एक नीति दस्तावेज़", "ಒಂದು ಪಾಲಿಸಿ ದಾಖಲೆ", "ఒక పాలసీ డాక్యుమెంట్", "ഒരു പോളിസി രേഖ"), "course material": ("பாடக் குறிப்புகள்", "पाठ्य सामग्री", "ಕೋರ್ಸ್ ಮಾಹಿತಿ", "కోర్సు మెటీరియల్", "പഠന സാമഗ്രികൾ"),
    "a document": ("ஒரு ஆவணம்", "एक दस्तावेज़", "ಒಂದು ದಾಖಲೆ", "ఒక డాక్యుమెంట్", "ഒരു രേഖ"),
}
_T = {
    "looks": {"en": "This looks like {label}{title}.", "ta": "இது {label} போலத் தெரிகிறது{title}.", "hi": "यह {label} लगता है{title}।", "kn": "ಇದು {label} ಹಾಗೆ ಕಾಣುತ್ತದೆ{title}.", "te": "ఇది {label} లాగా కనిపిస్తోంది{title}.", "ml": "ഇത് {label} പോലെ തോന്നുന്നു{title}."},
    "parts": {"en": " It has {n} parts, covering {list}.", "ta": " இதில் {n} பகுதிகள் உள்ளன: {list}.", "hi": " इसमें {n} हिस्से हैं: {list}।", "kn": " ಇದರಲ್ಲಿ {n} ಭಾಗಗಳಿವೆ: {list}.", "te": " ఇందులో {n} భాగాలు ఉన్నాయి: {list}.", "ml": " ഇതിൽ {n} ഭാഗങ്ങളുണ്ട്: {list}."},
    "more": {"en": ", and {n} more", "ta": ", மேலும் {n}", "hi": ", और {n} और", "kn": ", ಮತ್ತು ಇನ್ನೂ {n}", "te": ", మరియు మరో {n}", "ml": ", കൂടാതെ {n} എണ്ണം കൂടി"},
    "and": {"en": " and ", "ta": " மற்றும் ", "hi": " और ", "kn": " ಮತ್ತು ", "te": " మరియు ", "ml": " കൂടാതെ "},
    "table": {"en": "It covers {n} items by {key}: {list}.", "ta": "இது {key} வாரியாக {n} விஷயங்களைச் சொல்கிறது: {list}.",
              "hi": "इसमें {key} के हिसाब से {n} बातें हैं: {list}।", "kn": "ಇದರಲ್ಲಿ {key} ಪ್ರಕಾರ {n} ವಿಷಯಗಳಿವೆ: {list}.", "te": "ఇందులో {key} ప్రకారం {n} విషయాలు ఉన్నాయి: {list}.", "ml": "ഇതിൽ {key} അനുസരിച്ച് {n} കാര്യങ്ങൾ ഉണ്ട്: {list}."},
    "each": {"en": " For each, it gives the {cols}.", "ta": " ஒவ்வொன்றுக்கும் {cols} தருகிறது.", "hi": " हर एक के लिए {cols} दिया है।", "kn": " ಪ್ರತಿಯೊಂದಕ್ಕೂ {cols} ನೀಡಲಾಗಿದೆ.", "te": " ప్రతిదానికీ {cols} ఇచ్చారు.", "ml": " ഓരോന്നിനും {cols} നൽകിയിട്ടുണ്ട്."},
    "rest": {"en": "There {is_are} {n} more {points} here; ask about {name} to hear them.",
             "ta": "இங்கே இன்னும் {n} விஷயங்கள் உள்ளன; கேட்க {name} பற்றிக் கேளுங்கள்.",
             "hi": "यहाँ {n} और बातें हैं; सुनने के लिए {name} के बारे में पूछिए।", "kn": "ಇಲ್ಲಿ ಇನ್ನೂ {n} ವಿಷಯಗಳಿವೆ; ಕೇಳಲು {name} ಬಗ್ಗೆ ಕೇಳಿ.", "te": "ఇక్కడ ఇంకా {n} విషయాలు ఉన్నాయి; వినడానికి {name} గురించి అడగండి.", "ml": "ഇവിടെ ഇനിയും {n} കാര്യങ്ങൾ ഉണ്ട്; കേൾക്കാൻ {name}-നെ കുറിച്ച് ചോദിക്കൂ."},
}
HEAD = {"What this is": ("இது என்ன", "यह क्या है", "ಇದು ಏನು", "ಇది ఏమిటి", "ഇത് എന്താണ്"), "The main point": ("முக்கியக் கருத்து", "मुख्य बात", "ಮುಖ್ಯ ವಿಷಯ", "ముఖ్యమైన విషయం", "പ്രധാന കാര്യം"),
        "Key numbers": ("முக்கிய எண்கள்", "मुख्य आंकड़े", "ಮುಖ್ಯ ಅಂಕಿಅಂಶಗಳು", "ముఖ్యమైన సంఖ్యలు", "പ്രധാന സംഖ്യകൾ"), "Next steps": ("அடுத்த படிகள்", "अगले कदम", "ಮುಂದಿನ ಹಂತಗಳು", "తర్వాతి దశలు", "അടുത്ത ഘട്ടങ്ങൾ"),
        "What it asks you to do": ("நீங்கள் செய்ய வேண்டியது", "आपको क्या करना है", "ನೀವು ಏನು ಮಾಡಬೇಕು", "మీరు చేయాల్సింది", "നിങ്ങൾ ചെയ്യേണ്ടത്")}


def _t(template: str, lang: str, **kw) -> str:
    return _T[template].get(lang, _T[template]["en"]).format(**kw)


def _h(name: str, lang: str) -> str:
    from app.i18n import INDEX
    return name if lang not in INDEX or name not in HEAD else HEAD[name][INDEX[lang]]


def _join(items: list[str], lang: str) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + _t("and", lang) + items[-1]


@dataclass
class Point:
    heading: str
    text: str
    clause: Optional[Clause]
    say: Optional[str] = None


def explain_points(doc: IngestedDocument, per_part: int = 1, max_parts: int = 12, lang: str = "en") -> list[Point]:
    """The spoken explanation, in order: main point, each section's key point, key numbers, next steps."""
    from app.analysis.genre import detect
    from app.qa.understand import simplify
    g = detect(doc)
    m = model(doc)
    pts: list[Point] = []
    used: set = set()
    named = [p for p in m.parts if p.title]
    from app.i18n import INDEX
    i = INDEX.get(lang)
    label = g.label if i is None else LABELS.get(g.label, (g.label,) * 5)[i]
    intro = _t("looks", lang, label=label, title=f": {g.title}" if g.title else "")
    if len(named) >= 2:
        names = [p.title for p in named[:6]]
        listed = (", ".join(names) + _t("more", lang, n=len(named) - 6)) if len(named) > 6 else _join(names, lang)
        intro += _t("parts", lang, n=len(m.parts), list=listed)
    pts.append(Point(_h("What this is", lang), intro, doc.clauses[0] if doc.clauses else None))
    for x in main_point(doc):
        used.add(x.text)
        pts.append(Point(_h("The main point", lang), simplify(x.text), x.clause))
    for p in [x for x in m.parts if x.head.clause_id != "preamble" or len(m.parts) == 1][:max_parts]:
        if _SUMMARY_TITLE.search(p.title) and all(x.text in used for x in key_sentences(p, 2)):
            continue
        if re.search(r"\b(next steps?|recommendations?|action items?|way forward|call to action|what to do)\b", p.title, re.I) \
                and len(m.parts) > 2:
            continue  # "Next steps" / "Recommendations" are said once, at the end
        head = p.title or p.head.name
        r = rows(p)
        ks = key_sentences(p, per_part + (1 if len(" ".join(x.text for x in p.sents)) > 2500 else 0), used)
        if r and len(r) >= max(2, len(ks)):
            summary = table_summary(r, lang)
            pts.append(Point(head, summary, r[0].clause, say=f"{head}. {summary}"))
            used.update(x.text for x in r)
            continue
        for j, x in enumerate(ks):
            used.add(x.text)
            text = simplify(x.text)
            pts.append(Point(head, text, x.clause, say=f"{head}. {text}" if j == 0 else text))
    nums = [x for x in m.sents if _NUMBER.search(x.text) and x.text not in used and not _ROW.match(x.text)]
    nums = sorted(nums, key=lambda x: -(x.score + len(_NUMBER.findall(x.text)) * 0.1))[:3]
    for x in sorted(nums, key=lambda x: x.idx):
        used.add(x.text)
        pts.append(Point(_h("Key numbers", lang), simplify(x.text), x.clause))
    acts = []
    for p in m.parts:
        if _ACTION_TITLE.search(p.title):
            acts += key_sentences(p, 2, used)
    if not acts:
        acts = sorted([x for x in m.sents if _ACTION.search(x.text) and x.text not in used], key=lambda x: -x.score)[:2]
    for x in sorted(acts, key=lambda x: x.idx)[:3]:
        pts.append(Point(_h("What it asks you to do" if g.kind in ("letter", "notice", "invoice", "manual", "policy")
                            else "Next steps", lang), simplify(x.text), x.clause))
    return pts


def _common_words(m: Model) -> set:
    """Words in a large share of the document's sentences (its own name, its main subject): they say
    nothing about which section a question is about."""
    n = max(1, len(m.sents))
    df: Counter = Counter()
    for x in m.sents:
        df.update(set(x.vec))
    return {w for w, k in df.items() if k / n > 0.12}


# words that carry no topic of their own in a question
FILLER = set("""main key important all list give tell show explain describe mention mentioned say says said about does do did
done make makes made take takes took build get gets got use used using need needs want wants keep kept have has had can
could would should will may might also really exactly please thing things way ways much many long often way kind type
document report paper plan proposal letter section part chapter this that these those it its""".split())


def core_words(q: str) -> set:
    from app.qa.retrieve import tokens, _stem
    return {w for w in tokens(q)} - {_stem(f) for f in FILLER} - FILLER


def _covers(text_tokens: set, words: set) -> int:
    from app.qa.retrieve import tokens
    n = 0
    for w in words:
        alts = set(tokens(w, expand=True)) | {w}
        if alts & text_tokens:
            n += 1
    return n


def relevant(q: str, doc: IngestedDocument, k: int = 3, within: Optional[Part] = None,
             need: Optional[set] = None) -> list[Sent]:
    """Sentences that answer the question best: overlap of meaningful words (with synonyms), weighted by
    how rare each word is in the document. Fragments and headings are already filtered out."""
    from app.qa.retrieve import tokens
    m = model(doc)
    q_t = set(tokens(q, expand=True))
    pool = within.sents if within is not None else m.sents
    need = core_words(q) if need is None else need
    if need:  # the question's topic words must be there ("pet", not just "keep")
        want = max(1, math.ceil(0.5 * len(need)))
        pool = [x for x in pool if _covers(set(x.vec), need) >= want]
    n = max(1, len(m.sents))
    df: Counter = Counter()
    for x in m.sents:
        df.update(set(x.vec))
    scored = []
    for x in pool:
        hit = q_t & set(x.vec)
        if not hit:
            continue
        sc = sum(math.log((n + 1) / (df[w] + 0.5)) for w in hit) / math.sqrt(max(8, len(x.text.split())) / 8)
        scored.append((sc + 0.3 * x.score, x))
    scored.sort(key=lambda t: -t[0])
    if not scored:
        return []
    top = scored[0][0]
    return sorted([x for sc, x in scored[:k] if sc >= 0.5 * top], key=lambda x: x.idx)


def extra_words(q: str, part: Part) -> set:
    """Topic words in the question that the section's title doesn't already cover
    ('risks' vs 'risks of legal liability'; 'memory section ... about privacy')."""
    from app.qa.retrieve import tokens
    title_text = " ".join((c.title or "") for c in part.clauses).lower()
    title = set(tokens(title_text))
    out = set()
    for w in core_words(q):
        alts = [a for key, al in TOPICS.items() if w.startswith(key[:5]) or key.startswith(w[:5]) for a in al]
        if w in title or any(a in title_text for a in alts):
            continue
        out.add(w)
    return out


def section_for(q: str, doc: IngestedDocument) -> Optional[Part]:
    """The section a question is about, by its title: 'what are the risks' -> 'Risks and Mitigations'."""
    from app.qa.retrieve import _stem, tokens
    low = q.lower()
    qwords = {w for w in tokens(q)} | {_stem(w) for w in re.findall(r"[a-z]+", low)}
    wanted: set = set()
    for key, alts in TOPICS.items():
        if key in low or any(w.startswith(key) for w in qwords):
            wanted.update(alts)
    m = model(doc)
    common = _common_words(m)
    qwords -= common
    best, best_score = None, 0.0
    for p in m.parts:
        for c in p.clauses:
            title = (c.title or "").lower()
            if not title:
                continue
            tw = set(tokens(title)) - common
            score = len(qwords & tw) * 1.0 + sum(1.0 for a in wanted if a in title)
            score += 0.1 if c is p.head else 0.0  # a whole section beats a sub-section on a tie
            if score > best_score:
                best, best_score = (p, c), score
    if best is None or best_score < 1.0:
        return None
    p, c = best
    title_words = set(tokens(c.title or "")) | set(tokens(p.head.title or ""))
    rest = core_words(q) - title_words - {_stem(k) for k in TOPICS} - set(TOPICS)
    rest = {w for w in rest if not any(a.startswith(w) or w.startswith(a[:5]) for a in wanted)}
    if rest:  # "how does SaySure avoid hallucination": the section must actually talk about it
        ids = {x.clause_id for x in p.clauses}
        if not any(_covers(set(x.vec), rest) for x in m.sents if x.clause.clause_id in ids):
            return None
    if c is not p.head:  # a sub-section: answer from it alone
        ss = [x for x in p.sents if x.clause.clause_id == c.clause_id or (x.clause.parent_id == c.clause_id)]
        return Part(c, [c], ss) if ss else p
    return p


def walk_points(doc: IngestedDocument, per_clause: int = 3, lang: str = "en") -> list[Point]:
    """Every section, its key sentences (and every table row), in order: nothing skipped."""
    from app.qa.understand import simplify
    m = model(doc)
    out: list[Point] = []
    for p in m.parts:
        for c in p.clauses:
            ss = [x for x in p.sents if x.clause is c]
            if not ss:
                continue
            head = f"{c.name}: {c.title}" if c.title else c.name
            r = [x for x in ss if _ROW.match(x.text)]
            others = sorted(sorted([x for x in ss if x not in r], key=lambda x: -x.score)[:per_clause], key=lambda x: x.idx)
            for j, x in enumerate(others + r[:10]):
                out.append(Point(head, simplify(x.text), c))
            extra = len([x for x in ss if x not in r]) - len(others)
            if extra > 0:
                out.append(Point(head, _t("rest", lang, is_are="is" if extra == 1 else "are", n=extra,
                                          points="point" if extra == 1 else "points", name=c.title or c.name), c))
    return out
