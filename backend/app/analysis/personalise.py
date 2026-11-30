"""G6 Personalised risk: "Are you the tenant or the owner? Student or employee?"

The same clause matters differently to different people: a 6-month lock-in is a
big deal for a student tenant and protects an owner. A short role choice
re-scores the flags with a one-line reason written for that person. Flags the AI found are
re-scored too: each carries the topics its clause is about (lock-in, deposit, data...).
Every agreement type has roles; reports and other non-agreements have none.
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
    DocumentType.insurance: [("policyholder", "Policyholder"), ("nominee", "Nominee")],
    DocumentType.terms_of_service: [("user", "User or customer"), ("business", "Business or provider")],
    DocumentType.other: [("user", "Person signing"), ("business", "Business or provider")],
}
ROLE_NAMES = {"tenant": "the tenant", "owner": "the owner", "student": "a student or intern",
              "employee": "an employee", "borrower": "the borrower", "guarantor": "the guarantor",
              "policyholder": "the policyholder", "nominee": "the nominee",
              "user": "the person signing", "business": "the business or provider"}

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
    ("tenant", "arbitration"): ("amber", "If you and the owner disagree, this decides where and how it is settled."),
    ("tenant", "indemnity"): ("amber", "You could have to cover the owner's losses or costs."),
    ("owner", "auto_renewal"): ("amber", "It renews by itself, so give notice in time if you want the room back."),
    ("owner", "arbitration"): ("green", "Disputes go to a process the agreement fixes in advance."),
    ("employee", "liquidated_damages"): ("red", "Leaving before the bond period ends could cost you a large amount."),
    ("employee", "lock_in"): ("amber", "You must stay for a minimum period."),
    ("employee", "ip_outside_hours"): ("red", "Work you do in your own time could belong to the employer."),
    ("employee", "arbitration"): ("amber", "Disputes with the employer go to a fixed place or process."),
    ("student", "arbitration"): ("amber", "Disputes go to a fixed place or process, which may be far from you."),
    ("borrower", "late_fee"): ("amber", "Late instalments add penal interest for you."),
    ("borrower", "hypothecation"): ("amber", "Your goods or stock are pledged: the lender can take them if you default."),
    ("borrower", "arbitration"): ("amber", "Disputes with the lender go to a fixed place or process."),
    ("guarantor", "unilateral_change"): ("red", "The lender can change the loan terms, and you still guarantee all of it."),
    ("guarantor", "late_fee"): ("amber", "Penal interest on missed instalments adds to what you may have to pay."),
    ("guarantor", "prepayment"): ("green", "This is a charge for the borrower, not you."),
    ("policyholder", "unilateral_change"): ("red", "The insurer can change the terms or premium without asking you."),
    ("policyholder", "waiver"): ("red", "You give up a right you might need when you claim."),
    ("policyholder", "auto_renewal"): ("amber", "The policy renews and the premium is charged by itself unless you stop it."),
    ("policyholder", "recovery"): ("amber", "Money can be deducted from what the insurer pays you."),
    ("policyholder", "data_sharing"): ("amber", "Your personal and health information can be shared."),
    ("policyholder", "arbitration"): ("amber", "Claim disputes go to a fixed process before any court."),
    ("policyholder", "late_fee"): ("amber", "A late premium can cost you extra or stop your cover."),
    ("nominee", "waiver"): ("red", "A right you would need to make a claim may have been given up."),
    ("nominee", "arbitration"): ("amber", "If a claim is refused, this decides how you can challenge it."),
    ("nominee", "recovery"): ("amber", "Deductions reduce what you would receive."),
    ("nominee", "auto_renewal"): ("green", "Automatic renewal keeps the cover, and your benefit, running."),
    ("user", "data_sharing"): ("red", "Your personal data can be shared with others."),
    ("user", "unilateral_change"): ("red", "They can change the terms or price without your agreement."),
    ("user", "waiver"): ("red", "You give up a right, such as going to court or a class action."),
    ("user", "indemnity"): ("red", "You could have to pay their costs or losses."),
    ("user", "auto_renewal"): ("amber", "It renews and charges you again unless you cancel in time."),
    ("user", "arbitration"): ("amber", "Disputes go to their chosen process or city."),
    ("user", "late_fee"): ("amber", "Paying late costs you extra."),
    ("user", "forfeit"): ("red", "You could lose money you have already paid."),
    ("user", "lock_in"): ("amber", "You are tied in for a minimum period."),
    ("business", "data_sharing"): ("amber", "You must handle customers' data as promised here, or you are exposed."),
    ("business", "unilateral_change"): ("green", "This gives you, the provider, room to change terms."),
    ("business", "waiver"): ("green", "This limits claims against you."),
    ("business", "indemnity"): ("green", "This protects you: the customer covers certain losses."),
    ("business", "auto_renewal"): ("green", "Renewals keep the customer without a new sign-up."),
    ("business", "arbitration"): ("green", "Disputes go to the process you chose."),
    ("business", "late_fee"): ("green", "This protects you against late payment."),
}
_RANK = {"red": 3, "amber": 2, "green": 1}


def role_name(role: str) -> str:
    return ROLE_NAMES.get(role, role)


def roles_for(dtype: DocumentType, agreement: bool = True) -> list[dict]:
    """The sides a person can be on in this kind of agreement (none for reports, letters...)."""
    if not agreement:
        return []
    return [{"id": r, "label": label} for r, label in ROLES.get(dtype, ROLES[DocumentType.other])]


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


def role_summary(analysis: Analysis, role: Optional[str], doc, lang: str = "en") -> Optional[str]:
    """One spoken line for the briefing: who they are, and what matters most for them."""
    if not role:
        return None
    from app import i18n
    name = i18n.ROLE_NAMES.get(role, {}).get(i18n.norm(lang)) or ROLE_NAMES.get(role, role)
    top = analysis.top_risks[:1]
    if not top:
        return i18n.t("role_summary_none", lang, role=name)
    f = top[0]
    c = doc.clause(f.clause)
    ref = (c.ref if i18n.norm(lang) == "en" else i18n.ref(c, lang)) if c is not None else f.clause
    n = len(analysis.top_risks)
    return i18n.t("role_summary", lang, role=name, n=n, ref=ref, reason=i18n.reason(f.reason, lang))
