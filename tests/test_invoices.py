import io
from pathlib import Path
import pytest
from backend.app.models.invoice import Invoice
from backend.app.config import get_settings


def create_minimal_pdf_bytes(title: str = "Test Invoice") -> bytes:
    """Generates a small valid PDF using PyMuPDF."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), f"Tax Invoice: {title}", fontsize=14)
    page.insert_text((50, 80), "Supplier: Krishna Enterprises", fontsize=10)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_single_pdf_upload(client):
    pdf_bytes = create_minimal_pdf_bytes("Single Upload")
    files = [("files", ("single_inv.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]

    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["total_files"] == 1
    assert data["uploaded_count"] == 1
    assert data["duplicate_count"] == 0
    assert data["failed_count"] == 0

    item = data["items"][0]
    assert item["status"] == "uploaded"
    assert item["filename"] == "single_inv.pdf"
    assert item["invoice"]["page_count"] == 1
    assert item["invoice"]["processing_status"] == "ready_for_ocr"
    assert item["sha256"] is not None


def test_multiple_pdf_batch_upload(client):
    pdf1 = create_minimal_pdf_bytes("Batch Item 1")
    pdf2 = create_minimal_pdf_bytes("Batch Item 2")

    files = [
        ("files", ("inv1.pdf", io.BytesIO(pdf1), "application/pdf")),
        ("files", ("inv2.pdf", io.BytesIO(pdf2), "application/pdf")),
    ]

    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["total_files"] == 2
    assert data["uploaded_count"] == 2
    assert data["failed_count"] == 0

    batch_id = data["batch_id"]
    assert batch_id is not None

    # Verify both records share the batch_id
    list_res = client.get(f"/api/invoices?batch_id={batch_id}")
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["total"] == 2


def test_multipage_real_sample_upload(client):
    sample_pdf_path = Path("reference/IMG_20261104_0002_NEW.pdf")
    assert sample_pdf_path.is_file(), "Reference PDF must exist"
    real_pdf_bytes = sample_pdf_path.read_bytes()

    files = [("files", ("Real_Sample_10_Pages.pdf", io.BytesIO(real_pdf_bytes), "application/pdf"))]
    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["uploaded_count"] == 1

    item = data["items"][0]
    assert item["invoice"]["page_count"] == 10
    assert item["invoice"]["file_size_bytes"] == len(real_pdf_bytes)


def test_duplicate_pdf_detection_and_skip(client):
    pdf_bytes = create_minimal_pdf_bytes("Duplicate Test")
    files1 = [("files", ("original.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]

    # First upload succeeds
    res1 = client.post("/api/invoices/upload", files=files1)
    assert res1.status_code == 200
    assert res1.json()["uploaded_count"] == 1
    first_id = res1.json()["items"][0]["invoice"]["id"]

    # Second upload of identical file without allow_duplicate flag
    files2 = [("files", ("duplicate_copy.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    res2 = client.post("/api/invoices/upload", files=files2, data={"allow_duplicate": "false"})
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["uploaded_count"] == 0
    assert data2["duplicate_count"] == 1
    item2 = data2["items"][0]
    assert item2["status"] == "duplicate_warning"
    assert item2["existing_invoice_id"] == first_id
    assert "Duplicate file detected" in item2["error"]

    # Third upload WITH allow_duplicate=true succeeds and creates distinct record
    files3 = [("files", ("forced_duplicate.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    res3 = client.post("/api/invoices/upload", files=files3, data={"allow_duplicate": "true"})
    assert res3.status_code == 200
    data3 = res3.json()
    assert data3["uploaded_count"] == 1
    forced_id = data3["items"][0]["invoice"]["id"]
    assert forced_id != first_id


def test_corrupt_pdf_rejection(client):
    corrupt_bytes = b"%PDF-1.4\nSome broken trailer and damaged internal xref table \x00\xff"
    files = [("files", ("corrupted.pdf", io.BytesIO(corrupt_bytes), "application/pdf"))]

    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["uploaded_count"] == 0
    assert data["failed_count"] == 1
    item = data["items"][0]
    assert item["status"] == "failed"
    assert "Corrupt or unreadable PDF" in item["error"]


def test_non_pdf_file_rejection(client):
    text_content = b"This is just a plain text file masquerading as a PDF."
    files = [("files", ("fake.pdf", io.BytesIO(text_content), "application/pdf"))]

    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["failed_count"] == 1
    assert "Invalid file format" in data["items"][0]["error"]


def test_empty_file_rejection(client):
    files = [("files", ("empty.pdf", io.BytesIO(b""), "application/pdf"))]
    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    assert response.json()["failed_count"] == 1
    assert "empty" in response.json()["items"][0]["error"].lower()


def test_oversized_file_rejection(client, monkeypatch):
    # Set a tiny max upload limit for testing
    settings = get_settings()
    monkeypatch.setattr(settings, "max_upload_size_bytes", 100)

    pdf_bytes = create_minimal_pdf_bytes("Large")
    files = [("files", ("large.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]

    response = client.post("/api/invoices/upload", files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["failed_count"] == 1
    assert "exceeds maximum allowed limit" in data["items"][0]["error"]


def test_download_and_view_invoice_pdf(client):
    pdf_bytes = create_minimal_pdf_bytes("Download Test")
    files = [("files", ("view_test.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    upload_res = client.post("/api/invoices/upload", files=files)
    invoice_id = upload_res.json()["items"][0]["invoice"]["id"]

    # Inline stream
    inline_res = client.get(f"/api/invoices/{invoice_id}/file")
    assert inline_res.status_code == 200
    assert inline_res.headers["content-type"] == "application/pdf"
    assert 'inline; filename="view_test.pdf"' in inline_res.headers["content-disposition"]
    assert inline_res.content == pdf_bytes

    # Attachment download
    dl_res = client.get(f"/api/invoices/{invoice_id}/file?download=true")
    assert dl_res.status_code == 200
    assert 'attachment; filename="view_test.pdf"' in dl_res.headers["content-disposition"]


def test_retry_invoice(client):
    pdf_bytes = create_minimal_pdf_bytes("Retry Test")
    files = [("files", ("retry_inv.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    upload_res = client.post("/api/invoices/upload", files=files)
    invoice_id = upload_res.json()["items"][0]["invoice"]["id"]

    # Mark as failed
    patch_res = client.patch(f"/api/invoices/{invoice_id}/status", json={"status": "failed"})
    assert patch_res.status_code == 200
    assert patch_res.json()["processing_status"] == "failed"

    # Retry invoice
    retry_res = client.post(f"/api/invoices/{invoice_id}/retry")
    assert retry_res.status_code == 200
    assert retry_res.json()["processing_status"] == "ready_for_ocr"
    assert retry_res.json()["error_message"] is None


def test_delete_invoice_and_storage_cleanup(client, test_storage):
    pdf_bytes = create_minimal_pdf_bytes("Delete Test")
    files = [("files", ("delete_inv.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    upload_res = client.post("/api/invoices/upload", files=files)
    inv_data = upload_res.json()["items"][0]["invoice"]
    invoice_id = inv_data["id"]
    file_path = inv_data["file_path"]

    assert test_storage.file_exists(file_path) is True

    # Delete invoice
    del_res = client.delete(f"/api/invoices/{invoice_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    # Verify DB record is gone
    get_res = client.get(f"/api/invoices/{invoice_id}")
    assert get_res.status_code == 404

    # Verify storage file was purged
    assert test_storage.file_exists(file_path) is False


def test_view_invoice_pdf_alias_endpoint(client):
    pdf_bytes = create_minimal_pdf_bytes("PDF Alias Test")
    files = [("files", ("alias_test.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    upload_res = client.post("/api/invoices/upload", files=files)
    invoice_id = upload_res.json()["items"][0]["invoice"]["id"]

    # Stream using /{invoice_id}/pdf alias
    pdf_res = client.get(f"/api/invoices/{invoice_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert 'inline; filename="alias_test.pdf"' in pdf_res.headers["content-disposition"]
    assert pdf_res.content == pdf_bytes

    # Missing invoice returns 404
    missing_res = client.get("/api/invoices/non_existent_id/pdf")
    assert missing_res.status_code == 404
    assert missing_res.json()["detail"] == "Invoice not found"


def test_delete_invoice_cleans_up_store_invoice_links(client, test_db_session):
    from backend.app.models.store import Store, StoreInvoiceLink
    pdf_bytes = create_minimal_pdf_bytes("Link Cascade Test")
    files = [("files", ("cascade_inv.pdf", io.BytesIO(pdf_bytes), "application/pdf"))]
    upload_res = client.post("/api/invoices/upload", files=files)
    invoice_id = upload_res.json()["items"][0]["invoice"]["id"]

    # Create Store and Link
    store = Store(full_name="Cascade Supplier", gstin="33AAAAA0000A1Z5", review_status="pending")
    test_db_session.add(store)
    test_db_session.flush()

    link = StoreInvoiceLink(
        store_id=store.id,
        invoice_id=invoice_id,
        invoice_number="INV/CASCADE/1",
        is_primary=True,
    )
    test_db_session.add(link)
    test_db_session.commit()

    # Verify link exists
    assert test_db_session.query(StoreInvoiceLink).filter_by(invoice_id=invoice_id).count() == 1

    # Delete invoice via API
    del_res = client.delete(f"/api/invoices/{invoice_id}")
    assert del_res.status_code == 200

    # Verify link is deleted (no orphan link)
    assert test_db_session.query(StoreInvoiceLink).filter_by(invoice_id=invoice_id).count() == 0

