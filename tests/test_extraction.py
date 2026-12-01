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
from backend.app.services.pricing_service import calculate_sale_price, compute_line_pricing, round_currency
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow


SAMPLE_PDF_PATH = Path("reference/IMG_20261104_0002_NEW.pdf")


def test_tesseract_provider_initialization():
    """Verify TesseractOCRProvider initializes with configured DPI and parser."""
    provider = TesseractOCRProvider(dpi=150)
    assert provider.dpi == 150
    assert isinstance(provider.parser, InvoiceParser)


def test_parser_maps_mixed_cgst_sgst_rates_by_hsn():
    """Map separate tax-summary rates to the matching HSN product lines."""
    text = """
1. Item A 11111111 1 PCS 100.00 100.00
2. Item B 22222222 1 PCS 100.00 100.00
HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total
11111111 100.00 2.50% 2.50 2.50% 2.50 5.00
22222222 100.00 9.00% 9.00 9.00% 9.00 18.00
"""

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    rates_by_hsn = {item.hsn_sac: item.gst_rate for item in result.items}
    assert rates_by_hsn == {"11111111": 5.0, "22222222": 18.0}
    assert result.items[0].gst_components == {"cgst_rate": 2.5, "sgst_rate": 2.5}
    assert "11111111" in result.items[0].gst_evidence


def test_parser_uses_igst_rate_from_hsn_summary():
    """Use an explicitly printed IGST rate directly."""
    text = """
1. Item C 33333333 1 PCS 100.00 100.00
HSN/SAC Taxable IGST Rate Amount
33333333 100.00 12.00% 12.00
"""

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    assert len(result.items) == 1
    assert result.items[0].gst_rate == 12.0
    assert result.items[0].gst_components == {"igst_rate": 12.0}


def test_parser_reads_percent_columns_without_percent_signs():
    """Treat numeric entries under explicit CGST%/SGST% columns as rates."""
    text = """
1. Item G 77777777 1 PCS 100.00 100.00
Tax Summary:
HSN Code Qty Taxable Amt CGST% CGSTAmt SGST% SGSTAmt
77777777 1 100.00 2.50 2.50 2.50 2.50
"""

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    assert len(result.items) == 1
    assert result.items[0].gst_rate == 5.0
    assert result.items[0].gst_components == {"cgst_rate": 2.5, "sgst_rate": 2.5}


def test_parser_uses_single_invoice_tax_rate_for_product_lines():
    """Apply one explicit invoice tax-summary rate when no HSN mapping exists."""
    text = """
1. Item D 44444444 1 PCS 100.00 100.00
Tax Rate Taxable Amt. CGST Amt. SGST Amt. Total Tax
12% 100.00 6.00 6.00 12.00
"""

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    assert len(result.items) == 1
    assert result.items[0].gst_rate == 12.0


def test_parser_leaves_ambiguous_hsn_rate_unset():
    """Do not guess when same-HSN summary rates cannot be matched by taxable value."""
    text = """
1. Item E 55555555 1 PCS 150.00 150.00
HSN/SAC Taxable CGST Rate Amount SGST Rate Amount Total
55555555 100.00 2.50% 2.50 2.50% 2.50 5.00
55555555 200.00 9.00% 18.00 9.00% 18.00 36.00
"""

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    assert len(result.items) == 1
    assert result.items[0].gst_rate is None
    assert result.items[0].field_confidences["gst_rate"] == "uncertain"


def test_parser_leaves_gst_unset_without_invoice_evidence():
    """Do not apply a supplier or universal default when GST is absent."""
    text = "1. Item F 66666666 1 PCS 100.00 100.00"

    result = InvoiceParser().parse_document(
        [{"page_number": 1, "text": text, "mupdf_text": ""}]
    )

    assert len(result.items) == 1
    assert result.items[0].gst_rate is None
    assert result.items[0].field_confidences["gst_rate"] == "missing"
    assert result.metadata.total_tax_amount is None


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

    # 3. Verify GST-inclusive purchase price and automatic 20% sale price
    for item in result.items:
        if item.quantity and item.quantity > 0:
            pricing = compute_line_pricing(
                quantity=item.quantity,
                taxable_amount=item.taxable_amount,
                net_amount=item.net_amount,
                gst_rate=item.gst_rate,
                tax_treatment=item.tax_treatment,
                gst_included_in_amount=item.gst_included_in_amount,
                gst_confidence=item.field_confidences.get("gst_rate", "confident"),
            )
            assert item.purchase_price == pricing.purchase_price
            assert item.sale_price == pricing.sale_price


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
    expected_rates_by_page = {
        **{page: 18.0 for page in range(1, 9)},
        9: 5.0,
        10: 18.0,
    }
    assert all(item["gst_rate"] == expected_rates_by_page[item["page_number"]] for item in summary["items"])

    # 3. Verify Product Rows in DB
    rows_res = client.get(f"/api/invoices/{inv_id}/products")
    assert rows_res.status_code == 200
    products_data = rows_res.json()
    assert products_data["total"] == 59
    assert {item["gst_rate"] for item in products_data["items"] if item["page_number"] == 9} == {5.0}
    assert {
        item["gst_rate"] for item in products_data["items"] if item["page_number"] != 9
    } == {18.0}

    # Correct one extracted rate and verify it survives an OCR retry.
    corrected = next(
        item for item in products_data["items"]
        if item["page_number"] == 1 and item["line_number"] == 1
    )
    correction_res = client.patch(
        f"/api/invoices/{inv_id}/products/{corrected['id']}",
        json={"gst_rate": 12.0},
    )
    assert correction_res.status_code == 200
    assert correction_res.json()["gst_rate"] == 12.0

    for product in products_data["items"]:
        # Mandatory Business Rules:
        # Group and Brand must remain empty/None (strictly manual-entry)
        assert product["group_name"] is None, "Group name must not be fabricated"
        assert product["brand"] is None, "Brand must not be fabricated"
        assert product["type"] == "Product"
        assert product["product_name"] is not None and len(product["product_name"]) > 0

        # Purchase price must be GST-inclusive unit price, and Sale Price = Purchase Price * 1.20
        if product["raw_quantity"] and product["raw_quantity"] > 0:
            pricing = compute_line_pricing(
                quantity=product["raw_quantity"],
                taxable_amount=product["raw_taxable_amount"],
                net_amount=product["raw_net_amount"],
                gst_rate=product["gst_rate"],
                tax_treatment=product["tax_treatment"],
                gst_included_in_amount=product["gst_included_in_amount"],
                gst_confidence="confident" if product["gst_rate"] is not None else "missing",
            )
            assert product["purchase_price"] == pricing.purchase_price
            assert product["sale_price"] == pricing.sale_price

    # 4. Verify Idempotency: Trigger extraction a second time
    # Should purge previous rows and re-extract exactly 59 rows (zero duplicates)
    extract_res_2 = client.post(f"/api/invoices/{inv_id}/extract")
    assert extract_res_2.status_code == 200

    rows_res_2 = client.get(f"/api/invoices/{inv_id}/products")
    assert rows_res_2.status_code == 200
    assert rows_res_2.json()["total"] == 59, "Idempotent extraction must not create duplicate product rows"
    retried_corrected = next(
        item for item in rows_res_2.json()["items"]
        if item["page_number"] == 1 and item["line_number"] == 1
    )
    assert retried_corrected["gst_rate"] == 12.0
    assert retried_corrected["raw_gst_rate"] == 18.0

    persisted_invoice = test_db_session.query(Invoice).filter_by(id=inv_id).one()
    assert len(persisted_invoice.raw_ocr_data["pages"]) == 10
    assert all(page["text"] for page in persisted_invoice.raw_ocr_data["pages"])
    gst_audit = next(
        item for item in persisted_invoice.raw_ocr_data["gst_evidence"]
        if item["page_number"] == 9
    )
    assert gst_audit["gst_rate"] == 5.0
    assert gst_audit["gst_components"] == {"cgst_rate": 2.5, "sgst_rate": 2.5}


def test_extract_invoice_not_found(client: TestClient):
    """Verify 404 is returned when attempting to extract non-existent invoice."""
    res = client.post("/api/invoices/non_existent_id/extract")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()
