"""Risk reasons in the user's language, for the Risks list.

The analysis runs once, in English. Rule reasons have hand-made translations (i18n.REASONS); reasons the AI wrote
for a specific clause do not. Seen live (12 Dec 2026, Malayalam): the Risks list showed English reasons under
Malayalam stamps. So, in AI mode, the AI's reasons are translated once per language (one call, cached on the
session), keeping every number exactly; anything else falls back to the same wording the spoken briefing uses."""
from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel

from app import i18n
from app.llm.schema import strict_schema

log = logging.getLogger("saysure")
_NUM = re.compile(r"\d[\d,.]*")


class _Translated(BaseModel):
    items: list[str]


def _cache(s) -> dict:
    if getattr(s, "reason_tr", None) is None:
        s.reason_tr = {}
    return s.reason_tr


def _flags(s) -> list:
    return list(s.analysis.flags) if s.analysis else []


def shown_reasons(s) -> dict[str, str]:
    """English reason -> the text to show, for every flag (no AI call)."""
    lang = i18n.norm(s.language)
    out: dict[str, str] = {}
    if lang == "en":
        return out
    from app.qa.briefing import watch_reason
    cache = _cache(s)
    for f in _flags(s):
        t = i18n.reason(f.reason, lang)
        out[f.reason] = t if t != f.reason else cache.get((lang, f.reason)) or watch_reason(f, s.doc, lang)
    return out


def _keeps_numbers(en: str, tr: str) -> bool:
    return all(n.rstrip(".,") in tr for n in _NUM.findall(en))


def translate_reasons(s, provider) -> None:
    """Translate the AI-written reasons into the session language with one call; cached per language."""
    lang = i18n.norm(s.language)
    if lang == "en" or provider is None:
        return
    cache = _cache(s)
    todo = sorted({f.reason for f in _flags(s) if i18n.reason(f.reason, lang) == f.reason and (lang, f.reason) not in cache})
    if not todo:
        return
    script = re.compile("[" + i18n.SCRIPTS[lang] + "]")
    system = (f"Translate each sentence into simple everyday spoken {i18n.LANGUAGES[lang]} ({i18n.NATIVE[lang]}) for a "
              "person reading an agreement. Keep every number, amount (like Rs. 200), percentage and clause number "
              "exactly as written. Do not add advice or anything not in the sentence. Return the same number of items, "
              "in the same order.")
    try:
        raw = provider.complete_json(system, json.dumps(todo, ensure_ascii=False), strict_schema(_Translated),
                                     "translate_reasons")
        items = _Translated.model_validate(raw).items
    except Exception as e:   # noqa: BLE001  a missing translation must never break a language switch
        log.info("risk reasons not translated (%s): %s: %s", lang, type(e).__name__, e)
        return
    if len(items) != len(todo):
        return
    for en, tr in zip(todo, items):
        tr = (tr or "").strip()
        if tr and script.search(tr) and _keeps_numbers(en, tr):
            cache[(lang, en)] = tr
