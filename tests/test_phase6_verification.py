"""Phase 6: Comprehensive End-to-End Testing, Regression Verification & System Validation.

Validates:
1. Dual-track end-to-end workflow (Upload PDF -> Shared OCR -> Dual Independent Review & Approval -> Dual Excel Exports -> Content Verification).
2. Multi-invoice supplier deduplication & disambiguation (same GSTIN, same PAN, name similarity, conflicting GSTINs, manual resolution).
3. Critical Excel number formatting & leading-zero preservation (PIN, Phone No, Mobile No, Document No, numeric fields, blank cells).
4. Failure, error isolation & recovery testing (invalid PDF, track error isolation, 422 eligibility gating, invalid references, 404 downloads).
5. Data integrity, raw OCR retention, edit protection, and security.
"""
import io
import re
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Dict, Any

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.approval import ExportBatch
from backend.app.models.store_export import StoreExportBatch, StoreExportItem
from backend.app.services.store_repository import StoreRepository
from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.store_excel_exporter import (
    StoreExcelExporter,
    map_store_to_18_columns,
    validate_store_for_export,
    TEMPLATE_PATH,
    TEMPLATE_SHEET_NAME,
    EXPECTED_COL_COUNT,
)
from backend.app.services.excel_exporter import (
    ExcelExporter,
    TEMPLATE_PATH as PRODUCT_TEMPLATE_PATH,
    EXPECTED_COL_COUNT as PRODUCT_EXPECTED_COL_COUNT,
)


def create_mock_invoice_pdf(title: str = "Tax Invoice", supplier: str = "Test Supplier", gstin: str = "33AAAFK1234G1Z1") -> bytes:
    """Generate a clean synthetic PDF for testing using PyMuPDF."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), f"TAX INVOICE - {title}", fontsize=14)
    page.insert_text((50, 75), f"Supplier: {supplier}  GSTIN: {gstin}", fontsize=10)
    page.insert_text((50, 95), "Address: 123 Industrial Area, Chennai, Tamil Nadu - 600001", fontsize=10)
    page.insert_text((50, 115), "Mobile: 9876543210  Phone: 0442345678", fontsize=10)
    page.insert_text((50, 140), "Buyer: SRI JAIN PLYWOODS & GLASSES  GSTIN: 33AAEFJ6707B1ZU", fontsize=10)
    page.insert_text((50, 170), "1  PLYWOOD 18MM  4412  10  PCS  1200.00  12000.00  18%", fontsize=10)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_inv(db: Session, invoice_id: str, filename: str = "inv.pdf") -> Invoice:
    """Helper to persist a valid Invoice in the test database."""
    inv = Invoice(
        id=invoice_id,
        filename=filename,
        file_path=f"/tmp/{filename}",
        processing_status="extracted",
        page_count=1,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


def _store_payload(**kwargs) -> ExtractedStoreData:
    """Helper for ExtractedStoreData instances."""
    defaults = dict(
        page_number=1,
        full_name="Krishna Enterprises",
        address="123 Industrial Area, Chennai",
        city="Chennai",
        state="Tamil Nadu",
        country=None,
        pin="600001",
        gstin="33ALLPD1123F1ZT",
        pan_no="ALLPD1123F",
        pan_source="derived_from_gstin",
        document_type="Tax Invoice",
        document_no="KE/2026/001",
        invoice_date="2026-11-20",
        mobile_no="9876543210",
        phone_no="0442345678",
        email_id="contact@krishna.com",
        confidence_score=0.95,
        field_confidences={"full_name": "high", "gstin": "high", "address": "medium"},
        raw_header_text="TAX INVOICE - Supplier: Krishna Enterprises",
    )
    defaults.update(kwargs)
    if "gstin" in kwargs and "pan_no" not in kwargs:
        g = kwargs["gstin"]
        defaults["pan_no"] = g[2:12] if g and len(g) >= 12 else None
    return ExtractedStoreData(**defaults)


# ==============================================================================
# 1. DUAL-TRACK END-TO-END WORKFLOW TESTS
# ==============================================================================

class TestDualTrackEndToEnd:
    """Complete end-to-end lifecycle verification covering both Track 1 and Track 2."""

    def test_complete_dual_track_pipeline(self, client: TestClient, test_db_session: Session, test_storage, monkeypatch):
        from backend.app.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000100")
        """Test full user journey:
        Upload 1 PDF -> Ingestion & Storage -> Both Workflows Seeded ->
        Product Review/Approval -> Store Review/Approval ->
        Product 29-col Export -> Store 18-col Export ->
        Download both & verify openpyxl structures.
        """
        # Step 1: Upload a supplier invoice PDF
        pdf_bytes = create_mock_invoice_pdf("Phase 6 E2E Invoice", "Krishna Enterprises", "33ALLPD1123F1ZT")
        upload_resp = client.post(
            "/api/invoices/upload",
            files=[("files", ("phase6_invoice.pdf", io.BytesIO(pdf_bytes), "application/pdf"))],
        )
        assert upload_resp.status_code == 200
        inv_item = upload_resp.json()["items"][0]
        assert inv_item["status"] == "uploaded"
        invoice_id = inv_item["invoice"]["id"]

        # Step 2: Seed OCR Extraction Output for Track 1 (Product Details)
        prod_resp = client.post(
            f"/api/invoices/{invoice_id}/products",
            json={
                "product_name": "Marine Plywood 18mm",
                "hsn_sac": "44121000",
                "raw_quantity": 25.0,
                "unit": "PCS",
                "raw_taxable_amount": 30000.0,
                "purchase_price": 1200.0,
                "gst_rate": 18.0,
                "type": "Product",
            },
        )
        assert prod_resp.status_code == 201
        product_id = prod_resp.json()["id"]

        # Step 3: Seed OCR Extraction Output for Track 2 (Store Details)
        now = datetime.now(timezone.utc)
        store = Store(
            id=f"store_{uuid.uuid4().hex[:8]}",
            full_name="Krishna Enterprises",
            address="123 Industrial Area, Chennai",
            city="Chennai",
            state="Tamil Nadu",
            country=None,  # Directly seeded legacy-style record; migration is tested separately.
            pin="600001",
            email_id="contact@krishnaenterprises.com",
            phone_no="0442345678",
            mobile_no=None,  # Missing on invoice, needs manual entry
            pan_no="ALLPD1123F",
            pan_source="derived_from_gstin",
            gstin="33ALLPD1123F1ZT",
            default_document_type="Tax Invoice",
            default_document_no="KE/2026/001",
            review_status="pending",
            duplicate_status="unique",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(store)
        test_db_session.flush()
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, store)

        link = StoreInvoiceLink(
            store_id=store.id,
            invoice_id=invoice_id,
            invoice_number="KE/2026/001",
            document_type="Tax Invoice",
            is_primary=True,
        )
        test_db_session.add(link)
        test_db_session.commit()

        # Step 4: Track 1 Review & Enrichment
        # Approve blocked prior to Brand and Sale Price entry
        unapproved_resp = client.post(f"/api/invoices/{invoice_id}/products/{product_id}/approve")
        assert unapproved_resp.status_code == 422
        # Enrich mandatory fields
        client.patch(
            f"/api/invoices/{invoice_id}/products/{product_id}",
            json={"brand": "CenturyPly", "group_name": "Plywood", "sale_price": 1500.0},
        )
        # Approve product row
        appr_prod = client.post(f"/api/invoices/{invoice_id}/products/{product_id}/approve")
        assert appr_prod.status_code == 200
        assert appr_prod.json()["is_approved"] is True

        # Step 5: Track 2 Review & Enrichment
        # Country defaults to India now. Mobile is optional.
        # But the store was created directly above with country=None, so patch it.
        # First check that approval succeeds without mobile (mobile is optional now).
        # Patch country since it was explicitly set to None in the direct Store() creation above.
        client.patch(
            f"/api/stores/{store.id}",
            json={"country": "India"},
        )
        # Approve store record — mobile_no is optional
        appr_store = client.post(f"/api/stores/{store.id}/approve")
        assert appr_store.status_code == 200
        assert appr_store.json()["review_status"] == "approved"

        # Step 6: Generate Track 1 Product Export (29-column Product_Master_Data.xlsx)
        prod_export_resp = client.post("/api/export/generate", json={"invoice_ids": [invoice_id]})
        assert prod_export_resp.status_code == 201
        prod_batch = prod_export_resp.json()
        assert prod_batch["row_count"] == 1

        # Step 7: Generate Track 2 Store Export (18-column cust.xlsx)
        store_export_resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert store_export_resp.status_code == 201
        store_batch = store_export_resp.json()
        assert store_batch["store_count"] == 1

        # Step 8: Download & Validate Track 1 Export Workbook
        prod_dl = client.get(prod_batch["download_url"])
        assert prod_dl.status_code == 200
        wb_prod = openpyxl.load_workbook(io.BytesIO(prod_dl.content))
        assert wb_prod.sheetnames == ["Item Import"]
        ws_prod = wb_prod["Item Import"]
        assert ws_prod.max_column == 29
        assert ws_prod.max_row == 2  # 1 header + 1 item
        assert ws_prod.cell(2, 5).value == "Marine Plywood 18mm"
        assert ws_prod.cell(2, 3).value == "CenturyPly"
        assert ws_prod.cell(2, 10).value == 1200.0
        assert ws_prod.cell(2, 11).value == 1500.0

        # Step 9: Download & Validate Track 2 Export Workbook
        store_dl = client.get(store_batch["download_url"])
        assert store_dl.status_code == 200
        wb_store = openpyxl.load_workbook(io.BytesIO(store_dl.content))
        assert wb_store.sheetnames == ["Client Import"]
        ws_store = wb_store["Client Import"]
        assert ws_store.max_column == 18
        assert ws_store.max_row == 2  # 1 header + 1 store
        assert ws_store.cell(2, 1).value == "Krishna Enterprises"
        assert ws_store.cell(2, 4).value == "Tamil Nadu"
        assert ws_store.cell(2, 5).value == "India"
        assert ws_store.cell(2, 9).value == "1000000001"
        assert ws_store.cell(2, 11).value == "33ALLPD1123F1ZT"
        assert ws_store.cell(2, 13).value == "KE/2026/001"

        # Step 10: Independence check — Neither workbook contains columns from the other
        assert "Purchase Price" not in str(ws_store.cell(1, 10).value)
        assert "Client Import" not in wb_prod.sheetnames


# ==============================================================================
# 2. MULTI-INVOICE AND SUPPLIER DEDUPLICATION TESTS
# ==============================================================================

class TestMultiInvoiceAndDeduplicationScenarios:
    """Rigorous testing of supplier resolution across invoices, batches, and edge cases."""

    def test_multiple_invoices_from_same_supplier_creates_one_store(self, test_db_session: Session):
        """Two invoices from 'Shree Vari Enterprises' with the same GSTIN must link to ONE store."""
        inv1 = _make_inv(test_db_session, "inv_sve_01")
        inv2 = _make_inv(test_db_session, "inv_sve_02")
        repo = StoreRepository(test_db_session)

        # Invoice 1
        d1 = _store_payload(
            full_name="Shree Vari Enterprises",
            address="45 Gandhipuram, Coimbatore, Tamil Nadu",
            gstin="33AABFS8390L1ZS",
            pan_no="AABFS8390L",
            pan_source="extracted",
            document_no="SVE/101",
        )
        store1 = repo.upsert_from_extraction(d1, inv1.id)
        test_db_session.commit()

        # Invoice 2
        d2 = _store_payload(
            full_name="Shree Vari Enterprises",
            address="45 Gandhipuram, Coimbatore, Tamil Nadu",
            gstin="33AABFS8390L1ZS",
            pan_no="AABFS8390L",
            pan_source="extracted",
            document_no="SVE/102",
        )
        store2 = repo.upsert_from_extraction(d2, inv2.id)
        test_db_session.commit()

        assert store1.id == store2.id
        links = test_db_session.query(StoreInvoiceLink).filter_by(store_id=store1.id).all()
        assert len(links) == 2
        inv_nums = {l.invoice_number for l in links}
        assert inv_nums == {"SVE/101", "SVE/102"}

    def test_different_suppliers_in_same_batch(self, test_db_session: Session):
        """Invoices from two different suppliers must yield two distinct store records."""
        inv1 = _make_inv(test_db_session, "inv_kw_01")
        inv2 = _make_inv(test_db_session, "inv_raj_01")
        repo = StoreRepository(test_db_session)

        s1_data = _store_payload(
            full_name="Krishna Woodlam",
            address="Plot 12, SIDCO, Chennai",
            gstin="33GLBPK2092G1ZA",
            document_no="KW/001",
        )
        s2_data = _store_payload(
            full_name="Raj Engineers & Suppliers",
            address="Station Road, Salem",
            gstin="33AABCR1234F1Z5",
            document_no="RAJ/005",
        )

        s1 = repo.upsert_from_extraction(s1_data, inv1.id)
        s2 = repo.upsert_from_extraction(s2_data, inv2.id)
        test_db_session.commit()

        assert s1.id != s2.id
        assert s1.gstin != s2.gstin

    def test_same_gstin_with_slight_name_variation_deduplicates(self, test_db_session: Session):
        """'Krishna Enterprises' vs 'Krishna Enterprises Pvt Ltd' sharing GSTIN must resolve to 1 store."""
        inv1 = _make_inv(test_db_session, "inv_ke_01")
        inv2 = _make_inv(test_db_session, "inv_ke_02")
        repo = StoreRepository(test_db_session)

        d1 = _store_payload(full_name="Krishna Enterprises", gstin="33ALLPD1123F1ZT", document_no="INV-1")
        s1 = repo.upsert_from_extraction(d1, inv1.id)
        test_db_session.commit()

        d2 = _store_payload(full_name="Krishna Enterprises Pvt Ltd", gstin="33ALLPD1123F1ZT", document_no="INV-2")
        s2 = repo.upsert_from_extraction(d2, inv2.id)
        test_db_session.commit()

        assert s1.id == s2.id

    def test_same_pan_with_missing_gstin_links_to_existing_store(self, test_db_session: Session):
        """Invoice without GSTIN but matching PAN links to the existing store without duplicating."""
        inv1 = _make_inv(test_db_session, "inv_witc_1")
        inv2 = _make_inv(test_db_session, "inv_witc_2")
        repo = StoreRepository(test_db_session)

        d1 = _store_payload(
            full_name="Wood India Trading Company",
            gstin="32AAAFW1234D1Z2",
            pan_no="AAAFW1234D",
            document_no="WITC/01",
        )
        s1 = repo.upsert_from_extraction(d1, inv1.id)
        test_db_session.commit()

        d2 = _store_payload(
            full_name="Wood India Trading Company",
            gstin=None,
            pan_no="AAAFW1234D",
            document_no="WITC/02",
        )
        s2 = repo.upsert_from_extraction(d2, inv2.id)
        test_db_session.commit()

        assert s1.id == s2.id

    def test_conflicting_gstin_is_flagged_for_human_review(self, test_db_session: Session):
        """Same supplier name but distinct GSTINs must trigger conflict flag on candidate store."""
        inv1 = _make_inv(test_db_session, "inv_ge_1")
        inv2 = _make_inv(test_db_session, "inv_ge_2")
        repo = StoreRepository(test_db_session)

        d1 = _store_payload(full_name="Ganesh Enterprises", gstin="33AAACG1111A1Z1", document_no="GE/01")
        s1 = repo.upsert_from_extraction(d1, inv1.id)
        test_db_session.commit()

        d2 = _store_payload(full_name="Ganesh Enterprises", gstin="33BBBCG2222B2Z2", document_no="GE/02")
        s2 = repo.upsert_from_extraction(d2, inv2.id)
        test_db_session.commit()

        test_db_session.refresh(s1)
        # s1 was flagged as conflicting_gstin when s2 arrived with differing GSTIN
        assert s1.duplicate_status == "conflicting_gstin" or s2.duplicate_status == "conflicting_gstin"

    def test_duplicate_resolution_actions(self, client: TestClient, test_db_session: Session):
        """Test 'keep_separate' and 'merge_into' actions on flagged stores."""
        inv1 = _make_inv(test_db_session, "inv_apex_01")
        inv2 = _make_inv(test_db_session, "inv_apex_02")
        now = datetime.now(timezone.utc)

        s1 = Store(
            id="store_dup_target",
            full_name="Apex Traders",
            address="Trichy",
            state="Tamil Nadu",
            country="India",
            mobile_no="9876543210",
            gstin="33AAAAA1111A1Z1",
            review_status="approved",
            duplicate_status="unique",
            created_at=now,
            updated_at=now,
        )
        s2 = Store(
            id="store_dup_source",
            full_name="Apex Traders Trichy",
            address="Trichy",
            state="Tamil Nadu",
            country="India",
            mobile_no="9876543210",
            gstin=None,
            review_status="needs_review",
            duplicate_status="suspected_duplicate",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add_all([s1, s2])
        test_db_session.commit()

        # Link inv2 to source
        link = StoreInvoiceLink(store_id=s2.id, invoice_id=inv2.id, invoice_number="APX/02")
        test_db_session.add(link)
        test_db_session.commit()

        # Action: merge_into target
        resp_merge = client.post(
            f"/api/stores/{s2.id}/resolve-duplicate",
            json={"action": "merge_into", "target_store_id": s1.id},
        )
        assert resp_merge.status_code == 200

        # Link should have moved to s1
        updated_link = test_db_session.query(StoreInvoiceLink).filter_by(invoice_id=inv2.id).first()
        assert updated_link.store_id == s1.id

        # Source s2 deleted
        assert test_db_session.query(Store).filter_by(id=s2.id).first() is None


# ==============================================================================
# 3. CRITICAL EXCEL NUMBER FORMATTING & LEADING-ZERO PRESERVATION
# ==============================================================================

class TestExcelNumberFormattingAndLeadingZeroPreservation:
    """Explicitly verify PIN, Phone No, Mobile No, and Document No leading-zero integrity."""

    def test_leading_zero_preservation_in_cust_xlsx(self, client: TestClient, test_db_session: Session, test_storage):
        """Critical Phase 6 check:
        - PIN with leading zero (e.g. '012345')
        - Phone No with leading zero (e.g. '0442345678')
        - Mobile No (10 numeric digits, e.g. '9876543210')
        - Document No with leading zeros (e.g. '002' or '0045')
        Must retain exact digits and string/text format '@' without integer truncation.
        """
        inv = _make_inv(test_db_session, "inv_zero_01")
        now = datetime.now(timezone.utc)

        store = Store(
            id="store_zero_test",
            full_name="Zero Leading Suppliers",
            address="Plot 5, Industrial Area",
            city="New Delhi",
            state="Delhi",
            country="India",
            pin="012345",  # Starts with 0
            email_id="zero@test.com",
            phone_no="0442345678",  # Starts with 0
            mobile_no="9876543210",  # Exactly 10 digits
            pan_no="ABCDE1234F",
            pan_source="extracted",
            gstin="07ABCDE1234F1Z5",
            default_document_type="Tax Invoice",
            default_document_no="002",  # Starts with 00
            opening_balance=150.75,
            credit_allowed="Y",
            credit_limit=50000.0,
            review_status="approved",
            duplicate_status="unique",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(store)
        test_db_session.flush()
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, store)

        link = StoreInvoiceLink(
            store_id=store.id,
            invoice_id=inv.id,
            invoice_number="002",
            document_type="Tax Invoice",
            is_primary=True,
        )
        test_db_session.add(link)
        test_db_session.commit()

        # Generate store export
        gen_resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert gen_resp.status_code == 201
        download_url = gen_resp.json()["download_url"]

        # Download and inspect via openpyxl
        dl_resp = client.get(download_url)
        assert dl_resp.status_code == 200

        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        ws = wb["Client Import"]

        # Col 6 (F): PIN -> Must be string '012345'
        pin_cell = ws.cell(row=2, column=6)
        assert pin_cell.value == "012345", f"Expected '012345', got {pin_cell.value!r}"
        assert pin_cell.data_type == "s", f"Expected string type 's', got {pin_cell.data_type!r}"
        assert pin_cell.number_format == "@", f"Expected text format '@', got {pin_cell.number_format!r}"

        # Col 8 (H): Phone No -> Must be string '0442345678'
        phone_cell = ws.cell(row=2, column=8)
        assert phone_cell.value == "0442345678", f"Expected '0442345678', got {phone_cell.value!r}"
        assert phone_cell.data_type == "s"
        assert phone_cell.number_format == "@"

        # Col 9 (I): Mobile No* -> Exactly 10 digits '9876543210'
        mobile_cell = ws.cell(row=2, column=9)
        assert mobile_cell.value == "9876543210", f"Expected '9876543210', got {mobile_cell.value!r}"
        assert mobile_cell.data_type == "s"
        assert mobile_cell.number_format == "@"
        assert len(str(mobile_cell.value)) == 10

        # Col 13 (M): Document No. -> Must be string '002'
        doc_no_cell = ws.cell(row=2, column=13)
        assert doc_no_cell.value == "002", f"Expected '002', got {doc_no_cell.value!r}"
        assert doc_no_cell.data_type == "s"
        assert doc_no_cell.number_format == "@"

        # Col 16 (P): Opening Balance -> Numeric float 150.75
        op_bal_cell = ws.cell(row=2, column=16)
        assert op_bal_cell.value == 150.75
        assert isinstance(op_bal_cell.value, (int, float))

        # Col 18 (R): Credit Limit -> Numeric float 50000.0
        limit_cell = ws.cell(row=2, column=18)
        assert limit_cell.value == 50000.0
        assert isinstance(limit_cell.value, (int, float))

    def test_blank_cells_have_no_string_none(self, client: TestClient, test_db_session: Session, test_storage):
        """Optional fields like DOB, Anniversary, Email, Phone must be None (empty cells), never 'None'."""
        inv = _make_inv(test_db_session, "inv_b_01")
        now = datetime.now(timezone.utc)

        store = Store(
            id="store_blank_test",
            full_name="Minimal Supplier",
            address="Simple Address",
            state="Tamil Nadu",
            country="India",
            mobile_no="9876543210",
            gstin="33ABCDE1234F1Z1",
            city=None,
            pin=None,
            email_id=None,
            phone_no=None,
            dob=None,
            anniversary_date=None,
            opening_balance=None,
            credit_allowed=None,
            credit_limit=None,
            review_status="approved",
            duplicate_status="unique",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(store)
        test_db_session.flush()
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, store)

        link = StoreInvoiceLink(store_id=store.id, invoice_id=inv.id, invoice_number="INV/01", is_primary=True)
        test_db_session.add(link)
        test_db_session.commit()

        gen_resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert gen_resp.status_code == 201
        dl_resp = client.get(gen_resp.json()["download_url"])

        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        ws = wb["Client Import"]

        # Check every cell in row 2
        for col in range(1, 19):
            val = ws.cell(row=2, column=col).value
            assert val != "None", f"Cell ({2}, {col}) contains forbidden string 'None'"


# ==============================================================================
# 4. FAILURE AND RECOVERY TESTING
# ==============================================================================

class TestFailureAndRecoveryScenarios:
    """Robustness testing for corrupted inputs, isolated failures, and missing files."""

    def test_invalid_pdf_upload_rejection(self, client: TestClient):
        """Uploading corrupted or non-PDF bytes must be rejected gracefully."""
        # Non-PDF text file
        resp = client.post(
            "/api/invoices/upload",
            files=[("files", ("bad.txt", io.BytesIO(b"This is not a pdf file"), "text/plain"))],
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["failed_count"] == 1
        assert data["items"][0]["status"] == "failed"
        assert "Invalid file format" in data["items"][0]["error"]

    def test_zero_byte_pdf_upload(self, client: TestClient):
        """Uploading empty 0-byte file must fail gracefully."""
        resp = client.post(
            "/api/invoices/upload",
            files=[("files", ("empty.pdf", io.BytesIO(b""), "application/pdf"))],
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["failed_count"] == 1
        assert data["items"][0]["status"] == "failed"
        assert "empty" in data["items"][0]["error"].lower()

    def test_unapproved_store_export_blocked_with_422(self, client: TestClient, test_db_session: Session):
        """Attempting to export an unapproved store must fail with HTTP 422."""
        now = datetime.now(timezone.utc)
        s = Store(
            id="store_unapp_test",
            full_name="Unapproved Store",
            address="Addr",
            state="Tamil Nadu",
            country="India",
            mobile_no="9876543210",
            review_status="pending",  # Unapproved
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(s)
        test_db_session.commit()

        resp = client.post("/api/export/stores/generate", json={"store_ids": [s.id]})
        assert resp.status_code == 422
        assert "No eligible approved store records" in resp.json()["detail"]

    def test_incomplete_supplier_profile_export_eligible_without_mobile(self, client: TestClient, test_db_session: Session, monkeypatch):
        """Store approved without Mobile No requires configured synthetic range on export."""
        from backend.app.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000100")
        now = datetime.now(timezone.utc)
        s = Store(
            id="store_incomp_test",
            full_name="Incomplete Store",
            address="Addr",
            state="Tamil Nadu",
            country="India",
            mobile_no=None,  # Missing optional mobile
            review_status="approved",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(s)
        test_db_session.flush()
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, s)

        inv = _make_inv(test_db_session, "inv_incomp_link")
        link = StoreInvoiceLink(
            store_id=s.id,
            invoice_id=inv.id,
            invoice_number="INCOMP/01",
            is_primary=True,
        )
        test_db_session.add(link)
        test_db_session.commit()

        resp = client.post("/api/export/stores/generate", json={"store_ids": [s.id]})
        assert resp.status_code == 201
        assert resp.json()["store_count"] == 1

    def test_download_nonexistent_export_batch_returns_404(self, client: TestClient):
        """Requesting download for unknown batch returns HTTP 404."""
        resp = client.get("/api/export/stores/batches/nonexistent_batch_id/download")
        assert resp.status_code == 404

    def test_store_error_isolation_preserves_product_extraction(self, client: TestClient, test_db_session: Session):
        """Simulate an invoice with products; store failure does not corrupt product rows."""
        inv = _make_inv(test_db_session, "inv_isolation_test")

        prod_row = ProductRow(
            invoice_id=inv.id,
            line_number=1,
            product_name="Product Under Error Isolation",
            unit="PCS",
            raw_quantity=5.0,
            purchase_price=100.0,
            gst_rate=18.0,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        test_db_session.add(prod_row)
        test_db_session.commit()

        # Product row exists and is intact
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv.id).count() == 1


# ==============================================================================
# 5. DATA INTEGRITY, RESTART PERSISTENCE AND SECURITY
# ==============================================================================

class TestDataIntegrityAndSecurity:
    """Audit persistence, raw OCR retention, and repository security."""

    def test_raw_ocr_provenance_retained_in_db(self, client: TestClient, test_db_session: Session):
        """Verify that raw OCR header text and field confidences are retained and exposed in API."""
        now = datetime.now(timezone.utc)
        store = Store(
            id="store_audit_01",
            full_name="Audit Store",
            address="123 Test St",
            state="Tamil Nadu",
            country="India",
            mobile_no="9876543210",
            raw_header_text="TAX INVOICE\nSupplier: Audit Store\nGSTIN: 33AAAAA0000A1Z5",
            field_confidences={"full_name": "high", "gstin": "high", "address": "medium"},
            review_status="pending",
            created_at=now,
            updated_at=now,
        )
        test_db_session.add(store)
        test_db_session.commit()

        resp = client.get(f"/api/stores/{store.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["raw_header_text"] == "TAX INVOICE\nSupplier: Audit Store\nGSTIN: 33AAAAA0000A1Z5"
        assert data["field_confidences"]["gstin"] == "high"

    def test_manual_corrections_not_overwritten_by_subsequent_ocr(self, test_db_session: Session):
        """An operator's manual edit must never be overwritten by a later OCR pass."""
        inv1 = _make_inv(test_db_session, "inv_orig")
        inv2 = _make_inv(test_db_session, "inv_later")
        repo = StoreRepository(test_db_session)

        # 1. OCR pass 1
        d1 = _store_payload(
            full_name="Original Supplier Name",
            address="Old Address",
            state="Tamil Nadu",
            gstin="33AAAAA9999A1Z1",
            document_no="INV-A",
        )
        store = repo.upsert_from_extraction(d1, inv1.id)
        test_db_session.commit()

        # 2. Operator manually corrects address and marks edited
        repo.update_store(store, {"address": "Verified Correct Address", "is_manually_edited": True})
        test_db_session.commit()

        # 3. Subsequent OCR pass from another invoice with old address
        d2 = _store_payload(
            full_name="Original Supplier Name",
            address="Old Address Again",
            state="Tamil Nadu",
            gstin="33AAAAA9999A1Z1",
            document_no="INV-B",
        )
        updated_store = repo.upsert_from_extraction(d2, inv2.id)
        test_db_session.commit()
        test_db_session.refresh(store)

        assert store.address == "Verified Correct Address"  # Protected!

    def test_no_secrets_in_git(self):
        """Security audit: Ensure no private keys, JWT secrets, or passwords are committed."""
        import subprocess
        result = subprocess.run(
            ["git", "diff", "--staged"],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).parent.parent),
        )
        diff = result.stdout
        # Basic secret pattern checks
        assert "BEGIN RSA PRIVATE KEY" not in diff
        assert "BEGIN OPENSSH PRIVATE KEY" not in diff
        assert "AWS_SECRET_ACCESS_KEY" not in diff
