"""Start the real SaySure app with the scripted TEST provider (no OpenAI calls).
TEST USE ONLY: lets the browser tests exercise AI screens offline.
Usage (from backend/): python -m tests.e2e.stub_server 8766"""
import sys

import uvicorn

from app.llm import set_provider
from app.main import app
from tests.stub_provider import ScriptedProvider
from tests.test_analysis import _rental_extraction


def answer(system, user, schema):
    q = user.rsplit("QUESTION:", 1)[-1].lower()
    if "security deposit" in q:
        return {"not_found": False, "follow_up": None, "clarify": None, "claims": [
            {"text": "You have paid a refundable security deposit of Rs. 50,000.", "source_clause": "4.1"}]}
    if "deposit" in q and "how much" in q:
        return {"not_found": False, "claims": [], "follow_up": None, "clarify": {
            "question": "Do you mean the security deposit, or what is deducted from it?",
            "options": ["How much is the security deposit?", "What can be deducted from my deposit?"]}}
    if "leave" in q:
        return {"not_found": False, "follow_up": "Want me to explain the notice period too?", "claims": [
            {"text": "If you leave during the lock-in period, you forfeit two months' rent from the deposit.", "source_clause": "6.3"},
            {"text": "The lock-in period is 6 months from the start date.", "source_clause": "6.2"},
            {"text": "That means you pay Rs. 25,000.", "source_clause": "6.3"},  # computed -> verification must drop it
        ]}
    return {"not_found": True, "claims": [], "follow_up": None}


def verify(system, user, schema):
    return {"verdicts": [{"index": i, "supported": True, "reason": "stated"} for i in range(user.count("CLAIM:"))]}


BRIEFING = {
    "what_it_is": [{"text": "This is an 11-month rental agreement for a room in Velachery, Chennai.", "source_clause": "2.1"}],
    "pay": [{"text": "You pay rent of Rs. 12,500 by the 5th of every month.", "source_clause": "3.1"},
            {"text": "You also pay Rs. 1,000 a month for maintenance.", "source_clause": "5.1"}],
    "must_do": [{"text": "You can use the room only to live in.", "source_clause": "1.2"}],
    "how_it_ends": [{"text": "Either side can end it with two months' written notice.", "source_clause": "6.1"}],
}

provider = ScriptedProvider({
    "agreement_extraction": _rental_extraction(),
    "briefing": BRIEFING,
    "cited_answer": answer,
    "claim_verification": verify,
}, transcript="If I leave after 4 months do I lose ₹25,000?")

if __name__ == "__main__":
    set_provider(provider)
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1] if len(sys.argv) > 1 else 8766), log_level="warning")
