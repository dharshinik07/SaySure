"""G5 calendar export and the questions-to-ask helper."""
from datetime import date
from pathlib import Path

from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.analysis.timeline import build_basic_timeline
from app.features import build_ics
from app.ingest.pipeline import ingest
from app.main import app

FIX = Path(__file__).parent / "fixtures"


def test_ics_has_monthly_due_dates_with_alarms():
    d = ingest("l.pdf", (FIX / "business_loan.pdf").read_bytes())
    tl = build_basic_timeline(d)
    ics, added, skipped = build_ics(tl.recurring, tl.dated, "loan.pdf", today=date(2026, 11, 29))
    assert added == 1
    assert "DTSTART;VALUE=DATE:20261210" in ics and "RRULE:FREQ=MONTHLY;BYMONTHDAY=10;COUNT=36" in ics
    assert "TRIGGER:-P1D" in ics and ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))


def test_penalties_are_not_calendar_events():
    d = ingest("r.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    tl = build_basic_timeline(d)
    ics, added, skipped = build_ics(tl.recurring, tl.dated, "r.pdf", today=date(2026, 11, 29))
    assert added == 1 and skipped >= 1 and "late fee" not in ics.lower()


def test_calendar_endpoint(monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
    c.post(f"/api/sessions/{sid}/analyze")
    r = c.get(f"/api/sessions/{sid}/calendar.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert r.headers["x-saysure-added"] == "1"


def test_questions_to_ask_are_attached_to_flags():
    d = ingest("r.pdf", (FIX / "rental_agreement.pdf").read_bytes())
    flags = {f.clause: f for f in assess(d, None).flags}
    assert flags["6.2"].ask[0] == "Can the lock-in period be shorter?"
    assert all("sign" not in q.lower() for f in flags.values() for q in f.ask)   # questions, never advice
