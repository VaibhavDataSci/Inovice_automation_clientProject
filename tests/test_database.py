from datetime import datetime, timezone
import pytest
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.approval import ExportBatch


def test_create_and_retrieve_invoice(test_db_session):
    invoice = Invoice(
        filename="test_invoice.pdf",
        file_path="pdfs/test_invoice.pdf",
        file_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        file_size_bytes=10240,
        page_count=2,
        supplier_name="Krishna Enterprises",
        supplier_gstin="33ALLPD1123F1ZT",
        invoice_number="3/26-27",
        invoice_date="01-04-2026",
        buyer_name="Sri Jain Plywoods & Glasses",
        buyer_gstin="33AAEFJ6707B1ZU",
        total_taxable_amount=7072.00,
        total_tax_amount=1272.96,
        total_invoice_amount=8345.00,
        processing_status="extracted",
    )
    test_db_session.add(invoice)
    test_db_session.commit()

    retrieved = test_db_session.query(Invoice).filter_by(invoice_number="3/26-27").first()
    assert retrieved is not None
    assert retrieved.supplier_name == "Krishna Enterprises"
    assert retrieved.page_count == 2
    assert retrieved.total_invoice_amount == 8345.00
    assert retrieved.processing_status == "extracted"


def test_invoice_product_rows_relationship(test_db_session):
    invoice = Invoice(
        filename="sample.pdf",
        file_path="pdfs/sample.pdf",
        supplier_name="Shree Vari Enterprises",
        processing_status="needs_review",
    )
    test_db_session.add(invoice)
    test_db_session.flush()

    row1 = ProductRow(
        invoice_id=invoice.id,
        page_number=1,
        line_number=1,
        type="Product",
        product_name="FEVICOL HEATX NF [ 1LT X 10 ]",
        print_name="FEVICOL HEATX NF [ 1LT X 10 ]",
        unit="NOS",
        purchase_price=406.31,
        hsn_sac="35061000",
        gst_rate=18.0,
        review_status="needs_review",
        is_approved=False,
    )
    row2 = ProductRow(
        invoice_id=invoice.id,
        page_number=1,
        line_number=2,
        type="Product",
        product_name="FEVICOL HEATX NF [ 2 X 5 LT ]",
        print_name="FEVICOL HEATX NF [ 2 X 5 LT ]",
        unit="NOS",
        purchase_price=758.72,
        hsn_sac="35069190",
        gst_rate=18.0,
        review_status="needs_review",
        is_approved=False,
    )
    test_db_session.add_all([row1, row2])
    test_db_session.commit()

    # Query invoice and check relationship
    saved_invoice = test_db_session.query(Invoice).filter_by(id=invoice.id).first()
    assert len(saved_invoice.products) == 2
    assert saved_invoice.products[0].product_name == "FEVICOL HEATX NF [ 1LT X 10 ]"
    assert saved_invoice.products[1].purchase_price == 758.72
    assert saved_invoice.products[0].is_approved is False

    # Simulate manual user input: Brand, Group, Sale Price, and Approval
    saved_invoice.products[0].brand = "Pidilite"
    saved_invoice.products[0].group_name = "Adhesive"
    saved_invoice.products[0].sale_price = 450.00
    saved_invoice.products[0].is_approved = True
    saved_invoice.products[0].approved_at = datetime.now(timezone.utc)
    saved_invoice.products[0].approved_by = "test_user"
    saved_invoice.products[0].review_status = "verified"
    test_db_session.commit()

    updated_row = test_db_session.query(ProductRow).filter_by(id=row1.id).first()
    assert updated_row.brand == "Pidilite"
    assert updated_row.sale_price == 450.00
    assert updated_row.is_approved is True
    assert updated_row.review_status == "verified"


def test_cascade_delete(test_db_session):
    invoice = Invoice(
        filename="cascade_test.pdf",
        file_path="pdfs/cascade_test.pdf",
        supplier_name="Test Supplier",
    )
    test_db_session.add(invoice)
    test_db_session.flush()

    row = ProductRow(
        invoice_id=invoice.id,
        product_name="Test Item",
        line_number=1,
    )
    test_db_session.add(row)
    test_db_session.commit()

    # Delete invoice
    test_db_session.delete(invoice)
    test_db_session.commit()

    # Verify associated product row was also deleted
    orphan = test_db_session.query(ProductRow).filter_by(invoice_id=invoice.id).first()
    assert orphan is None


def test_create_and_retrieve_export_batch(test_db_session):
    batch = ExportBatch(
        filename="Product_Master_Export_20261113.xlsx",
        file_path="exports/Product_Master_Export_20261113.xlsx",
        row_count=15,
        source_invoice_count=2,
        source_invoice_ids=["inv_01", "inv_02"],
        exported_by="admin",
    )
    test_db_session.add(batch)
    test_db_session.commit()

    retrieved = test_db_session.query(ExportBatch).filter_by(id=batch.id).first()
    assert retrieved is not None
    assert retrieved.row_count == 15
    assert retrieved.source_invoice_count == 2
    assert "inv_01" in retrieved.source_invoice_ids

