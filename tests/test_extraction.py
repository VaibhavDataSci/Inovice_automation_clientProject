"""Automated test suite for OCR extraction pipeline and API endpoints."""

import io
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.services.ocr import (
    TesseractOCRProvider,
    InvoiceParser,
    ExtractedLineItem,
    ExtractedInvoiceMetadata,
)
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow


SAMPLE_PDF_PATH = Path("reference/IMG_20261104_0002_NEW.pdf")


def test_tesseract_provider_initialization():
    """Verify TesseractOCRProvider initializes with configured DPI and parser."""
    provider = TesseractOCRProvider(dpi=150)
    assert provider.dpi == 150
    assert isinstance(provider.parser, InvoiceParser)


def test_parser_multi_supplier_coverage():
    """Verify InvoiceParser accurately extracts items and metadata from all 7 supplier formats."""
    eval_cache_path = Path("/Users/VAIBHAV/.gemini/antigravity/brain/f2ab524d-bc51-48fd-ba77-ec8828393f68/scratch/comprehensive_eval.json")
    if not eval_cache_path.exists():
        pytest.skip("Comprehensive OCR evaluation cache not available")

    eval_data = json.loads(eval_cache_path.read_text(encoding="utf-8"))
    parser = InvoiceParser()

    pages_raw = [
        {
            "page_number": p["page"],
            "text": p["tesseract"]["text"],
            "mupdf_text": p["mupdf"]["text"],
            "avg_confidence": p["tesseract"]["avg_confidence"],
        }
        for p in eval_data
    ]

    result = parser.parse_document(pages_raw)

    # 1. Total item count across all 10 pages must match ground truth (59 items)
    assert len(result.items) == 59

    # 2. Page item breakdown verification
    page_item_counts = {p.page_number: len(p.items) for p in result.pages}
    assert page_item_counts[1] == 1   # Krishna Woodlam copy 1
    assert page_item_counts[2] == 1   # Krishna Woodlam copy 2
    assert page_item_counts[3] == 7   # Krishna Enterprises
    assert page_item_counts[4] == 6   # Shree Vari Enterprises
    assert page_item_counts[5] == 19  # Raj Engineers & Suppliers
    assert page_item_counts[6] == 7   # Ganesh Enterprises
    assert page_item_counts[7] == 1   # WITCO
    assert page_item_counts[8] == 6   # Shreenathji Apex (inv 43)
    assert page_item_counts[9] == 10  # Shreenathji Apex (inv 44)
    assert page_item_counts[10] == 1  # Shreenathji Apex (inv 45)

    # 3. Verify effective purchase price calculation: taxable / qty
    for item in result.items:
        if item.quantity and item.quantity > 0 and item.taxable_amount:
            expected_price = round(item.taxable_amount / item.quantity, 2)
            assert item.purchase_price == expected_price


def test_extract_invoice_api_idempotency_and_integrity(client: TestClient, test_db_session):
    """Test full API extraction workflow, idempotency, and strict rule enforcement."""
    if not SAMPLE_PDF_PATH.exists():
        pytest.skip("Reference PDF not found")

    pdf_bytes = SAMPLE_PDF_PATH.read_bytes()

    # 1. Upload sample invoice
    upload_res = client.post(
        "/api/invoices/upload",
        files={"files": ("reference_invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_res.status_code == 200
    batch = upload_res.json()
    assert batch["uploaded_count"] == 1
    inv_id = batch["items"][0]["invoice"]["id"]

    # 2. Call Extract endpoint
    extract_res = client.post(f"/api/invoices/{inv_id}/extract")
    assert extract_res.status_code == 200
    summary = extract_res.json()

    assert summary["invoice_id"] == inv_id
    assert summary["status"] == "extracted"
    assert summary["supplier_name"] is not None
    assert summary["supplier_gstin"] is not None
    assert summary["total_items_extracted"] == 59
    assert len(summary["items"]) == 59

    # 3. Verify Product Rows in DB
    rows_res = client.get(f"/api/invoices/{inv_id}/products")
    assert rows_res.status_code == 200
    products_data = rows_res.json()
    assert products_data["total"] == 59

    for product in products_data["items"]:
        # Mandatory Business Rules:
        # Group, Brand, and Sale Price must be empty/None (strictly manual-entry)
        assert product["group_name"] is None, "Group name must not be fabricated"
        assert product["brand"] is None, "Brand must not be fabricated"
        assert product["sale_price"] is None, "Sale price must not be fabricated"
        assert product["type"] == "Product"
        assert product["product_name"] is not None and len(product["product_name"]) > 0

        # Purchase price must be effective unit price
        if product["raw_quantity"] and product["raw_quantity"] > 0 and product["raw_taxable_amount"]:
            assert product["purchase_price"] == round(product["raw_taxable_amount"] / product["raw_quantity"], 2)

    # 4. Verify Idempotency: Trigger extraction a second time
    # Should purge previous rows and re-extract exactly 59 rows (zero duplicates)
    extract_res_2 = client.post(f"/api/invoices/{inv_id}/extract")
    assert extract_res_2.status_code == 200

    rows_res_2 = client.get(f"/api/invoices/{inv_id}/products")
    assert rows_res_2.status_code == 200
    assert rows_res_2.json()["total"] == 59, "Idempotent extraction must not create duplicate product rows"


def test_extract_invoice_not_found(client: TestClient):
    """Verify 404 is returned when attempting to extract non-existent invoice."""
    res = client.post("/api/invoices/non_existent_id/extract")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()
