"""Automated test suite for Phase 5: Exact 29-Column Excel Export Engine."""
import io
from pathlib import Path
import openpyxl
import pytest

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.approval import ExportBatch
from backend.app.services.excel_exporter import (
    ExcelExporter,
    validate_row_for_export,
    map_row_to_29_columns,
    TEMPLATE_PATH,
    EXPECTED_COL_COUNT,
)


@pytest.fixture
def sample_invoices_and_rows(test_db_session):
    """Seed 2 invoices with approved and unapproved/incomplete rows."""
    inv1 = Invoice(
        id="inv_test_001",
        filename="invoice_1.pdf",
        file_path="pdfs/invoice_1.pdf",
        supplier_name="Krishna Enterprises",
        processing_status="verified",
    )
    inv2 = Invoice(
        id="inv_test_002",
        filename="invoice_2.pdf",
        file_path="pdfs/invoice_2.pdf",
        supplier_name="Raj Engineers",
        processing_status="needs_review",
    )
    test_db_session.add_all([inv1, inv2])
    test_db_session.commit()

    # Invoice 1: 2 eligible approved rows
    row1 = ProductRow(
        id="row_inv1_1",
        invoice_id="inv_test_001",
        page_number=1,
        line_number=1,
        type="Product",
        product_name="PVC Pipe 4 inch Astral",
        hsn_sac="39172310",
        unit="MTR",
        raw_quantity=10.0,
        raw_taxable_amount=1000.0,
        purchase_price=100.0,
        gst_rate=18.0,
        brand="ASTRAL",
        group_name="Pipes",
        sale_price=130.0,
        is_approved=True,
    )
    row2 = ProductRow(
        id="row_inv1_2",
        invoice_id="inv_test_001",
        page_number=1,
        line_number=2,
        type="Product",
        product_name="PVC Bend 4 inch",
        hsn_sac="39172310",
        unit="PCS",
        raw_quantity=20.0,
        raw_taxable_amount=600.0,
        purchase_price=30.0,
        gst_rate=18.0,
        brand="ASTRAL",
        group_name="Fittings",
        sale_price=45.0,
        is_approved=True,
    )

    # Invoice 2: 1 eligible approved row, 1 unapproved row, 1 incomplete row (missing Brand)
    row3 = ProductRow(
        id="row_inv2_1",
        invoice_id="inv_test_002",
        page_number=1,
        line_number=1,
        type="Product",
        product_name="Brass Valve 1/2 inch",
        hsn_sac="84818090",
        unit="NOS",
        raw_quantity=5.0,
        raw_taxable_amount=750.0,
        purchase_price=150.0,
        gst_rate=18.0,
        brand="ZOLOTO",
        group_name="Valves",
        sale_price=200.0,
        is_approved=True,
    )
    # Unapproved row
    row4 = ProductRow(
        id="row_inv2_2",
        invoice_id="inv_test_002",
        page_number=1,
        line_number=2,
        type="Product",
        product_name="Unapproved Item",
        hsn_sac="84818090",
        unit="NOS",
        raw_quantity=2.0,
        raw_taxable_amount=200.0,
        purchase_price=100.0,
        gst_rate=18.0,
        brand="ZOLOTO",
        group_name="Valves",
        sale_price=150.0,
        is_approved=False,
    )
    # Incomplete row (missing brand and sale price)
    row5 = ProductRow(
        id="row_inv2_3",
        invoice_id="inv_test_002",
        page_number=1,
        line_number=3,
        type="Product",
        product_name="Incomplete Item",
        hsn_sac="84818090",
        unit="NOS",
        raw_quantity=2.0,
        raw_taxable_amount=200.0,
        purchase_price=100.0,
        gst_rate=18.0,
        brand=None,  # Missing
        group_name="Valves",
        sale_price=None,  # Missing
        is_approved=True,  # Even if flagged approved, must be blocked
    )

    test_db_session.add_all([row1, row2, row3, row4, row5])
    test_db_session.commit()
    return {"inv1": inv1, "inv2": inv2}


class TestTemplatePreservation:
    """Verify authoritative template integrity and sample-record exclusion."""

    def test_authoritative_template_exists(self):
        assert TEMPLATE_PATH.exists(), f"Reference template missing at {TEMPLATE_PATH}"

    def test_exact_29_columns_in_template(self):
        wb = openpyxl.load_workbook(str(TEMPLATE_PATH))
        assert "Item Import" in wb.sheetnames
        ws = wb["Item Import"]
        assert ws.max_column == EXPECTED_COL_COUNT

    def test_sample_992_records_excluded_in_export(self, test_db_session, test_storage, sample_invoices_and_rows):
        """Exporting 2 approved items produces exactly 2 data rows (row 2 and 3), not 992+2."""
        exporter = ExcelExporter(template_path=TEMPLATE_PATH)
        batch = exporter.export_invoices(
            invoice_ids=["inv_test_001"],
            db=test_db_session,
            storage=test_storage,
        )

        file_bytes = test_storage.get_file(batch.file_path)
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes))
        ws = wb["Item Import"]

        # Max row must be exactly 1 (header) + 2 (exported items) = 3
        assert ws.max_row == 3
        assert batch.row_count == 2

    def test_exact_sheet_name_preserved(self, test_db_session, test_storage, sample_invoices_and_rows):
        exporter = ExcelExporter(template_path=TEMPLATE_PATH)
        batch = exporter.export_invoices(
            invoice_ids=["inv_test_001"],
            db=test_db_session,
            storage=test_storage,
        )
        file_bytes = test_storage.get_file(batch.file_path)
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes))
        assert wb.sheetnames == ["Item Import"]

    def test_exact_header_text_and_ordering(self, test_db_session, test_storage, sample_invoices_and_rows):
        """Headers in generated file must match template byte-for-byte including line breaks."""
        orig_wb = openpyxl.load_workbook(str(TEMPLATE_PATH))
        orig_headers = [orig_wb["Item Import"].cell(1, col).value for col in range(1, 30)]

        exporter = ExcelExporter(template_path=TEMPLATE_PATH)
        batch = exporter.export_invoices(
            invoice_ids=["inv_test_001"],
            db=test_db_session,
            storage=test_storage,
        )
        file_bytes = test_storage.get_file(batch.file_path)
        gen_wb = openpyxl.load_workbook(io.BytesIO(file_bytes))
        gen_headers = [gen_wb["Item Import"].cell(1, col).value for col in range(1, 30)]

        assert len(gen_headers) == 29
        for col_idx, (orig, gen) in enumerate(zip(orig_headers, gen_headers), 1):
            assert orig == gen, f"Header mismatch at column {col_idx}: {orig!r} vs {gen!r}"


class TestExportEligibilityAndBlocking:
    """Verify strict export gating and blocked row reporting."""

    def test_unapproved_row_is_blocked(self, test_db_session):
        row = ProductRow(
            product_name="Item",
            group_name="G",
            brand="B",
            purchase_price=10.0,
            sale_price=15.0,
            gst_rate=18.0,
            is_approved=False,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("not approved" in i for i in issues)

    def test_missing_brand_is_blocked(self, test_db_session):
        row = ProductRow(
            product_name="Item",
            group_name="G",
            brand=None,
            purchase_price=10.0,
            sale_price=15.0,
            gst_rate=18.0,
            is_approved=True,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("Brand" in i for i in issues)

    def test_missing_type_is_blocked(self, test_db_session):
        """Step 1 verification: Type* (Col A: Product/Service) is mandatory."""
        row = ProductRow(
            type=None,
            product_name="Item",
            group_name="G",
            brand="B",
            purchase_price=10.0,
            sale_price=15.0,
            gst_rate=18.0,
            is_approved=True,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("Type" in i for i in issues)

    def test_invalid_type_is_blocked(self, test_db_session):
        """Step 1 verification: Col A Type cannot be confused with Col X Category (General/Apparel/Footwear)."""
        row = ProductRow(
            type="General",  # Invalid for Col A Type (must be Product or Service)
            product_name="Item",
            group_name="G",
            brand="B",
            purchase_price=10.0,
            sale_price=15.0,
            gst_rate=18.0,
            is_approved=True,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("Col 1 must be 'Product' or 'Service'" in i for i in issues)

    def test_missing_sale_price_is_blocked(self, test_db_session):
        row = ProductRow(
            product_name="Item",
            group_name="G",
            brand="B",
            purchase_price=10.0,
            sale_price=None,
            gst_rate=18.0,
            is_approved=True,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("Sale Price" in i for i in issues)

    def test_invalid_gst_rate_is_blocked(self, test_db_session):
        row = ProductRow(
            product_name="Item",
            group_name="G",
            brand="B",
            purchase_price=10.0,
            sale_price=15.0,
            gst_rate=15.0,  # non-standard
            is_approved=True,
        )
        is_valid, issues = validate_row_for_export(row)
        assert is_valid is False
        assert any("GST Rate" in i for i in issues)

    def test_preview_endpoint_reports_blocked_details(self, client, sample_invoices_and_rows):
        resp = client.post("/api/export/preview", json={"invoice_ids": ["inv_test_001", "inv_test_002"]})
        assert resp.status_code == 200
        data = resp.json()

        assert data["total_selected_invoices"] == 2
        assert data["total_product_rows"] == 5
        assert data["approved_rows"] == 4  # rows 1, 2, 3, 5
        assert data["pending_rows"] == 1   # row 4
        assert data["eligible_rows_count"] == 3  # rows 1, 2, 3
        assert data["blocked_rows_count"] == 2   # row 4 (unapproved) & row 5 (missing brand/sale price)
        assert len(data["blocked_rows"]) == 2

        # Check blocked reason detail
        blocked_ids = [b["row_id"] for b in data["blocked_rows"]]
        assert "row_inv2_2" in blocked_ids
        assert "row_inv2_3" in blocked_ids


class TestMultiInvoiceCombinedExport:
    """Verify combining multiple invoices into one single 29-column workbook."""

    def test_multi_invoice_export_row_count(self, client, sample_invoices_and_rows):
        """Invoice 1 (2 eligible) + Invoice 2 (1 eligible) = 3 combined rows in one workbook."""
        resp = client.post(
            "/api/export/generate",
            json={"invoice_ids": ["inv_test_001", "inv_test_002"]},
        )
        assert resp.status_code == 201
        data = resp.json()

        assert data["row_count"] == 3
        assert data["source_invoice_count"] == 2
        assert set(data["source_invoice_ids"]) == {"inv_test_001", "inv_test_002"}
        assert data["download_url"].startswith("/api/export/batches/")

    def test_exported_workbook_data_integrity(self, client, test_storage, sample_invoices_and_rows):
        """Reopen generated workbook with openpyxl and verify cell contents, types, and absence of None strings."""
        resp = client.post(
            "/api/export/generate",
            json={"invoice_ids": ["inv_test_001", "inv_test_002"]},
        )
        assert resp.status_code == 201
        batch_id = resp.json()["id"]

        # Download via API
        dl_resp = client.get(f"/api/export/batches/{batch_id}/download")
        assert dl_resp.status_code == 200
        assert dl_resp.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        # Reopen with openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        ws = wb["Item Import"]

        assert ws.max_column == 29
        assert ws.max_row == 4  # 1 header + 3 data rows

        # Inspect Row 2 (PVC Pipe from inv1)
        # Col 1: Type
        assert ws.cell(2, 1).value == "Product"
        # Col 2: Group
        assert ws.cell(2, 2).value == "Pipes"
        # Col 3: Brand
        assert ws.cell(2, 3).value == "ASTRAL"
        # Col 5: Product Name
        assert ws.cell(2, 5).value == "PVC Pipe 4 inch Astral"
        # Col 7: Unit
        assert ws.cell(2, 7).value == "MTR"
        # Col 10: Purchase Price (numeric float)
        assert ws.cell(2, 10).value == 100.0
        assert isinstance(ws.cell(2, 10).value, (int, float))
        # Col 11: Sale Price (numeric float)
        assert ws.cell(2, 11).value == 130.0
        assert isinstance(ws.cell(2, 11).value, (int, float))
        # Col 15: GST Rate (numeric float)
        assert ws.cell(2, 15).value == 18.0
        assert isinstance(ws.cell(2, 15).value, (int, float))

        # Verify no string "None" anywhere in cells
        for r in range(2, ws.max_row + 1):
            for c in range(1, 30):
                val = ws.cell(r, c).value
                assert val != "None", f"String 'None' found at cell ({r}, {c})"

    def test_corrected_gst_rate_is_used_in_export(
        self, client, test_storage, sample_invoices_and_rows
    ):
        correction = client.patch(
            "/api/invoices/inv_test_001/products/row_inv1_1",
            json={"gst_rate": 12.0},
        )
        assert correction.status_code == 200
        approval = client.post(
            "/api/invoices/inv_test_001/products/row_inv1_1/approve"
        )
        assert approval.status_code == 200

        export = client.post(
            "/api/export/generate",
            json={"invoice_ids": ["inv_test_001"]},
        )
        assert export.status_code == 201
        download = client.get(
            f"/api/export/batches/{export.json()['id']}/download"
        )
        workbook = openpyxl.load_workbook(io.BytesIO(download.content))
        assert workbook["Item Import"].cell(2, 15).value == 12.0

    def test_export_history_endpoint(self, client, sample_invoices_and_rows):
        # Generate 2 exports
        client.post("/api/export/generate", json={"invoice_ids": ["inv_test_001"]})
        client.post("/api/export/generate", json={"invoice_ids": ["inv_test_001", "inv_test_002"]})

        hist_resp = client.get("/api/export/batches")
        assert hist_resp.status_code == 200
        hist_data = hist_resp.json()
        assert hist_data["total"] >= 2
        assert len(hist_data["batches"]) >= 2
        assert hist_data["batches"][0]["row_count"] in (2, 3)

    def test_export_with_zero_eligible_rows_returns_422(self, client, test_db_session):
        # Invoice with no approved rows
        empty_inv = Invoice(
            id="inv_empty_001",
            filename="empty.pdf",
            file_path="pdfs/empty.pdf",
            processing_status="uploaded",
        )
        test_db_session.add(empty_inv)
        test_db_session.commit()

        resp = client.post("/api/export/generate", json={"invoice_ids": ["inv_empty_001"]})
        assert resp.status_code == 422
        assert "No eligible approved product rows" in resp.json()["detail"]

