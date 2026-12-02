"""Asynchronous OCR job orchestration via Zoho Catalyst Job Scheduling.

Dispatches OCR jobs to the Catalyst AppSail Job Pool (ocr_appsail_pool), enforces
idempotent execution per invoice, tracks status in OcrJobs, and handles retries.
"""
from __future__ import annotations

import hmac
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from backend.app.config import Settings, get_settings
from backend.app.models.invoice import Invoice
from backend.app.models.ocr_job import OcrJob
from backend.app.orm_compat import Session
from backend.app.services.extraction_service import ExtractionService
from backend.app.services.storage import StorageService

logger = logging.getLogger("invoice_automation.ocr_jobs")

_ACTIVE_INVOICE_LOCKS_GUARD = threading.Lock()
_ACTIVE_INVOICE_LOCKS: Dict[str, threading.Lock] = {}


def _get_invoice_lock(invoice_id: str) -> threading.Lock:
    with _ACTIVE_INVOICE_LOCKS_GUARD:
        lock = _ACTIVE_INVOICE_LOCKS.get(invoice_id)
        if lock is None:
            lock = threading.Lock()
            _ACTIVE_INVOICE_LOCKS[invoice_id] = lock
        return lock


def build_catalyst_job_name(invoice_id: str) -> str:
    """Build a Catalyst-compliant job_name (1-20 chars, alphanumeric + underscore only)."""
    clean = "".join(ch for ch in invoice_id if ch.isalnum())[:12]
    suffix = uuid.uuid4().hex[:3]
    return f"ocr_{clean}_{suffix}"[:20]


def verify_internal_job_secret(provided_secret: Optional[str], settings: Optional[Settings] = None) -> bool:
    """Verify the shared secret protecting internal Catalyst Job Scheduling callbacks."""
    cfg = settings or get_settings()
    expected = (cfg.catalyst_ocr_job_secret or "").strip()
    if not expected:
        return False
    if not provided_secret:
        return False
    return hmac.compare_digest(expected, provided_secret.strip())


def submit_catalyst_appsail_ocr_job(
    *,
    catalyst_app: Any,
    invoice_id: str,
    ocr_job_id: str,
    job_name: str,
    settings: Settings,
) -> Optional[str]:
    """Submit an immediate AppSail job to Catalyst Job Scheduling.

    Returns the Catalyst `job_id` string if dispatched, or None when running in local fallback.
    """
    jobpool_id = (settings.catalyst_ocr_jobpool_id or "").strip()
    target_id = (settings.catalyst_ocr_appsail_target_id or "").strip()
    job_secret = (settings.catalyst_ocr_job_secret or "").strip()

    if not (jobpool_id and target_id and job_secret):
        raise RuntimeError(
            "Catalyst Job Scheduling requires CATALYST_OCR_JOBPOOL_ID, "
            "CATALYST_OCR_APPSAIL_TARGET_ID, and CATALYST_OCR_JOB_SECRET."
        )

    payload: Dict[str, Any] = {
        "job_name": job_name,
        "target_type": "AppSail",
        "target_id": target_id,
        "jobpool_id": jobpool_id,
        "url": "/api/internal/jobs/ocr-extract",
        "request_method": "POST",
        "params": {
            "invoice_id": invoice_id,
            "ocr_job_id": ocr_job_id,
        },
        "headers": {
            "X-Catalyst-Job-Secret": job_secret,
        },
        "job_config": {
            "number_of_retries": 2,
            "retry_interval": 60,  # Catalyst requires seconds in [60, 86400]
        },
    }
    job_scheduling = catalyst_app.job_scheduling()
    # zcatalyst_sdk exposes `.job` as a @property; keep callable fallback for legacy test doubles
    job_attr = getattr(job_scheduling, "job", None)
    job_client = job_attr() if callable(job_attr) else job_attr
    resp = job_client.submit_job(payload)
    if isinstance(resp, dict):
        job_id = resp.get("job_id")
        return str(job_id) if job_id is not None else None
    return None


def enqueue_ocr_job(
    db: Session,
    *,
    invoice: Invoice,
    settings: Optional[Settings] = None,
    catalyst_app: Optional[Any] = None,
    background_runner: Optional[Any] = None,
) -> OcrJob:
    """Idempotently enqueue an OCR job for an invoice via Catalyst Job Scheduling."""
    cfg = settings or get_settings()

    # Prevent duplicate concurrent jobs for the same invoice
    existing_active = (
        db.query(OcrJob)
        .filter(
            OcrJob.invoice_id == invoice.id,
            OcrJob.job_status.in_(["PENDING", "RUNNING"]),
        )
        .order_by(OcrJob.created_at.desc())
        .first()
    )
    if existing_active is not None:
        return existing_active

    now = datetime.now(timezone.utc)
    job_name = build_catalyst_job_name(invoice.id)
    ocr_job = OcrJob(
        id=uuid.uuid4().hex,
        invoice_id=invoice.id,
        job_name=job_name,
        job_status="PENDING",
        attempt_count=0,
        created_at=now,
        updated_at=now,
    )
    invoice.processing_status = "queued"
    invoice.error_message = None
    invoice.updated_at = now
    db.add(ocr_job)
    db.commit()
    db.refresh(ocr_job)

    if catalyst_app is not None and cfg.catalyst_ocr_jobpool_id and cfg.catalyst_ocr_appsail_target_id:
        try:
            cat_job_id = submit_catalyst_appsail_ocr_job(
                catalyst_app=catalyst_app,
                invoice_id=invoice.id,
                ocr_job_id=ocr_job.id,
                job_name=job_name,
                settings=cfg,
            )
            ocr_job.catalyst_job_id = cat_job_id
            ocr_job.updated_at = datetime.now(timezone.utc)
            db.commit()
            return ocr_job
        except Exception as exc:
            ocr_job.job_status = "FAILURE"
            ocr_job.error_message = f"Dispatch failed: {type(exc).__name__}"
            ocr_job.completed_at = datetime.now(timezone.utc)
            invoice.processing_status = "failed"
            invoice.error_message = "Failed to dispatch background OCR job."
            db.commit()
            raise

    if background_runner is not None:
        background_runner(invoice.id, ocr_job.id)

    return ocr_job


def execute_ocr_job_idempotently(
    db: Session,
    *,
    storage: StorageService,
    invoice_id: str,
    ocr_job_id: Optional[str] = None,
) -> OcrJob:
    """Execute OCR extraction inside a background worker with per-invoice lock & idempotency."""
    lock = _get_invoice_lock(invoice_id)
    with lock:
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not invoice:
            raise FileNotFoundError(f"Invoice '{invoice_id}' not found")

        ocr_job: Optional[OcrJob] = None
        if ocr_job_id:
            ocr_job = db.query(OcrJob).filter(OcrJob.id == ocr_job_id, OcrJob.invoice_id == invoice_id).first()
        if ocr_job is None:
            ocr_job = (
                db.query(OcrJob)
                .filter(OcrJob.invoice_id == invoice_id)
                .order_by(OcrJob.created_at.desc())
                .first()
            )
        if ocr_job is None:
            ocr_job = OcrJob(
                id=ocr_job_id or uuid.uuid4().hex,
                invoice_id=invoice_id,
                job_name=build_catalyst_job_name(invoice_id),
                job_status="PENDING",
                attempt_count=0,
            )
            db.add(ocr_job)

        # Idempotent guard: already completed for this specific job record
        if ocr_job.job_status == "SUCCESS":
            return ocr_job

        now = datetime.now(timezone.utc)
        ocr_job.job_status = "RUNNING"
        ocr_job.attempt_count = int(ocr_job.attempt_count or 0) + 1
        ocr_job.error_message = None
        ocr_job.updated_at = now
        db.commit()

        try:
            ExtractionService().extract_invoice(invoice_id=invoice_id, db=db, storage=storage)
            done_at = datetime.now(timezone.utc)
            ocr_job.job_status = "SUCCESS"
            ocr_job.error_message = None
            ocr_job.updated_at = done_at
            ocr_job.completed_at = done_at
            db.commit()
            return ocr_job
        except Exception as exc:
            db.rollback()
            fail_at = datetime.now(timezone.utc)
            ocr_job = (
                db.query(OcrJob).filter(OcrJob.id == ocr_job.id).first()
                or ocr_job
            )
            ocr_job.job_status = "FAILURE"
            ocr_job.error_message = f"{type(exc).__name__}"
            ocr_job.updated_at = fail_at
            ocr_job.completed_at = fail_at
            inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
            if inv is not None:
                inv.processing_status = "failed"
                inv.error_message = f"OCR processing failed ({type(exc).__name__})"
                inv.updated_at = fail_at
            db.commit()
            raise
