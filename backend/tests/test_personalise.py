"""G6: personalised risk by role."""
from pathlib import Path

from starlette.testclient import TestClient

from app.analysis.assess import assess
from app.analysis.personalise import personalise, roles_for
from app.ingest.pipeline import ingest
from app.main import app

FIX = Path(__file__).parent / "fixtures"


def analysis(name):
    d = ingest(name, (FIX / name).read_bytes())
    return assess(d, None)


def flag(a, clause):
    return next(f for f in a.flags if f.clause == clause)


def test_roles_per_document_type():
    assert [r["id"] for r in roles_for(analysis("rental_agreement.pdf").document_type)] == ["tenant", "owner"]
    assert [r["id"] for r in roles_for(analysis("internship_offer.pdf").document_type)] == ["student", "employee"]
    assert [r["id"] for r in roles_for(analysis("business_loan.pdf").document_type)] == ["borrower", "guarantor"]


def test_lock_in_is_red_for_tenant_and_green_for_owner():
    base = analysis("rental_agreement.pdf")
    assert flag(base, "6.2").severity == "amber"
    tenant = personalise(base, "tenant")
    assert flag(tenant, "6.2").severity == "red" and flag(tenant, "6.2").personal
    assert "As a tenant" in flag(tenant, "6.2").reason
    owner = personalise(base, "owner")
    assert flag(owner, "6.2").severity == "green" and flag(owner, "6.3").severity == "green"
    assert all(f.clause not in {"6.2", "6.3"} for f in owner.top_risks)   # green is not a risk for the owner
    assert flag(base, "6.2").severity == "amber"                          # base analysis untouched


def test_guarantor_and_student():
    g = personalise(analysis("business_loan.pdf"), "guarantor")
    assert "As the guarantor" in flag(g, "5").reason and flag(g, "5").escalate
    s = personalise(analysis("internship_offer.pdf"), "student")
    assert flag(s, "3").severity == "red" and "As a student" in flag(s, "3").reason


def test_role_endpoint_and_voice_command(monkeypatch):
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        up = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()
    sid = up["session_id"]
    assert [r["id"] for r in up["roles"]] == ["tenant", "owner"]
    c.post(f"/api/sessions/{sid}/analyze")
    r = c.post(f"/api/sessions/{sid}/role", json={"role": "owner"}).json()
    assert r["role"] == "owner"
    watch = [s for s in r["briefing"]["segments"] if s["heading"] == "Things to watch"]
    assert all(s["clause"] not in {"6.2", "6.3"} for s in watch)
    assert c.post(f"/api/sessions/{sid}/role", json={"role": "guarantor"}).status_code == 400
    v = c.post(f"/api/sessions/{sid}/ask", json={"text": "I'm the tenant"}).json()
    assert v["kind"] == "role" and v["role"] == "tenant"
    assert v["spoken"] == "Got it. I've adjusted the risks for you as the tenant."
    assert next(f for f in v["analysis"]["flags"] if f["clause"] == "6.2")["severity"] == "red"
