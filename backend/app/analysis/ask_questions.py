"""V3 negotiation helper: questions the user could ask the other party about a
flagged clause. Questions only, never advice on whether to sign."""
from __future__ import annotations

QUESTIONS: dict[str, list[str]] = {
    "lock_in": ["Can the lock-in period be shorter?", "What exactly do I pay if I need to leave early for a genuine reason?"],
    "forfeit": ["How much exactly would be kept, and can it be capped?", "Can this be reduced if I give enough notice?"],
    "liquidated_damages": ["Can the bond amount or period be reduced?", "Does the amount reduce for each month I have already served?"],
    "auto_renewal": ["Can it end automatically instead of renewing?", "When exactly must I give notice so it does not renew?"],
    "late_fee": ["Is there a grace period before the late fee starts?", "Is there a maximum late fee?"],
    "increase": ["Can the increase on renewal be lower or fixed in advance?"],
    "prepayment": ["Can the prepayment charge be waived or reduced?"],
    "recovery": ["Can you list in writing what can be deducted, with amounts?", "Will I get receipts for any deduction?"],
    "personal_guarantee": ["Is a guarantor really required?", "Can the guarantee be limited to a fixed amount or time?"],
    "unilateral_change": ["Can changes need my written agreement first?", "How much notice will I get before a change?"],
    "ip_outside_hours": ["Can this cover only work done for you, during work hours or with your equipment?"],
    "waiver": ["Can this waiver be removed?"],
    "property_transfer": ["Can you explain exactly what property is being transferred and when?"],
    "hypothecation": ["What happens to the pledged goods if I repay on time?"],
    "recall": ["How much warning will I get before the whole amount is demanded?"],
    "arbitration": ["Where would a dispute be heard, and who pays the costs?"],
    "data_sharing": ["Who exactly will my data be shared with, and can I opt out?"],
    "indemnity": ["Can the indemnity be limited to losses I directly caused?"],
}
GENERIC = "Could you explain what this clause would mean for me, with an example?"


def questions_for(rule_keys: list[str], limit: int = 2) -> list[str]:
    out: list[str] = []
    for k in rule_keys:
        for q in QUESTIONS.get(k, []):
            if q not in out:
                out.append(q)
    return (out or [GENERIC])[:limit]
