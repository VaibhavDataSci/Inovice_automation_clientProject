"""Tests for Cascade Invoice Deletion across Product Details, Store Details, and Export History."""

import io
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.approval import ExportBatch
from backend.app.models.store_export import StoreExportBatch, StoreExportItem
from backend.app.services.store_repository import StoreRepository
from backend.app.services.ocr.base import ExtractedStoreData


def _create_pdf_bytes(label: str) -> bytes:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), f"Tax Invoice: {label}", fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def _upload_invoice(client: TestClient, filename: str, label: str) -> str:
    pdf_bytes = _create_pdf_bytes(label)
    res = client.post(
        "/api/invoices/upload",
        files=[("files", (filename, io.BytesIO(pdf_bytes), "application/pdf"))],
    )
    assert res.status_code == 200
    return res.json()["items"][0]["invoice"]["id"]


def _add_product_row(db, invoice_id: str, name: str = "Plywood Sheet", approved: bool = True) -> ProductRow:
    row = ProductRow(
        id=uuid.uuid4().hex,
        invoice_id=invoice_id,
        page_number=1,
        line_number=1,
        type="Product",
        group_name="Plywood",
        brand="Greenply",
        product_name=name,
        raw_quantity=10.0,
        unit="PCS",
        raw_taxable_amount=5000.0,
        purchase_price=500.0,
        sale_price=650.0,
        gst_rate=18.0,
        hsn_sac="4412",
        is_approved=approved,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _store_data(gstin: str = "33AABCS1234A1Z5", doc_no: str = "INV-001", name: str = "Alpha Timber Co") -> ExtractedStoreData:
    return ExtractedStoreData(
        page_number=1,
        full_name=name,
        address="100 Timber Market, Chennai",
        city="Chennai",
        state="Tamil Nadu",
        country="India",
        country_source="extracted",
        pin="600001",
        gstin=gstin,
        pan_no=gstin[2:12],
        pan_source="derived_from_gstin",
        document_type="Tax Invoice",
        document_no=doc_no,
        invoice_date="2026-11-01",
        mobile_no="9876543210",
        confidence_score=0.95,
    )


class TestCascadeInvoiceDeletion:
    def test_single_invoice_deletion_removes_products_links_and_store(self, client: TestClient, test_db_session):
        inv_id = _upload_invoice(client, "single.pdf", "Single")
        row = _add_product_row(test_db_session, inv_id)
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(doc_no="INV-100"), inv_id)
        repo.approve_store(store)
        test_db_session.commit()

        # Verify active state before deletion
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv_id).count() == 1
        assert client.get("/api/stores").json()["total"] == 1
        assert client.get("/api/stores").json()["status_summary"]["approved"] == 1

        # Delete invoice
        del_res = client.delete(f"/api/invoices/{inv_id}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        # 1. Product rows removed
        assert test_db_session.query(ProductRow).filter_by(id=row.id).count() == 0
        # 2. StoreInvoiceLink removed
        assert test_db_session.query(StoreInvoiceLink).filter_by(invoice_id=inv_id).count() == 0
        # 3. Store disappears from active Store Details
        stores_res = client.get("/api/stores").json()
        assert stores_res["total"] == 0
        assert stores_res["status_summary"]["approved"] == 0
        assert client.get(f"/api/stores/{store.id}").status_code == 404

    def test_multi_invoice_supplier_retains_store_and_reassigns_primary(self, client: TestClient, test_db_session):
        inv1 = _upload_invoice(client, "m1.pdf", "M1")
        inv2 = _upload_invoice(client, "m2.pdf", "M2")
        inv3 = _upload_invoice(client, "m3.pdf", "M3")
        unrelated_inv = _upload_invoice(client, "other.pdf", "Other")

        _add_product_row(test_db_session, inv1, "Item 1")
        _add_product_row(test_db_session, inv2, "Item 2")
        _add_product_row(test_db_session, inv3, "Item 3")

        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(gstin="33MULTI1234A1Z5", doc_no="DOC-1", name="Multi Supplier"), inv1)
        repo.upsert_from_extraction(_store_data(gstin="33MULTI1234A1Z5", doc_no="DOC-2", name="Multi Supplier"), inv2)
        repo.upsert_from_extraction(_store_data(gstin="33MULTI1234A1Z5", doc_no="DOC-3", name="Multi Supplier"), inv3)
        unrelated_store = repo.upsert_from_extraction(_store_data(gstin="33OTHER1234A1Z5", doc_no="OTH-1", name="Unrelated Co"), unrelated_inv)
        test_db_session.commit()

        # inv1 is primary initially
        store_data = client.get(f"/api/stores/{store.id}").json()
        assert len(store_data["linked_invoices"]) == 3
        assert store_data["default_document_no"] == "DOC-1"

        # Delete primary invoice (inv1)
        assert client.delete(f"/api/invoices/{inv1}").status_code == 200

        # Product row for inv1 gone; inv2 & inv3 intact
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv1).count() == 0
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv2).count() == 1
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv3).count() == 1

        # Store retained with 2 remaining links; primary reassigned deterministically to DOC-2
        store_data = client.get(f"/api/stores/{store.id}").json()
        assert len(store_data["linked_invoices"]) == 2
        remaining_nos = [l["invoice_number"] for l in store_data["linked_invoices"]]
        assert remaining_nos == ["DOC-2", "DOC-3"]
        primary_links = [l for l in store_data["linked_invoices"] if l["is_primary"]]
        assert len(primary_links) == 1
        assert primary_links[0]["invoice_number"] == "DOC-2"
        assert store_data["default_document_no"] == "DOC-2"

        # Delete remaining two invoices
        assert client.delete(f"/api/invoices/{inv2}").status_code == 200
        assert client.delete(f"/api/invoices/{inv3}").status_code == 200

        # Now Multi Supplier is gone, Unrelated Co is untouched
        stores_res = client.get("/api/stores").json()
        assert stores_res["total"] == 1
        assert stores_res["items"][0]["id"] == unrelated_store.id

    def test_historical_exports_preserved_when_source_invoice_deleted(self, client: TestClient, test_db_session):
        inv_id = _upload_invoice(client, "exported.pdf", "Exported")
        _add_product_row(test_db_session, inv_id, "Exported Plywood", approved=True)

        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(gstin="33EXPRT1234A1Z5", doc_no="EXP-001"), inv_id)
        repo.approve_store(store)
        test_db_session.commit()

        # Generate Product Export
        prod_exp = client.post("/api/export/generate", json={"invoice_ids": [inv_id], "exported_by": "Tester"})
        assert prod_exp.status_code == 201
        prod_batch = prod_exp.json()

        # Generate Store Export
        store_exp = client.post("/api/export/stores/generate", json={"store_ids": [store.id], "exported_by": "Tester"})
        assert store_exp.status_code == 201
        store_batch = store_exp.json()

        # Download both workbooks before deletion to capture exact bytes
        prod_bytes_before = client.get(prod_batch["download_url"]).content
        store_bytes_before = client.get(store_batch["download_url"]).content

        # Delete source invoice
        del_res = client.delete(f"/api/invoices/{inv_id}")
        assert del_res.status_code == 200

        # Store disappears from active Store Details & active Store Export Preview
        assert client.get("/api/stores").json()["total"] == 0
        assert client.get(f"/api/stores/{store.id}").status_code == 404
        store_preview = client.post("/api/export/stores/preview", json={}).json()
        assert store_preview["total_selected"] == 0
        assert store_preview["can_export"] is False

        # Product Export Preview excludes deleted invoice & its products
        prod_preview = client.post("/api/export/preview", json={"invoice_ids": [inv_id]}).json()
        assert prod_preview["total_selected_invoices"] == 0
        assert prod_preview["total_product_rows"] == 0
        assert prod_preview["can_export"] is False

        # Historical ExportBatch & StoreExportBatch remain intact and downloadable unchanged
        assert client.get("/api/export/batches").json()["total"] == 1
        assert client.get("/api/export/stores/batches").json()["total"] == 1
        assert client.get(prod_batch["download_url"]).content == prod_bytes_before
        assert client.get(store_batch["download_url"]).content == store_bytes_before

        # StoreExportItem still exists for audit traceability
        assert test_db_session.query(StoreExportItem).filter_by(batch_id=store_batch["id"]).count() == 1

        # Uploading a new invoice for the same GSTIN creates a fresh active Store cleanly
        new_inv = _upload_invoice(client, "reupload_new.pdf", "Reupload New")
        _add_product_row(test_db_session, new_inv, "New Plywood", approved=False)
        new_store = repo.upsert_from_extraction(_store_data(gstin="33EXPRT1234A1Z5", doc_no="EXP-002"), new_inv)
        test_db_session.commit()

        assert new_store.id != store.id
        assert new_store.review_status == "pending"
        assert client.get("/api/stores").json()["total"] == 1

    def test_repeated_delete_returns_404_safely(self, client: TestClient):
        inv_id = _upload_invoice(client, "repeat.pdf", "Repeat")
        assert client.delete(f"/api/invoices/{inv_id}").status_code == 200
        second = client.delete(f"/api/invoices/{inv_id}")
        assert second.status_code == 404
        assert second.json()["detail"] == "Invoice not found"

    def test_transaction_rollback_preserves_records_and_pdf_on_failure(
        self, client: TestClient, test_db_session, test_storage, monkeypatch
    ):
        inv_id = _upload_invoice(client, "rollback.pdf", "Rollback")
        inv = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        file_path = inv.file_path
        _add_product_row(test_db_session, inv_id)
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(gstin="33ROLLB1234A1Z5", doc_no="RB-001"), inv_id)
        test_db_session.commit()

        def boom(*args, **kwargs):
            raise RuntimeError("Simulated DB failure during cascade")

        monkeypatch.setattr(StoreRepository, "handle_invoice_deletion", boom)

        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            client.delete(f"/api/invoices/{inv_id}")

        # Everything must remain intact after rollback
        test_db_session.expire_all()
        assert test_db_session.query(Invoice).filter_by(id=inv_id).count() == 1
        assert test_db_session.query(ProductRow).filter_by(invoice_id=inv_id).count() == 1
        assert test_db_session.query(StoreInvoiceLink).filter_by(invoice_id=inv_id).count() == 1
        assert test_db_session.query(Store).filter_by(id=store.id, is_active=True).count() == 1
        assert test_storage.file_exists(file_path) is True
