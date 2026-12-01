"""Tests for Unique Synthetic Mobile Number Generation & Provenance (Store Export)."""

import io
import uuid
from concurrent.futures import ThreadPoolExecutor
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import Settings, get_settings
from backend.app.database import Base
from backend.app.models.invoice import Invoice
from backend.app.models.store import Store, StoreInvoiceLink, SyntheticMobileAllocation
from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.store_repository import StoreRepository
from backend.app.services.synthetic_mobile import (
    SyntheticMobileConfigError,
    SyntheticMobileExhaustedError,
    allocate_synthetic_mobile_for_store,
    validate_synthetic_mobile_config,
)


def _extract_store(db, store_id: str, name: str = "Supplier", mobile_no=None, gstin=None) -> Store:
    """Create a Store via StoreRepository.upsert_from_extraction (the real extraction path)."""
    inv = Invoice(
        id=f"inv-{store_id}",
        filename=f"{store_id}.pdf",
        file_path=f"/tmp/{store_id}.pdf",
        processing_status="extracted",
        page_count=1,
    )
    db.add(inv)
    db.flush()
    repo = StoreRepository(db)
    s = repo.upsert_from_extraction(
        ExtractedStoreData(
            page_number=1,
            full_name=name,
            address="123 Market St",
            state="Tamil Nadu",
            country="India",
            country_source="defaulted",
            gstin=gstin,
            mobile_no=mobile_no,
            document_type="Tax Invoice",
            document_no=f"DOC/{store_id}",
        ),
        inv.id,
    )
    db.commit()
    db.refresh(s)
    return s


def _make_store(db, store_id: str, name: str = "Supplier", mobile_no=None, mobile_source="none", gstin=None) -> Store:
    s = Store(
        id=store_id,
        full_name=name,
        address="123 Market St",
        state="Tamil Nadu",
        country="India",
        country_source="defaulted",
        gstin=gstin,
        mobile_no=mobile_no,
        mobile_source=mobile_source,
        review_status="approved",
    )
    db.add(s)
    db.flush()
    inv = Invoice(
        id=f"inv-{store_id}",
        filename=f"{store_id}.pdf",
        file_path=f"/tmp/{store_id}.pdf",
        processing_status="extracted",
        page_count=1,
    )
    db.add(inv)
    db.flush()
    db.add(
        StoreInvoiceLink(
            store_id=s.id,
            invoice_id=inv.id,
            invoice_number=f"DOC/{store_id}",
            document_type="Tax Invoice",
            is_primary=True,
        )
    )
    db.commit()
    db.refresh(s)
    return s


class TestSyntheticMobileConfigValidation:
    def test_disabled_by_default(self):
        cfg = Settings(synthetic_mobile_start=None, synthetic_mobile_end=None)
        assert validate_synthetic_mobile_config(cfg) is None

    def test_valid_prefixes_and_range(self):
        cfg = Settings(
            synthetic_mobile_prefixes="1,2,3,4,5",
            synthetic_mobile_start="1000000001",
            synthetic_mobile_end="5999999999",
        )
        res = validate_synthetic_mobile_config(cfg)
        assert res is not None
        assert res.allowed_prefixes == {"1", "2", "3", "4", "5"}
        assert res.start == 1000000001
        assert res.end == 5999999999

    @pytest.mark.parametrize("bad_prefix", ["6", "7", "8", "9", "0", "1,6", "1,9"])
    def test_disallowed_prefixes_rejected(self, bad_prefix):
        cfg = Settings(
            synthetic_mobile_prefixes=bad_prefix,
            synthetic_mobile_start="1000000001",
            synthetic_mobile_end="1000000100",
        )
        with pytest.raises(SyntheticMobileConfigError):
            validate_synthetic_mobile_config(cfg)

    def test_range_overlapping_disallowed_prefix_rejected(self):
        cfg = Settings(
            synthetic_mobile_prefixes="1,3",
            synthetic_mobile_start="1000000001",
            synthetic_mobile_end="3000000001",
        )
        with pytest.raises(SyntheticMobileConfigError, match="overlaps disallowed starting digit"):
            validate_synthetic_mobile_config(cfg)

    def test_non_10_digit_or_inverted_range_rejected(self):
        with pytest.raises(SyntheticMobileConfigError):
            validate_synthetic_mobile_config(
                Settings(synthetic_mobile_start="100000001", synthetic_mobile_end="1000000100")
            )
        with pytest.raises(SyntheticMobileConfigError):
            validate_synthetic_mobile_config(
                Settings(synthetic_mobile_start="1000000100", synthetic_mobile_end="1000000001")
            )
        with pytest.raises(SyntheticMobileConfigError):
            validate_synthetic_mobile_config(
                Settings(synthetic_mobile_start="1000000001", synthetic_mobile_end=None)
            )


class TestSyntheticMobileAllocationAndExport:
    def test_missing_config_blocks_export_for_missing_mobile_but_allows_real_mobile(
        self, client: TestClient, test_db_session
    ):
        # Default settings: synthetic_mobile_start/end are None (disabled)
        s_missing = _make_store(test_db_session, "s-miss-1", "Missing Mobile Co", mobile_no=None, gstin="33AAAAA1111A1Z1")
        s_real = _make_store(test_db_session, "s-real-1", "Real Mobile Co", mobile_no="9876543210", mobile_source="ocr_extracted", gstin="33BBBBB2222B1Z2")

        # Preview flags missing-mobile store as blocked due to missing config
        prev = client.post("/api/export/stores/preview", json={"store_ids": [s_missing.id, s_real.id]}).json()
        by_id = {item["store_id"]: item for item in prev["items"]}
        assert by_id[s_missing.id]["is_eligible"] is False
        assert any("SYNTHETIC_MOBILE_START" in m for m in by_id[s_missing.id]["missing_fields"])
        assert by_id[s_real.id]["is_eligible"] is True

        # Export of s_missing is blocked with 422
        resp_miss = client.post("/api/export/stores/generate", json={"store_ids": [s_missing.id]})
        assert resp_miss.status_code == 422
        assert "SYNTHETIC_MOBILE_START" in resp_miss.json()["detail"]

        # Export of s_real succeeds normally without synthetic config
        resp_real = client.post("/api/export/stores/generate", json={"store_ids": [s_real.id]})
        assert resp_real.status_code == 201

    def test_sequential_allocation_during_extraction_collision_and_persistence(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000010")

        # Pre-existing store already occupies 1000000002 as an actual manual number
        s_existing = _make_store(test_db_session, "s-coll", "Existing 1000000002", mobile_no="1000000002", mobile_source="manual", gstin="33COLL0001A1Z1")
        # Extraction allocates synthetic numbers BEFORE approval
        s1 = _extract_store(test_db_session, "s-seq-1", "Alpha Timber Mills", gstin="33SEQ00001A1Z1")
        s2 = _extract_store(test_db_session, "s-seq-2", "Beta Glass Trading", gstin="33SEQ00002A1Z2")
        s_ocr = _extract_store(test_db_session, "s-ocr-1", "OCR Supplier", mobile_no="9988776655", gstin="33OCR00001A1Z3")

        # Numbers are already assigned before human approval!
        assert s1.mobile_no == "1000000001"
        assert s1.mobile_source == "synthetic_placeholder"
        assert s2.mobile_no == "1000000003"  # Skipped 1000000002 collision
        assert s2.mobile_source == "synthetic_placeholder"
        assert s_ocr.mobile_no == "9988776655"
        assert s_ocr.mobile_source == "ocr_extracted"

        # Multiple invoices for the same supplier reuse the same number (never allocate a second)
        inv_extra = Invoice(
            id="inv-s1-second",
            filename="s1_second.pdf",
            file_path="/tmp/s1_second.pdf",
            processing_status="extracted",
            page_count=1,
        )
        test_db_session.add(inv_extra)
        test_db_session.flush()
        StoreRepository(test_db_session).upsert_from_extraction(
            ExtractedStoreData(
                page_number=1,
                full_name="Alpha Timber Mills",
                gstin="33SEQ00001A1Z1",
                document_type="Tax Invoice",
                document_no="DOC/S1-2",
            ),
            inv_extra.id,
        )
        test_db_session.commit()
        test_db_session.refresh(s1)
        assert s1.mobile_no == "1000000001"

        # Approve stores without manual mobile entry
        assert client.post(f"/api/stores/{s1.id}/approve").status_code == 200
        assert client.post(f"/api/stores/{s2.id}/approve").status_code == 200
        assert client.post(f"/api/stores/{s_ocr.id}/approve").status_code == 200

        resp = client.post("/api/export/stores/generate", json={"store_ids": [s_existing.id, s1.id, s2.id, s_ocr.id]})
        assert resp.status_code == 201
        batch = resp.json()

        # Verify Excel workbook formatting and values
        dl = client.get(batch["download_url"])
        wb = openpyxl.load_workbook(io.BytesIO(dl.content))
        ws = wb["Client Import"]
        mobiles = {ws.cell(r, 1).value: ws.cell(r, 9) for r in range(2, ws.max_row + 1)}
        assert mobiles["Alpha Timber Mills"].value == "1000000001"
        assert mobiles["Alpha Timber Mills"].number_format == "@"
        assert len(mobiles["Alpha Timber Mills"].value) == 10
        assert mobiles["Beta Glass Trading"].value == "1000000003"
        assert mobiles["OCR Supplier"].value == "9988776655"
        assert mobiles["Existing 1000000002"].value == "1000000002"

        # Repeated export reuses exact persisted synthetic numbers (never regenerates)
        resp2 = client.post("/api/export/stores/generate", json={"store_ids": [s1.id, s2.id]})
        assert resp2.status_code == 201
        test_db_session.refresh(s1)
        test_db_session.refresh(s2)
        assert s1.mobile_no == "1000000001"
        assert s2.mobile_no == "1000000003"

    def test_manual_replacement_retires_synthetic_permanently_and_keeps_old_export(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "2000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "2000000010")

        s1 = _extract_store(test_db_session, "s-ret-1", "Retire Supplier 1", gstin="33RET00001A1Z1")
        assert s1.mobile_no == "2000000001"
        assert s1.mobile_source == "synthetic_placeholder"
        assert client.post(f"/api/stores/{s1.id}/approve").status_code == 200

        first_export = client.post("/api/export/stores/generate", json={"store_ids": [s1.id]})
        assert first_export.status_code == 201
        first_url = first_export.json()["download_url"]
        first_bytes = client.get(first_url).content

        # Operator replaces synthetic placeholder with actual mobile number
        patch_res = client.patch(
            f"/api/stores/{s1.id}",
            json={"mobile_no": "9123456780", "expected_updated_at": s1.updated_at.isoformat()},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["mobile_no"] == "9123456780"
        assert patch_res.json()["mobile_source"] == "manual"

        # Verify 2000000001 is permanently retired
        alloc = test_db_session.query(SyntheticMobileAllocation).filter_by(mobile_no="2000000001").first()
        assert alloc is not None
        assert alloc.status == "retired"

        # Another supplier needing synthetic number during extraction must NOT reuse 2000000001
        s2 = _extract_store(test_db_session, "s-ret-2", "Retire Supplier 2", gstin="33RET00002A1Z2")
        assert s2.mobile_no == "2000000002"
        assert client.post(f"/api/stores/{s2.id}/approve").status_code == 200

        second_export = client.post("/api/export/stores/generate", json={"store_ids": [s1.id, s2.id]})
        assert second_export.status_code == 201

        # Previous export workbook remains completely unchanged
        assert client.get(first_url).content == first_bytes

    def test_missing_config_during_extraction_flags_store_and_persists_across_restart(
        self, client: TestClient, test_db_session, tmp_path, monkeypatch
    ):
        # 1. Missing config during extraction does NOT generate arbitrary numbers and flags warning
        s_unconf = _extract_store(test_db_session, "s-unconf", "Unconfigured Supplier", gstin="33UNCONF1A1Z1")
        assert s_unconf.mobile_no is None
        assert s_unconf.mobile_source == "none"

        api_store = client.get(f"/api/stores/{s_unconf.id}").json()
        assert api_store["mobile_config_warning"] is not None
        assert "SYNTHETIC_MOBILE_START" in api_store["mobile_config_warning"]

        # 2. Persistence across simulated server/engine restart
        db_path = tmp_path / "restart_persist.db"
        engine1 = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine1)
        Session1 = sessionmaker(autocommit=False, autoflush=False, bind=engine1)

        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "5000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "5000000010")

        with Session1() as db1:
            st = _extract_store(db1, "s-pers-1", "Persist Co", gstin="33PERS0001A1Z1")
            assert st.mobile_no == "5000000001"
        engine1.dispose()

        engine2 = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Session2 = sessionmaker(autocommit=False, autoflush=False, bind=engine2)
        with Session2() as db2:
            st_reloaded = db2.query(Store).filter_by(gstin="33PERS0001A1Z1").first()
            assert st_reloaded.mobile_no == "5000000001"
            assert st_reloaded.mobile_source == "synthetic_placeholder"
            st_next = _extract_store(db2, "s-pers-2", "Persist Co 2", gstin="33PERS0002A1Z2")
            assert st_next.mobile_no == "5000000002"
        engine2.dispose()

    def test_ocr_extraction_replaces_synthetic_and_never_overwrites_real(self, test_db_session, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "3000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "3000000010")

        s = _make_store(test_db_session, "s-ocr-rep", "OCR Replace Co", gstin="33OCRREP01A1Z1")
        allocated = allocate_synthetic_mobile_for_store(test_db_session, s, settings)
        test_db_session.commit()
        assert allocated == "3000000001"

        inv2 = Invoice(
            id="inv-ocr-rep-2",
            filename="ocr_rep_2.pdf",
            file_path="/tmp/ocr_rep_2.pdf",
            processing_status="extracted",
            page_count=1,
        )
        test_db_session.add(inv2)
        test_db_session.commit()

        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(
            ExtractedStoreData(
                page_number=1,
                full_name="OCR Replace Co",
                gstin="33OCRREP01A1Z1",
                mobile_no="9876501234",
                document_type="Tax Invoice",
                document_no="DOC-2",
            ),
            inv2.id,
        )
        test_db_session.commit()
        test_db_session.refresh(s)
        assert s.mobile_no == "9876501234"
        assert s.mobile_source == "ocr_extracted"

        alloc = test_db_session.query(SyntheticMobileAllocation).filter_by(mobile_no="3000000001").first()
        assert alloc.status == "retired"

    def test_concurrent_allocation_produces_unique_sequential_numbers(self, tmp_path):
        db_path = tmp_path / "concurrent_test.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=engine)

        cfg = Settings(
            synthetic_mobile_prefixes="1,2,3,4,5",
            synthetic_mobile_start="4000000001",
            synthetic_mobile_end="4000000050",
        )

        store_ids = []
        with SessionMaker() as db:
            for i in range(10):
                sid = f"conc-store-{i}"
                db.add(Store(id=sid, full_name=f"Concurrent {i}", review_status="approved"))
                store_ids.append(sid)
            db.commit()

        def worker(sid: str) -> str:
            with SessionMaker() as db:
                st = db.query(Store).filter_by(id=sid).first()
                num = allocate_synthetic_mobile_for_store(db, st, cfg)
                db.commit()
                return num

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(worker, store_ids))

        assert len(results) == 10
        assert len(set(results)) == 10
        for num in results:
            assert len(num) == 10
            assert num[0] in {"1", "2", "3", "4", "5"}

    def test_read_operations_are_side_effect_free(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        """GET /api/stores and GET /api/stores/{id} must NEVER allocate numbers or modify database state."""
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000010")

        s = _make_store(test_db_session, "s-read-1", "Read Only Store", mobile_no=None, gstin="33READ0001A1Z1")

        # 1. GET /api/stores does not allocate
        r_list = client.get("/api/stores")
        assert r_list.status_code == 200
        item = next(it for it in r_list.json()["items"] if it["id"] == s.id)
        assert item["mobile_no"] is None
        assert item["mobile_source"] == "none"

        # 2. GET /api/stores/{id} does not allocate
        r_get = client.get(f"/api/stores/{s.id}")
        assert r_get.status_code == 200
        assert r_get.json()["mobile_no"] is None
        assert r_get.json()["mobile_source"] == "none"

        # 3. DB remains untouched and allocations table remains empty
        test_db_session.refresh(s)
        assert s.mobile_no is None
        assert test_db_session.query(SyntheticMobileAllocation).count() == 0

    def test_startup_backfill_idempotent_and_preserves_assignments(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        """Verify:
        - Backfill allocates missing numbers for 3 active suppliers without mobile numbers.
        - Repeated backfill/startup does not change existing assignments (0 new allocations).
        - Actual OCR and manual numbers are completely untouched.
        - Export reuses existing assignments.
        """
        settings = get_settings()
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000010")

        # Create active stores: 3 missing mobile, 1 manual, 1 OCR
        s1 = _make_store(test_db_session, "s-bk-1", "Alpha Plywoods", mobile_no=None, gstin="33BKA0001A1Z1")
        s2 = _make_store(test_db_session, "s-bk-2", "Beta Laminates", mobile_no="", gstin="33BKB0002A1Z2")
        s3 = _make_store(test_db_session, "s-bk-3", "Gamma Hardwares", mobile_no=None, gstin="33BKC0003A1Z3")
        s_manual = _make_store(test_db_session, "s-bk-m", "Manual Mobile Co", mobile_no="9876543210", mobile_source="manual", gstin="33BKM0004A1Z4")
        s_ocr = _make_store(test_db_session, "s-bk-o", "OCR Mobile Co", mobile_no="9123456789", mobile_source="ocr_extracted", gstin="33BKO0005A1Z5")

        # Inactive store should NOT receive an allocation
        s_inactive = _make_store(test_db_session, "s-bk-in", "Inactive Store", mobile_no=None, gstin="33BKIN006A1Z6")
        s_inactive.is_active = False
        test_db_session.commit()

        # Execute backfill
        from backend.app.database import backfill_missing_synthetic_mobiles
        count1 = backfill_missing_synthetic_mobiles(test_db_session.get_bind())
        assert count1 == 3

        test_db_session.refresh(s1)
        test_db_session.refresh(s2)
        test_db_session.refresh(s3)
        test_db_session.refresh(s_manual)
        test_db_session.refresh(s_ocr)
        test_db_session.refresh(s_inactive)

        # 3 missing active stores received 3 unique sequential identifiers
        assigned = {s1.mobile_no, s2.mobile_no, s3.mobile_no}
        assert assigned == {"1000000001", "1000000002", "1000000003"}
        assert s1.mobile_source == "synthetic_placeholder"
        assert s2.mobile_source == "synthetic_placeholder"
        assert s3.mobile_source == "synthetic_placeholder"

        # Manual and OCR numbers are completely untouched
        assert s_manual.mobile_no == "9876543210"
        assert s_manual.mobile_source == "manual"
        assert s_ocr.mobile_no == "9123456789"
        assert s_ocr.mobile_source == "ocr_extracted"

        # Inactive store remained untouched
        assert s_inactive.mobile_no is None

        # Repeated backfill/startup: IDEMPOTENT (0 stores backfilled, assignments unchanged)
        count2 = backfill_missing_synthetic_mobiles(test_db_session.get_bind())
        assert count2 == 0
        test_db_session.refresh(s1)
        test_db_session.refresh(s2)
        test_db_session.refresh(s3)
        assert {s1.mobile_no, s2.mobile_no, s3.mobile_no} == assigned

        # Total allocations in DB is exactly 3
        assert test_db_session.query(SyntheticMobileAllocation).count() == 3

        # Preview recognises all approved stores as eligible
        prev = client.post("/api/export/stores/preview", json={"store_ids": [s1.id, s2.id, s3.id, s_manual.id, s_ocr.id]}).json()
        assert prev["eligible_count"] == 5
        assert prev["blocked_count"] == 0

        # Export generates workbook and reuses the exact assignments
        resp_exp = client.post("/api/export/stores/generate", json={"store_ids": [s1.id, s2.id, s3.id]})
        assert resp_exp.status_code == 201
        batch = resp_exp.json()
        dl = client.get(batch["download_url"])
        wb = openpyxl.load_workbook(io.BytesIO(dl.content))
        ws = wb["Client Import"]
        mobiles = {ws.cell(r, 1).value: ws.cell(r, 9).value for r in range(2, ws.max_row + 1)}
        assert set(mobiles.values()) == assigned

        # Repeated export reuses exact same numbers
        resp_exp2 = client.post("/api/export/stores/generate", json={"store_ids": [s1.id, s2.id, s3.id]})
        assert resp_exp2.status_code == 201
        batch2 = resp_exp2.json()
        dl2 = client.get(batch2["download_url"])
        wb2 = openpyxl.load_workbook(io.BytesIO(dl2.content))
        ws2 = wb2["Client Import"]
        mobiles2 = {ws2.cell(r, 1).value: ws2.cell(r, 9).value for r in range(2, ws2.max_row + 1)}
        assert mobiles2 == mobiles

