"""Basic mode: works with NO API key.

Questions are first understood (app/qa/understand.py): what kind of question it is, which facts in the
document answer it, and what they mean for the person (with any arithmetic shown). Anything else falls
back to finding the most relevant sentences. Everything is built from the document's own words, put
into plain language, and cited; nothing is invented. An AI key adds free-form reasoning on top.
"""
from __future__ import annotations

import re
from typing import Optional

from app.analysis.assess import Analysis
from app.analysis.classify import CHECKLISTS  # noqa: F401  (kept for parity with AI mode)
from app.models.schemas import Clause, DocumentType, IngestedDocument
from app.qa.answer import (not_found_text, OCR_NOTE, AnswerResult, CitedSentence, display_numbers,
                           needs_escalation, ESCALATE)
from app.qa.briefing import CLOSING, Briefing, BriefingSection, build_segments, risks_sentence
from app.qa.retrieve import ClauseIndex, tokens

BASIC_NOTE = ("Basic mode: answers are worked out from the document's own words, without AI. Tap a source to see "
              "the exact text. Connect a free Gemini or Groq key for fuller explanations.")

TYPE_NAMES = {
    DocumentType.rental: "a rental agreement", DocumentType.employment: "an employment or internship offer",
    DocumentType.loan: "a loan agreement", DocumentType.insurance: "an insurance policy",
    DocumentType.terms_of_service: "terms of service", DocumentType.other: "an agreement",
}

_NUMBER_WORDS = {"one", "two", "thre", "four", "fiv", "six", "seven", "eight", "nin", "ten", "twelv",
                 "first", "second", "third", "month", "year", "day", "week"}
# Everyday question words that say nothing about the topic
_GENERIC = {"get", "got", "much", "many", "happen", "happens", "mean", "need", "want", "tell", "know", "say",
            "give", "tak", "mak", "go", "com", "can", "will", "would", "should", "could", "lik", "also",
            "off", "keep", "back", "explain", "pleas", "help", "allow", "allowed", "ok", "okay", "sir", "madam"}
_ABBREV = {"rs", "mr", "ms", "mrs", "no", "dr", "ltd", "pvt", "st", "co", "inc", "vs", "e.g", "i.e", "sr", "jr"}
_MONEY = re.compile(r"(?:rs\.?|inr|₹)\s*\d[\d,]*", re.I)
_PAY = re.compile(r"\b(pay|paid|rent|stipend|salary|instalment|installment|premium|fee|charge|deposit|lend|repay|interest)\w*", re.I)
_DUTY = re.compile(r"\b(shall|must|agrees? to|is required to|will not|shall not)\b", re.I)
_ENDS_FIRST = re.compile(r"\b(terminat\w*|notice|lock[- ]?in|vacate|recall)\b", re.I)
_ENDS = re.compile(r"\b(terminat\w*|notice|lock[- ]?in|expir\w*|renew\w*|recall|leaves?|vacate|end this)\b", re.I)


_MAX_SENT = 220


def _split_periods(text: str) -> list[str]:
    out, start = [], 0
    for m in re.finditer(r"[.?!](?=\s+[A-Z0-9(\"“])", text):
        prev = re.findall(r"([A-Za-z.]+)$", text[start:m.start()])
        if m.group(0) == "." and prev and (prev[0].lower().rstrip(".") in _ABBREV or len(prev[0].rstrip(".")) == 1):
            continue  # "Rs.", "Mr.", initials like "R."
        out.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def _field_split(sent: str) -> list[str]:
    """"... 412 KB Software used to create the file: Word Submission Date: Nov 28, 2026" -> one piece per
    "Label: value". Walk back from each colon over the label's words (stopping at a value such as a number
    or an all-caps unit) and cut where the label starts."""
    cuts = []
    for m in re.finditer(r":\s", sent):
        words = list(re.finditer(r"\S+", sent[:m.start()]))
        label = []
        for w in reversed(words[-6:]):
            t = w.group(0)
            if re.fullmatch(r"[\d,./-]+|[A-Z]{2,}[\d/]*|.*[.;,:]", t) and label:
                break
            label.append(w)
        caps = [w for w in reversed(label) if w.group(0)[:1].isupper()]
        if caps and caps[0].start() > 0:
            cuts.append(caps[0].start())
    out, last = [], 0
    for c in sorted(set(cuts)):
        if sent[last:c].strip():
            out.append(sent[last:c].strip())
        last = c
    out.append(sent[last:].strip())
    return [x for x in out if x]


# a run of ALL-CAPS words (a title) glued to ordinary words
_CAPS_EDGE = re.compile(r"(?<=[A-Z][A-Z])\s+(?=[A-Z](?:[a-z]|\s+[A-Z][a-z]))|(?<=[a-z0-9])\s+(?=(?:[A-Z]{2,}\s+){2,}[A-Z]{2,}\b)")


def _split_long(s: str) -> list[str]:
    """Pieces of at most ~_MAX_SENT characters, cut at ; , or a space."""
    out = []
    while len(s) > _MAX_SENT:
        cut = max(s.rfind("; ", 0, _MAX_SENT), s.rfind(", ", 0, _MAX_SENT))
        if cut < _MAX_SENT // 2:
            cut = s.rfind(" ", 0, _MAX_SENT)
        if cut <= 0:
            break
        out.append(s[:cut + 1].strip().rstrip(",;"))
        s = s[cut + 1:].strip()
    if s:
        out.append(s)
    return out


def split_sentences(text: str) -> list[str]:
    """Sentences, and for text without full stops (title pages, PDF properties, forms) its lines and
    "Label: value" fields, so one fact can be quoted on its own instead of a whole page."""
    out: list[str] = []
    for block in re.split(r"\n+", text or ""):
        block = block.strip()
        if not block:
            continue
        for sent in _split_periods(block):
            pieces = [sent]
            if sent.count(":") >= 2 or (len(sent) > 120 and ":" in sent and not re.search(r"[.?!]\s", sent)):
                pieces = _field_split(sent)
            if len(sent) > 120 and not re.search(r"[.?!]\s", sent):
                pieces = [y for x in pieces for y in _CAPS_EDGE.split(x) if y.strip()]
            for piece in pieces:
                out += _split_long(piece.strip())
    return [s for s in out if len(s) > 3]


def _sent(c: Clause, text: str) -> CitedSentence:
    return CitedSentence(text=text, clause=c.clause_id, page=c.page_start, citation=c.citation,
                         clause_title=c.title, label=c.label)


def _ref(s: CitedSentence, lang: str = "en") -> str:
    from app import i18n
    return i18n.ref_id(s.clause, s.label, lang)


def quote_parts(sentences: list[CitedSentence], lang: str = "en") -> list[str]:
    from app import i18n
    from app.privacy.speech import speakable
    parts, last = [], None
    for s in sentences:
        text = speakable(re.sub(r"\s*[•▪●]\s*", " ", s.text).strip())  # bullets shown, not spoken; IDs never read aloud
        lead = (i18n.t("said_at", lang, id=s.clause) if getattr(s, "label", None) == "At"
                else i18n.t("says", lang, ref=_ref(s, lang)))
        parts.append(text if s.clause == last else f"{lead} {text}")
        last = s.clause
    return parts


def speak_quotes(sentences: list[CitedSentence], lang: str = "en") -> str:
    return " ".join(quote_parts(sentences, lang))


# ---------------------------------------------------------------- answers

def _lower_first(text: str) -> str:
    """"According to clause 3, the rent..." but not "...clause 3, submission Date: ..." or "...naveen N"."""
    first = text.split(" ", 1)[0]
    return text[:1].lower() + text[1:] if first.lower() in _LOWER_FIRST else text


_LOWER_FIRST = {"the", "you", "your", "if", "there", "it", "this", "either", "a", "an", "any", "both", "each", "all",
                "no", "only", "they", "he", "she", "we", "in", "on", "after", "before", "when", "for", "to", "as",
                "rent", "interest", "prepayment", "money", "work", "payment", "during", "within", "unless", "until",
                "money", "these", "those", "its", "their", "his", "her", "our", "one", "every", "where", "while"}


MAX_LINES = {"risks": 5, "obligations": 4, "dates": 4, "explain": 4, "overview": 7, "money": 6, "period": 4, "section": 3}


def understood_answer(question: str, doc: IngestedDocument, analysis: Optional[Analysis], lang: str = "en",
                      role: Optional[str] = None) -> Optional[AnswerResult]:
    """An answer that understands the question type (see understand.py), or None."""
    from app import i18n
    from app.qa import understand
    u = understand.answer(question, doc, analysis, role)
    if u is None or not u.lines:
        return None
    notices = [BASIC_NOTE] + ([OCR_NOTE] if doc.used_ocr else [])
    general = [understand.tr(l.text, lang) for l in u.lines if l.clause is None]   # e.g. what a legal word means
    cited = [l for l in u.lines if l.clause is not None]
    sentences = [CitedSentence(text=understand.tr(l.text, lang), clause=l.clause.clause_id, page=l.clause.page_start,
                               citation=l.clause.citation, clause_title=l.clause.title, label=l.clause.label,
                               calculation=l.calculation) for l in cited]
    # Answer the question, not the document: a few focused lines (the screen keeps every source a tap away)
    cap = MAX_LINES.get(u.intent, 3)
    sentences = sentences[:cap]
    lead = understand.tr(u.lead, lang)
    if u.brief:  # "only the date", "in one sentence": say just that; the cited line is on screen
        sentences = sentences[:1]
        say = [lead] if lead else [sentences[0].text] if sentences else []
        return AnswerResult(question=question, sentences=sentences, spoken=" ".join(say), say=say, notices=notices,
                            display_numbers=[], retrieved=[x.clause for x in sentences], intent=u.intent, lead=lead)
    say = [x for x in [lead] + general if x]
    last = None
    for sent in sentences:
        ref = _ref(sent, lang)
        ref = ref[:1].lower() + ref[1:] if ref.startswith("The ") else ref
        if sent.clause == last:
            say.append(sent.text)
        else:
            say.append(i18n.t("according", lang, ref=ref, text=_lower_first(sent.text))
                       if sent.label != "At" else f"{i18n.t('said_at', lang, id=sent.clause)} {sent.text}")
        last = sent.clause
    escalate = u.intent in ("leave", "risks", "consequence") and needs_escalation([x.clause for x in sentences], analysis)
    if escalate:
        say.append(i18n.t("escalate", lang))
    return AnswerResult(question=question, sentences=sentences, spoken=" ".join(say), say=say, notices=notices,
                        display_numbers=display_numbers([x.text for x in sentences] + [lead or ""]),
                        escalate=escalate, retrieved=[x.clause for x in sentences], intent=u.intent, lead=lead,
                        general=general)


def basic_answer(question: str, doc: IngestedDocument, index: ClauseIndex, analysis: Optional[Analysis],
                 lang: str = "en", role: Optional[str] = None) -> AnswerResult:
    from app import i18n
    smart = understood_answer(question, doc, analysis, lang, role)
    if smart is not None:
        return smart
    own = set(tokens(question))                 # the user's own words
    q = set(tokens(question, expand=True))      # plus everyday-word synonyms
    scored = [(s, c) for s, c in index.score(question) if s > 0 and c.text]
    notices = [BASIC_NOTE] + ([OCR_NOTE] if doc.used_ocr else [])
    base = dict(question=question, notices=notices, retrieved=[c.clause_id for _, c in scored[:5]])
    if not scored:
        return AnswerResult(**base, not_found=True, spoken=not_found_text(doc, lang))

    top = scored[0][0]
    idf = index.idf
    # The question's important words must be in the document: "Can I keep a pet?" should not
    # be answered from "record keeping". Words the document never uses count as most important.
    max_idf = max(idf.values()) if idf else 1.0
    content = [t for t in own if t not in _NUMBER_WORDS and t not in _GENERIC and not t.isdigit()]
    m = re.search(r"\b(?:clause|section)\s+(\d{1,2}(?:\.\d{1,2})*)\b", question, re.I)
    if m and doc.clause(m.group(1)) is not None and doc.clause(m.group(1)).text:
        c = doc.clause(m.group(1))  # "What does section 2 say?" names the place directly
        picked = [_sent(c, x) for x in split_sentences(c.text)[:2]]
        return AnswerResult(**base, sentences=picked, spoken=speak_quotes(picked, lang), say=quote_parts(picked, lang),
                            display_numbers=display_numbers([x.text for x in picked]),
                            escalate=needs_escalation([c.clause_id], analysis))
    if content:
        def covered(t: str) -> bool:  # the word, or an everyday synonym of it, is in the document
            return t in idf or any(x in idf for x in tokens(t, expand=True))
        weight = {t: idf.get(t, max_idf) for t in content}
        if sum(w for t, w in weight.items() if covered(t)) < 0.5 * sum(weight.values()):
            return AnswerResult(**base, not_found=True, spoken=not_found_text(doc, lang))
    # Ambiguity needs no extra step here: when two sections match, both cited sentences are shown.
    wants_amount = bool(re.search(r"\b(how much|amount|cost|price|fee|charges?)\b", question, re.I))
    from app.qa.noise import asks_about_file, is_metadata
    about_file = asks_about_file(question)
    candidates: list[tuple[float, CitedSentence]] = []
    for score, c in scored[:4]:
        if score < 0.4 * top:
            break
        title_hit = bool(q & set(tokens(c.title or "")))  # a clause titled "Prepayment" answers "pay off early"
        best, best_score = None, 0.0
        for s in split_sentences(c.text):
            if not about_file and is_metadata(s):
                continue  # PDF properties pasted on the first page are not what the document says
            st = set(tokens(s))
            if not (own & st) and not title_hit:
                continue  # a synonym alone is not enough evidence
            # rarer words count more ("leave" outweighs "pay"); the user's own words count double
            score_s = sum(2 * idf.get(t, 0) for t in own & st) + sum(idf.get(t, 0) for t in (q - own) & st)
            if wants_amount and _MONEY.search(s):
                score_s += 2  # "how much is rent?" -> the sentence with the amount
            if c.label == "At" and s.rstrip().endswith("?"):
                score_s *= 0.3  # in a recorded call, the reply answers; the question that prompted it doesn't
            if score_s > best_score:
                best, best_score = s, score_s
        if best is None and title_hit:
            best, best_score = split_sentences(c.text)[0], 0.1
        if best and c.label == "At" and len(c.text) <= 400:
            best = c.text  # a line said in a call is short: quote all of it, the promise is often in the second half
        if best:
            candidates.append((best_score + score * 0.1, _sent(c, best)))
    candidates.sort(key=lambda x: -x[0])
    picked = [s for _, s in candidates[:2]]
    if len(picked) > 1 and picked[0].label == "At":  # a recording: quote replies, not the question that prompted them
        picked = [x for x in picked if not x.text.rstrip().endswith("?")] or picked[:1]
    if not picked:
        return AnswerResult(**base, not_found=True, spoken=not_found_text(doc, lang))

    escalate = needs_escalation([s.clause for s in picked], analysis)
    say = quote_parts(picked, lang) + ([i18n.t("escalate", lang)] if escalate else [])
    return AnswerResult(**base, sentences=picked, spoken=" ".join(say), say=say,
                        display_numbers=display_numbers([s.text for s in picked]), escalate=escalate)


# ---------------------------------------------------------------- briefing

def _pick(doc: IngestedDocument, test, limit: int, used: set) -> list[CitedSentence]:
    from app.qa.noise import is_noise
    out = []
    for c in doc.clauses:
        if c.clause_id == "preamble" or not c.text:
            continue
        for s in split_sentences(c.text):
            if s in used or is_noise(s) or not test(s):
                continue
            out.append(_sent(c, s))
            used.add(s)
            if len(out) >= limit:
                return out
    return out


def basic_document_overview(doc: IngestedDocument, lang: str = "en") -> Briefing:
    """Reports, plans, letters, notices...: explained, not read out (see explain.py): what it is, its main
    point, the key point of each section (tables summarised), key numbers and next steps."""
    from app import i18n
    from app.privacy.speech import speakable
    from app.qa.briefing import Segment
    from app.qa.explain import explain_points
    lang = i18n.norm(lang)
    segs = []
    for p in explain_points(doc, lang=lang):
        c = p.clause
        segs.append(Segment(heading=p.heading, say=speakable(p.say or p.text), text=p.text,
                            clause=c.clause_id if c is not None and p.heading != explain_head(lang) else None,
                            page=c.page_start if c is not None else None,
                            citation=c.citation if c is not None and p.heading != explain_head(lang) else None))
    close = i18n.t("closing", lang)
    segs.append(Segment(heading=i18n.heading("Your turn", lang), say=close, text=close))
    return Briefing(segments=segs, sections=[], risks_spoken="", spoken=" ".join(s.say for s in segs),
                    display_numbers=display_numbers([s.text for s in segs]), dropped_claims=0, verification=[])


def explain_head(lang: str) -> str:
    from app.qa.explain import _h
    return _h("What this is", lang)


def plain_parts(sentences: list[CitedSentence], lang: str = "en") -> list[str]:
    """'According to clause 3.1, you must pay ...' (plain words; the exact text is one tap away)."""
    from app import i18n
    out, last = [], None
    for s in sentences:
        text = s.text[:1].lower() + s.text[1:]
        out.append(s.text if s.clause == last else i18n.t("according", lang, ref=_ref(s, lang), text=text))
        last = s.clause
    return out


def basic_briefing(doc: IngestedDocument, analysis: Analysis, lang: str = "en", role: Optional[str] = None) -> Briefing:
    from app import i18n
    from app.analysis.classify import looks_like_agreement
    from app.qa.understand import glance, simplify
    if not looks_like_agreement(doc):
        return basic_document_overview(doc, lang)
    used: set = set()
    pre = doc.clause("preamble")
    what = []
    if pre and pre.text:
        from app.qa.noise import is_noise
        sents = [re.sub(r"^(?:[A-Z]{2,}\s+)+(?=[A-Z][a-z])", "", x) for x in split_sentences(pre.text) if not is_noise(x)]
        intro = next((x for x in sents if re.search(r"\b(between|offer|agreement is|policy)\b", x, re.I)), None) \
            or next((x for x in sents if len(x.split()) >= 6), None)
        if intro:
            what = [_sent(pre, intro)]
    pay = _pick(doc, lambda s: bool(_MONEY.search(s) and _PAY.search(s)), 3, used)
    ends = _pick(doc, lambda s: bool(_ENDS_FIRST.search(s)), 2, used)       # notice, termination, lock-in first
    ends += _pick(doc, lambda s: bool(_ENDS.search(s)), 2 - len(ends), used) if len(ends) < 2 else []
    must = _pick(doc, lambda s: bool(_DUTY.search(s)) and not _MONEY.search(s), 2, used)

    sections = [
        BriefingSection(key="what_it_is", heading="What this is", sentences=what),
        BriefingSection(key="pay", heading="What you pay", sentences=pay),
        BriefingSection(key="must_do", heading="What you must do", sentences=must),
        BriefingSection(key="how_it_ends", heading="How it ends", sentences=ends),
    ]
    for sec in sections[1:]:  # plain words; the preamble stays as written (names, place, date)
        for x in sec.sentences:
            x.text = simplify(x.text, role)
    intro = [i18n.t("overview", lang, type=i18n.TYPES[analysis.document_type.value][i18n.norm(lang)])
             if analysis.document_type != DocumentType.other else i18n.t("overview_generic", lang)]
    short = glance(doc, i18n.norm(lang))
    if short:
        intro.append(short)
    segments = build_segments(doc, sections, intro, analysis, lambda ss: quote_parts(ss[:1], lang) + plain_parts(ss[1:], lang)
                              if ss and ss[0].clause == "preamble" else plain_parts(ss, lang), lang, role)
    risks = risks_sentence(analysis, doc=doc, lang=lang)
    texts = [s.text for sec in sections for s in sec.sentences]
    return Briefing(segments=segments, sections=sections, risks_spoken=risks, spoken=" ".join(s.say for s in segments),
                    display_numbers=display_numbers(texts), dropped_claims=0, verification=[])
