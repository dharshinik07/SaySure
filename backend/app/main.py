"""SaySure API + web app (Starlette ASGI).

Run (from backend/):  uvicorn app.main:app --port 8000
Then open http://localhost:8000
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from app.analysis.assess import Analysis, assess
from app.analysis.classify import looks_like_agreement
from app.analysis.timeline import build_basic_timeline, build_timeline
from app.config import settings
from app.ingest.pipeline import ingest
from app.llm import ProviderError, get_provider
from app.qa.answer import answer_question
from app.qa.basic import BASIC_NOTE, basic_answer, basic_briefing
from app.qa.briefing import make_briefing
from app.sessions import store
from app.voice.commands import parse_command
from app.voice.normalize import normalize_transcript
from app.voice.numbers import readback

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _doc_payload(s) -> dict:
    d = s.doc
    return {
        "session_id": s.id,
        "filename": d.filename,
        "page_count": d.page_count,
        "used_ocr": d.used_ocr,
        "warnings": d.warnings,
        "document_type": s.analysis.document_type.value,
        "clauses": [
            {"clause_id": c.clause_id, "title": c.title, "text": c.text, "page_start": c.page_start,
             "page_end": c.page_end, "parent_id": c.parent_id, "references": c.references, "label": c.label,
             "citation": c.citation}
            for c in d.clauses
        ],
        "analysis": json.loads(s.analysis.model_dump_json()),
        "ai_configured": get_provider() is not None,
    }


# --- Routes -------------------------------------------------------------------

async def index(request: Request):
    return FileResponse(FRONTEND / "index.html")


async def service_worker(request: Request):
    return FileResponse(FRONTEND / "sw.js", media_type="text/javascript")


async def health(request: Request):
    p = get_provider()
    return JSONResponse({
        "status": "ok", "ai_configured": p is not None, "provider": p.name if p else None,
        "models": {"llm": settings.llm_model, "small": settings.llm_small_model,
                   "asr": settings.asr_model, "tts": settings.tts_model} if p else None,
        "active_sessions": len(store),
    })


async def upload(request: Request):
    form = await request.form()
    f = form.get("file")
    if f is None or not hasattr(f, "read"):
        return error(400, "Please choose a PDF to upload.")
    data = await f.read()
    if not data:
        return error(400, "The file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        return error(413, f"File is larger than {settings.max_upload_mb} MB.")
    try:
        doc = await run_in_threadpool(ingest, f.filename or "document.pdf", data)
    except ValueError as e:
        return error(400, str(e))
    except Exception:
        return error(422, "We couldn't read this file. Is it a valid PDF?")
    if not any(c.text.strip() for c in doc.clauses):
        return error(422, "No readable text was found in this document.")
    # Offline first pass: document type + rule-based flags (instant, no AI)
    analysis = await run_in_threadpool(assess, doc, None)
    if not looks_like_agreement(doc):
        doc.warnings.insert(0, "This doesn't look like an agreement. SaySure can still read it out and answer "
                               "questions about it, but risk flags are designed for agreements.")
    s = store.create(doc, analysis)
    return JSONResponse(_doc_payload(s))


def _session(request: Request):
    return store.get(request.path_params["sid"])


def _fallback_notice(reason: str) -> str:
    return (f"AI explanations are unavailable right now ({reason.rstrip('.')}). "
            "SaySure switched to basic mode: these are the agreement's own words, each with its clause.")


def _basic_payload(s, notice: str) -> dict:
    briefing = basic_briefing(s.doc, s.analysis)
    s.briefing = briefing
    return {"mode": "basic", "analysis": json.loads(s.analysis.model_dump_json()),
            "briefing": json.loads(briefing.model_dump_json()),
            "timeline": json.loads(build_basic_timeline(s.doc).model_dump_json()), "notice": notice}


async def analyze(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    provider = get_provider()
    if provider is None:  # Basic mode: real, grounded output from the agreement's own sentences
        return JSONResponse(await run_in_threadpool(_basic_payload, s, BASIC_NOTE))
    try:
        analysis: Analysis = await run_in_threadpool(assess, s.doc, provider)
        briefing = await run_in_threadpool(make_briefing, s.doc, analysis, provider)
    except ProviderError as e:
        # Never dead-end: quota, rate limits or network problems fall back to basic mode.
        s.ai_down = str(e)
        return JSONResponse(await run_in_threadpool(_basic_payload, s, _fallback_notice(str(e))))
    s.analysis, s.briefing, s.ai_down = analysis, briefing, None
    timeline = build_timeline(analysis.extraction, s.doc)
    return JSONResponse({"mode": "ai", "analysis": json.loads(analysis.model_dump_json()),
                         "briefing": json.loads(briefing.model_dump_json()),
                         "timeline": json.loads(timeline.model_dump_json()) if timeline else None,
                         "notice": None})


async def ask(request: Request):
    s = _session(request)
    if s is None:
        return error(404, "This session has ended. Please upload the document again.")
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"your question\"}.")
    text = normalize_transcript((body.get("text") or "").strip()[:1000])
    if not text:
        return error(400, "Please ask a question.")
    # Voice navigation commands first: they need no AI.
    cmd = parse_command(text, s.doc, s.current_clause, s.nav_history)
    if cmd is not None:
        if cmd["kind"] == "navigate":
            s.current_clause = cmd["clause_id"]
        return JSONResponse({**cmd, "question": text})
    provider = get_provider()
    t0 = time.time()
    result = None
    if provider is not None and not s.ai_down:
        try:
            result = await run_in_threadpool(answer_question, text, s.doc, s.index, s.analysis, provider)
        except ProviderError as e:
            s.ai_down = str(e)
            result = await run_in_threadpool(basic_answer, text, s.doc, s.index, s.analysis)
            result.notices[0] = _fallback_notice(str(e))  # replaces the generic basic-mode note
    if result is None:
        result = await run_in_threadpool(basic_answer, text, s.doc, s.index, s.analysis)
    payload = json.loads(result.model_dump_json())
    s.qa_log.append({"question": text, "answer": payload, "latency_ms": int((time.time() - t0) * 1000)})
    return JSONResponse(payload)


LEGAL_VOCAB = ("clause, lock-in, deposit, forfeit, indemnity, lien, hypothecation, arbitration, jurisdiction, "
               "guarantor, instalment, EMI, prepayment, stipend, notice period, renewal, liquidated damages, rupees, lakh")


async def transcribe(request: Request):
    provider = get_provider()
    if provider is None:
        return error(503, "Voice input uses Whisper, which needs OPENAI_API_KEY. You can type your question instead.")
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
    if s is not None:
        titles = ", ".join(sorted({c.title for c in s.doc.clauses if c.title}))[:400]
        prompt = f"{prompt}. {titles}"
    try:
        text = await run_in_threadpool(provider.transcribe, audio, f.filename or "speech.webm", prompt)
    except ProviderError as e:
        return error(502, str(e))
    if not text.strip():
        return error(422, "Sorry, I didn't catch that. Could you say it again?")
    text = normalize_transcript(text)
    return JSONResponse({"text": text, "readback": readback(text)})


async def readback_endpoint(request: Request):
    """Read-back for speech recognised in the browser (basic mode, no key needed)."""
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"...\"}.")
    text = normalize_transcript((body.get("text") or "").strip()[:1000])
    if not text:
        return error(422, "Sorry, I didn't catch that. Could you say it again?")
    return JSONResponse({"text": text, "readback": readback(text)})


async def tts(request: Request):
    provider = get_provider()
    if provider is None:
        return error(503, "Server speech is not set up; the browser voice will be used.")
    try:
        body = await request.json()
    except Exception:
        return error(400, "Send JSON like {\"text\": \"...\"}.")
    text = (body.get("text") or "").strip()
    if not text:
        return error(400, "Nothing to say.")
    try:
        audio, mime = await run_in_threadpool(provider.speak, text, bool(body.get("slow")))
    except ProviderError as e:
        return error(502, str(e))
    return Response(audio, media_type=mime, headers={"Cache-Control": "no-store"})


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
    Route("/api/sessions/{sid}/log", qa_log),
    Route("/api/transcribe", transcribe, methods=["POST"]),
    Route("/api/tts", tts, methods=["POST"]),
    Route("/api/readback", readback_endpoint, methods=["POST"]),
    Route("/api/sessions/{sid}", end_session, methods=["DELETE"]),
    Mount("/static", app=StaticFiles(directory=FRONTEND), name="static"),
]

app = Starlette(routes=routes)
