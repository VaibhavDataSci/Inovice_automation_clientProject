"""Tests for Phase C asynchronous OCR orchestration and Section 10 migration utility."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.models.invoice import Invoice
from backend.app.models.ocr_job import OcrJob
from backend.app.models.product_row import ProductRow
from backend.app.services.catalyst_datastore import CatalystDataStoreSession
from backend.app.services.ocr_job_service import (
    build_catalyst_job_name,
    enqueue_ocr_job,
    execute_ocr_job_idempotently,
)
from backend.app.services.storage import CatalystStratusStorageService
from scripts.migrate_postgres_r2_to_catalyst import run_migration
from tests.test_catalyst_persistence import _FakeCatalystApp


def _make_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=300)
    page.insert_text((20, 40), "TAX INVOICE\nGSTIN: 33GLBPK2092G1ZA\n1. Plywood 2 Nos 1000")
    raw = doc.tobytes()
    doc.close()
    return raw


class TestAsyncOcrJobScheduling:
    def test_job_name_matches_catalyst_constraints(self):
        name = build_catalyst_job_name("a1b2c3d4-e5f6-7890-abcd-ef1234567890")
        assert 1 <= len(name) <= 20
        assert name.replace("_", "").isalnum()

    def test_async_dispatch_idempotency_and_internal_callback(
        self, client: TestClient, test_db_session, test_storage, monkeypatch
    ):
        from backend.app.api.routes import internal_jobs as internal_mod
        from backend.app.api.routes import invoices as inv_mod

        async_cfg = Settings(
            _env_file=None,
            environment="development",
            catalyst_ocr_async_enabled=True,
            catalyst_ocr_jobpool_id="108399000000017001",
            catalyst_ocr_appsail_target_id="appsail123",
            catalyst_ocr_job_secret="super-secret-job-token",
        )
        monkeypatch.setattr(inv_mod, "get_settings", lambda: async_cfg)
        monkeypatch.setattr(internal_mod, "get_settings", lambda: async_cfg)
        monkeypatch.setattr(internal_mod, "get_storage_service", lambda: test_storage)

        pdf = _make_pdf()
        r_up = client.post("/api/invoices/upload", files=[("files", ("async_test.pdf", pdf, "application/pdf"))])
        assert r_up.status_code == 200
        inv_id = r_up.json()["items"][0]["invoice"]["id"]

        submitted_jobs = []

        class _FakeJobClient:
            def submit_job(self, meta):
                submitted_jobs.append(meta)
                return {"job_id": "cat_job_999", "job_status": "PENDING"}

        fake_cat_app = SimpleNamespace(
            job_scheduling=lambda: SimpleNamespace(job=lambda: _FakeJobClient())
        )
        import backend.app.services.catalyst_context as ctx_mod

        monkeypatch.setattr(ctx_mod, "get_active_catalyst_app", lambda req=None: fake_cat_app)

        # 1. Trigger async extraction -> returns 202 and dispatches Catalyst AppSail job
        r_ext = client.post(f"/api/invoices/{inv_id}/extract")
        assert r_ext.status_code == 202
        body = r_ext.json()
        assert body["processing_status"] == "queued"
        assert body["job"]["catalyst_job_id"] == "cat_job_999"
        assert len(submitted_jobs) == 1
        assert submitted_jobs[0]["target_type"] == "AppSail"
        assert submitted_jobs[0]["job_config"]["retry_interval"] == 60

        ocr_job_id = body["job"]["id"]

        # 2. Duplicate trigger while PENDING returns the same OcrJob without double-dispatching
        inv_obj = test_db_session.query(Invoice).filter_by(id=inv_id).first()
        dup_job = enqueue_ocr_job(test_db_session, invoice=inv_obj, settings=async_cfg, catalyst_app=fake_cat_app)
        assert dup_job.id == ocr_job_id
        assert len(submitted_jobs) == 1

        # 3. Internal worker rejects missing/wrong secret
        r_forbid = client.post(
            "/api/internal/jobs/ocr-extract",
            params={"invoice_id": inv_id, "ocr_job_id": ocr_job_id},
            headers={"X-Catalyst-Job-Secret": "wrong-secret"},
        )
        assert r_forbid.status_code == 403

        # 4. Internal worker executes OCR cleanly with valid secret
        r_worker = client.post(
            "/api/internal/jobs/ocr-extract",
            params={"invoice_id": inv_id, "ocr_job_id": ocr_job_id},
            headers={"X-Catalyst-Job-Secret": "super-secret-job-token"},
        )
        assert r_worker.status_code == 200
        assert r_worker.json()["status"] == "SUCCESS"
        assert r_worker.json()["attempt_count"] == 1

        # 5. Re-delivery of same job is idempotent (does not re-run OCR)
        r_replay = client.post(
            "/api/internal/jobs/ocr-extract",
            params={"invoice_id": inv_id, "ocr_job_id": ocr_job_id},
            headers={"X-Catalyst-Job-Secret": "super-secret-job-token"},
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["attempt_count"] == 1

        # 6. Status endpoint reflects extracted state
        r_stat = client.get(f"/api/invoices/{inv_id}/extract/status")
        assert r_stat.status_code == 200
        assert r_stat.json()["processing_status"] == "extracted"
        assert r_stat.json()["job"]["job_status"] == "SUCCESS"


class TestMigrationUtilityDryRunAndExecute:
    def test_dry_run_default_and_approved_execute_with_checkpoint_restart(
        self, test_db_session, test_storage, tmp_path: Path
    ):
        pdf_key = test_storage.save_invoice_pdf(
            invoice_id="inv_mig_1",
            content=b"%PDF-1.4 migrate me",
            original_filename="mig.pdf",
        )
        inv = Invoice(
            id="inv_mig_1",
            filename="mig.pdf",
            file_path=pdf_key,
            file_hash="hash_mig_1",
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.commit()
        test_db_session.add(
            ProductRow(
                invoice_id=inv.id,
                page_number=1,
                line_number=1,
                product_name="Migrated Plywood",
                purchase_price=100.0,
                sale_price=120.0,
            )
        )
        test_db_session.commit()

        fake_cat_app = _FakeCatalystApp()
        target_storage = CatalystStratusStorageService(
            bucket_name="srijain-invoice-1083990000",
            app_provider=lambda: fake_cat_app,
        )
        target_session = CatalystDataStoreSession(fake_cat_app, storage_service=target_storage)
        ckpt = tmp_path / "ckpt.json"

        # 1. Dry-run makes zero mutations
        dry_report = run_migration(
            source_db=test_db_session,
            source_storage=test_storage,
            target_session=target_session,
            target_storage=target_storage,
            execute=False,
            checkpoint_path=ckpt,
        )
        assert dry_report["mode"] == "dry_run"
        assert dry_report["tables"]["Invoices"]["pending_or_migrated"] == 1
        assert len(fake_cat_app.db.tables["Invoices"]) == 0

        # 2. Execute without explicit approval is blocked
        with pytest.raises(PermissionError, match="approve-migration"):
            run_migration(
                source_db=test_db_session,
                source_storage=test_storage,
                target_session=target_session,
                target_storage=target_storage,
                execute=True,
                approve_migration=False,
            )

        # 3. Approved execute migrates rows, relationships, and Stratus objects
        exec_report = run_migration(
            source_db=test_db_session,
            source_storage=test_storage,
            target_session=target_session,
            target_storage=target_storage,
            execute=True,
            approve_migration=True,
            checkpoint_path=ckpt,
        )
        assert exec_report["tables"]["Invoices"]["pending_or_migrated"] == 1
        assert exec_report["tables"]["ProductRows"]["pending_or_migrated"] == 1
        assert exec_report["objects"]["verified_or_uploaded"] == 1
        assert target_storage.file_exists(pdf_key)

        # 4. Restarting with checkpoint skips already-migrated records cleanly
        restart_report = run_migration(
            source_db=test_db_session,
            source_storage=test_storage,
            target_session=target_session,
            target_storage=target_storage,
            execute=True,
            approve_migration=True,
            checkpoint_path=ckpt,
        )
        assert restart_report["tables"]["Invoices"]["skipped_checkpoint"] == 1
        assert restart_report["objects"]["skipped_checkpoint"] == 1
