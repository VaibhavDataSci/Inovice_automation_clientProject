"""Comprehensive unit and integration tests for LocalStorageService and S3StorageService (Cloudflare R2)."""
from __future__ import annotations

import io
import os
from typing import Any, Dict, List, Optional

import openpyxl
import pymupdf
import pytest
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import app
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink, SyntheticMobileAllocation
from backend.app.services.excel_exporter import ExcelExporter
from backend.app.services.storage import (
    LocalStorageService,
    S3StorageService,
    StorageConfigurationError,
    StorageOperationError,
    get_storage_service,
)
from backend.app.services.store_excel_exporter import StoreExcelExporter


class _MockBody:
    def __init__(self, data: bytes):
        self._stream = io.BytesIO(data)
        self.closed = False

    def read(self, amt: int = -1) -> bytes:
        return self._stream.read(amt)

    def iter_chunks(self, chunk_size: int = 65536):
        while True:
            chunk = self._stream.read(chunk_size)
            if not chunk:
                break
            yield chunk

    def close(self) -> None:
        self.closed = True


class MockR2Client:
    """In-memory S3/R2 mock implementing put/get/head/delete_object and head_bucket."""

    def __init__(self, expected_bucket: str = "private-invoice-bucket"):
        self.expected_bucket = expected_bucket
        self.objects: Dict[str, Dict[str, Any]] = {}
        self.put_calls: List[Dict[str, Any]] = []
        self.force_error: Optional[Exception] = None

    def _check_bucket(self, Bucket: str) -> None:
        if Bucket != self.expected_bucket:
            raise ClientError(
                {"Error": {"Code": "NoSuchBucket", "Message": "Bucket not found"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "BucketOp",
            )

    def head_bucket(self, Bucket: str) -> Dict[str, Any]:
        if self.force_error:
            raise self.force_error
        self._check_bucket(Bucket)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str = "application/octet-stream", **kwargs) -> Dict[str, Any]:
        if self.force_error:
            raise self.force_error
        self._check_bucket(Bucket)
        assert "ACL" not in kwargs, "Bucket objects must stay private (never set public ACL)"
        self.objects[Key] = {"body": bytes(Body), "content_type": ContentType}
        self.put_calls.append({"Bucket": Bucket, "Key": Key, "ContentType": ContentType, "Size": len(Body)})
        return {"ETag": '"mock-etag"', "ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_object(self, Bucket: str, Key: str) -> Dict[str, Any]:
        if self.force_error:
            raise self.force_error
        self._check_bucket(Bucket)
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "The specified key does not exist."}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject",
            )
        payload = self.objects[Key]["body"]
        return {
            "Body": _MockBody(payload),
            "ContentLength": len(payload),
            "ContentType": self.objects[Key]["content_type"],
        }

    def head_object(self, Bucket: str, Key: str) -> Dict[str, Any]:
        if self.force_error:
            raise self.force_error
        self._check_bucket(Bucket)
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "404", "Message": "Not Found"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "HeadObject",
            )
        return {"ContentLength": len(self.objects[Key]["body"])}

    def delete_object(self, Bucket: str, Key: str) -> Dict[str, Any]:
        if self.force_error:
            raise self.force_error
        self._check_bucket(Bucket)
        self.objects.pop(Key, None)
        return {"ResponseMetadata": {"HTTPStatusCode": 204}}


def _make_pdf_bytes(label: str = "R2 Test Invoice") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"TAX INVOICE\n{label}", fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def _patch_storage_everywhere(monkeypatch, storage_instance):
    import backend.app.services.storage as storage_mod
    import backend.app.api.routes.invoices as inv_route
    import backend.app.api.routes.health as health_route
    import backend.app.api.routes.export as export_route
    import backend.app.api.routes.store_export as store_export_route
    import backend.app.services.excel_exporter as exporter_mod
    import backend.app.services.store_excel_exporter as store_exporter_mod

    for mod in (
        storage_mod,
        inv_route,
        health_route,
        export_route,
        store_export_route,
        exporter_mod,
        store_exporter_mod,
    ):
        monkeypatch.setattr(mod, "get_storage_service", lambda: storage_instance)


class TestStorageFactoryAndConfig:
    def test_factory_selects_local_by_default(self, temp_dir, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "storage_backend", "local")
        monkeypatch.setattr(settings, "local_storage_dir", str(temp_dir / "local_default"))
        svc = get_storage_service()
        assert isinstance(svc, LocalStorageService)

    def test_factory_selects_r2_and_derives_account_endpoint(self, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "storage_backend", "r2")
        monkeypatch.setattr(settings, "r2_account_id", "acct123456")
        monkeypatch.setattr(settings, "r2_endpoint_url", None)
        monkeypatch.setattr(settings, "r2_bucket_name", "my-private-bucket")
        monkeypatch.setattr(settings, "r2_access_key_id", "test-access-key")
        monkeypatch.setattr(settings, "r2_secret_access_key", "super-secret-value-never-leaked")
        monkeypatch.setattr(settings, "r2_region", "auto")

        svc = get_storage_service()
        assert isinstance(svc, S3StorageService)
        assert svc.bucket_name == "my-private-bucket"
        assert svc.endpoint_url == "https://acct123456.r2.cloudflarestorage.com"
        assert svc.region == "auto"

    def test_missing_r2_config_raises_safe_error_without_leaking_secrets(self, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "storage_backend", "r2")
        monkeypatch.setattr(settings, "r2_account_id", None)
        monkeypatch.setattr(settings, "r2_endpoint_url", None)
        monkeypatch.setattr(settings, "r2_bucket_name", "bucket")
        monkeypatch.setattr(settings, "r2_access_key_id", "AKIA_SHOULD_NOT_APPEAR")
        monkeypatch.setattr(settings, "r2_secret_access_key", None)

        with pytest.raises(StorageConfigurationError) as exc_info:
            get_storage_service()
        msg = str(exc_info.value)
        assert "AKIA_SHOULD_NOT_APPEAR" not in msg

        monkeypatch.setattr(settings, "storage_backend", "unsupported_driver")
        with pytest.raises(StorageConfigurationError):
            get_storage_service()


class TestLocalAndS3StorageOperations:
    def test_local_storage_stream_and_helpers(self, temp_dir):
        local = LocalStorageService(base_dir=str(temp_dir / "local_stream"))
        key = local.save_invoice_pdf(
            invoice_id="inv123",
            content=b"%PDF-1.4 local payload",
            original_filename="test inv.pdf",
        )
        assert key.startswith("pdfs/")
        assert local.file_exists(key) is True
        chunks, length = local.open_stream(key, chunk_size=5)
        assert length == len(b"%PDF-1.4 local payload")
        assert b"".join(chunks) == b"%PDF-1.4 local payload"
        assert local.check_health()[0] is True

    def test_s3_storage_crud_streaming_keys_and_errors(self):
        mock_client = MockR2Client(expected_bucket="invoice-r2-bucket")
        r2 = S3StorageService(
            bucket_name="invoice-r2-bucket",
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            client=mock_client,
        )

        # 1. Organized keys & filename sanitization
        pdf_key = r2.save_invoice_pdf(
            invoice_id="inv_abc",
            content=b"%PDF-1.4 r2-content",
            original_filename="../../evil name (1).pdf",
        )
        assert pdf_key.startswith("invoices/inv_abc/")
        assert pdf_key.endswith("_evil_name__1.pdf")
        assert ".." not in pdf_key

        prod_key = r2.save_product_export(batch_id="batch_p1", content=b"xlsx-bytes", filename="Export_MasterData.xlsx")
        assert prod_key == "exports/products/batch_p1.xlsx"

        store_key = r2.save_store_export(batch_id="batch_s1", content=b"store-xlsx", filename="Export_ClientImport.xlsx")
        assert store_key == "exports/stores/batch_s1.xlsx"

        # 2. Retrieval & chunked streaming
        assert r2.file_exists(pdf_key) is True
        assert r2.get_file(pdf_key) == b"%PDF-1.4 r2-content"
        assert r2.get_absolute_path(pdf_key) is None

        chunks, length = r2.open_stream(pdf_key, chunk_size=4)
        assert length == len(b"%PDF-1.4 r2-content")
        assert b"".join(chunks) == b"%PDF-1.4 r2-content"

        # 3. Health check uses head_bucket cleanly
        healthy, base_dir = r2.check_health()
        assert healthy is True
        assert base_dir is None

        # 4. Path traversal blocked
        with pytest.raises(ValueError, match="Path traversal detected"):
            r2.get_file("../secrets.txt")

        # 5. Deletion & missing object behaviour
        assert r2.delete_file(pdf_key) is True
        assert r2.file_exists(pdf_key) is False
        assert r2.delete_file(pdf_key) is False
        with pytest.raises(FileNotFoundError):
            r2.get_file(pdf_key)
        with pytest.raises(FileNotFoundError):
            r2.open_stream(pdf_key)

        # 6. Transport / permission error wrapped safely without credential leaks
        mock_client.force_error = BotoCoreError()
        with pytest.raises(StorageOperationError):
            r2.save_file(b"abc", "fail.pdf", subfolder="pdfs")
        assert r2.check_health()[0] is False


class TestR2ApplicationIntegration:
    def test_r2_end_to_end_upload_preview_exports_deletion_and_auth(
        self, client: TestClient, unauth_client: TestClient, test_db_session, monkeypatch
    ):
        mock_client = MockR2Client(expected_bucket="prod-private-r2")
        r2 = S3StorageService(
            bucket_name="prod-private-r2",
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            client=mock_client,
        )
        _patch_storage_everywhere(monkeypatch, r2)
        settings = get_settings()
        monkeypatch.setattr(settings, "storage_backend", "r2")
        monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
        monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000050")

        # 1. Health check passes without leaking base_dir path
        h = unauth_client.get("/api/health")
        assert h.status_code == 200
        h_json = h.json()
        assert h_json["storage"]["backend"] == "r2"
        assert h_json["storage"]["initialized"] is True
        assert h_json["storage"].get("base_dir") is None

        # 2. Upload PDF -> stored privately in R2 under invoices/{id}/...
        pdf_bytes = _make_pdf_bytes("R2 E2E Supplier")
        up = client.post(
            "/api/invoices/upload",
            files={"files": ("supplier_bill.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert up.status_code == 200
        inv = up.json()["items"][0]["invoice"]
        inv_id = inv["id"]
        pdf_key = inv["file_path"]
        assert pdf_key.startswith(f"invoices/{inv_id}/")
        assert pdf_key in mock_client.objects

        # 3. Unauthenticated preview / download strictly blocked
        assert unauth_client.get(f"/api/invoices/{inv_id}/file").status_code == 401
        assert unauth_client.get(f"/api/invoices/{inv_id}/pdf").status_code == 401

        # 4. Authenticated inline preview & attachment download stream from R2
        prev_res = client.get(f"/api/invoices/{inv_id}/file")
        assert prev_res.status_code == 200
        assert prev_res.content == pdf_bytes
        assert "inline" in prev_res.headers["content-disposition"]

        dl_res = client.get(f"/api/invoices/{inv_id}/file?download=true")
        assert dl_res.status_code == 200
        assert dl_res.content == pdf_bytes
        assert "attachment" in dl_res.headers["content-disposition"]

        # 5. Seed approved ProductRow + Store with synthetic mobile -> export both to R2
        row = ProductRow(
            invoice_id=inv_id,
            page_number=1,
            line_number=1,
            type="Product",
            product_name="LAMINATE SHEET",
            hsn_sac="4823",
            unit="PCS",
            raw_quantity=9.0,
            raw_taxable_amount=3150.0,
            gst_rate=18.0,
            purchase_price=413.0,
            sale_price=495.6,
            brand="Greenlam",
            group_name="Laminates",
            is_approved=True,
            review_status="verified",
        )
        store = Store(
            full_name="R2 SUPPLIER",
            address="100 Cloud Way",
            state="Tamil Nadu",
            country="India",
            country_source="defaulted",
            mobile_no="1000000001",
            mobile_source="synthetic_placeholder",
            gstin="33AAAAA0000A1Z5",
            normalized_name="R2 SUPPLIER",
            review_status="approved",
        )
        test_db_session.add_all([row, store])
        test_db_session.flush()
        test_db_session.add(
            StoreInvoiceLink(store_id=store.id, invoice_id=inv_id, invoice_number="R2-001", is_primary=True)
        )
        test_db_session.add(
            SyntheticMobileAllocation(mobile_no="1000000001", store_id=store.id, status="active")
        )
        test_db_session.commit()

        p_exp = client.post("/api/export/generate", json={"invoice_ids": [inv_id]})
        assert p_exp.status_code == 201
        p_batch = p_exp.json()
        p_batch_id = p_batch["id"]
        assert f"exports/products/{p_batch_id}.xlsx" in mock_client.objects

        # Authenticated product export download vs unauthenticated 401
        assert unauth_client.get(p_batch["download_url"]).status_code == 401
        p_dl = client.get(p_batch["download_url"])
        assert p_dl.status_code == 200
        wb_prod = openpyxl.load_workbook(io.BytesIO(p_dl.content))
        assert "Item Import" in wb_prod.sheetnames
        assert wb_prod["Item Import"].max_column == 29

        s_exp = client.post("/api/export/stores/generate", json={"store_ids": [store.id]})
        assert s_exp.status_code == 201
        s_batch = s_exp.json()
        s_batch_id = s_batch["id"]
        assert f"exports/stores/{s_batch_id}.xlsx" in mock_client.objects

        assert unauth_client.get(s_batch["download_url"]).status_code == 401
        s_dl = client.get(s_batch["download_url"])
        assert s_dl.status_code == 200
        wb_store = openpyxl.load_workbook(io.BytesIO(s_dl.content))
        assert "Client Import" in wb_store.sheetnames
        assert wb_store["Client Import"].max_column == 18

        # CLIENT role restrictions remain enforced
        assert client.get("/api/auth/admin/users").status_code == 403

        # 6. Delete invoice -> PDF deleted from R2, historical exports & retired synthetic mobile preserved
        del_res = client.delete(f"/api/invoices/{inv_id}")
        assert del_res.status_code == 200
        assert pdf_key not in mock_client.objects
        assert f"exports/products/{p_batch_id}.xlsx" in mock_client.objects
        assert f"exports/stores/{s_batch_id}.xlsx" in mock_client.objects
        assert client.get(p_batch["download_url"]).status_code == 200
        assert client.get(s_batch["download_url"]).status_code == 200

        alloc = test_db_session.query(SyntheticMobileAllocation).filter_by(mobile_no="1000000001").one()
        assert alloc.status == "retired"

    def test_failed_db_commit_cleans_up_orphan_r2_upload_and_export(
        self, client: TestClient, test_db_session, monkeypatch
    ):
        mock_client = MockR2Client(expected_bucket="orphan-guard-bucket")
        r2 = S3StorageService(
            bucket_name="orphan-guard-bucket",
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            client=mock_client,
        )
        _patch_storage_everywhere(monkeypatch, r2)

        # Simulate DB commit failure after R2 upload succeeded
        real_commit = test_db_session.commit
        fail_next = {"flag": True}

        def failing_commit():
            if fail_next["flag"]:
                fail_next["flag"] = False
                raise RuntimeError("Simulated DB failure after object upload")
            return real_commit()

        monkeypatch.setattr(test_db_session, "commit", failing_commit)

        pdf_bytes = _make_pdf_bytes("Orphan Guard")
        up = client.post(
            "/api/invoices/upload",
            files={"files": ("orphan.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert up.status_code == 200
        assert up.json()["failed_count"] == 1
        # Object uploaded before commit must have been cleaned up automatically
        assert mock_client.objects == {}

        # Now seed an approved product and simulate DB failure during Excel export commit
        inv = Invoice(
            filename="ok.pdf",
            file_path="invoices/ok/ok.pdf",
            file_hash="e" * 64,
            page_count=1,
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.flush()
        row = ProductRow(
            invoice_id=inv.id,
            page_number=1,
            line_number=1,
            type="Product",
            product_name="ORPHAN EXPORT ITEM",
            hsn_sac="4412",
            unit="PCS",
            raw_quantity=1.0,
            raw_taxable_amount=100.0,
            gst_rate=18.0,
            purchase_price=118.0,
            sale_price=141.6,
            brand="Brand",
            group_name="Group",
            is_approved=True,
        )
        test_db_session.add(row)
        test_db_session.commit()

        fail_next["flag"] = True
        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            ExcelExporter().export_invoices(invoice_ids=[inv.id], db=test_db_session, storage=r2)
        assert mock_client.objects == {}

    def test_missing_r2_object_returns_404_cleanly(self, client: TestClient, test_db_session, monkeypatch):
        mock_client = MockR2Client(expected_bucket="missing-obj-bucket")
        r2 = S3StorageService(
            bucket_name="missing-obj-bucket",
            endpoint_url="https://acct.r2.cloudflarestorage.com",
            client=mock_client,
        )
        _patch_storage_everywhere(monkeypatch, r2)

        inv = Invoice(
            filename="ghost.pdf",
            file_path="invoices/ghost/missing.pdf",
            file_hash="f" * 64,
            page_count=1,
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.commit()

        res = client.get(f"/api/invoices/{inv.id}/file")
        assert res.status_code == 404


def test_r2_with_postgresql_backend(tmp_path, monkeypatch):
    raw_pg = os.environ.get("TEST_POSTGRES_URL")
    if not raw_pg:
        pytest.skip("TEST_POSTGRES_URL not set; skipping PostgreSQL + R2 test")

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from backend.app.database import normalize_database_url
    from backend.app.services.auth_service import create_user
    from tests.conftest import _configure_test_overrides

    pg_url = normalize_database_url(raw_pg)
    engine = create_engine(pg_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"))

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.upgrade(cfg, "head")

    PGSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = PGSession()
    mock_client = MockR2Client(expected_bucket="pg-r2-bucket")
    r2 = S3StorageService(
        bucket_name="pg-r2-bucket",
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        client=mock_client,
    )

    try:
        _configure_test_overrides(db, r2, monkeypatch)
        _patch_storage_everywhere(monkeypatch, r2)
        create_user(
            db,
            email="pg.r2@company.local",
            full_name="PG R2 User",
            password="PgR2Password!1",
            role="CLIENT",
        )
        with TestClient(app) as tc:
            login = tc.post("/api/auth/login", json={"email": "pg.r2@company.local", "password": "PgR2Password!1"})
            assert login.status_code == 200
            tc.headers["X-CSRF-Token"] = login.json()["csrf_token"]

            pdf_bytes = _make_pdf_bytes("PG + R2 Invoice")
            up = tc.post(
                "/api/invoices/upload",
                files={"files": ("pg_r2.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            )
            assert up.status_code == 200
            inv = up.json()["items"][0]["invoice"]
            assert inv["file_path"] in mock_client.objects
            assert tc.get(f"/api/invoices/{inv['id']}/file").content == pdf_bytes
            assert tc.delete(f"/api/invoices/{inv['id']}").status_code == 200
            assert inv["file_path"] not in mock_client.objects
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
