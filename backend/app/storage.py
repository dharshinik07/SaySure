"""Memory: optional, encrypted saving of a document (default is delete at session end).

Each saved document is encrypted with its own key (Fernet: AES-128-CBC + HMAC).
The key is returned to the user's browser and is NOT stored on the server, so
the server alone cannot read a saved document. Saved files expire after
SAVE_DAYS days and can be deleted at any time by whoever holds the key.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

SAVE_DIR = Path(os.getenv("SAVED_DIR", Path(__file__).resolve().parents[1] / "saved"))
SAVE_DAYS = int(os.getenv("SAVE_DAYS", "7"))


class StorageError(ValueError):
    pass


def _path(doc_id: str) -> Path:
    if not doc_id.replace("-", "").replace("_", "").isalnum() or len(doc_id) > 64:
        raise StorageError("Unknown saved document.")
    return SAVE_DIR / f"{doc_id}.bin"


def purge() -> None:
    if not SAVE_DIR.exists():
        return
    cutoff = time.time() - SAVE_DAYS * 86400
    for f in SAVE_DIR.glob("*.bin"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


def save(payload: dict) -> tuple[str, str, float]:
    purge()
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    doc_id = secrets.token_urlsafe(16)
    token = Fernet(key).encrypt(json.dumps(payload).encode())
    _path(doc_id).write_bytes(token)
    return doc_id, key.decode(), time.time() + SAVE_DAYS * 86400


def load(doc_id: str, key: str) -> dict:
    purge()
    p = _path(doc_id)
    if not p.exists():
        raise StorageError("This saved document has expired or was deleted.")
    try:
        return json.loads(Fernet(key.encode()).decrypt(p.read_bytes()))
    except (InvalidToken, ValueError):
        raise StorageError("This key can't open that document.")


def delete(doc_id: str, key: str) -> None:
    load(doc_id, key)  # only the key holder can delete
    _path(doc_id).unlink(missing_ok=True)
