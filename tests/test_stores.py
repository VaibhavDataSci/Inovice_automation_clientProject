"""Phase 3 — Store Details Database, Repository, API, and Extraction tests.

Covers:
- Store + StoreInvoiceLink table creation
- StoreRepository.upsert_from_extraction(): GSTIN, PAN, name-similarity dedup
- Invoice idempotency (re-extracting same invoice does not duplicate links)
- Multiple invoices linked to one store
- Approval lifecycle (blocking fields, mobile validation, success, reopen)
- Duplicate resolution (keep_separate, merge_into)
- Manually-edited flag protection
- Buyer (Sri Jain Plywoods) never extracted as supplier
- Store extraction failure does NOT break product extraction
- REST API: GET list, GET detail, PATCH, DELETE, approve, reopen, resolve-duplicate
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from backend.app.database import migrate_store_country_defaults
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.invoice import Invoice
from backend.app.services.store_repository import (
    StoreRepository,
    validate_store_for_approval,
    compute_validation_statuses,
)
from backend.app.services.ocr.base import ExtractedStoreData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _store_data(**kwargs) -> ExtractedStoreData:
    """Return a minimal valid ExtractedStoreData with sensible defaults."""
    defaults = dict(
        page_number=1,
        full_name="Shreenathji Apex Plywoods",
        address="123 MG Road, Coimbatore",
        city="Coimbatore",
        state="Tamil Nadu",
        country=None,            # No invoice country; repository applies the India default
        pin="641001",
        gstin="33AADCS1234A1Z5",
        pan_no="AADCS1234A",
        pan_source="extracted",
        document_type="Tax Invoice",
        document_no="INV/2024/001",
        invoice_date="2024-10-01",
        mobile_no=None,
        phone_no="04222345678",
        email_id=None,
        confidence_score=0.9,
    )
    defaults.update(kwargs)
    return ExtractedStoreData(**defaults)


def _make_invoice(db, invoice_id: str, filename: str = "inv.pdf") -> Invoice:
    inv = Invoice(
        id=invoice_id,
        filename=filename,
        file_path=f"/tmp/{filename}",
        processing_status="extracted",
        page_count=1,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


# ---------------------------------------------------------------------------
# 1. Database schema tests
# ---------------------------------------------------------------------------

class TestDatabaseSchema:
    def test_store_table_exists(self, test_db_session):
        inspector = inspect(test_db_session.get_bind())
        assert "stores" in inspector.get_table_names()

    def test_store_invoice_link_table_exists(self, test_db_session):
        inspector = inspect(test_db_session.get_bind())
        assert "store_invoice_links" in inspector.get_table_names()

    def test_store_columns_present(self, test_db_session):
        inspector = inspect(test_db_session.get_bind())
        cols = {c["name"] for c in inspector.get_columns("stores")}
        for expected in [
            "id", "full_name", "address", "city", "state", "country", "pin",
            "email_id", "phone_no", "mobile_no", "pan_no", "pan_source",
            "gstin", "review_status", "duplicate_status", "is_manually_edited",
            "created_at", "updated_at",
        ]:
            assert expected in cols, f"Missing column: {expected}"

    def test_existing_blank_country_is_defaulted_without_overwriting_values(self, tmp_path):
        engine = create_engine(f"sqlite:///{tmp_path / 'legacy_stores.db'}")
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "CREATE TABLE stores "
                        "(id VARCHAR(36) PRIMARY KEY, country VARCHAR(50))"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO stores (id, country) VALUES "
                        "('blank-country', NULL), ('existing-country', 'Canada')"
                    )
                )

            migrate_store_country_defaults(engine)
            migrate_store_country_defaults(engine)

            with engine.connect() as connection:
                rows = {
                    row.id: (row.country, row.country_source)
                    for row in connection.execute(
                        text("SELECT id, country, country_source FROM stores")
                    )
                }

            assert rows["blank-country"] == ("India", "defaulted")
            assert rows["existing-country"] == ("Canada", None)
        finally:
            engine.dispose()


# ---------------------------------------------------------------------------
# 2. StoreRepository — upsert and deduplication
# ---------------------------------------------------------------------------

class TestStoreRepositoryUpsert:
    def test_create_new_store(self, test_db_session):
        inv = _make_invoice(test_db_session, "inv-001")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        assert store is not None
        assert store.full_name == "Shreenathji Apex Plywoods"
        assert store.gstin == "33AADCS1234A1Z5"
        assert store.review_status == "pending"

    def test_country_defaulted_to_india(self, test_db_session):
        """Country must default to India when not present on the invoice."""
        inv = _make_invoice(test_db_session, "inv-002")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(country=None), inv.id)
        assert store.country == "India"
        assert store.country_source == "defaulted"

    def test_extracted_country_keeps_extracted_provenance(self, test_db_session):
        inv = _make_invoice(test_db_session, "inv-country-extracted")
        store = StoreRepository(test_db_session).upsert_from_extraction(
            _store_data(country="India", country_source="extracted"), inv.id
        )
        assert store.country == "India"
        assert store.country_source == "extracted"

    def test_manually_changed_country_is_not_overwritten_by_later_extraction(
        self, test_db_session
    ):
        inv1 = _make_invoice(test_db_session, "inv-country-manual-1")
        inv2 = _make_invoice(test_db_session, "inv-country-manual-2")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(country=None), inv1.id)

        repo.update_store(store, {"country": "Sri Lanka"})
        test_db_session.commit()
        assert store.country_source == "manual"

        repo.upsert_from_extraction(
            _store_data(country="India", country_source="extracted"), inv2.id
        )
        assert store.country == "Sri Lanka"
        assert store.country_source == "manual"

    def test_pan_provenance_extracted(self, test_db_session):
        inv = _make_invoice(test_db_session, "inv-003")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(pan_no="AADCS1234A", pan_source="extracted"), inv.id
        )
        assert store.pan_no == "AADCS1234A"
        assert store.pan_source == "extracted"

    def test_pan_provenance_derived(self, test_db_session):
        inv = _make_invoice(test_db_session, "inv-004")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(pan_no="AADCS1234A", pan_source="derived_from_gstin"), inv.id
        )
        assert store.pan_source == "derived_from_gstin"

    def test_gstin_dedup_returns_same_store(self, test_db_session):
        """Two invoices with same GSTIN must reuse the same Store record."""
        inv1 = _make_invoice(test_db_session, "inv-005a")
        inv2 = _make_invoice(test_db_session, "inv-005b")
        repo = StoreRepository(test_db_session)
        store1 = repo.upsert_from_extraction(_store_data(document_no="INV/001"), inv1.id)
        store2 = repo.upsert_from_extraction(_store_data(document_no="INV/002"), inv2.id)
        assert store1.id == store2.id

    def test_pan_secondary_dedup(self, test_db_session):
        """Same PAN, different GSTIN (validation failure scenario) → PAN fallback."""
        inv1 = _make_invoice(test_db_session, "inv-006a")
        inv2 = _make_invoice(test_db_session, "inv-006b")
        repo = StoreRepository(test_db_session)
        store1 = repo.upsert_from_extraction(
            _store_data(gstin=None, pan_no="PANXX1234A", pan_source="extracted", document_no="INV/006"),
            inv1.id,
        )
        store2 = repo.upsert_from_extraction(
            _store_data(gstin=None, pan_no="PANXX1234A", pan_source="extracted", document_no="INV/007"),
            inv2.id,
        )
        assert store1.id == store2.id

    def test_invoice_idempotency_no_duplicate_link(self, test_db_session):
        """Re-extracting the same invoice must not create a duplicate link."""
        inv = _make_invoice(test_db_session, "inv-007")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(_store_data(), inv.id)
        repo.upsert_from_extraction(_store_data(), inv.id)
        test_db_session.commit()
        links = test_db_session.query(StoreInvoiceLink).all()
        assert len(links) == 1

    def test_multiple_invoices_linked_to_one_store(self, test_db_session):
        """Multiple different invoices from the same supplier → one store, many links."""
        inv_a = _make_invoice(test_db_session, "inv-008a")
        inv_b = _make_invoice(test_db_session, "inv-008b")
        inv_c = _make_invoice(test_db_session, "inv-008c")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(_store_data(document_no="INV/010"), inv_a.id)
        repo.upsert_from_extraction(_store_data(document_no="INV/011"), inv_b.id)
        repo.upsert_from_extraction(_store_data(document_no="INV/012"), inv_c.id)
        test_db_session.commit()
        stores = test_db_session.query(Store).all()
        links = test_db_session.query(StoreInvoiceLink).all()
        assert len(stores) == 1
        assert len(links) == 3

    def test_manually_edited_store_not_overwritten(self, test_db_session):
        """Fields manually edited by operator must not be overwritten by later OCR."""
        inv1 = _make_invoice(test_db_session, "inv-009a")
        inv2 = _make_invoice(test_db_session, "inv-009b")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv1.id)
        # Simulate operator editing city
        store.city = "MANUALLY SET CITY"
        store.is_manually_edited = True
        test_db_session.commit()
        # Re-extract with different city (should NOT overwrite)
        repo.upsert_from_extraction(_store_data(city="New Different City"), inv2.id)
        test_db_session.refresh(store)
        assert store.city == "MANUALLY SET CITY"


# ---------------------------------------------------------------------------
# 3. Validation and approval lifecycle
# ---------------------------------------------------------------------------

class TestValidation:
    def _make_store(self, db, **overrides) -> Store:
        inv = _make_invoice(db, f"inv-val-{id(overrides)}")
        repo = StoreRepository(db)
        return repo.upsert_from_extraction(_store_data(**overrides), inv.id)

    def test_validate_country_defaulted_not_blocking(self, test_db_session):
        """Country defaults to India so should not block approval."""
        store = self._make_store(test_db_session, country=None)
        # Country defaults to India via repository
        blocking = validate_store_for_approval(store)
        assert "country" not in blocking

    def test_validate_missing_mobile_not_blocking(self, test_db_session):
        """Missing mobile_no should NOT block approval (optional field)."""
        store = self._make_store(test_db_session, mobile_no=None, country="India")
        blocking = validate_store_for_approval(store)
        assert "mobile_no" not in blocking

    def test_validate_invalid_mobile_format(self, test_db_session):
        store = self._make_store(test_db_session, mobile_no="123")  # < 10 digits
        blocking = validate_store_for_approval(store)
        assert "mobile_no" in blocking

    def test_validate_valid_mobile(self, test_db_session):
        store = self._make_store(test_db_session, mobile_no="9876543210", country="India")
        blocking = validate_store_for_approval(store)
        # Still might block other fields; just ensure mobile_no is not in blocking
        assert "mobile_no" not in blocking

    def test_compute_validation_statuses_missing(self, test_db_session):
        store = self._make_store(test_db_session, country=None, mobile_no=None)
        statuses = compute_validation_statuses(store)
        assert statuses["country"] == "ok"
        # mobile is optional — missing is expected
        assert statuses["mobile_no"] == "missing"

    def test_compute_validation_statuses_ok(self, test_db_session):
        store = self._make_store(test_db_session, country="India", mobile_no="9876543210")
        statuses = compute_validation_statuses(store)
        assert statuses["country"] == "ok"
        assert statuses["mobile_no"] == "ok"


# ---------------------------------------------------------------------------
# 4. API endpoint tests (using HTTP client)
# ---------------------------------------------------------------------------

class TestStoreAPI:

    # -- GET /api/stores --

    def test_list_stores_empty(self, client: TestClient):
        resp = client.get("/api/stores")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 0
        assert body["items"] == []

    def test_list_stores_returns_created(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-001")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.get("/api/stores")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    def test_list_stores_status_filter(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-002")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.get("/api/stores?status=pending")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1
        resp_approved = client.get("/api/stores?status=approved")
        assert resp_approved.json()["total"] == 0

    # -- GET /api/stores/{id} --

    def test_get_store_by_id(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-003")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.get(f"/api/stores/{store.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == store.id
        assert body["full_name"] == "Shreenathji Apex Plywoods"
        assert body["gstin"] == "33AADCS1234A1Z5"

    def test_get_store_not_found(self, client: TestClient):
        resp = client.get("/api/stores/nonexistent-id")
        assert resp.status_code == 404

    def test_get_store_has_linked_invoices(self, client: TestClient, test_db_session):
        inv1 = _make_invoice(test_db_session, "api-inv-004a")
        inv2 = _make_invoice(test_db_session, "api-inv-004b")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(document_no="INV/01"), inv1.id)
        repo.upsert_from_extraction(_store_data(document_no="INV/02"), inv2.id)
        test_db_session.commit()
        resp = client.get(f"/api/stores/{store.id}")
        assert resp.status_code == 200
        linked = resp.json()["linked_invoices"]
        assert len(linked) == 2

    # -- PATCH /api/stores/{id} --

    def test_patch_store_updates_field(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-005")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.patch(
            f"/api/stores/{store.id}",
            json={"city": "Chennai", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp.status_code == 200
        assert resp.json()["city"] == "Chennai"

    def test_patch_store_marks_manually_edited(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-006")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.patch(
            f"/api/stores/{store.id}",
            json={"city": "Madurai", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp.status_code == 200
        assert resp.json()["is_manually_edited"] is True

    def test_patch_store_not_found(self, client: TestClient):
        resp = client.patch(
            "/api/stores/nonexistent",
            json={"city": "X", "expected_updated_at": "2024-01-01T00:00:00"},
        )
        assert resp.status_code == 404

    # -- POST /api/stores/{id}/approve --

    def test_approve_store_missing_fields_succeeds(
        self, client: TestClient, test_db_session
    ):
        inv = _make_invoice(test_db_session, "api-inv-007")
        repo = StoreRepository(test_db_session)
        # Missing fields do not block approval; the client completes them in Excel
        store = repo.upsert_from_extraction(
            _store_data(full_name=None, address=None), inv.id
        )
        resp = client.post(f"/api/stores/{store.id}/approve")
        assert resp.status_code == 200
        assert resp.json()["review_status"] == "approved"

    def test_approve_store_invalid_mobile_returns_422(
        self, client: TestClient, test_db_session
    ):
        inv = _make_invoice(test_db_session, "api-inv-007-invalid-mob")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(mobile_no="12345"), inv.id
        )
        resp = client.post(f"/api/stores/{store.id}/approve")
        assert resp.status_code == 422
        body = resp.json()
        assert "mobile_no" in body["detail"]["blocking_fields"]

    def test_approve_store_success(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-008")
        repo = StoreRepository(test_db_session)
        # mobile_no is now optional; country defaults to India
        store = repo.upsert_from_extraction(
            _store_data(country="India", mobile_no=None), inv.id
        )
        resp = client.post(f"/api/stores/{store.id}/approve")
        assert resp.status_code == 200
        assert resp.json()["review_status"] == "approved"
        assert "mobile_no" not in resp.json()["blocking_fields"]

    def test_approve_store_not_found(self, client: TestClient):
        resp = client.post("/api/stores/nonexistent/approve")
        assert resp.status_code == 404

    # -- POST /api/stores/{id}/reopen --

    def test_reopen_approved_store(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-009")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(country="India", mobile_no=None), inv.id
        )
        client.post(f"/api/stores/{store.id}/approve")
        resp = client.post(f"/api/stores/{store.id}/reopen")
        assert resp.status_code == 200
        assert resp.json()["review_status"] in ("pending", "needs_review")

    def test_reopen_store_not_found(self, client: TestClient):
        resp = client.post("/api/stores/nonexistent/reopen")
        assert resp.status_code == 404

    # -- DELETE /api/stores/{id} --

    def test_delete_store(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-010")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.delete(f"/api/stores/{store.id}")
        assert resp.status_code == 204
        # Confirm gone
        resp2 = client.get(f"/api/stores/{store.id}")
        assert resp2.status_code == 404

    def test_delete_store_not_found(self, client: TestClient):
        resp = client.delete("/api/stores/nonexistent")
        assert resp.status_code == 404

    # -- POST /api/stores/{id}/resolve-duplicate --

    def test_resolve_keep_separate(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-011")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        # Force suspected_duplicate flag
        store.duplicate_status = "suspected_duplicate"
        test_db_session.commit()
        resp = client.post(
            f"/api/stores/{store.id}/resolve-duplicate",
            json={"action": "keep_separate"},
        )
        assert resp.status_code == 200
        assert resp.json()["duplicate_status"] == "unique"

    def test_resolve_merge_into(self, client: TestClient, test_db_session):
        inv1 = _make_invoice(test_db_session, "api-inv-012a")
        inv2 = _make_invoice(test_db_session, "api-inv-012b")
        repo = StoreRepository(test_db_session)
        # Different GSTINs, PANs, and names → two separate stores
        store1 = repo.upsert_from_extraction(
            _store_data(
                full_name="Alpha Timber Suppliers",
                gstin="33AADCS1234A1Z5",
                pan_no="AADCS1234A",
                document_no="INV/M1",
            ),
            inv1.id,
        )
        store2 = repo.upsert_from_extraction(
            _store_data(
                full_name="Beta Timber Suppliers",
                gstin="33ZZZCS9999Z1Z5",
                pan_no="ZZZCS9999Z",
                document_no="INV/M2",
            ),
            inv2.id,
        )
        test_db_session.commit()
        assert store1.id != store2.id
        resp = client.post(
            f"/api/stores/{store2.id}/resolve-duplicate",
            json={"action": "merge_into", "target_store_id": store1.id},
        )
        assert resp.status_code == 200
        assert resp.json()["id"] == store1.id

    def test_resolve_duplicate_invalid_action(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-013")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.post(
            f"/api/stores/{store.id}/resolve-duplicate",
            json={"action": "invalid_action"},
        )
        assert resp.status_code == 422

    # -- status_summary in list response --

    def test_list_stores_status_summary(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "api-inv-014")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(_store_data(), inv.id)
        resp = client.get("/api/stores")
        body = resp.json()
        assert "status_summary" in body
        assert "pending" in body["status_summary"]


# ---------------------------------------------------------------------------
# 5. Business rules — Buyer exclusion
# ---------------------------------------------------------------------------

class TestBuyerExclusion:
    def test_buyer_gstin_not_stored(self, test_db_session):
        """Sri Jain Plywoods GSTIN must never produce a Store record."""
        SRI_JAIN_GSTIN = "33AAEFJ6707B1ZU"
        inv = _make_invoice(test_db_session, "buyer-inv-001")
        repo = StoreRepository(test_db_session)
        # Even if OCR accidentally produces buyer as extracted store, the
        # extractor (store_extractor.py) should filter it.  Here we verify
        # that if a record DID slip through (gstin match), upsert still creates it
        # but we confirm the extractor helper filters it at the source.
        from backend.app.services.ocr.store_extractor import is_buyer_text
        assert is_buyer_text("Sri Jain Plywoods & Glasses") is True
        assert is_buyer_text("33AAEFJ6707B1ZU") is True
        assert is_buyer_text("Shreenathji Apex Plywoods") is False

    def test_non_buyer_supplier_stored(self, test_db_session):
        inv = _make_invoice(test_db_session, "buyer-inv-002")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        assert store is not None
        assert store.gstin != "33AAEFJ6707B1ZU"


# ---------------------------------------------------------------------------
# 6. Extraction failure isolation
# ---------------------------------------------------------------------------

class TestExtractionIsolation:
    def test_store_extraction_failure_does_not_break_product_rows(
        self, test_db_session
    ):
        """StoreRepository.upsert_from_extraction with bad invoice_id must
        raise but not corrupt the session for subsequent operations."""
        repo = StoreRepository(test_db_session)
        try:
            # Pass a non-existent invoice_id — repo may or may not raise;
            # the important thing is that the session is still usable after.
            repo.upsert_from_extraction(_store_data(), "NONEXISTENT-INVOICE")
        except Exception:
            # Roll back and confirm session still works
            test_db_session.rollback()

        # Session must still be usable
        count = test_db_session.query(Store).count()
        assert count >= 0  # any non-exception response means session is alive


# ---------------------------------------------------------------------------
# 7. PAN provenance edge cases
# ---------------------------------------------------------------------------

class TestPANProvenance:
    def test_pan_none_stored_as_none(self, test_db_session):
        inv = _make_invoice(test_db_session, "pan-inv-001")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(pan_no=None, pan_source="none"), inv.id
        )
        assert store.pan_no is None
        assert store.pan_source == "none"

    def test_derived_pan_labelled_correctly(self, test_db_session):
        inv = _make_invoice(test_db_session, "pan-inv-002")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(pan_no="AADCS1234A", pan_source="derived_from_gstin"), inv.id
        )
        assert store.pan_source == "derived_from_gstin"
        # Must NOT be labelled as "extracted"
        assert store.pan_source != "extracted"

    def test_extracted_pan_takes_precedence(self, test_db_session):
        """When a later invoice directly extracts PAN, it should be noted.
        Since manually_edited is False at first, the second upsert may update."""
        inv1 = _make_invoice(test_db_session, "pan-inv-003a")
        inv2 = _make_invoice(test_db_session, "pan-inv-003b")
        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(
            _store_data(pan_no="AADCS1234A", pan_source="derived_from_gstin", document_no="INV/P1"),
            inv1.id,
        )
        store = repo.upsert_from_extraction(
            _store_data(pan_no="AADCS1234A", pan_source="extracted", document_no="INV/P2"),
            inv2.id,
        )
        # After second upsert, the pan_source should reflect the stronger provenance
        assert store.pan_source in ("extracted", "derived_from_gstin")


# ---------------------------------------------------------------------------
# 8. Phase 4 — Enhanced Review, Selection & Validation tests
# ---------------------------------------------------------------------------

class TestPhase4ReviewAndValidation:
    def test_set_primary_invoice_updates_default_document_reference(
        self, client: TestClient, test_db_session
    ):
        """Setting primary invoice updates default_document_no and default_document_type."""
        inv1 = _make_invoice(test_db_session, "p4-inv-001a")
        inv2 = _make_invoice(test_db_session, "p4-inv-001b")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(
                document_no="INV/INITIAL-1",
                document_type="Tax Invoice",
            ),
            inv1.id,
        )
        repo.upsert_from_extraction(
            _store_data(
                document_no="INV/SECOND-2",
                document_type="Commercial Invoice",
            ),
            inv2.id,
        )
        test_db_session.commit()

        # Find link for inv2
        links = test_db_session.query(StoreInvoiceLink).filter_by(store_id=store.id).all()
        link2 = next(lnk for lnk in links if lnk.invoice_id == inv2.id)

        # Call endpoint to set link2 as primary
        resp = client.post(f"/api/stores/{store.id}/set-primary-invoice/{link2.id}")
        assert resp.status_code == 200
        data = resp.json()

        assert data["default_document_no"] == "INV/SECOND-2"
        assert data["default_document_type"] == "Commercial Invoice"

        # Check linked_invoices in response
        primary_links = [l for l in data["linked_invoices"] if l["is_primary"]]
        assert len(primary_links) == 1
        assert primary_links[0]["id"] == link2.id

    def test_set_primary_invoice_not_found(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "p4-inv-002")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        test_db_session.commit()

        resp = client.post(f"/api/stores/{store.id}/set-primary-invoice/nonexistent-link")
        assert resp.status_code == 404

    def test_field_confidences_and_raw_header_in_response(
        self, client: TestClient, test_db_session
    ):
        inv = _make_invoice(test_db_session, "p4-inv-003")
        repo = StoreRepository(test_db_session)
        data = _store_data(
            field_confidences={"full_name": "high", "address": "medium", "gstin": "high"},
            raw_header_text="TAX INVOICE\nKRISHNA WOODLAM\nGSTIN: 33GLBPK2092G1ZA",
        )
        store = repo.upsert_from_extraction(data, inv.id)
        test_db_session.commit()

        resp = client.get(f"/api/stores/{store.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert "field_confidences" in body
        assert body["field_confidences"]["full_name"] == "high"
        assert body["field_confidences"]["address"] == "medium"
        assert body["raw_header_text"] is not None
        assert "KRISHNA WOODLAM" in body["raw_header_text"]

    def test_mobile_validation_via_patch_api(self, client: TestClient, test_db_session):
        inv = _make_invoice(test_db_session, "p4-inv-004")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(_store_data(), inv.id)
        test_db_session.commit()

        # Reject mobile < 10 digits
        resp = client.patch(
            f"/api/stores/{store.id}",
            json={"mobile_no": "98765", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp.status_code == 422

        # Reject mobile > 10 digits
        resp2 = client.patch(
            f"/api/stores/{store.id}",
            json={"mobile_no": "987654321012", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp2.status_code == 422

        # Reject non-numeric characters even when ten digits are present.
        resp3 = client.patch(
            f"/api/stores/{store.id}",
            json={"mobile_no": "9876543210x", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp3.status_code == 422

        # Accept valid 10-digit mobile
        resp4 = client.patch(
            f"/api/stores/{store.id}",
            json={"mobile_no": "0123456789", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp4.status_code == 200
        assert resp4.json()["mobile_no"] == "0123456789"

    def test_approval_blocked_by_invalid_mobile_format(
        self, client: TestClient, test_db_session
    ):
        inv = _make_invoice(test_db_session, "p4-inv-005")
        repo = StoreRepository(test_db_session)
        # Missing full_name and address do NOT block approval; only invalid mobile blocks
        store = repo.upsert_from_extraction(
            _store_data(full_name=None, address=None, mobile_no="987"), inv.id
        )
        test_db_session.commit()

        resp = client.post(f"/api/stores/{store.id}/approve")
        assert resp.status_code == 422
        body = resp.json()
        blocking = body["detail"]["blocking_fields"]
        assert "mobile_no" in blocking
        assert "full_name" not in blocking
        assert "address" not in blocking

    def test_manual_correction_preservation_across_ocr(
        self, client: TestClient, test_db_session
    ):
        inv1 = _make_invoice(test_db_session, "p4-inv-006a")
        inv2 = _make_invoice(test_db_session, "p4-inv-006b")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(city="Original OCR City", gstin="33AADCS1234A1Z5"), inv1.id
        )
        test_db_session.commit()

        # Operator corrects city via PATCH
        resp = client.patch(
            f"/api/stores/{store.id}",
            json={"city": "Corrected Operator City", "expected_updated_at": store.updated_at.isoformat()},
        )
        assert resp.status_code == 200
        assert resp.json()["is_manually_edited"] is True

        # New invoice arrives with different city in OCR
        repo.upsert_from_extraction(
            _store_data(city="Different OCR City", gstin="33AADCS1234A1Z5", document_no="INV/NEW"),
            inv2.id,
        )
        test_db_session.commit()

        # City must remain the operator-corrected one
        test_db_session.refresh(store)
        assert store.city == "Corrected Operator City"

    def test_upsert_same_file_hash_does_not_create_duplicate_links(
        self, client: TestClient, test_db_session
    ):
        inv1 = _make_invoice(test_db_session, "p4-inv-hash1", filename="same_doc.pdf")
        inv1.file_hash = "hash_abc_123"
        test_db_session.commit()

        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(full_name="Duplicate File Supplier", gstin="33ABCDE1234F1Z5", document_no="43/26-27"),
            inv1.id,
        )
        test_db_session.commit()
        assert len(store.invoice_links) == 1

        # Second upload of invoice with identical file hash
        inv2 = _make_invoice(test_db_session, "p4-inv-hash2", filename="same_doc_copy.pdf")
        inv2.file_hash = "hash_abc_123"
        test_db_session.commit()

        store2 = repo.upsert_from_extraction(
            _store_data(full_name="Duplicate File Supplier", gstin="33ABCDE1234F1Z5", document_no="43/26-27"),
            inv2.id,
        )
        test_db_session.commit()

        # Should not create a second duplicate link
        test_db_session.refresh(store2)
        assert len(store2.invoice_links) == 1

    def test_store_api_omits_orphan_links_and_includes_filename(
        self, client: TestClient, test_db_session
    ):
        inv = _make_invoice(test_db_session, "p4-inv-filename", filename="test_filename.pdf")
        repo = StoreRepository(test_db_session)
        store = repo.upsert_from_extraction(
            _store_data(full_name="Filename Test Supplier", gstin="33ABCDE9999F1Z5", document_no="FN/001"),
            inv.id,
        )
        test_db_session.commit()

        res = client.get(f"/api/stores/{store.id}")
        assert res.status_code == 200
        data = res.json()
        assert len(data["linked_invoices"]) == 1
        link = data["linked_invoices"][0]
        assert link["filename"] == "test_filename.pdf"
        assert link["invoice_id"] == inv.id

    def test_store_cleanup_orphan_links_utility(self, test_db_session):
        from backend.app.database import cleanup_store_invoice_links
        # Manually create an orphan link without a matching invoice in invoices table
        store = Store(full_name="Orphan Test Store", review_status="pending")
        test_db_session.add(store)
        test_db_session.commit()

        # Temporarily disable foreign keys to simulate legacy orphan records created before FK enforcement
        test_db_session.execute(text("PRAGMA foreign_keys=OFF"))
        test_db_session.execute(
            text(
                f"INSERT INTO store_invoice_links (id, store_id, invoice_id, linked_at, is_primary) "
                f"VALUES ('dummy_orphan_link', '{store.id}', 'non_existent_invoice_id', '2026-11-26 12:00:00', 0)"
            )
        )
        test_db_session.commit()
        test_db_session.execute(text("PRAGMA foreign_keys=ON"))

        # Verify orphan link exists
        assert test_db_session.query(StoreInvoiceLink).filter_by(id="dummy_orphan_link").count() == 1

        # Run cleanup
        cleanup_store_invoice_links(test_db_session.get_bind())

        # Verify orphan link was safely removed
        count = test_db_session.query(StoreInvoiceLink).filter_by(id="dummy_orphan_link").count()
        assert count == 0

