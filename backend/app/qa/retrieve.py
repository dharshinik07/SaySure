"""Retrieval over clause-segmented chunks (BM25), plus the clauses each hit
cross-references and the preamble (parties). In-memory: documents live only
for the session in this hackathon cut, so no vector database is needed.

relevant(): the clauses that match the question (with a sensible fallback when little matches).
retrieve(): relevant() padded with every other clause for short documents, so an answer is never
missed just because the question used different words from the document."""
from __future__ import annotations

import math
import re
from collections import Counter

from app.models.schemas import Clause, IngestedDocument

_STOP = set("""a an the and or of to in on for by with at from as is are be been was were will shall may can
this that these those it its i me my you your we our they their he she his her if what when how do does did
any all not no than then there here which who whom about into after before under over per""".split())
# Romanised Hindi / Tamil question and filler words (code-mixed questions)
_STOP |= set("""kya kitna kitni kitne kab kaise kahan kaun hai hain ho hoga hogi kar karna karo ke ki ka ko se me mein
par pe baad pehle mera meri mere mujhe main hum aur ya toh bhi nahi wala wali milega milegi
evlo evvalavu enna eppo eppadi enga yaar irukku iruku aagum agum la le ku kku oda en enakku naan na
nu thaan dhaan illa venum""".split())

# Plain-language words people say -> words agreements use
_SYNONYMS = {
    "leave": ["terminate", "termination", "notice", "vacate", "lock", "exit"],
    "quit": ["terminate", "termination", "notice", "resign"],
    "early": ["lock", "before", "notice", "prepayment", "foreclosure"],
    "pay": ["rent", "payment", "stipend", "salary", "instalment", "fee", "charge", "amount"],
    "money": ["rent", "deposit", "amount", "fee", "charge", "payment"],
    "deposit": ["security", "refund"],
    "back": ["refund", "return"],
    "late": ["delay", "overdue", "penal", "fee"],
    "fine": ["penalty", "penal", "fee", "charge", "damages"],
    "penalty": ["penal", "fine", "forfeit", "damages", "charge"],
    "end": ["terminate", "termination", "expiry", "notice"],
    "cancel": ["terminate", "termination", "notice", "cancellation"],
    "renew": ["renewal", "renews", "automatically"],
    "fight": ["dispute", "arbitration", "court"],
    "court": ["dispute", "arbitration", "jurisdiction"],
    "data": ["privacy", "personal", "information", "share"],
    "interest": ["rate", "penal"],
    "emi": ["instalment", "installment", "repayment"],
    "guarantee": ["guarantor", "guarantees", "guarantee"],
    # broad and simple questions
    "summary": ["purpose", "agreement", "between", "overview", "introduction", "scope", "conclusion"],
    "summarise": ["purpose", "agreement", "between", "overview", "introduction", "scope", "conclusion"],
    "summarize": ["purpose", "agreement", "between", "overview", "introduction", "scope", "conclusion"],
    "overview": ["purpose", "agreement", "between", "introduction", "scope"],
    "parties": ["between", "party", "owner", "tenant", "borrower", "lender", "employer", "company", "name"],
    "party": ["between", "owner", "tenant", "borrower", "lender", "employer", "company"],
    "date": ["dated", "day", "effective", "commence", "start", "due", "deadline", "expiry", "until"],
    "dates": ["dated", "day", "effective", "commence", "start", "due", "deadline", "expiry"],
    "total": ["amount", "sum", "rent", "fee", "charge", "payment", "deposit"],
    "cost": ["fee", "charge", "price", "amount", "payment", "rent", "rs", "rupees"],
    "costs": ["fee", "charge", "price", "amount", "payment", "rent", "rs", "rupees"],
    "price": ["fee", "charge", "amount", "rs", "rupees"],
    "duration": ["term", "period", "months", "years", "tenure", "until", "ending"],
    "long": ["term", "period", "months", "years", "tenure", "duration"],
    "rules": ["shall", "must", "prohibited", "condition", "conditions", "obligations", "use", "only"],
    "rule": ["shall", "must", "prohibited", "condition", "obligations"],
    "allowed": ["permitted", "may", "prohibited", "consent", "only"],
    "say": ["purpose", "agreement", "overview", "introduction", "summary"],
}

# Question words that are stop words on their own but say what kind of answer is wanted
_BROAD = {
    "who": ["party", "parties", "between", "owner", "tenant", "borrower", "lender", "employer", "company", "name"],
    "when": ["date", "dated", "day", "due", "start", "commence", "effective", "expiry", "deadline", "month"],
    "about": ["purpose", "agreement", "between", "overview", "introduction", "scope", "summary"],
    "much": ["amount", "rs", "rupees", "fee", "charge", "cost", "price", "rent", "payment"],
    "many": ["number", "months", "days", "instalments"],
}


def _stem(w: str) -> str:
    for suf in ("ings", "ing", "ies", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    if len(w) > 4 and w.endswith("e"):  # leave/leaves -> leav, notice -> notic
        w = w[:-1]
    return w


def tokens(text: str, expand: bool = False) -> list[str]:
    from app.voice.normalize import translate_terms  # Tamil/Hindi everyday words -> agreement words
    raw = re.findall(r"[a-z]+|\d+", translate_terms(text).lower())
    words = [w for w in raw if w not in _STOP]
    if expand:
        extra = [s for w in words for s in _SYNONYMS.get(w, [])]
        words += extra
    return [_stem(w) for w in words]


def broad_tokens(text: str) -> list[str]:
    """What a broad question word ("who", "when", "how much", "about") asks for."""
    from app.voice.normalize import translate_terms
    raw = re.findall(r"[a-z]+", translate_terms(text).lower())
    return [_stem(x) for w in raw for x in _BROAD.get(w, [])]


class ClauseIndex:
    def __init__(self, doc: IngestedDocument, k1: float = 1.4, b: float = 0.75):
        self.doc = doc
        self.clauses = [c for c in doc.clauses if (c.text or c.title)]
        self.docs = [Counter(tokens(f"{c.title or ''} {c.title or ''} {c.text}")) for c in self.clauses]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df = Counter(t for d in self.docs for t in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def score(self, query: str) -> list[tuple[float, Clause]]:
        own = tokens(query)
        weights = {t: 1.0 for t in own}
        for t in tokens(query, expand=True):
            weights.setdefault(t, 0.5)  # synonyms count, but less than the user's own words
        if len(own) <= 2:  # a short or broad question: its question word says what is wanted
            for t in broad_tokens(query):
                weights.setdefault(t, 0.25)
        out = []
        for c, d, ln in zip(self.clauses, self.docs, self.lens):
            s = 0.0
            for t, w in weights.items():
                if t in d:
                    tf = d[t]
                    s += w * self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * ln / self.avg))
            # an explicit "clause 6.3" in the question is a strong signal
            if re.search(rf"\b(?:clause|section)\s+{re.escape(c.clause_id)}\b", query, re.IGNORECASE):
                s += 50
            out.append((s, c))
        return sorted(out, key=lambda x: -x[0])

    SMALL_CLAUSES = 15
    SMALL_CHARS = 12_000

    @property
    def small(self) -> bool:
        """Short enough to hand over whole: every clause goes to the model with the question."""
        content = [c for c in self.clauses if c.text]
        return len(content) <= self.SMALL_CLAUSES or sum(len(c.text) for c in content) <= self.SMALL_CHARS

    def relevant(self, query: str, k: int = 6, max_total: int = 10) -> list[Clause]:
        """Clauses that match the question, the clauses they refer to, their headings and the preamble.
        When little matches (a broad or oddly worded question), the opening, the main titled sections
        and the best-scoring clauses are added, so the answer is never built on the preamble alone."""
        scored = self.score(query)
        hits = [c for s, c in scored[:k] if s > 0]
        picked: list[Clause] = []

        def add(c):
            if c is not None and c not in picked and len(picked) < max_total:
                picked.append(c)

        pre = self.doc.clause("preamble")
        for c in hits:
            if c.text:
                add(c)
            else:  # a matching heading ("6. TERMINATION AND LOCK-IN") brings in its sub-clauses
                for kid in self.doc.clauses:
                    if kid.parent_id == c.clause_id:
                        add(kid)
        for c in hits:  # "subject to Clause 14" pulls Clause 14 in (G9)
            for ref in c.references:
                add(self.doc.clause(ref))
            if c.parent_id:  # heading gives the topic
                parent = self.doc.clause(c.parent_id)
                if parent is not None and parent.text:
                    add(parent)
        add(pre)
        if len([c for c in picked if c.clause_id != "preamble"]) < 3:
            content = [c for c in self.clauses if c.text and c.clause_id != "preamble"]
            for c in content[:2]:                                   # the opening says what it is
                add(c)
            for c in [c for c in content if c.title and not c.parent_id][:4]:   # the main sections
                add(c)
            for s, c in scored:                                      # then whatever scored best
                if len(picked) >= max(4, min(max_total, 6)):
                    break
                if c.text:
                    add(c)
        order = {c.clause_id: i for i, c in enumerate(self.doc.clauses)}
        return sorted(picked, key=lambda c: order[c.clause_id])

    def retrieve(self, query: str, k: int = 6, max_total: int = 10, pad: bool = True) -> list[Clause]:
        picked = self.relevant(query, k, max_total)
        if pad and self.small:  # short document: nothing is left out
            picked = picked + [c for c in self.clauses if c.text and c not in picked]
        order = {c.clause_id: i for i, c in enumerate(self.doc.clauses)}
        return sorted(picked, key=lambda c: order[c.clause_id])
