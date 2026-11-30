"""Routes for features beyond the core flow: comprehension quiz (G11),
calendar export (G5), help contacts (G12), version comparison, saving (memory),
verbal agreements (G13). Kept apart from main.py so each stays small."""
from __future__ import annotations

import json

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.llm import ProviderError, get_provider
from app.qa.quiz import LETTERS, ai_quiz, basic_quiz, match_choice
from app.sessions import store


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _session(request: Request):
    return store.get(request.path_params["sid"])


# ---------------------------------------------------------------- G11 quiz

async def quiz_start(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    provider = get_provider()
    qs = []
    from app.main import ai_ready, mark_ai_down
    if ai_ready(s, provider) and s.mode == "ai":
        try:
            from app.i18n import language_line
            qs = await run_in_threadpool(ai_quiz, s.doc, provider, language_line(s.language))
        except ProviderError as e:
            mark_ai_down(s, e, "quiz")
            qs = []
    if len(qs) < 2:
        qs = await run_in_threadpool(basic_quiz, s.doc, s.analysis, 3, s.language)
    if not qs:
        return error(422, "There isn't enough in this document for a quiz.")
    s.quiz = qs
    s.quiz_results = []
    public = [{k: v for k, v in q.model_dump().items() if k not in ("answer", "explain")} for q in qs]
    from app import i18n
    return JSONResponse({"questions": public, "intro": i18n.t("quiz_intro", s.language, n=len(qs))})


async def quiz_answer(request: Request):
    s = _session(request)
    if s is None or not s.quiz:
        return error(404, "Start the quiz first.")
    body = await request.json()
    try:
        q = s.quiz[int(body.get("qid", -1))]
    except (ValueError, IndexError):
        return error(400, "Unknown question.")
    choice = body.get("choice")
    if choice is None and body.get("text"):
        choice = match_choice(str(body["text"]), q.options)
        if choice is None:
            from app import i18n
            return JSONResponse({"understood": False, "say": i18n.t("quiz_unclear", s.language)})
    choice = int(choice)
    correct = choice == q.answer
    s.quiz_results = [r for r in s.quiz_results if r["qid"] != q.id] + [{"qid": q.id, "correct": correct}]
    from app import i18n
    lang = s.language
    say = i18n.t("quiz_right", lang) if correct else i18n.t(
        "quiz_wrong", lang, letter=LETTERS[q.answer], option=q.options[q.answer], explain=q.explain)
    done = len(s.quiz_results) == len(s.quiz)
    score = sum(r["correct"] for r in s.quiz_results)
    if done:
        say += " " + i18n.t("quiz_score", lang, score=score, total=len(s.quiz)) + " " + (
            i18n.t("quiz_well", lang) if score == len(s.quiz) else i18n.t("quiz_more", lang))
    return JSONResponse({"understood": True, "choice": choice, "correct": correct, "answer": q.answer,
                         "explain": q.explain, "say": say, "done": done, "score": score, "total": len(s.quiz)})


# ---------------------------------------------------------------- G5 calendar export

import re as _re
from datetime import date as _date, datetime as _dt, timedelta as _td, timezone as _tz

from starlette.responses import Response


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, b = [], line.encode()
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80:  # don't split a UTF-8 character
            cut -= 1
        out.append(b[:cut].decode())
        b = b" " + b[cut:]
    out.append(b.decode())
    return "\r\n".join(out)


def _next_month_day(day: int, today: _date) -> _date:
    y, m = today.year, today.month
    for _ in range(2):
        try:
            d = _date(y, m, day)
        except ValueError:
            d = None
        if d and d >= today:
            return d
        m, y = (1, y + 1) if m == 12 else (m + 1, y)
    return today


def build_ics(items_recurring, items_dated, doc_name: str, today: _date | None = None) -> tuple[str, int, int]:
    today = today or _date.today()
    stamp = _dt.now(_tz.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SaySure//Obligations//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    added = skipped = 0

    def event(uid, start: _date, summary, desc, rrule=None, alarms=("-P1D",)):
        ev = ["BEGIN:VEVENT", f"UID:{uid}@saysure", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
              f"DTEND;VALUE=DATE:{start + _td(days=1):%Y%m%d}", f"SUMMARY:{_ics_escape(summary)}",
              f"DESCRIPTION:{_ics_escape(desc)}"]
        if rrule:
            ev.append(f"RRULE:{rrule}")
        for a in alarms:
            ev += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(summary)}", f"TRIGGER:{a}", "END:VALARM"]
        ev.append("END:VEVENT")
        return ev

    for i, it in enumerate(items_recurring):
        when = f"{it.when or ''} {it.what}"
        # only real due dates ("on or before the 5th", "due on the 10th"), not penalties ("per day after the 5th")
        if not _re.search(r"on or before|by the \d|due on|on the \d|last (working )?day|monthly instal", when, _re.I):
            skipped += 1
            continue
        m = _re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", when)
        last_day = _re.search(r"last (working )?day", when, _re.I)
        if not (m or last_day):
            skipped += 1
            continue
        n = _re.search(r"\b(\d+)\s+monthly instal", when, _re.I)
        count = int(n.group(1)) if n else 12
        if last_day:
            start, rule = _next_month_day(28, today), f"FREQ=MONTHLY;BYMONTHDAY=-1;COUNT={count}"
        else:
            day = int(m.group(1))
            start, rule = _next_month_day(day, today), f"FREQ=MONTHLY;BYMONTHDAY={day};COUNT={count}"
        title = (it.what if len(it.what) <= 60 else it.what[:57] + "…") + (f" ({it.amount})" if it.amount else "")
        desc = f"{it.when or ''}. Source: Clause {it.clause}, page {it.page} of {doc_name}. From SaySure: check the document for exact terms."
        lines += event(f"r{i}-{it.clause}", start, title, desc, rule)
        added += 1
    for i, it in enumerate(items_dated):
        if not it.sort_date:
            skipped += 1
            continue
        d = _date.fromisoformat(it.sort_date)
        title = (it.what if len(it.what) <= 60 else it.what[:57] + "…")
        desc = f"Source: Clause {it.clause}, page {it.page} of {doc_name}. From SaySure."
        lines += event(f"d{i}-{it.clause}", d, title, desc, alarms=("-P7D", "-P1D"))
        added += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n", added, skipped


async def calendar(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    from app.analysis.timeline import build_basic_timeline, build_timeline
    tl = build_timeline(s.analysis.extraction, s.doc) if (s.mode == "ai" and s.analysis.extraction) else build_basic_timeline(s.doc)
    ics, added, skipped = build_ics(tl.recurring, tl.dated, s.doc.filename)
    if not added:
        return error(422, "No dated or monthly items were found to add to a calendar.")
    return Response(ics, media_type="text/calendar", headers={
        "Content-Disposition": 'attachment; filename="saysure-reminders.ics"',
        "X-SaySure-Added": str(added), "X-SaySure-Skipped": str(skipped)})


# ---------------------------------------------------------------- V2: compare two versions

async def compare_versions(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    from app.analysis.compare import compare
    from app.ingest.pipeline import ingest
    form = await request.form()
    f = form.get("file")
    if f is None or not hasattr(f, "read"):
        return error(400, "Choose the other version (PDF or photo).")
    data = await f.read()
    try:
        other = await run_in_threadpool(ingest, f.filename or "other.pdf", data)
    except ValueError as e:
        return error(400, str(e))
    result = await run_in_threadpool(compare, s.doc, other)
    return JSONResponse(json.loads(result.model_dump_json()))


# ---------------------------------------------------------------- Memory: encrypted save

async def save_session(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    from app import storage
    payload = {
        "doc": json.loads(s.doc.model_dump_json()),
        "base_analysis": json.loads((s.base_analysis or s.analysis).model_dump_json()),
        "briefing": json.loads(s.briefing.model_dump_json()) if s.briefing else None,
        "mode": s.mode, "role": s.role, "language": s.language, "verbal": s.verbal, "saved_at": __import__("time").time(),
    }
    doc_id, key, expires = await run_in_threadpool(storage.save, payload)
    return JSONResponse({"saved_id": doc_id, "key": key, "expires": expires, "name": s.doc.filename,
                         "document_type": s.analysis.document_type.value, "days": storage.SAVE_DAYS})


async def open_saved(request: Request):
    from app import storage
    from app.analysis.assess import Analysis
    from app.models.schemas import IngestedDocument
    from app.qa.briefing import Briefing
    body = await request.json()
    try:
        data = await run_in_threadpool(storage.load, request.path_params["doc_id"], str(body.get("key", "")))
    except storage.StorageError as e:
        return error(404, str(e))
    doc = IngestedDocument.model_validate(data["doc"])
    base = Analysis.model_validate(data["base_analysis"])
    s = store.create(doc, base)
    s.base_analysis, s.mode, s.language = base, data.get("mode", "basic"), data.get("language", "en")
    s.verbal = bool(data.get("verbal"))
    s.briefing = Briefing.model_validate(data["briefing"]) if data.get("briefing") else None
    from app.main import _doc_payload, analysis_payload, apply_role
    apply_role(s, data.get("role"))
    return JSONResponse({"document": _doc_payload(s), "analysis": analysis_payload(s, None)})


async def delete_saved(request: Request):
    from app import storage
    body = await request.json()
    try:
        await run_in_threadpool(storage.delete, request.path_params["doc_id"], str(body.get("key", "")))
    except storage.StorageError as e:
        return error(404, str(e))
    return JSONResponse({"deleted": True})
