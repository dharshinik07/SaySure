"""G6 Personalised risk: "Are you the tenant or the owner? Student or employee?"

The same clause matters differently to different people: a 6-month lock-in is a
big deal for a student tenant and protects an owner. A short role choice
re-scores the rule-based flags with a one-line reason written for that person.
Flags found only by the AI are left as they are.
"""
from __future__ import annotations

import copy
from typing import Optional

from app.analysis.assess import Analysis, top_risks
from app.models.schemas import DocumentType

# document type -> [(role id, label)]
ROLES: dict[DocumentType, list[tuple[str, str]]] = {
    DocumentType.rental: [("tenant", "Tenant"), ("owner", "Owner")],
    DocumentType.employment: [("student", "Student or intern"), ("employee", "Employee")],
    DocumentType.loan: [("borrower", "Borrower"), ("guarantor", "Guarantor")],
}
ROLE_NAMES = {"tenant": "the tenant", "owner": "the owner", "student": "a student or intern",
              "employee": "an employee", "borrower": "the borrower", "guarantor": "the guarantor"}

# (role, rule key) -> (severity, reason written for that person)
ADJUST: dict[tuple[str, str], tuple[str, str]] = {
    ("tenant", "lock_in"): ("red", "As a tenant, moving out before the lock-in ends would cost you money."),
    ("tenant", "forfeit"): ("red", "As a tenant, you could lose part of your deposit."),
    ("tenant", "recovery"): ("amber", "Deductions come out of your deposit."),
    ("tenant", "increase"): ("amber", "Your rent goes up by a fixed percentage."),
    ("tenant", "late_fee"): ("amber", "Paying rent late adds charges for you."),
    ("tenant", "auto_renewal"): ("amber", "It renews by itself, so you must give notice in time to leave."),
    ("owner", "lock_in"): ("green", "This protects you as the owner: the tenant must stay for the minimum period."),
    ("owner", "forfeit"): ("green", "This protects you as the owner if the tenant leaves early."),
    ("owner", "recovery"): ("green", "This lets you, the owner, recover costs from the deposit."),
    ("owner", "increase"): ("green", "Your rent income goes up on renewal."),
    ("owner", "late_fee"): ("green", "This protects you, the owner, against late rent."),
    ("student", "liquidated_damages"): ("red", "As a student, a service bond can tie you down for years or cost you a large amount."),
    ("student", "lock_in"): ("red", "As a student, a minimum period may clash with your studies or plans."),
    ("student", "ip_outside_hours"): ("red", "Your own projects and college work could end up belonging to them."),
    ("student", "recovery"): ("amber", "Money can be recovered from your stipend."),
    ("employee", "recovery"): ("amber", "Money can be recovered from your salary."),
    ("borrower", "personal_guarantee"): ("red", "Someone you know becomes responsible if you cannot repay."),
    ("borrower", "unilateral_change"): ("red", "Your interest, and so your EMI, can go up without your agreement."),
    ("borrower", "recall"): ("red", "Missing payments can make the whole loan due at once."),
    ("borrower", "prepayment"): ("amber", "Paying off early costs you extra."),
    ("guarantor", "personal_guarantee"): ("red", "As the guarantor, you would have to pay the full loan if the borrower does not."),
    ("guarantor", "recall"): ("red", "As the guarantor, you could be asked to pay everything at once."),
    ("guarantor", "hypothecation"): ("amber", "The borrower's goods are pledged, but you are still personally responsible."),
}
_RANK = {"red": 3, "amber": 2, "green": 1}


def roles_for(dtype: DocumentType) -> list[dict]:
    return [{"id": r, "label": label} for r, label in ROLES.get(dtype, [])]


def personalise(base: Analysis, role: Optional[str]) -> Analysis:
    a = copy.deepcopy(base)
    if not role:
        return a
    for f in a.flags:
        hits = [ADJUST[(role, k)] for k in f.rules if (role, k) in ADJUST]
        if not hits:
            continue
        # the most serious reading for this person wins
        sev, reason = max(hits, key=lambda h: _RANK[h[0]])
        f.severity, f.reason, f.personal = sev, reason, True
        if sev == "green":
            f.escalate = False
    a.top_risks = top_risks(a.flags)
    return a
