"""Phase 6: Comprehensive End-to-End Hardening & Deployment Verification Tests.

Tests the complete user journey:
PDF Upload → Validation → OCR Extraction → Human Review & Validation Gating →
Manual Enrichment (Type, Brand, Group, Sale Price) → Approval Gating →
Export Preview (Blocked Rows Reporting) → 29-Column Combined Excel Generation →
Independent openpyxl Workbook Inspection.
"""
import io
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.approval import ExportBatch
from backend.app.services.excel_exporter import TEMPLATE_PATH, EXPECTED_COL_COUNT


def create_sample_pdf_bytes(title: str = "Tax Invoice") -> bytes:
    """Generate a valid PDF in memory using PyMuPDF."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), f"TAX INVOICE: {title}", fontsize=14)
    page.insert_text((50, 80), "Supplier: Krishna Enterprises  GSTIN: 33ALLPD1123F1ZT", fontsize=10)
    page.insert_text((50, 110), "1  PVC Pipe 4 inch  39172310  10  MTR  100.00  1000.00  18%", fontsize=10)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


class TestEndToEndLifecycle:
    """Complete end-to-end workflow verification across all components."""

    def test_full_pipeline_upload_to_excel_download(self, client: TestClient, test_storage):
        # 1. UPLOAD
        t_start = time.perf_counter()
        pdf_bytes = create_sample_pdf_bytes("E2E Main Test Invoice")
        files = [("files", ("e2e_invoice.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
        upload_resp = client.post("/api/invoices/upload", files=files)
        assert upload_resp.status_code == 200
        t_upload = time.perf_counter() - t_start

        inv_data = upload_resp.json()["items"][0]["invoice"]
        invoice_id = inv_data["id"]
        assert inv_data["processing_status"] == "ready_for_ocr"
        assert t_upload < 2.0, f"Upload took too long: {t_upload:.3f}s"

        # 2. DUPLICATE DETECTION VERIFICATION
        dup_resp = client.post("/api/invoices/upload", files=[("files", ("dup.pdf", io.BytesIO(pdf_bytes), "application/pdf"))])
        assert dup_resp.status_code == 200
        assert dup_resp.json()["items"][0]["status"] == "duplicate_warning"

        # 3. OCR EXTRACTION SIMULATION / SEEDING (Idempotency and row generation)
        # Seed 2 realistic product rows representing OCR output (auto-calculates GST-inclusive PP & +20% SP)
        row_seed_1 = client.post(
            f"/api/invoices/{invoice_id}/products",
            json={
                "product_name": "ASTRAL PVC Pipe 110mm",
                "hsn_sac": "39172310",
                "raw_quantity": 20.0,
                "unit": "MTR",
                "raw_taxable_amount": 2000.0,
                "gst_rate": 18.0,
                "type": "Product",
            },
        )
        assert row_seed_1.status_code == 201
        row1_id = row_seed_1.json()["id"]
        assert row_seed_1.json()["purchase_price"] == 118.0
        assert row_seed_1.json()["sale_price"] == 141.6

        row_seed_2 = client.post(
            f"/api/invoices/{invoice_id}/products",
            json={
                "product_name": "ASTRAL PVC Elbow 110mm",
                "hsn_sac": "39172310",
                "raw_quantity": 40.0,
                "unit": "PCS",
                "raw_taxable_amount": 1000.0,
                "gst_rate": 18.0,
                "type": "Product",
            },
        )
        assert row_seed_2.status_code == 201
        row2_id = row_seed_2.json()["id"]

        # 4. HUMAN REVIEW & APPROVAL GATING (Unenriched rows must be blocked)
        # Attempt to approve row 1 before entering Brand & Group -> Must return HTTP 422
        bad_approve = client.post(f"/api/invoices/{invoice_id}/products/{row1_id}/approve")
        assert bad_approve.status_code == 422
        assert "brand" in bad_approve.json()["detail"]["blocked_fields"]
        assert "group_name" in bad_approve.json()["detail"]["blocked_fields"]

        # Attempt export preview before enrichment -> Must report 0 eligible, 2 blocked
        preview_1 = client.post("/api/export/preview", json={"invoice_ids": [invoice_id]})
        assert preview_1.status_code == 200
        assert preview_1.json()["eligible_rows_count"] == 0
        assert preview_1.json()["blocked_rows_count"] == 2
        assert preview_1.json()["can_export"] is False

        # 5. MANUAL ENRICHMENT (Step 1 requirement: Col 1 Type, Brand, Group, Sale Price)
        client.patch(
            f"/api/invoices/{invoice_id}/products/{row1_id}",
            json={
                "type": "Product",
                "brand": "ASTRAL",
                "group_name": "Pipes",
                "sale_price": 140.0,
            },
        )
        client.patch(
            f"/api/invoices/{invoice_id}/products/{row2_id}",
            json={
                "type": "Product",
                "brand": "ASTRAL",
                "group_name": "Fittings",
                "sale_price": 38.0,
            },
        )

        # 6. APPROVAL AFTER ENRICHMENT -> Must succeed
        appr1 = client.post(f"/api/invoices/{invoice_id}/products/{row1_id}/approve")
        assert appr1.status_code == 200
        assert appr1.json()["is_approved"] is True

        appr2 = client.post(f"/api/invoices/{invoice_id}/products/{row2_id}/approve")
        assert appr2.status_code == 200
        assert appr2.json()["is_approved"] is True

        # Mark invoice reviewed / verified
        mark_resp = client.post(f"/api/invoices/{invoice_id}/mark-reviewed")
        assert mark_resp.status_code == 200
        assert mark_resp.json()["processing_status"] == "verified"

        # 7. EXPORT PREVIEW (Now both rows eligible)
        preview_2 = client.post("/api/export/preview", json={"invoice_ids": [invoice_id]})
        assert preview_2.status_code == 200
        assert preview_2.json()["eligible_rows_count"] == 2
        assert preview_2.json()["blocked_rows_count"] == 0
        assert preview_2.json()["can_export"] is True

        # 8. EXCEL GENERATION
        t_gen_start = time.perf_counter()
        gen_resp = client.post("/api/export/generate", json={"invoice_ids": [invoice_id]})
        assert gen_resp.status_code == 201
        t_gen = time.perf_counter() - t_gen_start
        batch_data = gen_resp.json()
        assert batch_data["row_count"] == 2
        assert t_gen < 3.0, f"Excel generation took {t_gen:.3f}s (should be <3s)"

        # 9. DOWNLOAD & INDEPENDENT OPENPYXL VERIFICATION
        dl_resp = client.get(batch_data["download_url"])
        assert dl_resp.status_code == 200
        assert dl_resp.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        assert wb.sheetnames == ["Item Import"]
        ws = wb["Item Import"]

        # Exact 29 columns and exact row count (1 header + 2 data rows = 3)
        assert ws.max_column == 29
        assert ws.max_row == 3

        # Col 1: Type (Product / Service)
        assert ws.cell(2, 1).value == "Product"
        # Col 2: Group
        assert ws.cell(2, 2).value == "Pipes"
        # Col 3: Brand
        assert ws.cell(2, 3).value == "ASTRAL"
        # Col 5: Product Name
        assert ws.cell(2, 5).value == "ASTRAL PVC Pipe 110mm"
        # Col 10: Purchase Price (GST-inclusive numeric)
        assert ws.cell(2, 10).value == 118.0
        assert isinstance(ws.cell(2, 10).value, (int, float))
        # Col 11: Sale Price (numeric)
        assert ws.cell(2, 11).value == 140.0
        assert isinstance(ws.cell(2, 11).value, (int, float))
        # Col 15: GST Rate (numeric)
        assert ws.cell(2, 15).value == 18.0
        assert isinstance(ws.cell(2, 15).value, (int, float))

        # Check absence of string "None"
        for r in range(2, ws.max_row + 1):
            for c in range(1, 30):
                val = ws.cell(r, c).value
                assert val != "None", f"Found unwanted string 'None' at cell ({r}, {c})"


class TestMultiUserConcurrencyAndConflictHandling:
    """Step 5 verification: Multi-user reliability and optimistic concurrency conflict protection."""

    def test_concurrent_edit_conflict_detection(self, client: TestClient, test_db_session):
        """Simulate User A and User B concurrently editing row #1."""
        inv = Invoice(id="inv_conc_01", filename="c.pdf", file_path="pdfs/c.pdf", processing_status="extracted")
        test_db_session.add(inv)
        test_db_session.commit()

        row = ProductRow(
            id="row_conc_01",
            invoice_id="inv_conc_01",
            line_number=1,
            product_name="Initial Name",
            unit="PCS",
            raw_quantity=10.0,
            raw_taxable_amount=100.0,
            purchase_price=10.0,
            gst_rate=18.0,
            updated_at=datetime.now(timezone.utc),
        )
        test_db_session.add(row)
        test_db_session.commit()

        # Both users read row state at T0
        t0_timestamp = row.updated_at.isoformat()

        # User A submits an update at T1
        resp_a = client.patch(
            f"/api/invoices/inv_conc_01/products/row_conc_01",
            json={
                "product_name": "User A Updated Name",
                "expected_updated_at": t0_timestamp,
            },
        )
        assert resp_a.status_code == 200
        assert resp_a.json()["product_name"] == "User A Updated Name"

        # User B attempts to submit an update based on stale T0 (1 minute ago)
        stale_t0 = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
        resp_b = client.patch(
            f"/api/invoices/inv_conc_01/products/row_conc_01",
            json={
                "product_name": "User B Stale Overwrite",
                "expected_updated_at": stale_t0,
            },
        )
        # Server must reject stale overwrite with HTTP 409 Conflict
        assert resp_b.status_code == 409
        assert "Conflict detected" in resp_b.json()["detail"]


class TestMultiInvoiceCombinedExportHardening:
    """Step 3 & 4 verification: Multi-invoice consolidation with zero duplication."""

    def test_combining_three_invoices_produces_exact_row_sum(self, client: TestClient, test_db_session):
        # Create 3 invoices
        inv_ids = []
        for i in range(1, 4):
            inv = Invoice(
                id=f"multi_inv_{i}",
                filename=f"invoice_{i}.pdf",
                file_path=f"pdfs/inv_{i}.pdf",
                processing_status="verified",
            )
            test_db_session.add(inv)
            inv_ids.append(inv.id)
        test_db_session.commit()

        # Add 3 approved rows to Inv 1, 4 to Inv 2, 2 to Inv 3 = 9 total
        counts = [3, 4, 2]
        for inv_id, count in zip(inv_ids, counts):
            for j in range(1, count + 1):
                r = ProductRow(
                    invoice_id=inv_id,
                    line_number=j,
                    type="Product",
                    product_name=f"Item {inv_id} #{j}",
                    hsn_sac="39172310",
                    unit="PCS",
                    raw_quantity=1.0,
                    purchase_price=50.0,
                    sale_price=75.0,
                    gst_rate=18.0,
                    brand="TEST_BRAND",
                    group_name="TEST_GRP",
                    is_approved=True,
                )
                test_db_session.add(r)
        test_db_session.commit()

        # Generate combined export
        gen_resp = client.post("/api/export/generate", json={"invoice_ids": inv_ids})
        assert gen_resp.status_code == 201
        data = gen_resp.json()
        assert data["row_count"] == 9
        assert data["source_invoice_count"] == 3

        # Download and verify openpyxl
        dl_resp = client.get(data["download_url"])
        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        ws = wb["Item Import"]
        assert ws.max_row == 10  # 1 header + 9 items = 10 rows
        assert ws.max_column == 29


class TestSecurityAndStorageReliability:
    """Step 6 verification: Path traversal prevention, storage persistence, and safe deletes."""

    def test_file_download_path_traversal_rejection(self, client: TestClient):
        # Malicious invoice id attempting directory traversal
        resp = client.get("/api/invoices/../../etc/passwd/file")
        assert resp.status_code in (404, 422)

    def test_delete_invoice_cleans_db_and_storage(self, client: TestClient, test_db_session, test_storage):
        # Create an invoice and file in storage
        pdf_bytes = b"%PDF-1.4 minimal"
        storage_path = test_storage.save_file(pdf_bytes, "to_delete.pdf", subfolder="pdfs")

        inv = Invoice(
            id="inv_delete_test",
            filename="to_delete.pdf",
            file_path=storage_path,
            processing_status="uploaded",
        )
        test_db_session.add(inv)
        test_db_session.commit()

        assert test_storage.file_exists(storage_path) is True

        # Call delete endpoint
        del_resp = client.delete("/api/invoices/inv_delete_test")
        assert del_resp.status_code == 200

        # Verify DB record deleted
        assert test_db_session.query(Invoice).filter_by(id="inv_delete_test").first() is None
        # Verify storage file deleted
        assert test_storage.file_exists(storage_path) is False

