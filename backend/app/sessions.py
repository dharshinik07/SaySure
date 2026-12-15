"""Temporary document sessions, held in memory only (G8: nothing written to
disk; deleted on 'End session' or after SESSION_TTL_MINUTES of inactivity)."""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from app.analysis.assess import Analysis
from app.config import settings
from app.models.schemas import IngestedDocument
from app.qa.retrieve import ClauseIndex


@dataclass
class Session:
    id: str
    doc: IngestedDocument
    index: ClauseIndex
    analysis: Analysis
    briefing: Optional[object] = None
    qa_log: list[dict] = field(default_factory=list)      # every answer with its source clauses
    nav_history: list[str] = field(default_factory=list)  # for "go back"
    current_clause: Optional[str] = None                  # clause the user is "on"
    ai_down: Optional[str] = None                         # set when AI failed; answers use basic mode until it recovers
    ai_down_at: float = 0.0
    base_analysis: Optional[Analysis] = None              # before personalisation
    role: Optional[str] = None                            # G6: tenant / owner / student / ...
    mode: str = "basic"                                   # "ai" or "basic" briefing
    quiz: Optional[list] = None
    quiz_results: list[dict] = field(default_factory=list)
    language: str = "en"
    verbal: bool = False                                  # G13: a recorded conversation, not a document
    walk_cache: dict = field(default_factory=dict)       # "every clause" walkthroughs by (language, role, ai)
    reason_tr: dict = field(default_factory=dict)        # AI risk reasons translated: (language, English) -> text
    last_used: float = field(default_factory=time.time)


class SessionStore:
    def __init__(self, ttl_minutes: int, max_sessions: int = 200):
        self.ttl = ttl_minutes * 60
        self.max = max(1, max_sessions)   # memory ceiling: the least recently used session goes first
        self._data: dict[str, Session] = {}
        self._lock = threading.Lock()

    def _purge(self) -> None:
        now = time.time()
        for sid in [k for k, s in self._data.items() if now - s.last_used > self.ttl]:
            del self._data[sid]

    def create(self, doc: IngestedDocument, analysis: Analysis) -> Session:
        with self._lock:
            self._purge()
            while len(self._data) >= self.max:
                oldest = min(self._data, key=lambda k: self._data[k].last_used)
                del self._data[oldest]
            s = Session(id=secrets.token_urlsafe(16), doc=doc, index=ClauseIndex(doc), analysis=analysis)
            self._data[s.id] = s
            return s

    def get(self, sid: str) -> Optional[Session]:
        with self._lock:
            self._purge()
            s = self._data.get(sid)
            if s:
                s.last_used = time.time()
            return s

    def delete(self, sid: str) -> bool:
        with self._lock:
            return self._data.pop(sid, None) is not None

    def __len__(self) -> int:
        return len(self._data)


store = SessionStore(settings.session_ttl_minutes, settings.max_sessions)
