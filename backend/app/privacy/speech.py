"""Never read sensitive identifiers aloud (Appendix B PRIVACY), even when quoting
the document in basic mode. The screen still shows the document's own text."""
from __future__ import annotations

import re

from app.privacy.pii import _PATTERNS

_SPOKEN = {"EMAIL": "an email address", "PAN": "a PAN number", "IFSC": "a bank code", "AADHAAR": "an Aadhaar number",
           "PHONE": "a phone number", "ACCOUNT": "an account number"}


def speakable(text: str) -> str:
    for label, pat in _PATTERNS:
        text = pat.sub(_SPOKEN[label], text)
    return text
