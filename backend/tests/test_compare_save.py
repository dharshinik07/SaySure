"""V2 compare two versions; Memory: optional encrypted save."""
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app import storage
from app.analysis.compare import compare
from app.ingest.pipeline import ingest
from app.main import app

FIX = Path(__file__).parent / "fixtures"


def doc(name):
    return ingest(name, (FIX / name).read_bytes())


def test_compare_finds_the_real_changes():
    r = compare(doc("rental_agreement.pdf"), doc("rental_agreement_v2.pdf"))
    kinds = {(c.kind, c.clause) for c in r.changes}
    assert kinds == {("changed", "3.1"), ("changed", "6.2"), ("changed", "6.3"), ("added", "7.2"), ("removed", "3.3")}
    assert r.say[0] == "5 things changed in the new version."
    assert "Clause 3.1: Rs. 12,500 became Rs. 14,000." in r.say
    assert "Clause 6.2: 6 months became 9 months." in r.say


def test_compare_identical():
    r = compare(doc("business_loan.pdf"), doc("business_loan.pdf"))
    assert r.changes == [] and r.say == ["I didn't find any changes between the two versions."]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "SAVE_DIR", tmp_path)
    monkeypatch.setattr("app.main.get_provider", lambda: None)
    c = TestClient(app)
    with open(FIX / "rental_agreement.pdf", "rb") as f:
        sid = c.post("/api/documents", files={"file": ("r.pdf", f, "application/pdf")}).json()["session_id"]
    c.post(f"/api/sessions/{sid}/analyze")
    return c, sid, tmp_path


def test_compare_endpoint(client):
    c, sid, _ = client
    with open(FIX / "rental_agreement_v2.pdf", "rb") as f:
        r = c.post(f"/api/sessions/{sid}/compare", files={"file": ("v2.pdf", f, "application/pdf")}).json()
    assert len(r["changes"]) == 5


def test_saved_document_is_encrypted_and_needs_the_key(client):
    c, sid, folder = client
    c.post(f"/api/sessions/{sid}/role", json={"role": "tenant"})
    s = c.post(f"/api/sessions/{sid}/save").json()
    blob = (folder / f"{s['saved_id']}.bin").read_bytes()
    assert b"12,500" not in blob and b"Tenant" not in blob           # unreadable on disk
    assert c.post(f"/api/saved/{s['saved_id']}/open", json={"key": "wrong"}).status_code == 404
    opened = c.post(f"/api/saved/{s['saved_id']}/open", json={"key": s["key"]}).json()
    assert opened["document"]["filename"] == "r.pdf" and opened["analysis"]["role"] == "tenant"
    new_sid = opened["document"]["session_id"]
    a = c.post(f"/api/sessions/{new_sid}/ask", json={"text": "How much is rent?"}).json()
    assert a["sentences"][0]["clause"] == "3.1"                      # a working session again
    assert c.post(f"/api/saved/{s['saved_id']}/delete", json={"key": "wrong"}).status_code == 404
    assert c.post(f"/api/saved/{s['saved_id']}/delete", json={"key": s["key"]}).json()["deleted"]
    assert not (folder / f"{s['saved_id']}.bin").exists()


def test_bad_saved_ids_are_rejected(client):
    c, _, _ = client
    assert c.post("/api/saved/..%2F..%2Fetc/open", json={"key": "x"}).status_code == 404
