"""What kind of document is this? Agreement, or report, letter, notice, proposal, resume...

Agreements get the agreement treatment (parties, payments, obligations, risk checks). Everything else
gets an explainer (what it is, its main point, the key point of each section, key numbers, actions),
and is never given contract risk flags or called "clauses". Decided from structure as well as words:
a blueprint that mentions rent and deposits is still a report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.schemas import IngestedDocument

_GENRES = [
    # (kind, label, heading/phrase patterns)
    ("research paper", "a research paper", r"\babstract\b|\bmethodology\b|\bmethods\b|\breferences\b|\bliterature review\b|\bresults\b|\bdiscussion\b|\bet al\.?"),
    ("report", "a report", r"executive summary|\bfindings\b|\brecommendations?\b|\bconclusions?\b|\bbackground\b|\banalysis\b|\bkey insights?\b|\boverview\b"),
    ("proposal", "a proposal or plan", r"\bproposal\b|\bproposed\b|\bobjectives?\b|\bscope\b|\broadmap\b|\bmilestones?\b|\bdeliverables?\b|\bblueprint\b|\bbudget\b|\btimeline\b|\bphases?\b"),
    ("resume", "a resume", r"\bcurriculum vitae\b|\bresume\b|\beducation\b|\bwork experience\b|\bskills\b|\bcertifications?\b|\bprojects\b|\bcareer objective\b"),
    ("letter", "a letter", r"^\s*dear\b|\byours (?:sincerely|faithfully|truly)\b|\bregards\b|\bsubject:"),
    ("notice", "a notice or circular", r"\bnotice is hereby\b|\bcircular\b|\ball concerned\b|\bit is hereby informed\b|\bnotification\b"),
    ("invoice", "an invoice or bill", r"\binvoice\b|\bbill to\b|\bamount due\b|\bgstin\b|\bsubtotal\b|\btotal payable\b|\bdue date\b"),
    ("statement", "an account statement", r"\baccount statement\b|\bopening balance\b|\bclosing balance\b|\btransaction\b"),
    ("medical", "a medical document", r"\bdiagnosis\b|\bprescription\b|\bpatient\b|\bdosage\b|\bmg\b|\bclinical\b|\bsymptoms?\b"),
    ("manual", "a guide or manual", r"\bhow to\b|\bstep \d\b|\binstructions?\b|\binstall\w*\b|\btroubleshoot\w*\b|\buser guide\b"),
    ("minutes", "meeting minutes", r"\bminutes of\b|\battendees\b|\bagenda\b|\baction items?\b"),
    ("policy", "a policy document", r"\bpolicy\b|\bapplicability\b|\bprocedure\b|\bcompliance\b|\bguidelines?\b"),
    ("academic", "course material", r"\bsyllabus\b|\bcourse outcomes?\b|\bcredits\b|\bunit [ivx\d]+\b|\bsemester\b"),
]

# What a document calls itself on its cover ("A Project Report", "Research Paper", "Minutes of the meeting")
# beats counting headings: a project report has "Results" and "Conclusion" too, but it is still a report.
_SELF_NAMED = [
    ("research paper", re.compile(r"^\s*(?:a\s+)?research (?:paper|article)\s*$", re.I | re.M)),
    ("report", re.compile(r"^\s*(?:a|an|the)?\s*(?:[a-z]+\s+){0,2}report\s*$", re.I | re.M)),
    ("proposal", re.compile(r"^\s*(?:a|the)?\s*(?:[a-z]+\s+){0,2}proposal\s*$", re.I | re.M)),
    ("minutes", re.compile(r"^\s*minutes of (?:the )?[\w ]{0,40}meeting\b", re.I | re.M)),
    ("resume", re.compile(r"^\s*(?:resume|résumé|curriculum vitae)\s*$", re.I | re.M)),
    ("invoice", re.compile(r"^\s*(?:tax\s+)?invoice\s*$", re.I | re.M)),
]

_PARTY_DEF = re.compile(r"\((?:the |hereinafter[^)]*)?\"?(?:Owner|Landlord|Tenant|Lessor|Lessee|Licensor|Licensee|Borrower|Lender|"
                        r"Guarantor|Employer|Employee|Company|Candidate|Intern|Insured|Insurer|Policyholder|Vendor|Client|"
                        r"Buyer|Seller|Service Provider|Customer|First Party|Second Party|Party)\"?\)", re.I)
_AGREEMENT_TITLE = re.compile(r"\b(this (?:rental |rent |lease |loan |service |employment |licen[cs]e )?(?:agreement|deed|contract|"
                              r"memorandum of understanding)|leave and licen[cs]e|terms (?:of service|of use|and conditions)|"
                              r"offer (?:letter|of (?:employment|internship))|we are pleased to offer|policy schedule|"
                              r"loan agreement|rental agreement|lease agreement|non-disclosure agreement|you agree to)\b", re.I)
_OBLIGATION = re.compile(r"\b(shall|must|agrees? to|undertakes? to|is liable|will be liable|is required to|binding)\b", re.I)
# terms of service and app policies speak to "you" and say what "we may" do, often without named parties
_TOS = re.compile(r"\b(we may|you agree|by using|your (?:plan|account|subscription|personal data|data)|renews? automatically|"
                  r"auto-renew\w*|cancel (?:at any time|anytime)|refund policy|privacy policy|terms of (?:service|use)|"
                  r"we (?:will|may) (?:share|collect|charge|renew|terminate|suspend))\b", re.I)
_SIGN = re.compile(r"\b(in witness whereof|signed (?:by|and delivered)|signature of|witness(?:es)?:|accepted and agreed|"
                   r"sign and return|for and on behalf of)\b", re.I)
_REPORT_HEADINGS = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(executive summary|abstract|introduction|methodology|methods|"
                              r"findings|results|discussion|conclusions?|recommendations?|references|bibliography|appendix|"
                              r"table of contents|contents|background|problem (?:definition|statement)|objectives?|"
                              r"evaluation(?: plan)?|roadmap|literature review|scope|risks and mitigations|"
                              r"next steps|acknowledg\w*)\b", re.I | re.M)


@dataclass
class Genre:
    is_agreement: bool
    kind: str            # "agreement" or one of _GENRES
    label: str           # "a report", "an agreement"...
    score: int
    title: str = ""
    reasons: list[str] = field(default_factory=list)


_CACHE: dict[int, tuple[IngestedDocument, Genre]] = {}


_FIELD_LINE = re.compile(r"^[A-Z][\w &/.]{1,40}:\s*(?=.*\d)|^(?:[\w ]*\b(?:date|name|roll|reg(?:ister)?|no|number|type|size|"
                         r"pages?|author|by|course|class|semester|guide|email|phone)\b)\s*:", re.I)


def _title(doc: IngestedDocument) -> str:
    from app.qa.noise import is_noise
    # skip PDF properties and labelled fields ("Submission Date: ...") pasted above the real title
    lines = [ln.strip() for ln in (doc.pages[0].text if doc.pages else "").splitlines()[:24]
             if ln.strip() and not is_noise(ln) and not _FIELD_LINE.match(ln.strip())]
    lines = lines[:8]
    for i, line in enumerate(lines):
        if 3 <= len(line) <= 120 and not re.match(r"^(page \d|\d+$)", line, re.I):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            # a title broken over two lines: "... Gaps and" + "Build Blueprint"
            if nxt and (re.search(r"\b(and|of|for|the|to|in|on|&|-|–)$", line, re.I) or line.endswith(",")) and len(nxt) <= 80:
                line = f"{line} {nxt}"
            return line.rstrip(".:")
    return ""


def detect(doc: IngestedDocument) -> Genre:
    hit = _CACHE.get(id(doc))
    if hit is not None and hit[0] is doc:
        return hit[1]
    text = "\n".join(p.text for p in doc.pages)
    head = "\n".join(p.text for p in doc.pages[:2])[:6000]
    words = max(1, len(text.split()))
    score, why = 0, []
    parties = len(_PARTY_DEF.findall(head))
    if parties:
        score += min(6, 3 * parties); why.append(f"{parties} defined parties")
    if _AGREEMENT_TITLE.search(head[:2500]):
        score += 3; why.append("agreement wording at the start")
    if re.search(r"\bbetween\b.{0,200}\band\b", head[:2500], re.I | re.S):
        score += 1; why.append("'between ... and ...'")
    density = len(_OBLIGATION.findall(text)) * 1000 / words
    if density >= 6:
        score += 3; why.append("many obligations")
    elif density >= 3:
        score += 2; why.append("obligations")
    tos = {m.group(1).lower() for m in _TOS.finditer(text)}
    if len(tos) >= 3:
        score += 5; why.append("terms-of-service wording")
    elif len(tos) == 2:
        score += 3; why.append("terms-of-service wording")
    if _SIGN.search(text):
        score += 2; why.append("signature block")
    report_heads = {m.group(1).lower() for m in _REPORT_HEADINGS.finditer(text)}
    if report_heads:
        score -= min(8, 2 * len(report_heads)); why.append(f"report headings: {', '.join(sorted(report_heads)[:4])}")
    is_agreement = score >= 5
    if is_agreement:
        g = Genre(True, "agreement", "an agreement", score, _title(doc), why)
    else:
        best, best_n = ("document", "a document"), 0
        low = text.lower()
        for kind, label, pat in _GENRES:
            n = len(re.findall(pat, low, re.M))
            if n > best_n:
                best, best_n = (kind, label), n
        cover = (doc.pages[0].text if doc.pages else "")[:1500]
        labels = {k: lbl for k, lbl, _ in _GENRES}
        for kind, pat in _SELF_NAMED:
            if pat.search(cover):
                best = (kind, labels[kind]); why.append(f"calls itself {labels[kind]}")
                break
        g = Genre(False, best[0], best[1], score, _title(doc), why)
    if len(_CACHE) > 64:
        _CACHE.clear()
    _CACHE[id(doc)] = (doc, g)
    return g


def is_agreement(doc: IngestedDocument) -> bool:
    return detect(doc).is_agreement
