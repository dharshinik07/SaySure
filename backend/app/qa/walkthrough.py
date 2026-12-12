"""'Every clause': a walk through the whole document so nothing is skipped.

Each clause is explained in plain words, in order, with its risk (if any) right after it. Without AI the
explanation is the clause's own sentences in plain language; with AI each clause gets a short plain summary
whose numbers are checked against the clause (a summary that changes a number falls back to plain wording).
"""
from __future__ import annotations

import re

from typing import Optional

from pydantic import BaseModel

from app.analysis.context import clauses_context
from app.llm.schema import strict_schema
from app.models.schemas import IngestedDocument
from app.privacy.speech import speakable
from app.qa.briefing import Briefing, Segment
from app.qa.noise import is_noise
from app.qa.understand import simplify, split_sentences
from app.qa.verify import numbers_in_text


class _Plain(BaseModel):
    clause: str
    plain: list[str]


class _PlainBatch(BaseModel):
    items: list[_Plain]


WALK_PROMPT = """Explain each clause below in plain, everyday words, as a patient friend would, one clause at a time.
For each clause give 1 to 3 short sentences: what it means for the person and anything they must do or could lose.
Keep every amount, date, period and percentage exactly as written. Do not add facts, advice or opinions.
Explain what it means rather than repeating it. If a part is only file properties (file type, size, software used),
cover-page details, a certificate or an acknowledgement, say in one short sentence what that part is (for example
"This is the cover page: the title, the author and the date.") and do not read it out.
Return items in the same order, one per clause, using the clause id exactly as labelled."""


def _ai_plain(doc: IngestedDocument, provider, lang: str, role: Optional[str] = None) -> dict[str, list[str]]:
    from app import i18n
    out: dict[str, list[str]] = {}
    who = ""
    if role:
        from app.analysis.personalise import role_name
        who = f"\nThe reader is {role_name(role)}: explain each clause from their side (what they must do, could lose, or gain)."
    parts = [c for c in doc.clauses if c.text and c.clause_id != "signatures"]
    for i in range(0, len(parts), 18):
        batch = parts[i:i + 18]
        raw = provider.complete_json(f"{WALK_PROMPT}{who}\n{i18n.language_line(lang)}",
                                     clauses_context(batch), strict_schema(_PlainBatch), "plain_clauses")
        for item in _PlainBatch.model_validate(raw).items:
            c = doc.clause(item.clause)
            if c is None or not item.plain:
                continue
            if all(numbers_in_text(x, f"{c.title or ''} {c.text}") for x in item.plain):
                out[c.clause_id] = [x.strip() for x in item.plain if x.strip()][:3]
    return out


_WEIGHT = re.compile(r"(?:Rs\.?|₹|INR)\s?\d|\d+\s*%|\b\d+\s*(?:days?|months?|years?|weeks?)\b|\b(must|shall|will|may not|shall not|"
                     r"forfeit|penalt|interest|refund|terminat|notice|deposit|liable|not|only|unless|except|without)\b", re.I)


def key_lines(sentences: list[str], keep: int = 2) -> list[str]:
    """The sentences that carry the clause (amounts, periods, duties, exceptions), in their order."""
    if len(sentences) <= keep:
        return sentences
    ranked = sorted(range(len(sentences)), key=lambda i: (-len(_WEIGHT.findall(sentences[i])), i))[:keep]
    return [sentences[i] for i in sorted(ranked)]


def build_document(doc: IngestedDocument, lang: str, provider=None) -> Briefing:
    """Reports, plans, letters: every section in order with its key points and every table row."""
    from app import i18n
    from app.qa.explain import walk_points
    plain: dict[str, list[str]] = {}
    if provider is not None:
        try:
            plain = _ai_plain(doc, provider, lang)
        except Exception as e:  # the plain-words pass is a bonus: fall back to the document's sentences, but say why
            import logging
            logging.getLogger("saysure").warning("walkthrough AI pass failed: %s", e)
            plain = {}
    segs: list[Segment] = []
    done: set = set()
    points = walk_points(doc, lang=lang)
    n = len({p.clause.clause_id for p in points if p.clause is not None})
    for p in points:
        c = p.clause
        if c is not None and c.clause_id in plain:
            if c.clause_id in done:
                continue
            done.add(c.clause_id)
            for k, line in enumerate(plain[c.clause_id]):
                segs.append(Segment(heading=p.heading, say=speakable(f"{p.heading}. {line}" if k == 0 else line), text=line,
                                    clause=c.clause_id, page=c.page_start, citation=c.citation))
            continue
        first = not segs or segs[-1].heading != p.heading
        segs.append(Segment(heading=p.heading, say=speakable(f"{p.heading}. {p.text}" if first else p.text), text=p.text,
                            clause=c.clause_id if c is not None else None, page=c.page_start if c is not None else None,
                            citation=c.citation if c is not None else None))
    intro = {"en": f"Here is every part of the document, {n} in all, with its key points. Say stop, or tap pause, any time.",
             "ta": f"ஆவணத்தின் ஒவ்வொரு பகுதியும், மொத்தம் {n}, அதன் முக்கியக் கருத்துகளுடன். எப்போது வேண்டுமானாலும் நிறுத்தலாம்.",
             "hi": f"दस्तावेज़ का हर हिस्सा, कुल {n}, उसकी मुख्य बातों के साथ। कभी भी रोक सकते हैं।", "kn": f"ದಾಖಲೆಯ ಪ್ರತಿಯೊಂದು ಭಾಗ, ಒಟ್ಟು {n}, ಅದರ ಮುಖ್ಯ ಅಂಶಗಳೊಂದಿಗೆ. ಯಾವಾಗ ಬೇಕಾದರೂ ನಿಲ್ಲಿಸಬಹುದು.", "te": f"డాక్యుమెంట్‌లోని ప్రతి భాగం, మొత్తం {n}, దాని ముఖ్యమైన అంశాలతో. ఎప్పుడైనా ఆపవచ్చు.", "ml": f"രേഖയുടെ ഓരോ ഭാഗവും, ആകെ {n}, അതിന്റെ പ്രധാന കാര്യങ്ങളോടെ. എപ്പോൾ വേണമെങ്കിലും നിർത്താം."}[i18n.norm(lang)]
    segs.insert(0, Segment(heading=i18n.heading("Overview", lang), say=intro, text=intro))
    end = i18n.t("closing", lang)
    segs.append(Segment(heading=i18n.heading("Your turn", lang), say=end, text=end))
    return Briefing(segments=segs, sections=[], risks_spoken="", spoken=" ".join(s.say for s in segs), display_numbers=[],
                    dropped_claims=0, verification=[])


def build(doc: IngestedDocument, analysis, lang: str = "en", role: Optional[str] = None, provider=None) -> Briefing:
    from app import i18n
    from app.analysis.genre import is_agreement
    if not is_agreement(doc):
        return build_document(doc, i18n.norm(lang), provider)
    plain: dict[str, list[str]] = {}
    if provider is not None:
        try:
            plain = _ai_plain(doc, provider, lang, role)
        except Exception as e:  # AI failed: the plain-wording version still covers everything
            import logging
            logging.getLogger("saysure").warning("walkthrough AI pass failed: %s", e)
            plain = {}
    flags = {f.clause: f for f in (analysis.flags if analysis else [])}
    segs: list[Segment] = []
    n_clauses = 0
    for c in doc.clauses:
        if c.clause_id == "signatures":
            continue
        heading = c.name if c.clause_id != "preamble" else i18n.heading("What this is", lang)
        if c.title:
            heading = f"{heading}: {c.title.title() if c.title.isupper() else c.title}"
        if not c.text:  # a heading with its parts below it
            continue
        lines = plain.get(c.clause_id) or [simplify(s, role) for s in key_lines([x for x in split_sentences(c.text) if not is_noise(x)])]
        if not lines:  # only file properties or certificate text: nothing to explain
            continue
        n_clauses += 1
        for k, line in enumerate(lines):
            say = i18n.t("according", lang, ref=c.ref if i18n.norm(lang) == "en" else i18n.ref(c, lang),
                         text=line[:1].lower() + line[1:]) if k == 0 and c.label != "At" else line
            segs.append(Segment(heading=heading, say=speakable(say), text=line, clause=c.clause_id, page=c.page_start,
                                citation=c.citation))
        f = flags.get(c.clause_id)
        if f is not None and f.severity in ("red", "amber"):
            why = i18n.reason(f.reason, lang)
            segs.append(Segment(heading=heading, say=f"{i18n.severity(f.severity, lang)}: {why}", text=why,
                                clause=c.clause_id, page=c.page_start, citation=c.citation, severity=f.severity))
    intro = {"en": f"Here is every part of the document, {n_clauses} in all, in plain words. Say stop, or tap pause, any time.",
             "ta": f"ஆவணத்தின் ஒவ்வொரு பகுதியும், மொத்தம் {n_clauses}, எளிய சொற்களில். எப்போது வேண்டுமானாலும் நிறுத்தலாம்.",
             "hi": f"दस्तावेज़ का हर हिस्सा, कुल {n_clauses}, आसान शब्दों में। कभी भी रोक सकते हैं।", "kn": f"ದಾಖಲೆಯ ಪ್ರತಿಯೊಂದು ಭಾಗ, ಒಟ್ಟು {n_clauses}, ಸರಳ ಮಾತುಗಳಲ್ಲಿ. ಯಾವಾಗ ಬೇಕಾದರೂ ನಿಲ್ಲಿಸಬಹುದು.", "te": f"డాక్యుమెంట్‌లోని ప్రతి భాగం, మొత్తం {n_clauses}, సులభమైన మాటల్లో. ఎప్పుడైనా ఆపవచ్చు.", "ml": f"രേഖയുടെ ഓരോ ഭാഗവും, ആകെ {n_clauses}, ലളിതമായ വാക്കുകളിൽ. എപ്പോൾ വേണമെങ്കിലും നിർത്താം."}[i18n.norm(lang)]
    segs.insert(0, Segment(heading=i18n.heading("Overview", lang), say=intro, text=intro))
    end = i18n.t("closing", lang)
    segs.append(Segment(heading=i18n.heading("Your turn", lang), say=end, text=end))
    return Briefing(segments=segs, sections=[], risks_spoken="", spoken=" ".join(s.say for s in segs), display_numbers=[],
                    dropped_claims=0, verification=[])
