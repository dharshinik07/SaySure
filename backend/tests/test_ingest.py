"""Step 2 tests: ingestion and clause segmentation on 3 sample documents."""
from pathlib import Path

import pytest

from app.ingest.pipeline import ingest
from app.ingest.segment import find_references, segment
from app.models.schemas import PageText
from tests.ocr_marks import requires_tesseract

FIX = Path(__file__).parent / "fixtures"


def load(name: str):
    path = FIX / name
    if not path.exists():
        pytest.skip(f"{name} missing: run python tests/fixtures/make_samples.py")
    return ingest(name, path.read_bytes())


# --- Rental agreement (Priya, Chennai PG) --------------------------------

def test_rental_clause_ids_in_order():
    doc = load("rental_agreement.pdf")
    ids = [c.clause_id for c in doc.clauses]
    assert ids == [
        "preamble", "1", "1.1", "1.2", "2", "2.1", "2.2", "3", "3.1", "3.2", "3.3",
        "4", "4.1", "4.2", "5", "5.1", "5.2", "6", "6.1", "6.2", "6.3", "7", "7.1", "signatures",
    ]
    assert doc.clause("signatures").citation == "Signatures, page 3"
    assert "Signed by" not in doc.clause("7.1").text   # signature line not glued onto the last clause
    assert not doc.used_ocr


def test_rental_wrapped_reference_line_is_not_a_heading():
    doc = load("rental_agreement.pdf")
    c42 = doc.clause("4.2")
    assert "Clause 5 and Clause 6.3" in c42.text
    assert set(c42.references) == {"5", "6.3"}
    assert doc.clause("5").title == "MAINTENANCE"


def test_rental_pages_and_parents():
    doc = load("rental_agreement.pdf")
    assert doc.page_count == 3
    assert doc.clause("3.1").page_start == 1
    assert doc.clause("6.3").page_start == 2
    assert doc.clause("7.1").page_start == 3
    assert doc.clause("6.3").parent_id == "6"
    assert doc.clause("6.3").citation == "Clause 6.3, page 2"


def test_rental_numbered_list_stays_inside_clause():
    doc = load("rental_agreement.pdf")
    c52 = doc.clause("5.2")
    assert "all keys" in c52.text and "electricity bills" in c52.text


def test_rental_cross_reference_graph():
    doc = load("rental_agreement.pdf")
    assert doc.clause("2.1").references == ["6"]
    assert doc.clause("2.2").references == ["6.1"]
    pulled = [c.clause_id for c in doc.with_references("4.2")]
    assert pulled == ["4.2", "5", "6.3"]


def test_rental_missing_reference_is_flagged():
    doc = load("rental_agreement.pdf")
    assert doc.clause("7.1").unresolved_references == ["9"]
    assert any("Clause 9" in w for w in doc.warnings)


def test_numbers_survive_extraction():
    doc = load("rental_agreement.pdf")
    assert "Rs. 12,500" in doc.clause("3.1").text
    assert "Rs. 50,000" in doc.clause("4.1").text


# --- Internship offer ("Clause N - Title" style) --------------------------

def test_offer_keyword_headings():
    doc = load("internship_offer.pdf")
    assert [c.clause_id for c in doc.clauses] == ["preamble", "1", "2", "3", "4", "5", "signatures"]
    assert doc.clause("3").title == "Service Bond"
    assert "1,50,000" in doc.clause("3").text
    assert doc.clause("3").references == ["5"]
    assert "Priya Raman" in doc.clause("preamble").text


# --- Business loan ("Section N: Title" style, multi-page) ------------------

def test_loan_sections_and_references():
    doc = load("business_loan.pdf")
    ids = [c.clause_id for c in doc.clauses]
    assert ids == ["preamble", "1", "2", "2.1", "2.2", "3", "3.1", "3.2", "4", "5", "6", "7"]
    assert doc.clause("5").title == "Personal Guarantee"
    assert doc.clause("7").references == ["5", "6"]
    assert doc.clause("5").page_start == 2


# --- Scanned copy goes through OCR -----------------------------------------

@requires_tesseract
def test_scanned_rental_uses_ocr_and_keeps_structure():
    scanned = load("rental_agreement_scanned.pdf")
    digital = load("rental_agreement.pdf")
    assert scanned.used_ocr
    assert [c.clause_id for c in scanned.clauses] == [c.clause_id for c in digital.clauses]
    assert "12,500" in scanned.clause("3.1").text


# --- Unit tests for edge cases ---------------------------------------------

def test_find_references_variants():
    assert find_references("subject to Clause 14") == ["14"]
    assert find_references("under Clauses 4, 5 and 6.2") == ["4", "5", "6.2"]
    assert find_references("as per Section 3.1 and paragraph 2") == ["3.1", "2"]


def test_amounts_at_line_start_are_not_headings():
    pages = [PageText(page=1, text="1. RENT\nThe rent is\n25,000 per month.\n2. DEPOSIT\nTwo months.")]
    ids = [c.clause_id for c in segment(pages)]
    assert ids == ["1", "2"]


def test_lowercase_wrapped_number_is_not_heading():
    # "1.1" would be a valid next number, so only the lowercase rule rejects it.
    pages = [PageText(page=1, text="1. NOTICE\nNotice must follow clause\n1.1 of this agreement and more.\n2. END")]
    clauses = segment(pages)
    assert [c.clause_id for c in clauses] == ["1", "2"]
    assert clauses[0].references == []  # own sub-clause, not a cross-reference edge


def test_unsupported_file_type():
    with pytest.raises(ValueError):
        ingest("notes.docx", b"PK\x03\x04 not a pdf")


# --- Phone photo taken sideways --------------------------------------------

@requires_tesseract
def test_sideways_photo_is_rotated_and_read(tmp_path):
    import io
    import pypdfium2 as pdfium
    src = FIX / "rental_agreement.pdf"
    if not src.exists():
        pytest.skip("run make_samples.py")
    img = pdfium.PdfDocument(str(src))[0].render(scale=200 / 72).to_pil().convert("RGB").rotate(90, expand=True)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    doc = ingest("photo.jpg", buf.getvalue())
    assert doc.used_ocr
    assert doc.clause("3.1") is not None
    assert "12,500" in doc.clause("3.1").text
