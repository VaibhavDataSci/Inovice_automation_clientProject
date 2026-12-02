"""Asynchronous OCR job orchestration via Zoho Catalyst Job Scheduling.

Dispatches OCR jobs to the Catalyst AppSail Job Pool (ocr_appsail_pool), enforces
idempotent execution per invoice, tracks durable RUNNING leases/heartbeats in OcrJobs,
supports non-blocking worker handoff to avoid Catalyst 408 timeouts, and recovers stale leases.
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import hmac
import inspect
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional, Tuple

from backend.app.config import Settings, get_settings
from backend.app.models.invoice import Invoice
from backend.app.models.ocr_job import OcrJob
from backend.app.orm_compat import Session
from backend.app.services.extraction_service import ExtractionService
from backend.app.services.storage import StorageService

logger = logging.getLogger("invoice_automation.ocr_jobs")

_ACTIVE_INVOICE_LOCKS_GUARD = threading.Lock()
_ACTIVE_INVOICE_LOCKS: Dict[str, threading.Lock] = {}

_ACTIVE_FUTURES_GUARD = threading.Lock()
_ACTIVE_INVOICE_FUTURES: Dict[str, Future] = {}
_OCR_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ocr-worker")


def _get_invoice_lock(invoice_id: str) -> threading.Lock:
    with _ACTIVE_INVOICE_LOCKS_GUARD:
        lock = _ACTIVE_INVOICE_LOCKS.get(invoice_id)
        if lock is None:
            lock = threading.Lock()
            _ACTIVE_INVOICE_LOCKS[invoice_id] = lock
        return lock


def get_ocr_executor() -> ThreadPoolExecutor:
    """Return the shared bounded background executor for AppSail OCR workers."""
    return _OCR_EXECUTOR


def is_invoice_ocr_active_in_process(invoice_id: str) -> bool:
    """Return True if this AppSail process currently has an unfinished OCR future for invoice_id."""
    with _ACTIVE_FUTURES_GUARD:
        fut = _ACTIVE_INVOICE_FUTURES.get(invoice_id)
        if fut is not None and not fut.done():
            return True
        if fut is not None and fut.done():
            _ACTIVE_INVOICE_FUTURES.pop(invoice_id, None)
        return False


def register_invoice_ocr_future(invoice_id: str, fut: Future) -> None:
    """Track an in-process OCR future and remove it automatically on completion."""
    with _ACTIVE_FUTURES_GUARD:
        _ACTIVE_INVOICE_FUTURES[invoice_id] = fut

    def _cleanup(done_future: Future) -> None:
        with _ACTIVE_FUTURES_GUARD:
            current = _ACTIVE_INVOICE_FUTURES.get(invoice_id)
            if current is done_future:
                _ACTIVE_INVOICE_FUTURES.pop(invoice_id, None)

    fut.add_done_callback(_cleanup)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_ocr_job_stale(
    ocr_job: Optional[OcrJob],
    *,
    settings: Optional[Settings] = None,
    now: Optional[datetime] = None,
) -> bool:
    """Determine whether an in-flight OCR job's durable lease/queue timestamp has expired."""
    if ocr_job is None:
        return False
    cfg = settings or get_settings()
    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    stale_after = max(10, int(getattr(cfg, "ocr_job_stale_seconds", 120) or 120))
    ref = _as_utc(ocr_job.updated_at or ocr_job.created_at)
    if ocr_job.job_status == "RUNNING":
        if ref is None:
            return True
        return (now_utc - ref).total_seconds() >= stale_after
    if ocr_job.job_status == "PENDING":
        if ref is None:
            return True
        return (now_utc - ref).total_seconds() >= max(30, stale_after * 2)
    return False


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

    # Prevent duplicate concurrent jobs for the same invoice (unless the active lease is stale)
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
        if is_invoice_ocr_active_in_process(invoice.id) or not is_ocr_job_stale(existing_active, settings=cfg):
            return existing_active
        now_stale = datetime.now(timezone.utc)
        existing_active.job_status = "FAILURE"
        existing_active.error_message = "Superseded stale OCR lease"
        existing_active.updated_at = now_stale
        existing_active.completed_at = now_stale
        db.commit()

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


def _find_or_create_ocr_job(db: Session, *, invoice_id: str, ocr_job_id: Optional[str]) -> OcrJob:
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
        now = datetime.now(timezone.utc)
        ocr_job = OcrJob(
            id=ocr_job_id or uuid.uuid4().hex,
            invoice_id=invoice_id,
            job_name=build_catalyst_job_name(invoice_id),
            job_status="PENDING",
            attempt_count=0,
            created_at=now,
            updated_at=now,
        )
        db.add(ocr_job)
    return ocr_job


def claim_ocr_job_lease(
    db: Session,
    *,
    invoice_id: str,
    ocr_job_id: Optional[str] = None,
    settings: Optional[Settings] = None,
    force_reclaim: bool = False,
) -> Tuple[OcrJob, str]:
    """Atomically claim a durable RUNNING lease for an OCR job.

    Returns (ocr_job, action) where action is one of:
    - "claimed": caller holds the active lease (attempt_count incremented, status RUNNING)
    - "already_completed": job already succeeded
    - "already_running": another worker holds an active, non-stale lease
    - "exhausted": stale lease reached ocr_job_max_attempts and was marked FAILURE
    """
    cfg = settings or get_settings()
    lock = _get_invoice_lock(invoice_id)
    with lock:
        if hasattr(db, "expire_all"):
            db.expire_all()
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not invoice:
            raise FileNotFoundError(f"Invoice '{invoice_id}' not found")

        ocr_job = _find_or_create_ocr_job(db, invoice_id=invoice_id, ocr_job_id=ocr_job_id)

        if ocr_job.job_status == "SUCCESS":
            return ocr_job, "already_completed"

        now = datetime.now(timezone.utc)
        if ocr_job.job_status == "RUNNING" and not force_reclaim:
            active_locally = is_invoice_ocr_active_in_process(invoice_id)
            if active_locally or not is_ocr_job_stale(ocr_job, settings=cfg, now=now):
                return ocr_job, "already_running"
            max_attempts = max(1, int(getattr(cfg, "ocr_job_max_attempts", 3) or 3))
            if int(ocr_job.attempt_count or 0) >= max_attempts:
                ocr_job.job_status = "FAILURE"
                ocr_job.error_message = "Exceeded maximum OCR recovery attempts"
                ocr_job.updated_at = now
                ocr_job.completed_at = now
                invoice.processing_status = "failed"
                invoice.error_message = "OCR timed out repeatedly. Please retry OCR."
                invoice.updated_at = now
                db.commit()
                return ocr_job, "exhausted"

        ocr_job.job_status = "RUNNING"
        ocr_job.attempt_count = int(ocr_job.attempt_count or 0) + 1
        ocr_job.error_message = None
        ocr_job.updated_at = now
        ocr_job.completed_at = None
        invoice.processing_status = "processing"
        invoice.error_message = None
        invoice.updated_at = now
        db.commit()
        return ocr_job, "claimed"


def touch_ocr_job_heartbeat(
    db: Session,
    *,
    ocr_job_id: str,
    expected_attempt: Optional[int] = None,
) -> bool:
    """Refresh OcrJob.updated_at while a worker is actively making progress."""
    try:
        ocr_job = db.query(OcrJob).filter(OcrJob.id == ocr_job_id).first()
        if ocr_job is None or ocr_job.job_status != "RUNNING":
            return False
        if expected_attempt is not None and int(ocr_job.attempt_count or 0) != int(expected_attempt):
            return False
        ocr_job.updated_at = datetime.now(timezone.utc)
        db.commit()
        return True
    except Exception as exc:
        logger.warning("Failed to update OCR heartbeat for job %s: %s", ocr_job_id, type(exc).__name__)
        try:
            db.rollback()
        except Exception:
            pass
        return False


def run_claimed_ocr_job(
    db: Session,
    *,
    storage: StorageService,
    invoice_id: str,
    ocr_job_id: str,
    claimed_attempt: Optional[int] = None,
    heartbeat_cb: Optional[Callable[[], None]] = None,
) -> OcrJob:
    """Execute OCR extraction for a previously claimed job lease and finalize durable state."""
    service = ExtractionService()

    def _default_heartbeat() -> None:
        touch_ocr_job_heartbeat(db, ocr_job_id=ocr_job_id, expected_attempt=claimed_attempt)

    hb = heartbeat_cb or _default_heartbeat
    extract_sig = inspect.signature(service.extract_invoice)

    try:
        if "heartbeat_cb" in extract_sig.parameters:
            service.extract_invoice(invoice_id=invoice_id, db=db, storage=storage, heartbeat_cb=hb)
        else:
            service.extract_invoice(invoice_id=invoice_id, db=db, storage=storage)

        done_at = datetime.now(timezone.utc)
        lock = _get_invoice_lock(invoice_id)
        with lock:
            ocr_job = db.query(OcrJob).filter(OcrJob.id == ocr_job_id).first()
            if ocr_job is None:
                raise FileNotFoundError(f"OcrJob '{ocr_job_id}' disappeared during execution")
            if claimed_attempt is not None and int(ocr_job.attempt_count or 0) != int(claimed_attempt):
                logger.warning(
                    "OCR job %s completed under superseded attempt %s (current=%s)",
                    ocr_job_id,
                    claimed_attempt,
                    ocr_job.attempt_count,
                )
                return ocr_job
            ocr_job.job_status = "SUCCESS"
            ocr_job.error_message = None
            ocr_job.updated_at = done_at
            ocr_job.completed_at = done_at
            db.commit()
            return ocr_job
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        fail_at = datetime.now(timezone.utc)
        lock = _get_invoice_lock(invoice_id)
        with lock:
            ocr_job = db.query(OcrJob).filter(OcrJob.id == ocr_job_id).first()
            if ocr_job is not None and (
                claimed_attempt is None or int(ocr_job.attempt_count or 0) == int(claimed_attempt)
            ):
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


def execute_ocr_job_idempotently(
    db: Session,
    *,
    storage: StorageService,
    invoice_id: str,
    ocr_job_id: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> OcrJob:
    """Execute OCR extraction synchronously with durable lease claiming and idempotency."""
    ocr_job, action = claim_ocr_job_lease(
        db,
        invoice_id=invoice_id,
        ocr_job_id=ocr_job_id,
        settings=settings,
    )
    if action in {"already_completed", "already_running"}:
        return ocr_job
    if action == "exhausted":
        raise RuntimeError(f"OCR job '{ocr_job.id}' exceeded maximum recovery attempts")
    return run_claimed_ocr_job(
        db,
        storage=storage,
        invoice_id=invoice_id,
        ocr_job_id=ocr_job.id,
        claimed_attempt=ocr_job.attempt_count,
    )


def recover_stale_ocr_jobs(
    db: Session,
    *,
    settings: Optional[Settings] = None,
    catalyst_app: Optional[Any] = None,
    background_runner: Optional[Callable[[str, str], Any]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Recover or finalize stale PENDING/RUNNING OCR jobs whose worker lease expired."""
    cfg = settings or get_settings()
    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    max_attempts = max(1, int(getattr(cfg, "ocr_job_max_attempts", 3) or 3))

    if hasattr(db, "expire_all"):
        db.expire_all()

    candidates = (
        db.query(OcrJob)
        .filter(OcrJob.job_status.in_(["RUNNING", "PENDING"]))
        .order_by(OcrJob.created_at.asc())
        .all()
    )

    requeued: list[str] = []
    failed: list[str] = []
    skipped_active: list[str] = []

    for job in candidates:
        if is_invoice_ocr_active_in_process(job.invoice_id):
            skipped_active.append(job.id)
            continue
        if not is_ocr_job_stale(job, settings=cfg, now=now_utc):
            continue

        lock = _get_invoice_lock(job.invoice_id)
        with lock:
            current = db.query(OcrJob).filter(OcrJob.id == job.id).first()
            if current is None or current.job_status not in {"RUNNING", "PENDING"}:
                continue
            if is_invoice_ocr_active_in_process(current.invoice_id) or not is_ocr_job_stale(
                current, settings=cfg, now=now_utc
            ):
                skipped_active.append(current.id)
                continue

            invoice = db.query(Invoice).filter(Invoice.id == current.invoice_id).first()
            if invoice is None:
                current.job_status = "FAILURE"
                current.error_message = "Orphaned job: invoice missing"
                current.updated_at = now_utc
                current.completed_at = now_utc
                db.commit()
                failed.append(current.id)
                continue

            if int(current.attempt_count or 0) >= max_attempts:
                current.job_status = "FAILURE"
                current.error_message = "Lease expired after max recovery attempts"
                current.updated_at = now_utc
                current.completed_at = now_utc
                invoice.processing_status = "failed"
                invoice.error_message = "OCR timed out and could not be recovered automatically. Please retry OCR."
                invoice.updated_at = now_utc
                db.commit()
                failed.append(current.id)
                continue

            new_job_name = build_catalyst_job_name(current.invoice_id)
            if catalyst_app is not None and cfg.catalyst_ocr_jobpool_id and cfg.catalyst_ocr_appsail_target_id:
                try:
                    cat_job_id = submit_catalyst_appsail_ocr_job(
                        catalyst_app=catalyst_app,
                        invoice_id=current.invoice_id,
                        ocr_job_id=current.id,
                        job_name=new_job_name,
                        settings=cfg,
                    )
                    current.catalyst_job_id = cat_job_id
                except Exception as exc:
                    current.job_status = "FAILURE"
                    current.error_message = f"Recovery dispatch failed: {type(exc).__name__}"
                    current.updated_at = now_utc
                    current.completed_at = now_utc
                    invoice.processing_status = "failed"
                    invoice.error_message = "Failed to re-dispatch interrupted OCR job."
                    invoice.updated_at = now_utc
                    db.commit()
                    failed.append(current.id)
                    continue

            current.job_status = "PENDING"
            current.job_name = new_job_name
            current.error_message = "Recovered expired worker lease"
            current.updated_at = now_utc
            current.completed_at = None
            invoice.processing_status = "queued"
            invoice.error_message = None
            invoice.updated_at = now_utc
            db.commit()

            if background_runner is not None and not (
                catalyst_app is not None and cfg.catalyst_ocr_jobpool_id and cfg.catalyst_ocr_appsail_target_id
            ):
                background_runner(current.invoice_id, current.id)

            requeued.append(current.id)

    return {
        "checked": len(candidates),
        "requeued_count": len(requeued),
        "failed_count": len(failed),
        "skipped_active_count": len(skipped_active),
        "requeued_job_ids": requeued,
        "failed_job_ids": failed,
    }
