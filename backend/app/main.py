"""SaySure API + web app (Starlette ASGI).

Run (from backend/):  uvicorn app.main:app --port 8000
Then open http://localhost:8000
"""
from __future__ import annotations

import json
import logging
import os
from collections import OrderedDict
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from app.analysis.assess import Analysis, assess
from app.analysis.classify import looks_like_agreement
from app.analysis.personalise import ROLE_NAMES, personalise, roles_for
from app.analysis.timeline import build_basic_timeline, build_timeline
from app.config import settings
from app.ingest.pipeline import ingest
from app.llm import ProviderError, get_provider
from app.qa.answer import answer_question
from app.qa.basic import BASIC_NOTE, basic_answer, basic_briefing
from app.qa.answer import say_parts
from app.qa.briefing import build_segments, make_briefing
from app import features
from app.sessions import store
from app.voice.commands import parse_command
from app.voice.normalize import normalize_transcript
from app.ingest.ocr import status as ocr_status
from app.security import ProductionMiddleware
from app.verbal import Utterance, build_document, promises, verbal_briefing
from app.voice.numbers import readback
from app import i18n
from app.qa.reasons import shown_reasons, translate_reasons

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
log = logging.getLogger("saysure")

# After an AI failure, a session tries AI again once a working service is free (Failover tells us),
# or, with a single service, after this many seconds. One hiccup never locks a session in basic mode.
AI_RETRY_S = 45


def ai_ready(s, provider) -> bool:
    if provider is None:
        return False
    if not s.ai_down:
        return True
    if hasattr(provider, "available"):
        return provider.available(None)
    return time.time() - s.ai_down_at >= AI_RETRY_S


def mark_ai_down(s, e: Exception, where: str) -> None:
    if getattr(e, "kind", "") == "rate":
        # A per-minute limit clears in seconds: this answer falls back, the next question tries AI again.
        log.info("AI rate-limited during %s (session %s): %s", where, s.id[:6], e)
        return
    s.ai_down, s.ai_down_at = str(e), time.time()
    log.warning("AI unavailable during %s (session %s, %s): %s", where, s.id[:6], getattr(e, "kind", "error"), e)


# A per-minute rate limit (Gemini's free tier allows ~10 requests a minute) usually clears in seconds:
# wait and try again before giving up on AI for this request.
RATE_RETRY_DELAYS = (2.0, 4.0)
RATE_MAX_WAIT_S = 6.0


def _llm_sleep(seconds: float) -> None:
    import app.llm as llm
    llm._sleep(seconds)


def with_rate_retry(fn, *args):
    """Call fn; on a rate limit, wait briefly (backoff, or the service's own Retry-After if short) and retry."""
    waited = 0.0
    for attempt in range(len(RATE_RETRY_DELAYS) + 1):
        try:
            return fn(*args)
        except ProviderError as e:
            if getattr(e, "kind", "") != "rate" or attempt == len(RATE_RETRY_DELAYS) or getattr(e, "retried", False):
                raise  # not a rate limit, out of retries, or Failover already waited and retried
            delay = RATE_RETRY_DELAYS[attempt]
            hint = getattr(e, "retry_after", None)
            if hint is not None:
                delay = max(delay, float(hint))
            if waited + delay > RATE_MAX_WAIT_S:
                raise
            log.info("rate-limited (%s); retrying in %.1f s", e, delay)
            _llm_sleep(delay)
            waited += delay


def _busy_notice() -> str:
    return ("The AI service is busy for a moment (too many requests), so this answer uses the document's own words. "
            "Ask again in a few seconds for a fuller explanation.")


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _genre(doc) -> dict:
    from app.analysis.genre import detect
    g = detect(doc)
    return {"agreement": g.is_agreement, "kind": g.kind, "label": g.label, "title": g.title}


def _roles(s) -> list[dict]:
    """Sides of this agreement the user can choose (G6); none for a report, letter or recording."""
    return [] if s.verbal else roles_for(s.analysis.document_type, looks_like_agreement(s.doc))


def _doc_payload(s) -> dict:
    d = s.doc
    return {
        "session_id": s.id,
        "filename": d.filename,
        "page_count": d.page_count,
        "used_ocr": d.used_ocr,
        "warnings": d.warnings,
        "document_type": s.analysis.document_type.value,
        "genre": _genre(s.doc),
        "clauses": [
            {"clause_id": c.clause_id, "title": c.title, "text": c.text, "page_start": c.page_start,
             "page_end": c.page_end, "parent_id": c.parent_id, "references": c.references, "label": c.label,
             "citation": c.citation}
            for c in d.clauses
        ],
        "analysis": json.loads(s.analysis.model_dump_json()),
        "roles": _roles(s),
        "ai_configured": get_provider() is not None,
        "capabilities": capabilities(),
    }


def capabilities() -> dict:
    """What the AI services can do right now (a resting service doesn't count), so the app uses the
    browser for the rest instead of calling a server route that is bound to fail."""
    p = get_provider()
    if p is None:
        return {"asr": False, "tts": False, "vision": False, "chat": False, "chat_engine": None, "chat_retry_s": 0,
                "asr_engine": None, "asr_retry_s": 0}
    if hasattr(p, "available"):
        return {"asr": p.available("asr"), "tts": p.available("tts"), "vision": p.has("vision"),
                "chat": p.available(None), "chat_engine": p.chat_engine(), "chat_retry_s": p.retry_in(None),
                "asr_engine": p.asr_engine(), "asr_retry_s": p.retry_in("asr")}
    # a single full provider (tests)
    return {"asr": True, "tts": True, "vision": True, "chat": True, "chat_engine": getattr(p, "name", "AI"), "chat_retry_s": 0,
            "asr_engine": getattr(p, "name", "AI"), "asr_retry_s": 0}


# --- Routes -------------------------------------------------------------------

async def index(request: Request):
    return FileResponse(FRONTEND / "index.html")


async def service_worker(request: Request):
    return FileResponse(FRONTEND / "sw.js", media_type="text/javascript")


async def health(request: Request):
    p = get_provider()
    return JSONResponse({
        "status": "ok", "version": (os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "dev")[:7],
        "ai_configured": p is not None, "provider": p.name if p else None,
        "providers": p.status() if hasattr(p, "status") else None,
        "capabilities": capabilities(),
        "active_sessions": len(store),
        "ocr": await run_in_threadpool(ocr_status),
    })


def _ingest_source(form_text: str | None, url: str | None):
    from app.ingest.pipeline import ingest_pages
    from app.ingest.sources import fetch_url, html_to_pages, text_pages
    if form_text:
        return ingest_pages("Pasted text", text_pages(form_text))
    name, data, kind = fetch_url(url)
    if kind == "pdf":
        return ingest(name, data)
    if kind == "image":   # a link to a photo or scan of a document: read like an uploaded photo
        from app.ingest.extract import IMAGE_EXTS
        from app.ingest.sources import SourceError
        doc = ingest(name if name.lower().endswith(IMAGE_EXTS) else f"{name}.png", data)
        if sum(len(c.text.strip()) for c in doc.clauses) < 40:   # a logo or a photo with no document in it
            raise SourceError("That picture has no readable text. Link to a photo or scan of the document itself.")
        return doc
    pages = html_to_pages(data) if kind == "html" else text_pages(data.decode("utf-8", "replace"))
    return ingest_pages(name, pages)


async def upload(request: Request):
    form = await request.form()
    f = form.get("file")
    text, url = form.get("text"), form.get("url")
    try:
        if isinstance(text, str) and text.strip() or isinstance(url, str) and url.strip():
            # G9: pasted text or a link (for terms of service and policies online)
            doc = await run_in_threadpool(_ingest_source, text if isinstance(text, str) and text.strip() else None,
                                          url if isinstance(url, str) else None)
        else:
            if f is None or not hasattr(f, "read"):
                return error(400, "Please choose a PDF or photo, paste text, or give a link.")
            data = await f.read()
            if not data:
                return error(400, "The file is empty.")
            if len(data) > settings.max_upload_mb * 1024 * 1024:
                return error(413, f"File is larger than {settings.max_upload_mb} MB.")
            # "Read faster with AI": only when the user ticked it for this upload (private Tesseract otherwise)
            from app.ingest.ocr import read_with_consent
            ai = form.get("ocr") == "ai"
            doc = await run_in_threadpool(read_with_consent, ingest, f.filename or "document.pdf", data, ai=ai)
    except ValueError as e:
        return error(400, str(e))
    except Exception:
        return error(422, "We couldn't read this. Is it a valid PDF, photo or web page?")
    if not any(c.text.strip() for c in doc.clauses):
        return error(422, "No readable text was found in this document.")
    # Offline first pass: document type + rule-based flags (instant, no AI)
    analysis = await run_in_threadpool(assess, doc, None)
    if not looks_like_agreement(doc):
        from app.analysis.genre import detect
        doc.warnings.insert(0, f"This looks like {detect(doc).label}, not an agreement, so SaySure explains it part by part "
                               "and answers questions about it. Contract risk checks are only used on agreements.")
    s = store.create(doc, analysis)
    return JSONResponse(_doc_payload(s))


def _session(request: Request):
    return store.get(request.path_params["sid"])


def _fallback_notice(reason: str) -> str:
    return (f"AI explanations are unavailable right now ({reason.rstrip('.')}). "
            "SaySure switched to basic mode: these are the agreement's own words, each with its clause.")


def rebuild_briefing(s):
    """Re-make the briefing after the risks change (role chosen). AI wording is kept;
    only the 'Things to watch' part is rebuilt, so no new model call is needed."""
    if s.verbal:  # G13: always the exact words said, with times
        s.briefing = verbal_briefing(s.doc, s.language)
    elif s.mode == "basic" or s.briefing is None:
        s.briefing = basic_briefing(s.doc, s.analysis, s.language, s.role)
    else:
        b, doc = s.briefing, s.doc
        b.segments = build_segments(doc, b.sections, [], s.analysis if looks_like_agreement(doc) else None,
                                    lambda ss: say_parts(ss, doc, s.language), s.language, s.role)
        b.spoken = " ".join(x.say for x in b.segments)
    return s.briefing


def apply_role(s, role):
    s.role = role
    s.analysis = personalise(s.base_analysis or s.analysis, role)
    return rebuild_briefing(s)


def _timeline(s):
    if s.mode == "ai" and s.analysis.extraction is not None:
        t = build_timeline(s.analysis.extraction, s.doc)
    else:
        t = build_basic_timeline(s.doc)
    return json.loads(t.model_dump_json()) if t else None


def analysis_payload(s, notice) -> dict:
    return {"mode": s.mode, "analysis": json.loads(s.analysis.model_dump_json()),
            "briefing": json.loads(s.briefing.model_dump_json()), "timeline": _timeline(s),
            "notice": notice, "role": s.role, "roles": _roles(s), "language": s.language,
            "reasons": shown_reasons(s), "capabilities": capabilities()}


def _basic_payload(s, notice: str) -> dict:
    s.mode = "basic"
    s.base_analysis = s.base_analysis or s.analysis
    s.briefing = None
    apply_role(s, s.role)
    return analysis_payload(s, notice)


async def _read_language(request: Request, s) -> None:
    try:
        body = await request.json()
    except Exception:
        body = {}
    if isinstance(body, dict) and body.get("language"):
        s.language = i18n.norm(body["language"])


async def analyze(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    await _read_language(request, s)
    provider = get_provider()
    if s.verbal:  # a recording: quote what was said; answers still use AI when it is available
        s.mode = "ai" if ai_ready(s, provider) else "basic"
        s.base_analysis = s.base_analysis or s.analysis
        rebuild_briefing(s)
        return JSONResponse(analysis_payload(s, None))
    if provider is None:  # Basic mode: real, grounded output from the agreement's own sentences
        return JSONResponse(await run_in_threadpool(_basic_payload, s, BASIC_NOTE))
    try:
        analysis: Analysis = await run_in_threadpool(with_rate_retry, assess, s.doc, provider)
        briefing = await run_in_threadpool(with_rate_retry, make_briefing, s.doc, analysis, provider, s.language)
    except ProviderError as e:
        # Never dead-end: quota, rate limits or network problems fall back to basic mode.
        mark_ai_down(s, e, "analyze")
        notice = _busy_notice() if getattr(e, "kind", "") == "rate" else _fallback_notice(str(e))
        return JSONResponse(await run_in_threadpool(_basic_payload, s, notice))
    s.mode, s.base_analysis, s.analysis, s.briefing, s.ai_down = "ai", analysis, analysis, briefing, None
    if s.role:
        apply_role(s, s.role)
    await run_in_threadpool(translate_reasons, s, provider)
    return JSONResponse(analysis_payload(s, None))


async def set_language(request: Request):
    """Switch language mid-conversation; the briefing is re-made in that language."""
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    body = await request.json()
    s.language = i18n.norm(body.get("language"))
    provider = get_provider()
    if s.mode == "ai" and ai_ready(s, provider) and not s.verbal:
        try:
            s.briefing = await run_in_threadpool(make_briefing, s.doc, s.base_analysis or s.analysis, provider, s.language)
        except ProviderError as e:
            mark_ai_down(s, e, "language switch")
            return JSONResponse(await run_in_threadpool(_basic_payload, s, _fallback_notice(str(e))))
    await run_in_threadpool(apply_role, s, s.role)
    if s.mode == "ai" and ai_ready(s, provider):
        await run_in_threadpool(translate_reasons, s, provider)
    return JSONResponse(analysis_payload(s, None))


async def set_role(request: Request):
    """G6: re-score the risks for the user's role."""
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    body = await request.json()
    role = body.get("role") or None
    if role is not None and role not in {r["id"] for r in _roles(s)}:
        return error(400, "That role doesn't fit this document.")
    await run_in_threadpool(apply_role, s, role)
    payload = analysis_payload(s, None)
    payload["spoken"] = (i18n.t("role_set", s.language, role=i18n.ROLE_NAMES[role][i18n.norm(s.language)])
                         if role else i18n.t("role_cleared", s.language))
    return JSONResponse(payload)


_ROLE_WORDS = {"tenant": "tenant", "renter": "tenant", "owner": "owner", "landlord": "owner",
               "student": "student", "intern": "student", "employee": "employee", "borrower": "borrower",
               "guarantor": "guarantor"}


def parse_role(text: str, s):
    """'I'm the tenant', 'I am a student' -> personalise the risks."""
    import re as _re
    m = _re.match(r"^\s*(?:i\s*(?:'m| am)|i\s+m|me)\s+(?:the\s+|a\s+|an\s+)?(\w+)\b", text, _re.I)
    if not m:
        return None
    role = _ROLE_WORDS.get(m.group(1).lower())
    if role is None or role not in {r["id"] for r in _roles(s)}:
        return None
    return {"kind": "role", "role": role,
            "spoken": i18n.t("role_set", s.language, role=i18n.ROLE_NAMES[role][i18n.norm(s.language)])}


async def ask(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"your question\"}.")
    if body.get("language"):
        s.language = i18n.norm(body["language"])
    text = normalize_transcript((body.get("text") or "").strip()[:1000])
    if not text:
        return error(400, "Please ask a question.")
    # Voice navigation commands first: they need no AI.
    cmd = parse_command(text, s.doc, s.current_clause, s.nav_history, s.language)
    if cmd is None:
        cmd = parse_role(text, s)
    if cmd is not None:
        if cmd["kind"] == "navigate":
            s.current_clause = cmd["clause_id"]
        if cmd["kind"] == "role":
            await run_in_threadpool(apply_role, s, cmd["role"])
            cmd.update(analysis_payload(s, None))
        return JSONResponse({**cmd, "question": text})
    provider = get_provider()
    t0 = time.time()
    result, mode = None, "basic"
    if ai_ready(s, provider):
        try:
            result = await run_in_threadpool(with_rate_retry, answer_question, text, s.doc, s.index, s.analysis,
                                             provider, s.language, s.role)
            mode = "ai"
            if s.ai_down:
                log.info("AI is answering again in session %s", s.id[:6])
            s.ai_down = None
        except ProviderError as e:
            mark_ai_down(s, e, "ask")
            result = await run_in_threadpool(basic_answer, text, s.doc, s.index, s.analysis, s.language, s.role)
            # replaces the generic basic-mode note
            result.notices[0] = _busy_notice() if getattr(e, "kind", "") == "rate" else _fallback_notice(str(e))
    if result is None:
        result = await run_in_threadpool(basic_answer, text, s.doc, s.index, s.analysis, s.language, s.role)
    payload = json.loads(result.model_dump_json())
    payload["mode"] = mode
    s.qa_log.append({"question": text, "answer": payload, "latency_ms": int((time.time() - t0) * 1000)})
    return JSONResponse(payload)


LEGAL_VOCAB = ("clause, lock-in, deposit, forfeit, indemnity, lien, hypothecation, arbitration, jurisdiction, "
               "guarantor, instalment, EMI, prepayment, stipend, notice period, renewal, liquidated damages, rupees, lakh")


async def ai_settings(request: Request):
    """GET: which AI services are connected (never the keys). POST {service, key} or {service, remove: true}:
    connect or remove one; only from this computer (see setup_ai.py)."""
    from app import setup_ai
    editable = setup_ai.can_edit(request.client.host if request.client else None, request.headers)
    if request.method == "GET":
        return JSONResponse({**setup_ai.status(), "can_edit": editable})
    if not editable:
        return error(403, "AI keys can only be changed on the computer SaySure runs on.")
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON: {service, key}.")
    service = str(body.get("service", "")).lower()
    out = await run_in_threadpool(setup_ai.disconnect if body.get("remove") else setup_ai.connect,
                                  *( (service,) if body.get("remove") else (service, str(body.get("key", ""))) ))
    return JSONResponse({**out, **setup_ai.status(), "can_edit": True}, status_code=200 if out["ok"] else 400)


async def walkthrough(request: Request):
    """'Every clause': the whole document explained part by part, so nothing is skipped."""
    from app.qa.walkthrough import build as build_walk
    s = store.get(request.path_params["sid"])
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    try:
        body = await request.json()
    except Exception:
        body = {}
    lang = i18n.norm(body.get("language") or s.language)
    use_ai = s.mode == "ai" and ai_ready(s, get_provider())
    key = (lang, s.role, use_ai)
    if key not in s.walk_cache:
        provider = get_provider() if use_ai else None
        s.walk_cache[key] = await run_in_threadpool(build_walk, s.doc, s.analysis, lang, s.role, provider)
    w = s.walk_cache[key]
    return JSONResponse({"briefing": json.loads(w.model_dump_json()), "language": lang})


async def verbal(request: Request):
    """G13: a conversation recorded with everyone's consent -> transcript with times -> a session.

    Either the audio (transcribed by Whisper with timestamps) or, without an API key, the lines the
    browser's own speech recognition heard, each with its time."""
    form = await request.form()
    if form.get("consent") != "all":
        return error(400, "Recording needs the consent of everyone in the conversation. Confirm that first.")
    lang = i18n.norm(form.get("language") if isinstance(form.get("language"), str) else "en")
    utterances: list[Utterance] = []
    f = form.get("audio")
    if f is not None and hasattr(f, "read"):
        provider = get_provider()
        if provider is None:
            return error(503, "Transcribing a recording needs OPENAI_API_KEY. Use live captions in this browser instead.")
        audio = await f.read()
        if len(audio) < 1000:
            return error(400, "That recording was too short.")
        if len(audio) > 25 * 1024 * 1024:
            return error(413, "That recording is too long. Keep it under about 20 minutes.")
        try:
            segs = await run_in_threadpool(provider.transcribe_timed, audio, f.filename or "call.webm", i18n.WHISPER_CODES[lang])
        except ProviderError as e:
            log.warning("recording transcription failed (%s): %s", getattr(e, "kind", "error"), e)
            return error(502, f"{e} Try again, or record with live captions.")
        utterances = [Utterance(t, normalize_transcript(x)) for t, x in segs]
    else:
        raw = form.get("utterances")
        try:
            items = json.loads(raw) if isinstance(raw, str) else []
            utterances = [Utterance(float(x["start"]), str(x["text"])) for x in items if isinstance(x, dict)]
        except (ValueError, KeyError, TypeError):
            return error(400, "The transcript could not be read.")
    try:
        doc = build_document(utterances)
    except ValueError as e:
        return error(422, str(e))
    analysis = await run_in_threadpool(assess, doc, None)
    s = store.create(doc, analysis)
    s.verbal, s.language = True, lang
    payload = _doc_payload(s)
    payload["promises"] = promises(doc)
    return JSONResponse(payload)


def _asr_unavailable(message: str) -> JSONResponse:
    """503 with what the app needs to carry on in the browser without asking the user again."""
    return JSONResponse({"error": message, "fallback": "browser", "capabilities": capabilities()}, status_code=503)


async def transcribe(request: Request):
    provider = get_provider()
    if provider is None:
        return _asr_unavailable("Server speech-to-text needs a GROQ_API_KEY, GEMINI_API_KEY or OPENAI_API_KEY. "
                                "The browser's recognition is used instead.")
    if hasattr(provider, "available") and not provider.available("asr"):
        caps = capabilities()
        why = "No speech-to-text service is configured." if not provider.has("asr") else \
            f"Speech-to-text is resting for {caps['asr_retry_s']} s after an error."
        log.info("transcribe skipped: %s", why)
        return _asr_unavailable(why)
    form = await request.form()
    f = form.get("audio")
    if f is None or not hasattr(f, "read"):
        return error(400, "No audio received.")
    audio = await f.read()
    if len(audio) < 1000:
        return error(400, "That recording was too short. Hold the mic a little longer.")
    if len(audio) > 25 * 1024 * 1024:
        return error(413, "That recording is too long.")
    # Custom vocabulary (G7): legal terms + this document's clause titles help Whisper.
    prompt = LEGAL_VOCAB
    sid = form.get("session_id")
    s = store.get(sid) if isinstance(sid, str) else None
    lang = i18n.norm(form.get("language") if isinstance(form.get("language"), str) else (s.language if s else "en"))
    if s is not None:
        titles = ", ".join(sorted({c.title for c in s.doc.clauses if c.title}))[:400]
        prompt = f"{prompt}. {titles}"
    try:
        text = await run_in_threadpool(provider.transcribe, audio, f.filename or "speech.webm", prompt,
                                       i18n.WHISPER_CODES[lang])
    except ProviderError as e:
        log.warning("transcribe failed (%s, %d bytes, %s): %s", getattr(e, "kind", "error"), len(audio),
                    f.filename or "speech.webm", e)
        return _asr_unavailable(str(e))
    if not text.strip():
        return error(422, "Sorry, I didn't catch that. Could you say it again?")
    text = normalize_transcript(text)
    engine = capabilities().get("asr_engine")
    if hasattr(provider, "active"):
        p = next((x for x in provider.providers if x.name == provider.active), None)
        engine = getattr(p, "asr_label", engine)
    return JSONResponse({"text": text, "readback": readback(text, lang), "engine": engine})


async def readback_endpoint(request: Request):
    """Read-back for speech recognised in the browser (basic mode, no key needed)."""
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"...\"}.")
    text = normalize_transcript((body.get("text") or "").strip()[:1000])
    if not text:
        return error(422, "Sorry, I didn't catch that. Could you say it again?")
    return JSONResponse({"text": text, "readback": readback(text, i18n.norm(body.get("language")))})


# Spoken audio, kept for replays and for the next person hearing the same sample briefing: free speech services
# allow only a few requests a minute (Gemini: 3 per model), so a sentence is never synthesised twice.
_TTS_CACHE: "OrderedDict[tuple[str, str], tuple[bytes, str]]" = OrderedDict()
_TTS_CACHE_MAX_BYTES = 40 * 1024 * 1024


def _tts_cached(lang: str, text: str):
    hit = _TTS_CACHE.get((lang, text))
    if hit is not None:
        _TTS_CACHE.move_to_end((lang, text))
    return hit


def _tts_remember(lang: str, text: str, audio: bytes, mime: str) -> None:
    _TTS_CACHE[(lang, text)] = (audio, mime)
    while sum(len(a) for a, _ in _TTS_CACHE.values()) > _TTS_CACHE_MAX_BYTES and len(_TTS_CACHE) > 1:
        _TTS_CACHE.popitem(last=False)


async def tts(request: Request):
    provider = get_provider()
    if provider is None:
        return JSONResponse({"error": "Server speech is not set up.", "fallback": "browser"}, status_code=503)
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"...\"}.")
    text = " ".join((body.get("text") or "").split())[:1500]
    if not text:
        return error(400, "Nothing to say.")
    from app import i18n
    lang = i18n.norm(body.get("language"))
    hit = _tts_cached(lang, text)
    if hit is not None:
        return Response(hit[0], media_type=hit[1], headers={"Cache-Control": "no-store", "X-SaySure-Voice": "cache"})
    try:
        # always normal speed: the page slows playback itself, so one cached clip serves both speeds
        audio, mime = await run_in_threadpool(_speak_with, provider, text, False, lang)
    except ProviderError as e:
        log.warning("tts failed (%s): %s", getattr(e, "kind", "error"), e)
        # 503: the page uses the browser's own voice for this language if it has one, or waits and tries again
        wait = getattr(e, "retry_after", None) or (provider.retry_in("tts") if hasattr(provider, "retry_in") else 0)
        return JSONResponse({"error": str(e), "fallback": "browser", "retry_s": int(wait or 0)}, status_code=503)
    _tts_remember(lang, text, audio, mime)
    return Response(audio, media_type=mime, headers={"Cache-Control": "no-store", "X-SaySure-Voice": "server"})


def _speak_with(provider, text: str, slow: bool, lang: str):
    try:
        return provider.speak(text, slow, language=lang)
    except TypeError:   # an older provider without the language argument
        return provider.speak(text, slow)


async def qa_log(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "Session not found.")
    return JSONResponse({"log": s.qa_log})


async def end_session(request: Request):
    store.delete(request.path_params["sid"])
    return JSONResponse({"deleted": True})


routes = [
    Route("/", index),
    Route("/sw.js", service_worker),
    Route("/api/health", health),
    Route("/api/documents", upload, methods=["POST"]),
    Route("/api/sessions/{sid}/analyze", analyze, methods=["POST"]),
    Route("/api/sessions/{sid}/ask", ask, methods=["POST"]),
    Route("/api/sessions/{sid}/role", set_role, methods=["POST"]),
    Route("/api/sessions/{sid}/language", set_language, methods=["POST"]),
    Route("/api/verbal", verbal, methods=["POST"]),
    Route("/api/sessions/{sid}/walkthrough", walkthrough, methods=["POST"]),
    Route("/api/settings/ai", ai_settings, methods=["GET", "POST"]),
    Route("/api/sessions/{sid}/quiz", features.quiz_start, methods=["POST"]),
    Route("/api/sessions/{sid}/calendar.ics", features.calendar),
    Route("/api/sessions/{sid}/compare", features.compare_versions, methods=["POST"]),
    Route("/api/sessions/{sid}/save", features.save_session, methods=["POST"]),
    Route("/api/saved/{doc_id}/open", features.open_saved, methods=["POST"]),
    Route("/api/saved/{doc_id}/delete", features.delete_saved, methods=["POST"]),
    Route("/api/sessions/{sid}/quiz/answer", features.quiz_answer, methods=["POST"]),
    Route("/api/sessions/{sid}/log", qa_log),
    Route("/api/transcribe", transcribe, methods=["POST"]),
    Route("/api/tts", tts, methods=["POST"]),
    Route("/api/readback", readback_endpoint, methods=["POST"]),
    Route("/api/sessions/{sid}", end_session, methods=["DELETE"]),
    Mount("/static", app=StaticFiles(directory=FRONTEND), name="static"),
]



class _Compress:
    """Gzip text (pages, scripts, styles, JSON: about 400 KB becomes about 90 KB on a phone connection).
    Speech audio is sent as is: it hardly compresses and would only cost time."""

    def __init__(self, app):
        self.plain, self.gzip = app, GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    async def __call__(self, scope, receive, send):
        target = self.plain if scope["type"] == "http" and scope.get("path") == "/api/tts" else self.gzip
        await target(scope, receive, send)


app = Starlette(routes=routes)
app.add_middleware(_Compress)
app.add_middleware(ProductionMiddleware)
