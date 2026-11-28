"""Automated test suite for Phase 5: 18-Column Store Excel Export Engine (cust.xlsx / Client Import).

Tests cover:
- Exact worksheet name 'Client Import'
- Exact 18-column structure and header ordering
- Template formatting preservation
- Clean clearance of any sample data rows
- Accurate mapping for all 18 columns (A through R)
- Mandatory field gating (Full Name, Address, State, Country)
- Strict 10-digit Mobile No validation
- Missing optional fields remaining blank
- Country defaulting and provenance are covered by Store extraction/repository tests
- Only approved stores eligible for export
- Unresolved conflicting GSTINs blocked from export
- Multiple suppliers in one export with deduplication
- Primary invoice document reference selection (Col L & Col M)
- Rejection of invalid invoice associations
- Export history and batch traceability (StoreExportBatch & StoreExportItem)
- Historical batch download endpoint with valid MIME headers
- Verification that generated .xlsx reopens cleanly in openpyxl
- Product Details export regression verification
"""

import io
from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.invoice import Invoice
from backend.app.models.store_export import StoreExportBatch, StoreExportItem
from backend.app.services.store_excel_exporter import (
    StoreExcelExporter,
    validate_store_for_export,
    map_store_to_18_columns,
    TEMPLATE_PATH,
    TEMPLATE_SHEET_NAME,
    EXPECTED_COL_COUNT,
    EXPECTED_HEADERS,
)


# ---------------------------------------------------------------------------
# Fixtures & Helpers
# ---------------------------------------------------------------------------

def _make_inv(db, invoice_id: str, inv_number: str = "INV-001") -> Invoice:
    inv = Invoice(
        id=invoice_id,
        filename=f"{invoice_id}.pdf",
        file_path=f"/tmp/{invoice_id}.pdf",
        invoice_number=inv_number,
        processing_status="extracted",
        page_count=1,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


def _make_store(db, store_id: str, **kwargs) -> Store:
    defaults = dict(
        id=store_id,
        full_name="Krishna Woodlam",
        address="123 Industrial Area, Coimbatore",
        city="Coimbatore",
        state="Tamil Nadu",
        country="India",  # Explicitly entered during review
        pin="641001",
        email_id="sales@woodlam.com",
        phone_no="04222345678",
        mobile_no="9856776543",  # Exactly 10 digits
        pan_no="GLBPK2092G",
        pan_source="derived_from_gstin",
        gstin="33GLBPK2092G1ZA",
        default_document_type="Tax Invoice",
        default_document_no="002",
        dob=None,
        anniversary_date=None,
        opening_balance=0.0,
        credit_allowed="Y",
        credit_limit=50000.0,
        review_status="approved",
        duplicate_status="unique",
        is_manually_edited=True,
    )
    defaults.update(kwargs)
    store = Store(**defaults)
    db.add(store)
    db.commit()
    db.refresh(store)
    return store


def _link_invoice(db, store: Store, inv: Invoice, is_primary: bool = True, inv_no: str = "002") -> StoreInvoiceLink:
    link = StoreInvoiceLink(
        store_id=store.id,
        invoice_id=inv.id,
        invoice_number=inv_no,
        invoice_date="2026-04-01",
        document_type="Tax Invoice",
        is_primary=is_primary,
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return link


# ---------------------------------------------------------------------------
# 1. Template Integrity & Preservation Tests
# ---------------------------------------------------------------------------

class TestTemplatePreservation:
    def test_template_file_exists(self):
        assert TEMPLATE_PATH.exists(), f"Missing template at {TEMPLATE_PATH}"

    def test_exact_worksheet_name_client_import(self):
        wb = openpyxl.load_workbook(str(TEMPLATE_PATH))
        assert TEMPLATE_SHEET_NAME in wb.sheetnames
        assert wb.sheetnames == [TEMPLATE_SHEET_NAME], "Template should contain exactly one sheet"
        wb.close()

    def test_exact_18_columns_and_headers(self):
        wb = openpyxl.load_workbook(str(TEMPLATE_PATH))
        ws = wb[TEMPLATE_SHEET_NAME]
        assert ws.max_column == EXPECTED_COL_COUNT == 18

        actual_headers = [ws.cell(row=1, column=c).value for c in range(1, 19)]
        assert actual_headers == EXPECTED_HEADERS, "Header text or ordering does not match authoritative template"
        wb.close()

    def test_template_has_no_initial_sample_data_or_clears_it(self, test_db_session):
        """Exporter must verify max_row is cleared before appending rows."""
        wb = openpyxl.load_workbook(str(TEMPLATE_PATH))
        ws = wb[TEMPLATE_SHEET_NAME]
        # Reference template has only 1 row (headers)
        assert ws.max_row == 1
        wb.close()


# ---------------------------------------------------------------------------
# 2. 18-Column Field Mapping Tests
# ---------------------------------------------------------------------------

class TestFieldMapping:
    def test_all_18_columns_mapped_correctly(self, test_db_session):
        inv = _make_inv(test_db_session, "inv-map-1")
        store = _make_store(test_db_session, "store-map-1")
        link = _link_invoice(test_db_session, store, inv, is_primary=True, inv_no="INV/2026/01")

        cols = map_store_to_18_columns(store, link)
        assert len(cols) == 18

        # Col 1 (A): Full Name
        assert cols[0] == "Krishna Woodlam"
        # Col 2 (B): Address
        assert cols[1] == "123 Industrial Area, Coimbatore"
        # Col 3 (C): City
        assert cols[2] == "Coimbatore"
        # Col 4 (D): State
        assert cols[3] == "Tamil Nadu"
        # Col 5 (E): Country value already persisted on this Store
        assert cols[4] == "India"
        # Col 6 (F): PIN (Numeric digits)
        assert cols[5] == "641001"
        # Col 7 (G): Email ID
        assert cols[6] == "sales@woodlam.com"
        # Col 8 (H): Phone No
        assert cols[7] == "04222345678"
        # Col 9 (I): Mobile No (10 digits)
        assert cols[8] == "9856776543"
        # Col 10 (J): PAN No.
        assert cols[9] == "GLBPK2092G"
        # Col 11 (K): GSTIN
        assert cols[10] == "33GLBPK2092G1ZA"
        # Col 12 (L): Document Type
        assert cols[11] == "Tax Invoice"
        # Col 13 (M): Document No.
        assert cols[12] == "INV/2026/01"
        # Col 14 (N): DOB (None for commercial suppliers)
        assert cols[13] is None
        # Col 15 (O): Anniversary Date (None for commercial suppliers)
        assert cols[14] is None
        # Col 16 (P): Opening Balance
        assert cols[15] == 0.0
        # Col 17 (Q): Credit Allowed
        assert cols[16] == "Y"
        # Col 18 (R): Credit Limit
        assert cols[17] == 50000.0

    def test_missing_optional_fields_remain_blank(self, test_db_session):
        """Optional fields that are None must map to None, never strings like 'None'."""
        inv = _make_inv(test_db_session, "inv-map-2")
        store = _make_store(
            test_db_session,
            "store-map-2",
            city=None,
            pin=None,
            email_id=None,
            phone_no=None,
            mobile_no=None,
            opening_balance=None,
            credit_allowed=None,
            credit_limit=None,
        )
        link = _link_invoice(test_db_session, store, inv)

        cols = map_store_to_18_columns(store, link)
        assert cols[2] is None   # City
        assert cols[5] is None   # PIN
        assert cols[6] is None   # Email ID
        assert cols[7] is None   # Phone No
        assert cols[8] is None   # Optional Mobile No
        assert cols[15] is None  # Opening Balance
        assert cols[16] is None  # Credit Allowed
        assert cols[17] is None  # Credit Limit

    def test_country_mapping_uses_store_value(self, test_db_session):
        """Export maps the country value already defaulted or reviewed on the Store."""
        store = _make_store(test_db_session, "store-map-3", country=None)
        cols = map_store_to_18_columns(store, None)
        assert cols[4] is None  # Directly seeded rows are not changed by export mapping


# ---------------------------------------------------------------------------
# 3. Export Eligibility & Validation Tests
# ---------------------------------------------------------------------------

class TestExportEligibility:
    def test_approved_store_is_eligible(self, test_db_session):
        store = _make_store(test_db_session, "store-elig-1", review_status="approved")
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is True
        assert issues == []

    def test_unapproved_store_is_blocked(self, test_db_session):
        store = _make_store(test_db_session, "store-elig-2", review_status="pending")
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is False
        assert any("not approved" in i for i in issues)

    def test_missing_country_is_eligible(self, test_db_session):
        """Missing country does NOT block export; operator can complete in Excel."""
        store = _make_store(test_db_session, "store-elig-3", country=None)
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is True
        assert issues == []

    def test_missing_address_and_state_is_eligible(self, test_db_session):
        """Missing address and state do NOT block export."""
        store = _make_store(test_db_session, "store-elig-3b", address=None, state=None)
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is True
        assert issues == []

    def test_missing_mobile_is_eligible(self, test_db_session):
        """Missing mobile_no should NOT block export (mobile is now optional)."""
        store = _make_store(test_db_session, "store-elig-4", mobile_no=None)
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is True
        assert not any("Mobile" in i for i in issues)

    def test_invalid_mobile_length_is_blocked(self, test_db_session):
        # 8 digits
        store = _make_store(test_db_session, "store-elig-5", mobile_no="98567765")
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is False
        assert any("10 numeric digits" in i for i in issues)

    def test_non_numeric_mobile_is_blocked_even_with_ten_digits(self, test_db_session):
        store = _make_store(
            test_db_session, "store-elig-invalid-mobile", mobile_no="9876543210x"
        )
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is False
        assert any("10 numeric digits" in i for i in issues)

    def test_unresolved_conflicting_gstin_is_blocked(self, test_db_session):
        store = _make_store(
            test_db_session,
            "store-elig-6",
            duplicate_status="conflicting_gstin",
            review_status="approved",
        )
        is_valid, issues, _ = validate_store_for_export(store)
        assert is_valid is False
        assert any("conflicting GSTIN" in i for i in issues)

    def test_zero_eligible_stores_raises_value_error(self, test_db_session):
        # Only unapproved stores
        _make_store(test_db_session, "store-elig-7", review_status="pending")
        exporter = StoreExcelExporter()
        with pytest.raises(ValueError, match="No eligible approved store records"):
            exporter.export_stores(db=test_db_session)


# ---------------------------------------------------------------------------
# 4. Invoice Reference Selection Tests
# ---------------------------------------------------------------------------

class TestInvoiceReferenceSelection:
    def test_default_primary_invoice_reference_selected(self, test_db_session):
        inv1 = _make_inv(test_db_session, "inv-sel-1", "INV-100")
        inv2 = _make_inv(test_db_session, "inv-sel-2", "INV-200")
        store = _make_store(test_db_session, "store-sel-1")

        _link_invoice(test_db_session, store, inv1, is_primary=True, inv_no="INV-100")
        _link_invoice(test_db_session, store, inv2, is_primary=False, inv_no="INV-200")

        is_valid, _, link = validate_store_for_export(store)
        assert is_valid is True
        assert link is not None
        assert link.invoice_number == "INV-100"

    def test_operator_selected_invoice_override(self, test_db_session):
        inv1 = _make_inv(test_db_session, "inv-sel-3", "INV-300")
        inv2 = _make_inv(test_db_session, "inv-sel-4", "INV-400")
        store = _make_store(test_db_session, "store-sel-2")

        _link_invoice(test_db_session, store, inv1, is_primary=True, inv_no="INV-300")
        _link_invoice(test_db_session, store, inv2, is_primary=False, inv_no="INV-400")

        # Operator explicitly chooses inv2
        is_valid, _, link = validate_store_for_export(store, selected_invoice_id=inv2.id)
        assert is_valid is True
        assert link.invoice_id == inv2.id
        assert link.invoice_number == "INV-400"

    def test_unlinked_invoice_selection_rejected(self, test_db_session):
        store = _make_store(test_db_session, "store-sel-3")
        is_valid, issues, _ = validate_store_for_export(store, selected_invoice_id="unrelated-invoice-id")
        assert is_valid is False
        assert any("does not belong to this supplier" in i for i in issues)


# ---------------------------------------------------------------------------
# 5. Multi-Store Export & Deduplication Tests
# ---------------------------------------------------------------------------

class TestMultiStoreExport:
    def test_multiple_stores_in_one_export(self, test_db_session, test_storage):
        inv1 = _make_inv(test_db_session, "inv-multi-1", "INV-M1")
        inv2 = _make_inv(test_db_session, "inv-multi-2", "INV-M2")

        store1 = _make_store(test_db_session, "store-multi-1", full_name="Alpha Timbers", gstin="33AAA1111A1Z1")
        store2 = _make_store(test_db_session, "store-multi-2", full_name="Beta Glass", gstin="33BBB2222B1Z2")

        _link_invoice(test_db_session, store1, inv1, is_primary=True, inv_no="INV-M1")
        _link_invoice(test_db_session, store2, inv2, is_primary=True, inv_no="INV-M2")

        exporter = StoreExcelExporter()
        batch = exporter.export_stores(db=test_db_session, storage=test_storage)

        assert batch.store_count == 2
        assert len(batch.store_ids) == 2

        # Verify saved workbook
        content = test_storage.get_file(batch.file_path)
        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb[TEMPLATE_SHEET_NAME]
        assert ws.max_row == 3  # 1 header + 2 data rows
        names = {ws.cell(row=r, column=1).value for r in [2, 3]}
        assert names == {"Alpha Timbers", "Beta Glass"}
        wb.close()

    def test_duplicate_supplier_in_selection_appears_only_once(self, test_db_session, test_storage):
        inv = _make_inv(test_db_session, "inv-dup-1")
        store = _make_store(test_db_session, "store-dup-1")
        _link_invoice(test_db_session, store, inv)

        exporter = StoreExcelExporter()
        # Pass same store_id twice
        batch = exporter.export_stores(
            db=test_db_session,
            store_ids=[store.id, store.id],
            storage=test_storage,
        )

        assert batch.store_count == 1
        content = test_storage.get_file(batch.file_path)
        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb[TEMPLATE_SHEET_NAME]
        assert ws.max_row == 2  # exactly 1 data row
        wb.close()

    def test_blank_and_leading_zero_mobile_export_as_text(self, test_db_session, test_storage, monkeypatch):
        from backend.app.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000100")

        inv1 = _make_inv(test_db_session, "inv-mob-blank")
        inv2 = _make_inv(test_db_session, "inv-mob-zero")
        blank_store = _make_store(
            test_db_session,
            "store-mob-blank",
            full_name="Blank Mobile Supplier",
            mobile_no=None,
            gstin="33AAA1111A1Z1",
        )
        zero_store = _make_store(
            test_db_session,
            "store-mob-zero",
            full_name="Leading Zero Supplier",
            mobile_no="0123456789",
            gstin="33BBB2222B1Z2",
        )
        _link_invoice(test_db_session, blank_store, inv1)
        _link_invoice(test_db_session, zero_store, inv2)
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, blank_store)
        test_db_session.commit()

        batch = StoreExcelExporter().export_stores(
            db=test_db_session,
            store_ids=[blank_store.id, zero_store.id],
            storage=test_storage,
        )
        wb = openpyxl.load_workbook(io.BytesIO(test_storage.get_file(batch.file_path)))
        ws = wb[TEMPLATE_SHEET_NAME]
        rows_by_name = {
            ws.cell(row=row, column=1).value: row for row in range(2, ws.max_row + 1)
        }
        blank_cell = ws.cell(rows_by_name[blank_store.full_name], 9)
        zero_cell = ws.cell(rows_by_name[zero_store.full_name], 9)
        assert blank_cell.value == "1000000001"
        assert blank_cell.data_type == "s"
        assert blank_cell.number_format == "@"
        assert zero_cell.value == "0123456789"
        assert zero_cell.data_type == "s"
        assert zero_cell.number_format == "@"
        wb.close()


# ---------------------------------------------------------------------------
# 6. REST API Endpoints Tests
# ---------------------------------------------------------------------------

class TestStoreExportAPI:
    def test_preview_endpoint(self, client: TestClient, test_db_session):
        inv = _make_inv(test_db_session, "api-inv-prev-1")
        store = _make_store(test_db_session, "api-store-prev-1")
        _link_invoice(test_db_session, store, inv, inv_no="002")

        resp = client.post("/api/export/stores/preview", json={})
        assert resp.status_code == 200
        data = resp.json()

        assert data["total_selected"] >= 1
        assert data["eligible_count"] >= 1
        assert data["can_export"] is True

        item = next(i for i in data["items"] if i["store_id"] == store.id)
        assert item["is_eligible"] is True
        assert item["selected_document_no"] == "002"
        assert "full_name" in item["mapped_values"]

    def test_generate_endpoint_success(self, client: TestClient, test_db_session):
        inv = _make_inv(test_db_session, "api-inv-gen-1")
        store = _make_store(test_db_session, "api-store-gen-1")
        _link_invoice(test_db_session, store, inv, inv_no="GEN-100")

        resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert resp.status_code == 201
        data = resp.json()

        assert "id" in data
        assert data["store_count"] == 1
        assert data["filename"].startswith("Export_ClientImport_")
        assert "download_url" in data

    def test_generate_endpoint_zero_eligible_returns_422(self, client: TestClient, test_db_session):
        # Store is unapproved
        store = _make_store(test_db_session, "api-store-gen-2", review_status="pending")
        resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert resp.status_code == 422

    def test_add_mobile_after_export_and_keep_previous_export_immutable(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        from backend.app.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000100")

        inv = _make_inv(test_db_session, "api-inv-mobile-after-export")
        store = _make_store(
            test_db_session,
            "api-store-mobile-after-export",
            mobile_no=None,
            gstin="33CCC3333C1Z3",
        )
        _link_invoice(test_db_session, store, inv, inv_no="MOBILE/001")
        from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store
        allocate_synthetic_mobile_for_store(test_db_session, store)
        test_db_session.commit()

        first_response = client.post(
            "/api/export/stores/generate", json={"store_ids": [store.id]}
        )
        assert first_response.status_code == 201
        first_batch = first_response.json()
        first_download = client.get(first_batch["download_url"])
        assert first_download.status_code == 200
        first_bytes = first_download.content

        first_wb = openpyxl.load_workbook(io.BytesIO(first_bytes))
        first_ws = first_wb[TEMPLATE_SHEET_NAME]
        assert first_ws.cell(2, 9).value == "1000000001"
        first_wb.close()

        reopened = client.post(f"/api/stores/{store.id}/reopen")
        assert reopened.status_code == 200
        patched = client.patch(
            f"/api/stores/{store.id}",
            json={
                "mobile_no": "0123456789",
                "expected_updated_at": reopened.json()["updated_at"],
            },
        )
        assert patched.status_code == 200
        assert patched.json()["mobile_no"] == "0123456789"
        assert client.post(f"/api/stores/{store.id}/approve").status_code == 200

        second_response = client.post(
            "/api/export/stores/generate", json={"store_ids": [store.id]}
        )
        assert second_response.status_code == 201
        second_batch = second_response.json()
        assert second_batch["id"] != first_batch["id"]

        second_download = client.get(second_batch["download_url"])
        assert second_download.status_code == 200
        second_wb = openpyxl.load_workbook(io.BytesIO(second_download.content))
        second_ws = second_wb[TEMPLATE_SHEET_NAME]
        mobile_cell = second_ws.cell(2, 9)
        assert mobile_cell.value == "0123456789"
        assert mobile_cell.data_type == "s"
        assert mobile_cell.number_format == "@"
        second_wb.close()

        # A later edit/export creates a new batch and never mutates the old file.
        assert client.get(first_batch["download_url"]).content == first_bytes
        assert test_db_session.query(Store).filter_by(id=store.id).count() == 1
        assert (
            test_db_session.query(StoreExportBatch)
            .filter(StoreExportBatch.id.in_([first_batch["id"], second_batch["id"]]))
            .count()
            == 2
        )

    def test_list_batches_and_download_flow(self, client: TestClient, test_db_session):
        inv = _make_inv(test_db_session, "api-inv-hist-1")
        store = _make_store(test_db_session, "api-store-hist-1")
        _link_invoice(test_db_session, store, inv)

        # Generate a batch
        gen_resp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert gen_resp.status_code == 201
        batch_id = gen_resp.json()["id"]

        # List batches
        list_resp = client.get("/api/export/stores/batches")
        assert list_resp.status_code == 200
        history_data = list_resp.json()
        assert history_data["total"] >= 1
        assert any(b["id"] == batch_id for b in history_data["batches"])

        # Download batch file
        dl_resp = client.get(f"/api/export/stores/batches/{batch_id}/download")
        assert dl_resp.status_code == 200
        assert "spreadsheetml.sheet" in dl_resp.headers["content-type"]
        assert "attachment" in dl_resp.headers["content-disposition"]

        # Reopen downloaded workbook
        wb = openpyxl.load_workbook(io.BytesIO(dl_resp.content))
        assert wb.sheetnames == ["Client Import"]
        ws = wb["Client Import"]
        assert ws.max_column == 18
        assert ws.cell(row=2, column=1).value == store.full_name
        wb.close()

    def test_download_nonexistent_batch_returns_404(self, client: TestClient):
        resp = client.get("/api/export/stores/batches/nonexistent-id/download")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 7. Traceability Tests
# ---------------------------------------------------------------------------

class TestStoreExportTraceability:
    def test_batch_and_items_recorded_in_db(self, test_db_session, test_storage):
        inv = _make_inv(test_db_session, "trace-inv-1", "INV-T1")
        store = _make_store(test_db_session, "trace-store-1")
        _link_invoice(test_db_session, store, inv, inv_no="INV-T1")

        exporter = StoreExcelExporter()
        batch = exporter.export_stores(db=test_db_session, storage=test_storage)

        # Inspect database records
        db_batch = test_db_session.query(StoreExportBatch).filter_by(id=batch.id).first()
        assert db_batch is not None
        assert db_batch.store_count == 1
        assert db_batch.invoice_references[store.id] == "INV-T1"

        items = test_db_session.query(StoreExportItem).filter_by(batch_id=batch.id).all()
        assert len(items) == 1
        assert items[0].store_id == store.id
        assert items[0].document_no_used == "INV-T1"
        assert items[0].document_type_used == "Tax Invoice"


# ---------------------------------------------------------------------------
# 8. Product Details Regression Guard
# ---------------------------------------------------------------------------

class TestProductExportRegressionGuard:
    def test_product_export_template_unaltered(self):
        """Ensure Product_Master_Data.xlsx remains the 29-column Item Import template."""
        from backend.app.services.excel_exporter import TEMPLATE_PATH as PROD_TEMPLATE_PATH
        wb = openpyxl.load_workbook(str(PROD_TEMPLATE_PATH))
        assert "Item Import" in wb.sheetnames
        ws = wb["Item Import"]
        assert ws.max_column == 29
        wb.close()
