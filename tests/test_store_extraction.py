"""Tests for Store Details Extraction and Deduplication Prototype.

Validates:
- GSTIN format and state code validation.
- PAN provenance tracking (extracted vs derived_from_gstin).
- Strict buyer (Sri Jain Plywoods & Glasses) exclusion across all pages.
- Country defaulting to India with distinct extracted/defaulted provenance.
- Supplier mobile extraction without using the buyer's mobile number.
- Supplier identification across all 10 pages of reference PDF.
- Multi-page and repeat-invoice deduplication into exactly 7 suppliers.
"""

import io
import os
import pytest
import pymupdf
import pytesseract
from PIL import Image

from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.ocr.store_extractor import (
    StoreExtractor,
    StoreDeduplicator,
    validate_gstin,
    derive_pan_from_gstin,
    is_buyer_text,
    BUYER_GSTIN,
    BUYER_PAN,
)

REFERENCE_PDF = "reference/IMG_20261104_0002_NEW.pdf"


# ---------------------------------------------------------------------------
# Unit Tests: GSTIN Validation & PAN Provenance
# ---------------------------------------------------------------------------

def test_validate_gstin_valid():
    assert validate_gstin("33GLBPK2092G1ZA") is True
    assert validate_gstin("33ALLPD1123F1ZT") is True
    assert validate_gstin("33AABFS8390L1ZS") is True
    assert validate_gstin("33AAOPY5921E1ZG") is True
    assert validate_gstin("33CAUPS4374R1Z1") is True
    assert validate_gstin("33AADFW4373K1ZX") is True
    assert validate_gstin("33AAYCS0664B2ZA") is True


def test_validate_gstin_invalid():
    assert validate_gstin("") is False
    assert validate_gstin("33GLBPK2092G1Z") is False  # 14 chars
    assert validate_gstin("33GLBPK2092G1ZAA") is False  # 16 chars
    assert validate_gstin("99GLBPK2092G1ZA") is False  # Invalid state code 99
    assert validate_gstin("INVALID_STRING!") is False


def test_derive_pan_from_gstin():
    assert derive_pan_from_gstin("33GLBPK2092G1ZA") == "GLBPK2092G"
    assert derive_pan_from_gstin("33AAYCS0664B2ZA") == "AAYCS0664B"
    assert derive_pan_from_gstin("INVALID") is None


def test_buyer_exclusion_logic():
    # Verify Sri Jain details are strictly flagged as buyer
    assert is_buyer_text(BUYER_GSTIN) is True
    assert is_buyer_text(BUYER_PAN) is True
    assert is_buyer_text("SRI JAIN PLYWOODS & GLASSES") is True
    assert is_buyer_text("SRI JAIN PLYWOODS") is True
    # Verify supplier details are NOT flagged as buyer
    assert is_buyer_text("KRISHNA WOODLAM") is False
    assert is_buyer_text("33GLBPK2092G1ZA") is False
    assert is_buyer_text("SHREENATHJI APEX PVT LTD") is False


# ---------------------------------------------------------------------------
# Integration Tests: 10-Page Reference Invoice Extraction
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def extracted_reference_pages():
    """Extract store details from all 10 pages of the reference invoice PDF."""
    if not os.path.exists(REFERENCE_PDF):
        pytest.skip(f"Reference invoice {REFERENCE_PDF} not found")

    doc = pymupdf.open(REFERENCE_PDF)
    extractor = StoreExtractor()
    pages = []

    for idx in range(doc.page_count):
        page = doc[idx]
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        tess_text = pytesseract.image_to_string(img)
        mupdf_text = page.get_text()
        res = extractor.extract_store_from_page(tess_text, mupdf_text, idx + 1)
        pages.append(res)

    doc.close()
    return pages


def test_all_ten_pages_extracted(extracted_reference_pages):
    assert len(extracted_reference_pages) == 10


def test_buyer_never_extracted_as_supplier(extracted_reference_pages):
    """Sri Jain Plywoods & Glasses must never be extracted as the supplier on any page."""
    for page in extracted_reference_pages:
        assert page.gstin != BUYER_GSTIN, f"Page {page.page_number} extracted buyer GSTIN"
        assert page.pan_no != BUYER_PAN, f"Page {page.page_number} extracted buyer PAN"
        if page.full_name:
            assert "SRI JAIN" not in page.full_name.upper(), f"Page {page.page_number} extracted buyer name"


def test_supplier_identification_accuracy(extracted_reference_pages):
    """Verify correct supplier name across all 10 pages."""
    expected_suppliers = {
        1: "KRISHNA WOODLAM",
        2: "KRISHNA WOODLAM",
        3: "KRISHNA ENTERPRISES",
        4: "SHREE VARI ENTERPRISES",
        5: "RAJ ENGINEERS & SUPPLIERS",
        6: "GANESH ENTERPRISES",
        7: "WOOD INDIA TRADING COMPANY",
        8: "SHREENATHJI APEX PVT LTD",
        9: "SHREENATHJI APEX PVT LTD",
        10: "SHREENATHJI APEX PVT LTD",
    }
    for page in extracted_reference_pages:
        assert page.full_name == expected_suppliers[page.page_number]


def test_pan_provenance_tracking(extracted_reference_pages):
    """Page 4 has explicitly printed PAN; other pages have PAN derived from GSTIN."""
    p4 = extracted_reference_pages[3]
    assert p4.pan_no == "AABFS8390L"
    assert p4.pan_source == "extracted"

    # Pages 1, 2, 3, 5, 6, 7, 8, 9, 10 must be derived_from_gstin
    for page in extracted_reference_pages:
        if page.page_number != 4:
            assert page.pan_source == "derived_from_gstin"
            assert page.pan_no is not None


def test_country_defaults_to_india_with_provenance(extracted_reference_pages):
    """Unprinted country defaults to India without being marked OCR-extracted."""
    # Page 7 has printed India
    p7 = extracted_reference_pages[6]
    assert p7.country == "India"
    assert p7.country_source == "extracted"
    assert p7.field_confidences["country"] != "defaulted"

    # Other pages do not have printed India; their default is explicitly labelled.
    for page in extracted_reference_pages:
        if page.page_number != 7:
            assert page.country == "India", f"Page {page.page_number} missed country default"
            assert page.country_source == "defaulted"
            assert "country" not in page.field_confidences


def test_mobile_is_extracted_from_supplier_not_buyer():
    text = (
        "Acme Timber Traders\n"
        "15 Market Road, Chennai\n"
        "GSTIN: 33AAAAA1234A1Z1\n"
        "Mobile: 9876543210\n"
        "Buyer (Bill to)\n"
        "Sri Jain Plywoods & Glasses\n"
        "Mobile: 9123456789\n"
    )
    store = StoreExtractor().extract_store_from_page(text, page_num=1)
    assert store.mobile_no == "9876543210"

def test_explicit_non_india_country_is_extracted():
    text = "Acme Imports\nCountry: Singapore\nMobile: 9876543210"
    store = StoreExtractor().extract_store_from_page(text, page_num=1)
    assert store.country == "Singapore"
    assert store.country_source == "extracted"


def test_explicit_country_replaces_default_in_page_deduplication():
    defaulted = ExtractedStoreData(
        full_name="Acme Imports",
        gstin="33AAAAA1234A1Z1",
        country="India",
        country_source="defaulted",
        document_no="INV-1",
    )
    extracted = ExtractedStoreData(
        full_name="Acme Imports",
        gstin="33AAAAA1234A1Z1",
        country="Singapore",
        country_source="extracted",
        field_confidences={"country": "confident"},
        document_no="INV-2",
    )
    result = StoreDeduplicator.deduplicate([defaulted, extracted])
    assert result[0]["store"].country == "Singapore"
    assert result[0]["store"].country_source == "extracted"


def test_deduplication_yields_seven_unique_stores(extracted_reference_pages):
    """Deduplication must consolidate 10 pages into exactly 7 unique stores."""
    unique_stores = StoreDeduplicator.deduplicate(extracted_reference_pages)
    assert len(unique_stores) == 7

    # Multi-page deduplication: Krishna Woodlam (P1, P2) consolidated into 1 store
    kw_entry = next(u for u in unique_stores if u["store"].full_name == "KRISHNA WOODLAM")
    assert len(kw_entry["linked_invoices"]) == 1  # Same invoice 002 on P1 & P2

    # Repeat invoice deduplication: Shreenathji Apex (P8, P9, P10) consolidated into 1 store with 3 invoices
    sna_entry = next(u for u in unique_stores if u["store"].full_name == "SHREENATHJI APEX PVT LTD")
    linked_inv_nos = [inv["document_no"] for inv in sna_entry["linked_invoices"]]
    assert len(linked_inv_nos) == 3
    assert "43/26-27" in linked_inv_nos
    assert "45/26-27" in linked_inv_nos
