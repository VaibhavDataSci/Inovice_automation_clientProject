"""Internal Catalyst Job Scheduling worker endpoints.

Protected by X-Catalyst-Job-Secret header (not browser cookies/CSRF) because
Catalyst Job Scheduling invokes AppSail endpoints directly with configured headers.
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.database import get_db, open_db_session
from backend.app.orm_compat import Session
from backend.app.services.catalyst_context import (
    bind_catalyst_app,
    get_active_catalyst_app,
    has_catalyst_request_headers,
    initialize_catalyst_app_from_request,
    reset_catalyst_app,
)
from backend.app.services.ocr_job_service import (
    claim_ocr_job_lease,
    get_ocr_executor,
    recover_stale_ocr_jobs,
    register_invoice_ocr_future,
    run_claimed_ocr_job,
    verify_internal_job_secret,
)
from backend.app.services.storage import get_storage_service

logger = logging.getLogger("invoice_automation.internal_jobs")
router = APIRouter(prefix="/internal/jobs", tags=["Internal Jobs"])


def _get_catalyst_app_if_configured(request: Request, settings) -> Optional[object]:
    if not (settings.catalyst_ocr_jobpool_id and settings.catalyst_ocr_appsail_target_id):
        return None
    try:
        from backend.app.services.catalyst_context import get_active_catalyst_app

        return get_active_catalyst_app(request)
    except Exception:
        return None


@router.post("/ocr-extract", summary="Catalyst Job Scheduling OCR worker callback")
async def run_ocr_extract_job(
    request: Request,
    invoice_id: Optional[str] = Query(None),
    ocr_job_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Execute asynchronous OCR extraction for a queued invoice with durable lease & bounded wait."""
    settings = get_settings()
    provided_secret = request.headers.get("X-Catalyst-Job-Secret")
    if not verify_internal_job_secret(provided_secret, settings=settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing internal job secret.",
        )

    inv_id = invoice_id
    job_id = ocr_job_id
    if not inv_id:
        try:
            body = await request.json()
            if isinstance(body, dict):
                inv_id = body.get("invoice_id") or inv_id
                job_id = body.get("ocr_job_id") or job_id
        except Exception:
            pass

    if not inv_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invoice_id is required.",
        )

    try:
        claimed_job, action = claim_ocr_job_lease(
            db,
            invoice_id=str(inv_id),
            ocr_job_id=str(job_id) if job_id else None,
            settings=settings,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if action == "already_completed":
        return {
            "status": claimed_job.job_status,
            "ocr_job_id": claimed_job.id,
            "invoice_id": claimed_job.invoice_id,
            "attempt_count": claimed_job.attempt_count,
        }

    if action == "already_running":
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "status": "RUNNING",
                "accepted": True,
                "deduplicated": True,
                "ocr_job_id": claimed_job.id,
                "invoice_id": claimed_job.invoice_id,
                "attempt_count": claimed_job.attempt_count,
            },
        )

    if action == "exhausted":
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="OCR job exceeded maximum recovery attempts.",
        )

    claimed_job_id = claimed_job.id
    claimed_inv_id = claimed_job.invoice_id
    claimed_attempt = claimed_job.attempt_count

    storage = get_storage_service()
    has_db_override = get_db in (getattr(request.app, "dependency_overrides", None) or {})
    bind = db.get_bind() if hasattr(db, "get_bind") else None
    request_snapshot = (
        SimpleNamespace(headers=dict(request.headers))
        if has_catalyst_request_headers(request)
        else None
    )
    fallback_catalyst_app = None
    if not has_db_override and request_snapshot is None:
        try:
            fallback_catalyst_app = get_active_catalyst_app(request)
        except Exception:
            fallback_catalyst_app = None

    def _run_worker():
        worker_catalyst_app = fallback_catalyst_app
        if request_snapshot is not None:
            # zcatalyst_sdk stores request tokens in threading.local(); re-initialize in worker thread.
            worker_catalyst_app = initialize_catalyst_app_from_request(request_snapshot, scope="admin")

        token = bind_catalyst_app(worker_catalyst_app) if worker_catalyst_app is not None else None
        try:
            if not has_db_override:
                worker_db = open_db_session(catalyst_app=worker_catalyst_app)
                try:
                    return run_claimed_ocr_job(
                        worker_db,
                        storage=storage,
                        invoice_id=claimed_inv_id,
                        ocr_job_id=claimed_job_id,
                        claimed_attempt=claimed_attempt,
                    )
                finally:
                    worker_db.close()
            if bind is not None:
                from sqlalchemy.orm import sessionmaker

                session_factory = sessionmaker(
                    bind=bind,
                    autocommit=False,
                    autoflush=False,
                    expire_on_commit=False,
                )
                worker_db = session_factory()
                try:
                    return run_claimed_ocr_job(
                        worker_db,
                        storage=storage,
                        invoice_id=claimed_inv_id,
                        ocr_job_id=claimed_job_id,
                        claimed_attempt=claimed_attempt,
                    )
                finally:
                    worker_db.close()
            return run_claimed_ocr_job(
                db,
                storage=storage,
                invoice_id=claimed_inv_id,
                ocr_job_id=claimed_job_id,
                claimed_attempt=claimed_attempt,
            )
        finally:
            if token is not None:
                reset_catalyst_app(token)

    future = get_ocr_executor().submit(_run_worker)
    register_invoice_ocr_future(claimed_inv_id, future)

    wait_seconds = float(getattr(settings, "ocr_callback_wait_seconds", 20) or 0)
    if wait_seconds > 0:
        try:
            done_job = await asyncio.wait_for(
                asyncio.shield(asyncio.wrap_future(future)),
                timeout=wait_seconds,
            )
            return {
                "status": done_job.job_status,
                "ocr_job_id": done_job.id,
                "invoice_id": done_job.invoice_id,
                "attempt_count": done_job.attempt_count,
            }
        except asyncio.TimeoutError:
            logger.info(
                "OCR job %s exceeded %ss callback wait window; continuing asynchronously.",
                claimed_job_id,
                wait_seconds,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except Exception as exc:
            logger.error(
                "Internal OCR job failed for invoice %s: %s",
                claimed_inv_id,
                type(exc).__name__,
            )
            # Non-2xx causes Catalyst Job Scheduling to mark FAILURE and trigger retries
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="OCR worker failed.",
            ) from exc

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "status": "RUNNING",
            "accepted": True,
            "ocr_job_id": claimed_job_id,
            "invoice_id": claimed_inv_id,
            "attempt_count": claimed_attempt,
        },
    )


@router.post("/recover-stale", summary="Recover expired or interrupted OCR worker leases")
def recover_stale_jobs_endpoint(
    request: Request,
    db: Session = Depends(get_db),
):
    """Periodic/cron recovery endpoint for stale PENDING/RUNNING OCR jobs."""
    settings = get_settings()
    provided_secret = request.headers.get("X-Catalyst-Job-Secret")
    if not verify_internal_job_secret(provided_secret, settings=settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing internal job secret.",
        )

    catalyst_app = _get_catalyst_app_if_configured(request, settings)
    return recover_stale_ocr_jobs(db, settings=settings, catalyst_app=catalyst_app)
