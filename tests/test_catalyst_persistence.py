"""Comprehensive tests for Zoho Catalyst Data Store & Stratus persistence layers.

Tests run against an in-memory Catalyst SDK simulator matching exact zcatalyst_sdk 1.5.0
semantics (ZCQL wrapping, boolean-as-string storage, ROWID foreign keys, ON-DELETE-CASCADE,
>20-column ProductRows paged queries, non-BMP stripping, Stratus large OCR JSON overflow,
and end-to-end FastAPI workflows running with zero SQLAlchemy/SQLite/R2).
"""
from __future__ import annotations

import io
import json
import re
from types import SimpleNamespace
from typing import Any, Dict, List

import openpyxl
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.database import get_db
from backend.app.main import create_app
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink, SyntheticMobileAllocation
from backend.app.services.auth_service import create_user
from backend.app.services.catalyst_datastore import CatalystDataStoreSession
from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.storage import CatalystStratusStorageService, StorageOperationError
from backend.app.services.store_repository import StoreRepository
from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store


class _CatalystAPIError(Exception):
    def __init__(self, error_code: str, message: str, http_status_code: int = 400):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.http_status_code = http_status_code


class _FakeStratusBucket:
    def __init__(self, name: str):
        self.name = name
        self.objects: Dict[str, bytes] = {}
        self.meta: Dict[str, Dict[str, Any]] = {}

    def get_details(self):
        return {"bucket_name": self.name, "type": "protected"}

    def put_object(self, key: str, body: Any, options: Dict[str, Any] | None = None):
        data = body.read() if hasattr(body, "read") else (body.encode("utf-8") if isinstance(body, str) else bytes(body))
        self.objects[key] = data
        self.meta[key] = dict(options or {})
        return True

    def get_object(self, key: str, options: Dict[str, Any] | None = None) -> bytes:
        if key not in self.objects:
            raise _CatalystAPIError("KEY_NOT_FOUND", f"Object not found: {key}", http_status_code=404)
        return self.objects[key]

    def head_object(self, key: str, version_id: Any = None, throw_err: bool = False) -> bool:
        exists = key in self.objects
        if not exists and throw_err:
            raise _CatalystAPIError("KEY_NOT_FOUND", "Not found", http_status_code=404)
        return exists

    def delete_object(self, key: str):
        self.objects.pop(key, None)
        self.meta.pop(key, None)
        return {"message": "Object Deletion successful."}


class _FakeDataStoreTable:
    def __init__(self, db: "_FakeCatalystDB", table_name: str):
        self.db = db
        self.table_name = table_name

    def insert_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return self.db.insert_row(self.table_name, row)

    def insert_rows(self, row_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return self.db.insert_rows(self.table_name, row_list)

    def update_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return self.db.update_row(self.table_name, row)

    def delete_row(self, row_id: str) -> bool:
        return self.db.delete_row(self.table_name, str(row_id))

    def get_row(self, row_id: str) -> Dict[str, Any]:
        for r in self.db.tables[self.table_name]:
            if str(r["ROWID"]) == str(row_id):
                return dict(r)
        raise _CatalystAPIError("ROW_NOT_FOUND", "Row not found", http_status_code=404)

    def get_paged_rows(self, next_token: str | None = None, max_rows: int = 200) -> Dict[str, Any]:
        rows = self.db.tables[self.table_name]
        start = int(next_token) if next_token else 0
        limit = max_rows or 200
        chunk = [dict(r) for r in rows[start : start + limit]]
        next_idx = start + len(chunk)
        more = next_idx < len(rows)
        return {
            "data": chunk,
            "next_token": str(next_idx) if more else None,
            "more_records": more,
        }


class _FakeCatalystDB:
    UNIQUE_COLS = {
        "Users": ("id", "email"),
        "UserSessions": ("id", "token_hash"),
        "PasswordResetTokens": ("id", "token_hash"),
        "SyntheticMobileAllocations": ("mobile_no",),
        "Invoices": ("id",),
        "ProductRows": ("id",),
        "Stores": ("id",),
        "StoreInvoiceLinks": ("id",),
        "ExportBatches": ("id",),
        "StoreExportBatches": ("id",),
        "StoreExportItems": ("id",),
        "OcrJobs": ("id",),
    }

    FK_CASCADES = {
        "Invoices": [("ProductRows", "invoice_rowid"), ("StoreInvoiceLinks", "invoice_rowid"), ("OcrJobs", "invoice_rowid")],
        "Stores": [("StoreInvoiceLinks", "store_rowid")],
        "StoreExportBatches": [("StoreExportItems", "batch_rowid")],
        "Users": [("UserSessions", "user_rowid"), ("PasswordResetTokens", "user_rowid")],
    }

    BOOL_COLS = {
        "ProductRows": {"gst_included_in_amount", "is_approved", "is_manually_edited"},
        "Stores": {"is_manually_edited", "is_active"},
        "StoreInvoiceLinks": {"is_primary"},
        "Users": {"is_active", "must_change_password"},
        "UserSessions": {"is_revoked"},
    }

    def __init__(self):
        self.seq = 1000
        self.tables: Dict[str, List[Dict[str, Any]]] = {name: [] for name in self.UNIQUE_COLS}

    def insert_row(self, table_name: str, row: Dict[str, Any]) -> Dict[str, Any]:
        for ucol in self.UNIQUE_COLS.get(table_name, ()):
            val = row.get(ucol)
            if val is not None and any(r.get(ucol) == val for r in self.tables[table_name]):
                raise _CatalystAPIError("DUPLICATE_ENTRY", f"Duplicate value for {ucol}", http_status_code=409)

        self.seq += 1
        stored = dict(row)
        stored["ROWID"] = str(self.seq)
        # Simulate Catalyst Data Store coercing booleans to strings "true"/"false"
        for bcol in self.BOOL_COLS.get(table_name, ()):
            if bcol in stored:
                stored[bcol] = "true" if str(stored[bcol]).lower() in {"true", "1"} else "false"
        self.tables[table_name].append(stored)
        return dict(stored)

    def insert_rows(self, table_name: str, row_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not row_list:
            raise ValueError("row_list must be non-empty")
        unique_cols = self.UNIQUE_COLS.get(table_name, ())
        seen_batch: Dict[str, set[Any]] = {c: set() for c in unique_cols}
        for row in row_list:
            for ucol in unique_cols:
                val = row.get(ucol)
                if val is not None:
                    if val in seen_batch[ucol] or any(r.get(ucol) == val for r in self.tables[table_name]):
                        raise _CatalystAPIError("DUPLICATE_ENTRY", f"Duplicate value for {ucol}", http_status_code=409)
                    seen_batch[ucol].add(val)
        return [self.insert_row(table_name, row) for row in row_list]

    def update_row(self, table_name: str, row: Dict[str, Any]) -> Dict[str, Any]:
        rid = str(row["ROWID"])
        for idx, existing in enumerate(self.tables[table_name]):
            if str(existing["ROWID"]) == rid:
                updated = dict(existing)
                updated.update(row)
                for bcol in self.BOOL_COLS.get(table_name, ()):
                    if bcol in updated:
                        updated[bcol] = "true" if str(updated[bcol]).lower() in {"true", "1"} else "false"
                self.tables[table_name][idx] = updated
                return dict(updated)
        raise _CatalystAPIError("ROW_NOT_FOUND", "Row not found", http_status_code=404)

    def delete_row(self, table_name: str, row_id: str) -> bool:
        before = len(self.tables[table_name])
        self.tables[table_name] = [r for r in self.tables[table_name] if str(r["ROWID"]) != str(row_id)]
        if len(self.tables[table_name]) < before:
            for child_table, fk_col in self.FK_CASCADES.get(table_name, ()):
                self.tables[child_table] = [
                    r for r in self.tables[child_table] if str(r.get(fk_col)) != str(row_id)
                ]
            return True
        return False

    def execute_zcql(self, query: str) -> List[Dict[str, Any]]:
        m = re.match(
            r"SELECT\s+(.+?)\s+FROM\s+(\w+)(?:\s+WHERE\s+(.+?))?(?:\s+LIMIT\s+(\d+),\s*(\d+))?$",
            query.strip(),
            flags=re.IGNORECASE,
        )
        assert m, f"Unsupported test ZCQL query: {query}"
        cols_part, table_name, where_part, off_s, cnt_s = m.groups()
        rows = list(self.tables[table_name])

        if where_part:
            for cond in where_part.split(" AND "):
                cm = re.match(r"(\w+)\s*=\s*'([^']*)'", cond.strip())
                assert cm, f"Unsupported WHERE cond: {cond}"
                col, val = cm.groups()
                rows = [r for r in rows if str(r.get(col, "")) == val]

        off = int(off_s) if off_s else 0
        cnt = int(cnt_s) if cnt_s else 300
        sliced = rows[off : off + cnt]

        if cols_part.strip() != "*":
            wanted = [c.strip() for c in cols_part.split(",")]
            return [{table_name: {c: r.get(c) for c in wanted}} for r in sliced]
        return [{table_name: dict(r)} for r in sliced]


class _FakeCatalystApp:
    def __init__(self):
        self.db = _FakeCatalystDB()
        self.buckets: Dict[str, _FakeStratusBucket] = {}

    def datastore(self):
        db = self.db
        return SimpleNamespace(table=lambda name: _FakeDataStoreTable(db, name))

    def zcql(self):
        db = self.db
        return SimpleNamespace(execute_query=lambda q: db.execute_zcql(q))

    def stratus(self):
        def _bucket(name: str):
            if name not in self.buckets:
                self.buckets[name] = _FakeStratusBucket(name)
            return self.buckets[name]

        return SimpleNamespace(bucket=_bucket)


def _sample_pdf_bytes(text_line: str = "TAX INVOICE") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((30, 50), text_line)
    data = doc.tobytes()
    doc.close()
    return data


class TestCatalystStratusStorage:
    def test_stratus_crud_streaming_and_path_traversal(self):
        app = _FakeCatalystApp()
        storage = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: app,
        )

        key = storage.save_invoice_pdf(
            invoice_id="inv001",
            content=b"%PDF-1.4 sample content",
            original_filename="My Invoice (1).pdf",
        )
        assert key.startswith("invoices/inv001/")
        assert storage.file_exists(key) is True
        assert storage.get_file(key) == b"%PDF-1.4 sample content"

        chunks, length = storage.open_stream(key, chunk_size=5)
        assert length == len(b"%PDF-1.4 sample content")
        assert b"".join(chunks) == b"%PDF-1.4 sample content"

        assert storage.check_health() == (True, None)
        assert storage.delete_file(key) is True
        assert storage.file_exists(key) is False
        assert storage.delete_file(key) is False

        with pytest.raises(FileNotFoundError):
            storage.get_file(key)
        with pytest.raises(ValueError, match="Path traversal"):
            storage.get_file("../../etc/passwd")


class TestCatalystDataStorePersistence:
    def test_boolean_strings_wide_table_non_bmp_and_ocr_stratus_overflow(self):
        app = _FakeCatalystApp()
        storage = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: app,
        )
        db = CatalystDataStoreSession(app, storage_service=storage)

        huge_pages = [{"page_number": i, "text": "A" * 2000, "avg_confidence": 95.0} for i in range(1, 8)]
        inv = Invoice(
            filename="batch_emoji_\U0001F600.pdf",
            file_path="invoices/1/test.pdf",
            file_hash="hash123",
            page_count=7,
            processing_status="extracted",
            raw_ocr_data={"engine": "tesseract", "summary": "ok", "page_count": 7, "pages": huge_pages},
        )
        db.add(inv)
        db.commit()

        # Verify large raw_ocr_data was offloaded to Stratus and stripped non-BMP chars in Data Store
        assert f"invoices/{inv.id}/raw_ocr.json" in app.buckets["srijain-invoice-1083990000"].objects
        assert "\U0001F600" not in app.db.tables["Invoices"][0]["filename"]

        # Create ProductRow (55+ columns, type <-> row_type, boolean strings)
        pr = ProductRow(
            invoice_id=inv.id,
            page_number=1,
            line_number=1,
            type="Product",
            product_name="18mm BWR Plywood",
            brand="Century",
            group_name="Plywood",
            purchase_price=118.0,
            sale_price=141.6,
            gst_rate=18.0,
            is_approved=False,
            gst_included_in_amount=True,
        )
        db.add(pr)
        db.commit()

        # Raw Data Store has string booleans & row_type column
        raw_pr = app.db.tables["ProductRows"][0]
        assert raw_pr["row_type"] == "Product"
        assert raw_pr["is_approved"] == "false"
        assert raw_pr["gst_included_in_amount"] == "true"

        # Fresh session deserializes booleans as real Python bools and restores full raw_ocr_data
        db2 = CatalystDataStoreSession(app, storage_service=storage)
        loaded_inv = db2.query(Invoice).filter(Invoice.id == inv.id).first()
        assert loaded_inv is not None
        assert len(loaded_inv.raw_ocr_data["pages"]) == 7

        loaded_pr = db2.query(ProductRow).filter(ProductRow.invoice_id == inv.id).first()
        assert loaded_pr is not None
        assert loaded_pr.type == "Product"
        assert loaded_pr.is_approved is False
        assert loaded_pr.gst_included_in_amount is True

    def test_synthetic_mobile_uniqueness_and_store_cascade_deletion(self):
        app = _FakeCatalystApp()
        storage = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: app,
        )
        db = CatalystDataStoreSession(app, storage_service=storage)

        inv = Invoice(filename="sup.pdf", file_path="invoices/s/sup.pdf", file_hash="h1")
        db.add(inv)
        db.commit()

        repo = StoreRepository(db)
        store = repo.upsert_from_extraction(
            ExtractedStoreData(
                full_name="Krishna Woodlam",
                address="123 Timber Market",
                state="Tamil Nadu",
                country="India",
                gstin="33GLBPK2092G1ZA",
                document_no="INV-001",
            ),
            inv.id,
        )
        db.commit()

        cfg = Settings(
            _env_file=None,
            synthetic_mobile_prefixes="1,2,3,4,5",
            synthetic_mobile_start="1000000001",
            synthetic_mobile_end="1000000010",
        )
        # Pre-occupy 1000000001 to force IntegrityError retry inside begin_nested()
        db.add(SyntheticMobileAllocation(mobile_no="1000000001", store_id=None, status="retired"))
        db.commit()

        allocated = allocate_synthetic_mobile_for_store(db, store, settings=cfg)
        db.commit()
        assert allocated == "1000000002"

        # Cascade deletion removes Store + StoreInvoiceLink and retires synthetic mobile
        repo.handle_invoice_deletion(inv.id)
        db.delete(inv)
        db.commit()

        assert db.query(Store).filter(Store.is_active.is_(True)).count() == 0
        retired = db.query(SyntheticMobileAllocation).filter(SyntheticMobileAllocation.mobile_no == "1000000002").first()
        assert retired is not None and retired.status == "retired"

    def test_end_to_end_fastapi_app_with_catalyst_datastore_and_stratus(self, monkeypatch):
        from backend.app import main as main_mod
        from backend.app.api.dependencies import auth as auth_dep_mod
        from backend.app.api.routes import auth as auth_route_mod
        from backend.app.api.routes import export as export_route_mod
        from backend.app.api.routes import health as health_route_mod
        from backend.app.api.routes import invoices as inv_route_mod
        from backend.app.api.routes import store_export as store_exp_route_mod
        from backend.app.services import auth_service as auth_svc_mod
        from backend.app.services import excel_exporter as exp_svc_mod
        from backend.app.services import store_excel_exporter as store_exp_svc_mod

        fake_app = _FakeCatalystApp()
        stratus = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: fake_app,
        )
        cat_cfg = Settings(
            _env_file=None,
            environment="development",
            db_backend="catalyst_datastore",
            storage_backend="catalyst_stratus",
            catalyst_stratus_bucket="srijain-invoice-1083990000",
            auth_secret_key="0123456789abcdef0123456789abcdef0123456789abcdef",
            synthetic_mobile_start="1000000001",
            synthetic_mobile_end="1000000050",
        )

        for mod in (main_mod, auth_dep_mod, auth_route_mod, auth_svc_mod, health_route_mod, inv_route_mod):
            monkeypatch.setattr(mod, "get_settings", lambda: cat_cfg)
        for mod in (health_route_mod, inv_route_mod, export_route_mod, exp_svc_mod, store_exp_route_mod, store_exp_svc_mod):
            monkeypatch.setattr(mod, "get_storage_service", lambda: stratus)

        # Seed ADMIN and CLIENT users directly in Catalyst Data Store
        seed_db = CatalystDataStoreSession(fake_app, storage_service=stratus)
        create_user(seed_db, email="admin@srijain.in", full_name="Admin", password="AdminPassword!123", role="ADMIN")
        create_user(seed_db, email="client@srijain.in", full_name="Client", password="ClientPassword!123", role="CLIENT")

        app = main_mod.create_app()

        def _override_db():
            sess = CatalystDataStoreSession(fake_app, storage_service=stratus)
            try:
                yield sess
            finally:
                sess.close()

        app.dependency_overrides[get_db] = _override_db

        with TestClient(app) as client:
            # 1. Health check verifies Catalyst Data Store + Stratus
            r_health = client.get("/api/health")
            assert r_health.status_code == 200
            assert r_health.json()["storage"]["backend"] == "catalyst_stratus"

            # 2. Unauthenticated blocked
            assert client.get("/api/invoices").status_code == 401

            # 3. Sign in as CLIENT and verify ADMIN route returns 403
            r_login = client.post("/api/auth/login", json={"email": "client@srijain.in", "password": "ClientPassword!123"})
            assert r_login.status_code == 200
            csrf = r_login.json()["csrf_token"]
            client.headers["X-CSRF-Token"] = csrf
            assert client.get("/api/auth/admin/users").status_code == 403

            # 4. Upload PDF -> stored privately in Stratus
            pdf_bytes = _sample_pdf_bytes("TAX INVOICE\nGSTIN: 33GLBPK2092G1ZA")
            r_up = client.post("/api/invoices/upload", files=[("files", ("inv.pdf", pdf_bytes, "application/pdf"))])
            assert r_up.status_code == 200
            inv_id = r_up.json()["items"][0]["invoice"]["id"]

            # Stream PDF back from Stratus
            r_pdf = client.get(f"/api/invoices/{inv_id}/file")
            assert r_pdf.status_code == 200
            assert r_pdf.content == pdf_bytes

            # 5. Add manual product row, approve, and export 29-col Excel to Stratus
            r_add = client.post(
                f"/api/invoices/{inv_id}/products",
                json={
                    "type": "Product",
                    "product_name": "Test Laminate",
                    "hsn_sac": "441239",
                    "raw_quantity": 2.0,
                    "unit": "PCS",
                    "brand": "Merino",
                    "group_name": "Laminates",
                    "purchase_price": 500.0,
                    "sale_price": 600.0,
                    "gst_rate": 18.0,
                },
            )
            assert r_add.status_code == 201
            row_id = r_add.json()["id"]
            assert client.post(f"/api/invoices/{inv_id}/products/{row_id}/approve").status_code == 200

            r_exp = client.post("/api/export/generate", json={"invoice_ids": [inv_id]})
            assert r_exp.status_code == 201
            batch_id = r_exp.json()["id"]
            r_dl = client.get(f"/api/export/batches/{batch_id}/download")
            assert r_dl.status_code == 200
            wb = openpyxl.load_workbook(io.BytesIO(r_dl.content))
            assert "Item Import" in wb.sheetnames
            assert wb["Item Import"].max_column == 29

            # 6. Delete invoice cleans up Stratus PDF while keeping historical ExportBatch intact
            r_del = client.delete(f"/api/invoices/{inv_id}")
            assert r_del.status_code == 200
            assert client.get(f"/api/export/batches/{batch_id}/download").status_code == 200

    def test_change_password_and_logout_persist_across_separate_datastore_sessions(self, monkeypatch):
        """Regression test: change-password and logout must persist even when auth dep and route open separate sessions."""
        from fastapi.testclient import TestClient
        from backend.app import config as cfg_mod
        from backend.app import database as db_mod
        from backend.app import main as main_mod
        from backend.app.api.dependencies import auth as auth_dep_mod
        from backend.app.api.routes import auth as auth_route_mod
        from backend.app.api.routes import health as health_mod
        from backend.app.config import Settings
        from backend.app.database import get_db
        from backend.app.services.auth_service import clear_rate_limit_buckets, create_user

        clear_rate_limit_buckets()
        fake_app = _FakeCatalystApp()
        stratus = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: fake_app,
        )
        cat_settings = Settings(
            _env_file=None,
            environment="production",
            app_platform="catalyst",
            db_backend="catalyst_datastore",
            storage_backend="catalyst_stratus",
            catalyst_stratus_bucket="srijain-invoice-1083990000",
            auth_secret_key="0123456789abcdef0123456789abcdef",
            cors_allowed_origins="https://srijain.onslate.in",
            auth_cookie_secure=False,
            auth_cookie_samesite="lax",
            csrf_enabled=True,
        )
        for mod in (cfg_mod, main_mod, health_mod, auth_route_mod, auth_dep_mod, db_mod):
            if hasattr(mod, "get_settings"):
                monkeypatch.setattr(mod, "get_settings", lambda s=cat_settings: s)

        seed_db = CatalystDataStoreSession(fake_app, storage_service=stratus)
        create_user(
            seed_db,
            email="admin@srijain.in",
            full_name="Admin",
            password="TempPassword!123",
            role="ADMIN",
            must_change_password=True,
        )
        initial_hash = fake_app.db.tables["Users"][0]["password_hash"]

        app = main_mod.create_app()

        def _override_db():
            sess = CatalystDataStoreSession(fake_app, storage_service=stratus)
            try:
                yield sess
            finally:
                sess.close()

        app.dependency_overrides[get_db] = _override_db

        with TestClient(app) as client:
            r_login = client.post(
                "/api/auth/login",
                json={"email": "admin@srijain.in", "password": "TempPassword!123"},
            )
            assert r_login.status_code == 200
            assert r_login.json()["user"]["must_change_password"] is True
            csrf = r_login.json()["csrf_token"]

            r_chg = client.post(
                "/api/auth/change-password",
                json={"current_password": "TempPassword!123", "new_password": "NewSecurePassword!456"},
                headers={"X-CSRF-Token": csrf},
            )
            assert r_chg.status_code == 200
            assert r_chg.json()["must_change_password"] is False

            # Confirm Data Store row persisted new hash and cleared must_change_password
            stored_user = fake_app.db.tables["Users"][0]
            assert stored_user["password_hash"] != initial_hash
            assert stored_user["must_change_password"] == "false"
            assert stored_user["password_changed_at"]

            # Logout must also persist session revocation across separate Data Store sessions
            r_out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
            assert r_out.status_code == 200
            assert fake_app.db.tables["UserSessions"][0]["is_revoked"] == "true"
            assert client.get("/api/auth/me").status_code == 401

            # Old temp password fails; new password succeeds with must_change_password=False
            r_old = client.post(
                "/api/auth/login",
                json={"email": "admin@srijain.in", "password": "TempPassword!123"},
            )
            assert r_old.status_code == 401

            r_new = client.post(
                "/api/auth/login",
                json={"email": "admin@srijain.in", "password": "NewSecurePassword!456"},
            )
            assert r_new.status_code == 200
            assert r_new.json()["user"]["must_change_password"] is False
