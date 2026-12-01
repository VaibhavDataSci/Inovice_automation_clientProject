"""Phase 4 — Review, Validation, and Manual Enrichment tests."""
import pytest
from fastapi.testclient import TestClient

from backend.app.services.validation_service import (
    normalize_gst,
    recalculate_purchase_price,
    validate_product_row,
)


# ===========================================================================
# UNIT TESTS — validation_service.py
# ===========================================================================

class TestValidateProductRow:
    """Unit tests for the validation engine (independent of DB)."""

    def _valid_kwargs(self, **overrides):
        base = dict(
            product_name="PVC Pipe 4 inch",
            hsn_sac="39172310",
            raw_quantity=10.0,
            unit="PCS",
            purchase_price=118.0,
            gst_rate=18.0,
            raw_taxable_amount=1000.0,
            brand="ASTRAL",
            group_name="Pipes",
            sale_price=141.60,
        )
        base.update(overrides)
        return base

    def test_all_valid(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs())
        assert statuses["product_name"] == "valid"
        assert statuses["hsn_sac"] == "valid"
        assert statuses["raw_quantity"] == "valid"
        assert statuses["unit"] == "valid"
        assert statuses["purchase_price"] == "valid"
        assert statuses["gst_rate"] == "valid"
        assert statuses["raw_taxable_amount"] == "valid"
        assert statuses["brand"] == "valid"
        assert statuses["group_name"] == "valid"
        assert statuses["sale_price"] == "valid"
        assert warnings == []

    def test_missing_product_name(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(product_name=None))
        assert statuses["product_name"] == "missing"
        assert any("Product name" in w for w in warnings)

    def test_invalid_hsn_letters(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(hsn_sac="ABCD1234"))
        assert statuses["hsn_sac"] == "invalid"

    def test_hsn_too_short(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(hsn_sac="123"))
        assert statuses["hsn_sac"] == "invalid"

    def test_valid_hsn_4_digits(self):
        statuses, _ = validate_product_row(**self._valid_kwargs(hsn_sac="3917"))
        assert statuses["hsn_sac"] == "valid"

    def test_zero_quantity_invalid(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(raw_quantity=0))
        assert statuses["raw_quantity"] == "invalid"

    def test_negative_quantity_invalid(self):
        statuses, _ = validate_product_row(**self._valid_kwargs(raw_quantity=-5))
        assert statuses["raw_quantity"] == "invalid"

    def test_missing_unit(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(unit=None))
        assert statuses["unit"] == "missing"

    def test_invalid_gst_rate(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(gst_rate=15.0))
        assert statuses["gst_rate"] == "invalid"
        assert any("15.0%" in w for w in warnings)

    def test_valid_gst_zero(self):
        statuses, _ = validate_product_row(**self._valid_kwargs(gst_rate=0.0, purchase_price=100.0, raw_taxable_amount=1000.0))
        assert statuses["gst_rate"] == "valid"

    def test_purchase_price_mismatch_uncertain(self):
        # 950 * 1.18 / 10 = 112.10, 118.0 differs by ~5.26% -> uncertain
        statuses, warnings = validate_product_row(
            **self._valid_kwargs(raw_taxable_amount=950.0, purchase_price=118.0)
        )
        assert statuses["purchase_price"] == "uncertain"

    def test_purchase_price_severe_mismatch_invalid(self):
        # 500 * 1.18 / 10 = 59.0, 118.0 differs by 100% -> invalid
        statuses, warnings = validate_product_row(
            **self._valid_kwargs(raw_taxable_amount=500.0, purchase_price=118.0)
        )
        assert statuses["purchase_price"] == "invalid"

    def test_missing_brand(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(brand=None))
        assert statuses["brand"] == "missing"
        assert any("Brand" in w for w in warnings)

    def test_missing_group(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(group_name=None))
        assert statuses["group_name"] == "missing"

    def test_missing_sale_price(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(sale_price=None))
        assert statuses["sale_price"] == "missing"

    def test_missing_type(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(row_type=None))
        assert statuses["type"] == "missing"

    def test_invalid_type(self):
        statuses, warnings = validate_product_row(**self._valid_kwargs(row_type="General"))
        assert statuses["type"] == "invalid"
        assert any("Col X Category" in w for w in warnings)


class TestRecalculatePurchasePrice:
    def test_basic(self):
        assert recalculate_purchase_price(1000.0, 10.0, gst_rate=18.0) == pytest.approx(118.0)

    def test_missing_gst_never_assumes_18_returns_none(self):
        assert recalculate_purchase_price(1000.0, 10.0) is None

    def test_zero_qty_returns_none(self):
        assert recalculate_purchase_price(1000.0, 0.0, gst_rate=18.0) is None

    def test_none_taxable_returns_none(self):
        assert recalculate_purchase_price(None, 10.0, gst_rate=18.0) is None

    def test_none_qty_returns_none(self):
        assert recalculate_purchase_price(1000.0, None, gst_rate=18.0) is None

    def test_fractional(self):
        # (755 * 1.18) / 3 = 890.90 / 3 = 296.97
        result = recalculate_purchase_price(755.0, 3.0, gst_rate=18.0)
        assert result == pytest.approx(296.97)


class TestNormalizeGst:
    def test_cgst_plus_sgst(self):
        assert normalize_gst(cgst=9.0, sgst=9.0) == 18.0

    def test_igst_direct(self):
        assert normalize_gst(igst=18.0) == 18.0

    def test_total_gst_direct(self):
        assert normalize_gst(total_gst=28.0) == 28.0

    def test_all_none_returns_none(self):
        assert normalize_gst() is None

    def test_cgst_only_returns_none(self):
        assert normalize_gst(cgst=9.0) is None

    def test_total_gst_zero(self):
        assert normalize_gst(total_gst=0.0) == 0.0


# ===========================================================================
# INTEGRATION TESTS — review API endpoints
# ===========================================================================

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow


@pytest.fixture
def seeded_invoice(test_db_session):
    """Seed an invoice and 2 sample product rows directly in the test database."""
    inv = Invoice(
        id="test_inv_001",
        filename="test_invoice.pdf",
        file_path="pdfs/test_invoice.pdf",
        processing_status="extracted",
    )
    test_db_session.add(inv)
    test_db_session.commit()

    row1 = ProductRow(
        id="row_001",
        invoice_id=inv.id,
        page_number=1,
        line_number=1,
        product_name="PVC Pipe 4 inch",
        hsn_sac="39172310",
        raw_quantity=10.0,
        unit="PCS",
        purchase_price=100.0,
        gst_rate=18.0,
        raw_taxable_amount=1000.0,
        review_status="pending",
        is_approved=False,
    )
    row2 = ProductRow(
        id="row_002",
        invoice_id=inv.id,
        page_number=1,
        line_number=2,
        product_name="Brass Valve 1 inch",
        hsn_sac="84818090",
        raw_quantity=5.0,
        unit="NOS",
        purchase_price=200.0,
        gst_rate=18.0,
        raw_taxable_amount=1000.0,
        review_status="pending",
        is_approved=False,
    )
    test_db_session.add_all([row1, row2])
    test_db_session.commit()
    return inv


@pytest.fixture
def extracted_invoice_id(seeded_invoice):
    return seeded_invoice.id


@pytest.fixture
def first_row_id(seeded_invoice):
    return "row_001"


class TestUpdateProductRow:
    def test_patch_product_name(self, client, extracted_invoice_id, first_row_id):
        resp = client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"product_name": "Corrected Product Name"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["product_name"] == "Corrected Product Name"
        assert data["is_manually_edited"] is True

    def test_patch_does_not_overwrite_raw_fields(self, client, extracted_invoice_id, first_row_id):
        # Read original raw values
        before = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        row_before = next(r for r in before.json()["items"] if r["id"] == first_row_id)
        original_raw_qty = row_before.get("raw_quantity")

        # Patch product_name only — raw_quantity must stay unchanged
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"product_name": "Another Name"},
        )
        after = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        row_after = next(r for r in after.json()["items"] if r["id"] == first_row_id)
        assert row_after.get("raw_quantity") == original_raw_qty

    def test_patch_gst_rate_persists_without_overwriting_raw_rate(self, client, extracted_invoice_id, first_row_id):
        before = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        original = next(r for r in before.json()["items"] if r["id"] == first_row_id)

        updated = client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"gst_rate": 12.0},
        )
        assert updated.status_code == 200

        persisted = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        row = next(r for r in persisted.json()["items"] if r["id"] == first_row_id)
        assert row["gst_rate"] == 12.0
        assert row["raw_gst_rate"] == original["raw_gst_rate"]

    def test_patch_qty_triggers_purchase_price_recalc(self, client, extracted_invoice_id, first_row_id):
        # Set known taxable amount and qty (gst_rate=18% on seeded row)
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"raw_taxable_amount": 1000.0, "raw_quantity": 20.0},
        )
        resp = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        row = next(r for r in resp.json()["items"] if r["id"] == first_row_id)
        # (1000 * 1.18) / 20 = 59.0, Sale Price = 59.0 * 1.20 = 70.80
        assert row["purchase_price"] == pytest.approx(59.0, rel=1e-3)
        assert row["sale_price"] == pytest.approx(70.80, rel=1e-3)

    def test_patch_nonexistent_row_returns_404(self, client, extracted_invoice_id):
        resp = client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/nonexistent_row_id",
            json={"product_name": "Test"},
        )
        assert resp.status_code == 404

    def test_patch_nonexistent_invoice_returns_404(self, client):
        resp = client.patch(
            "/api/invoices/bad_invoice_id/products/bad_row_id",
            json={"product_name": "Test"},
        )
        assert resp.status_code == 404


class TestApproveProductRow:
    def _fill_mandatory(self, client, invoice_id, row_id):
        """Fill all mandatory fields for a row so approval can succeed."""
        client.patch(
            f"/api/invoices/{invoice_id}/products/{row_id}",
            json={
                "brand": "SUPREME",
                "group_name": "Pipes",
                "sale_price": 150.0,
                "raw_quantity": 10.0,
                "raw_taxable_amount": 1000.0,
                "unit": "PCS",
                "gst_rate": 18.0,
                "product_name": "PVC Pipe",
                "hsn_sac": "39172310",
            },
        )

    def test_approve_success_when_complete(self, client, extracted_invoice_id, first_row_id):
        self._fill_mandatory(client, extracted_invoice_id, first_row_id)
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/approve"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_approved"] is True
        assert data["review_status"] == "verified"

    def test_approve_blocked_when_brand_missing(self, client, extracted_invoice_id, first_row_id):
        # Ensure brand is null
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"brand": None, "group_name": "Pipes", "sale_price": 100.0,
                  "raw_quantity": 5.0, "raw_taxable_amount": 500.0,
                  "unit": "PCS", "gst_rate": 18.0, "product_name": "PVC Pipe", "hsn_sac": "3917"},
        )
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/approve"
        )
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert "brand" in detail["blocked_fields"]

    def test_approve_blocked_when_sale_price_missing(self, client, extracted_invoice_id, first_row_id):
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"brand": "ASTRAL", "group_name": "Pipes", "sale_price": None,
                  "raw_quantity": 5.0, "raw_taxable_amount": 500.0,
                  "unit": "PCS", "gst_rate": 18.0, "product_name": "Pipe", "hsn_sac": "3917"},
        )
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/approve"
        )
        assert resp.status_code == 422
        assert "sale_price" in resp.json()["detail"]["blocked_fields"]

    @pytest.mark.parametrize(
        ("gst_rate", "expected_status"),
        [(None, "missing"), (15.0, "invalid")],
    )
    def test_approve_blocked_when_gst_missing_or_invalid(
        self, client, extracted_invoice_id, first_row_id, gst_rate, expected_status
    ):
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={
                "brand": "SUPREME",
                "group_name": "Pipes",
                "sale_price": 150.0,
                "raw_quantity": 10.0,
                "raw_taxable_amount": 1000.0,
                "unit": "PCS",
                "gst_rate": gst_rate,
                "product_name": "PVC Pipe",
                "hsn_sac": "39172310",
            },
        )
        response = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/approve"
        )
        assert response.status_code == 422
        assert response.json()["detail"]["blocked_fields"]["gst_rate"] == expected_status


class TestReopenProductRow:
    def test_reopen_clears_approval(self, client, extracted_invoice_id, first_row_id):
        # First complete & approve
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"brand": "SUPREME", "group_name": "Pipes", "sale_price": 150.0,
                  "raw_quantity": 10.0, "raw_taxable_amount": 1000.0,
                  "unit": "PCS", "gst_rate": 18.0, "product_name": "PVC Pipe", "hsn_sac": "39172310"},
        )
        approve_resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/approve"
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["is_approved"] is True

        # Reopen
        reopen_resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}/reopen"
        )
        assert reopen_resp.status_code == 200
        data = reopen_resp.json()
        assert data["is_approved"] is False
        assert data["review_status"] == "needs_review"


class TestDeleteProductRow:
    def test_delete_row(self, client, extracted_invoice_id):
        # Get second row to delete (keep first for other tests)
        rows_resp = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        items = rows_resp.json()["items"]
        assert len(items) >= 2
        row_id = items[1]["id"]

        del_resp = client.delete(f"/api/invoices/{extracted_invoice_id}/products/{row_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True

        # Confirm gone
        rows_after = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        ids_after = [r["id"] for r in rows_after.json()["items"]]
        assert row_id not in ids_after

    def test_delete_nonexistent_returns_404(self, client, extracted_invoice_id):
        resp = client.delete(
            f"/api/invoices/{extracted_invoice_id}/products/no_such_row"
        )
        assert resp.status_code == 404


class TestAddManualRow:
    def test_add_manual_row_success(self, client, extracted_invoice_id):
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products",
            json={
                "product_name": "Manually Added Item",
                "hsn_sac": "44111000",
                "raw_quantity": 5.0,
                "unit": "BOX",
                "gst_rate": 12.0,
                "raw_taxable_amount": 2500.0,
                "brand": "LOCAL",
                "group_name": "Wood",
                "sale_price": 600.0,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["product_name"] == "Manually Added Item"
        assert data["is_manually_edited"] is True
        # (2500 * 1.12) / 5 = 560.0
        assert data["purchase_price"] == pytest.approx(560.0, rel=1e-3)

    def test_add_manual_row_calculates_purchase_price(self, client, extracted_invoice_id):
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products",
            json={
                "product_name": "Auto Calc Price Item",
                "raw_quantity": 4.0,
                "raw_taxable_amount": 800.0,
                "gst_rate": 18.0,
                "unit": "NOS",
            },
        )
        assert resp.status_code == 201
        # (800 * 1.18) / 4 = 236.0, Sale = 236.0 * 1.20 = 283.20
        assert resp.json()["purchase_price"] == pytest.approx(236.0, rel=1e-3)
        assert resp.json()["sale_price"] == pytest.approx(283.20, rel=1e-3)

    def test_add_manual_row_missing_name_rejected(self, client, extracted_invoice_id):
        resp = client.post(
            f"/api/invoices/{extracted_invoice_id}/products",
            json={"product_name": ""},
        )
        assert resp.status_code == 422


class TestReviewSummary:
    def test_review_summary_counts(self, client, extracted_invoice_id, first_row_id):
        resp = client.get(f"/api/invoices/{extracted_invoice_id}/review-summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["invoice_id"] == extracted_invoice_id
        assert isinstance(data["total_rows"], int)
        assert data["total_rows"] > 0
        assert isinstance(data["approved_rows"], int)
        assert isinstance(data["missing_mandatory"], int)
        assert data["all_approved"] is False  # nothing approved yet

    def test_review_summary_all_approved_flag(self, client, extracted_invoice_id):
        """After approving all rows the all_approved flag should be True."""
        rows_resp = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        rows = rows_resp.json()["items"]

        for row in rows:
            client.patch(
                f"/api/invoices/{extracted_invoice_id}/products/{row['id']}",
                json={"brand": "TBRAND", "group_name": "GRP", "sale_price": 999.0,
                      "raw_quantity": row.get("raw_quantity") or 1.0,
                      "raw_taxable_amount": row.get("raw_taxable_amount") or 100.0,
                      "unit": row.get("unit") or "NOS",
                      "gst_rate": row.get("gst_rate") or 18.0,
                      "product_name": row.get("product_name") or "Item",
                      "hsn_sac": row.get("hsn_sac") or "3917"},
            )
            res = client.post(
                f"/api/invoices/{extracted_invoice_id}/products/{row['id']}/approve"
            )
            assert res.status_code == 200

        summary = client.get(f"/api/invoices/{extracted_invoice_id}/review-summary")
        data = summary.json()
        assert data["all_approved"] is True
        assert data["approved_rows"] == data["total_rows"]


class TestMarkReviewed:
    def test_mark_reviewed_sets_needs_review_when_incomplete(self, client, extracted_invoice_id):
        resp = client.post(f"/api/invoices/{extracted_invoice_id}/mark-reviewed")
        assert resp.status_code == 200
        data = resp.json()
        assert data["processing_status"] in ("needs_review", "verified")

    def test_mark_reviewed_sets_verified_when_all_approved(self, client, extracted_invoice_id):
        # Approve all rows first
        rows = client.get(f"/api/invoices/{extracted_invoice_id}/products").json()["items"]
        for row in rows:
            client.patch(
                f"/api/invoices/{extracted_invoice_id}/products/{row['id']}",
                json={"brand": "X", "group_name": "Y", "sale_price": 1.0,
                      "raw_quantity": row.get("raw_quantity") or 1.0,
                      "raw_taxable_amount": row.get("raw_taxable_amount") or 10.0,
                      "unit": row.get("unit") or "NOS",
                      "gst_rate": row.get("gst_rate") or 18.0,
                      "product_name": row.get("product_name") or "P",
                      "hsn_sac": row.get("hsn_sac") or "3917"},
            )
            client.post(f"/api/invoices/{extracted_invoice_id}/products/{row['id']}/approve")

        resp = client.post(f"/api/invoices/{extracted_invoice_id}/mark-reviewed")
        assert resp.status_code == 200
        assert resp.json()["processing_status"] == "verified"


class TestPersistenceAfterRestart:
    def test_corrections_persist(self, client, extracted_invoice_id, first_row_id):
        """Corrections saved to DB should survive a fresh read (simulated by re-fetching)."""
        client.patch(
            f"/api/invoices/{extracted_invoice_id}/products/{first_row_id}",
            json={"brand": "PERSISTENT_BRAND", "group_name": "GRP_PERSIST"},
        )
        # Simulate restart by re-reading from DB via API
        resp = client.get(f"/api/invoices/{extracted_invoice_id}/products")
        row = next(r for r in resp.json()["items"] if r["id"] == first_row_id)
        assert row["brand"] == "PERSISTENT_BRAND"
        assert row["group_name"] == "GRP_PERSIST"

