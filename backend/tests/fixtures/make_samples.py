"""Generate 3 fictional sample agreements (+ a scanned copy) for tests.

Run: python tests/fixtures/make_samples.py   (from backend/)
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).parent

RENTAL = [
    ("h", "RESIDENTIAL RENTAL AGREEMENT"),
    ("p", "This Rental Agreement is made on 1 June 2026 at Chennai between Mr. R. Senthil Kumar (the Owner) and Ms. Priya Raman (the Tenant)."),
    ("p", "1. PREMISES"),
    ("p", "1.1 The Owner lets the single room on the first floor of No. 14, 3rd Cross Street, Velachery, Chennai 600042 to the Tenant."),
    ("p", "1.2 The Tenant shall use the premises only for residence."),
    ("p", "2. TERM"),
    ("p", "2.1 This agreement is for 11 months starting 1 June 2026 and ending 30 April 2027, subject to Clause 6."),
    ("p", "2.2 The agreement renews automatically for another 11 months unless either party gives notice under Clause 6.1."),
    ("p", "3. RENT"),
    ("p", "3.1 The Tenant shall pay a monthly rent of Rs. 12,500 on or before the 5th of every month."),
    ("p", "3.2 A late fee of Rs. 200 per day applies after the 5th."),
    ("p", "3.3 Rent increases by 10% on renewal."),
    ("b", None),
    ("p", "4. SECURITY DEPOSIT"),
    ("p", "4.1 The Tenant has paid a refundable deposit of Rs. 50,000."),
    ("p", "4.2 The Owner will return the deposit within 30 days of the Tenant leaving, after deductions under Clause 5 and Clause 6.3."),
    ("p", "5. MAINTENANCE"),
    ("p", "5.1 The Tenant shall pay a maintenance charge of Rs. 1,000 per month."),
    ("p", "5.2 On leaving, the Tenant shall hand over:"),
    ("p", "1. all keys of the room;"),
    ("p", "2. the gate access card;"),
    ("p", "3. paid electricity bills up to the last month."),
    ("p", "6. TERMINATION AND LOCK-IN"),
    ("p", "6.1 Either party may end this agreement by giving two months' written notice."),
    ("p", "6.2 There is a lock-in period of 6 months from the start date."),
    ("p", "6.3 If the Tenant leaves during the lock-in period, the Tenant forfeits two months' rent from the deposit."),
    ("b", None),
    ("p", "7. DISPUTES"),
    ("p", "7.1 Any dispute shall be settled by arbitration in Chennai, and the courts of Chennai alone shall have jurisdiction, as provided in Clause 9."),
    ("p", "Signed by the Owner and the Tenant in the presence of two witnesses."),
]

OFFER = [
    ("h", "INTERNSHIP OFFER LETTER"),
    ("p", "Date: 10 May 2026. To: Ms. Priya Raman. From: Brightline Software Pvt. Ltd., Bengaluru."),
    ("p", "We are pleased to offer you an internship on the terms below."),
    ("p", "Clause 1 - Position"),
    ("p", "You will join as a Software Engineering Intern starting 1 July 2026 for 6 months."),
    ("p", "Clause 2 - Stipend"),
    ("p", "You will receive a monthly stipend of Rs. 25,000, paid on the last working day of each month."),
    ("p", "Clause 3 - Service Bond"),
    ("p", "If you accept a full-time offer, you agree to serve the Company for 24 months. If you leave before that, you shall pay Rs. 1,50,000 as liquidated damages, subject to Clause 5."),
    ("p", "Clause 4 - Confidentiality and IP"),
    ("p", "All work, code and ideas you create during the internship, including outside office hours, belong to the Company."),
    ("p", "Clause 5 - Notice Period"),
    ("p", "Either side may end the internship with 30 days' notice. If you do not serve the notice period, the stipend for the unserved days will be recovered."),
    ("p", "Please sign and return a copy to accept this offer."),
]

LOAN = [
    ("h", "BUSINESS LOAN AGREEMENT"),
    ("p", "This agreement is between Sri Lakshmi Finance Ltd. (the Lender) and Mr. K. Murugan, proprietor of Murugan Stores, Madurai (the Borrower)."),
    ("p", "Section 1: Loan Amount"),
    ("p", "The Lender agrees to lend Rs. 5,00,000 to the Borrower for working capital."),
    ("p", "Section 2: Interest"),
    ("p", "2.1 Interest is charged at 18% per year on a reducing balance."),
    ("p", "2.2 The Lender may revise the interest rate at any time with 15 days' notice."),
    ("p", "Section 3: Repayment"),
    ("p", "3.1 The Borrower shall repay in 36 monthly instalments of Rs. 18,076 due on the 10th of each month."),
    ("p", "3.2 A penal interest of 2% per month applies on any overdue instalment."),
    ("b", None),
    ("p", "Section 4: Prepayment"),
    ("p", "Prepayment within the first 12 months attracts a charge of 4% of the outstanding amount."),
    ("p", "Section 5: Personal Guarantee"),
    ("p", "Mrs. M. Selvi, spouse of the Borrower, personally guarantees repayment and is liable for the full outstanding amount if the Borrower defaults under Section 3."),
    ("p", "Section 6: Security"),
    ("p", "The stock and equipment of Murugan Stores are hypothecated to the Lender."),
    ("p", "Section 7: Default"),
    ("p", "If two instalments are missed, the Lender may recall the entire loan and enforce Section 5 and Section 6."),
]


# Version 2 of the rental agreement, for "compare two versions"
RENTAL_V2 = [x for x in RENTAL]
RENTAL_V2 = [(k, t.replace("Rs. 12,500", "Rs. 14,000") if t else t) for k, t in RENTAL_V2]
RENTAL_V2 = [(k, t.replace("lock-in period of 6 months", "lock-in period of 9 months") if t else t) for k, t in RENTAL_V2]
RENTAL_V2 = [(k, t.replace("forfeits two months' rent", "forfeits three months' rent") if t else t) for k, t in RENTAL_V2]
RENTAL_V2 = [x for x in RENTAL_V2 if not (x[1] or "").startswith("3.3 ")]
_i = RENTAL_V2.index(("p", "7.1 Any dispute shall be settled by arbitration in Chennai, and the courts of Chennai alone shall have jurisdiction, as provided in Clause 9."))
RENTAL_V2.insert(_i + 1, ("p", "7.2 The Tenant shall not keep pets in the premises without the Owner's written permission."))

REPORT = [
    ("h", "Literature Survey: Mobile Health Record Companion for ASHA Workers in Low-Internet Areas"),
    ("p", "<b>Introduction</b>"),
    ("p", "Accredited Social Health Activists (ASHA workers) visit households to record pregnancies, immunisations and illnesses. Most records are kept in paper registers and later copied into government portals, which takes time and causes errors."),
    ("p", "<b>Problem Statement:</b> ASHA workers in villages with weak mobile signal cannot update health records during home visits. Data is entered days later, and some visits are never recorded."),
    ("p", "<b>Existing Solutions</b>"),
    ("p", "• Government portals need a stable internet connection and long forms."),
    ("p", "• Some pilot apps work offline but are only in English and need typing."),
    ("p", "• Paper registers are reliable but cannot send alerts for missed vaccinations."),
    ("b", None),
    ("p", "<b>Research Gaps</b>"),
    ("p", "Few tools let workers record a visit by speaking in their own language. Syncing records when the signal returns is rarely tested in the field. No study measured how long a visit record takes on paper versus a phone."),
    ("p", "<b>Proposed Approach</b>"),
    ("p", "A voice-first mobile app that records visits offline in Hindi or Tamil, reads the entry back for confirmation, and syncs to the portal when the network returns. Reminders for due vaccinations are generated on the phone."),
    ("b", None),
    ("p", "<b>Expected Impact</b>"),
    ("p", "Visit records could be completed during the visit instead of days later. Missed vaccinations could be flagged within a week. Workers would spend less time copying registers."),
    ("p", "<b>Conclusion</b>"),
    ("p", "Offline, voice-first record keeping fits how ASHA workers already work and could reduce errors and delays. A field pilot in two districts is the next step."),
]


def build(path: Path, items) -> None:
    styles = getSampleStyleSheet()
    story = []
    for kind, text in items:
        if kind == "b":
            story.append(PageBreak())
        elif kind == "h":
            story += [Paragraph(text, styles["Title"]), Spacer(1, 12)]
        else:
            story += [Paragraph(text, styles["BodyText"]), Spacer(1, 4)]

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawCentredString(A4[0] / 2, 20, f"Page {doc.page}")

    SimpleDocTemplate(str(path), pagesize=A4).build(story, onFirstPage=footer, onLaterPages=footer)


def build_scanned(src: Path, dst: Path) -> None:
    """Rasterise a PDF so it has no text layer, like a scan."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(src))
    images = [pdf[i].render(scale=200 / 72).to_pil().convert("RGB") for i in range(len(pdf))]
    images[0].save(dst, save_all=True, append_images=images[1:], resolution=200)


def build_project_report(path: Path) -> None:
    """A student project report as people really upload it: PDF properties pasted onto the title page,
    no full stops on the cover, numbered sections after. Names are fictional."""
    from reportlab.pdfgen import canvas as rl_canvas
    c = rl_canvas.Canvas(str(path), pagesize=A4)

    def page(lines):
        y = 800
        for text, size, bold in lines:
            c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
            c.drawString(60, y, text)
            y -= size + 8
        c.showPage()
    page([("Document Properties", 11, True), ("File Type & Size: APPLICATION/PDF 412 KB", 10, False),
          ("Software used to create the file: Microsoft Word for Microsoft 365", 10, False),
          ("Submission Date: Nov 28, 2026", 10, False), ("Pages: 4", 10, False),
          ("SMART IRRIGATION USING IOT SENSORS", 16, True), ("A Project Report", 12, False), ("Submitted by", 11, False),
          ("A. Kavya", 11, True), ("Department of Information Technology", 11, False),
          ("Greenfield Institute of Technology", 11, False), ("Madurai", 11, False), ("NOVEMBER 2026", 12, True)])
    page([("1. Introduction", 13, True),
          ("Farmers in Tamil Nadu often water fields on a fixed schedule, which wastes water when the soil is", 10, False),
          ("already moist. This project measures soil moisture and switches the pump only when needed.", 10, False),
          ("2. Problem Statement", 13, True),
          ("Manual irrigation uses about 30 percent more water than the crop needs. Pumps are left running", 10, False),
          ("and electricity bills rise during the dry season.", 10, False),
          ("3. Proposed System", 13, True),
          ("Soil moisture sensors send readings every 10 minutes to an ESP32 controller. The controller turns", 10, False),
          ("the pump on below 35 percent moisture and off above 60 percent. A mobile app shows the readings.", 10, False)])
    page([("4. Results", 13, True),
          ("In a four week trial on a half acre plot, water use fell by 28 percent and the crop yield stayed", 10, False),
          ("the same. The total hardware cost was Rs. 4,200 per plot.", 10, False),
          ("5. Conclusion", 13, True),
          ("Sensor based irrigation saves water and power at a low cost. A larger trial across three villages", 10, False),
          ("is planned for the next season.", 10, False)])
    c.save()


if __name__ == "__main__":
    build(OUT / "rental_agreement.pdf", RENTAL)
    build(OUT / "internship_offer.pdf", OFFER)
    build(OUT / "business_loan.pdf", LOAN)
    build(OUT / "unnumbered_report.pdf", REPORT)
    build(OUT / "rental_agreement_v2.pdf", RENTAL_V2)
    build_scanned(OUT / "rental_agreement.pdf", OUT / "rental_agreement_scanned.pdf")
    build_project_report(OUT.parents[2] / "frontend" / "samples" / "project_report.pdf")
    print("Samples written to", OUT)
