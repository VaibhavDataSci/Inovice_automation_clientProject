"""Internal Catalyst Job Scheduling worker endpoints.

Protected by X-Catalyst-Job-Secret header (not browser cookies/CSRF) because
Catalyst Job Scheduling invokes AppSail endpoints directly with configured headers.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.orm_compat import Session
from backend.app.services.ocr_job_service import (
    execute_ocr_job_idempotently,
    verify_internal_job_secret,
)
from backend.app.services.storage import get_storage_service

logger = logging.getLogger("invoice_automation.internal_jobs")
router = APIRouter(prefix="/internal/jobs", tags=["Internal Jobs"])


@router.post("/ocr-extract", summary="Catalyst Job Scheduling OCR worker callback")
async def run_ocr_extract_job(
    request: Request,
    invoice_id: Optional[str] = Query(None),
    ocr_job_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Execute asynchronous OCR extraction for a queued invoice idempotently."""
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

    storage = get_storage_service()
    try:
        ocr_job = execute_ocr_job_idempotently(
            db,
            storage=storage,
            invoice_id=str(inv_id),
            ocr_job_id=str(job_id) if job_id else None,
        )
        return {
            "status": ocr_job.job_status,
            "ocr_job_id": ocr_job.id,
            "invoice_id": ocr_job.invoice_id,
            "attempt_count": ocr_job.attempt_count,
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        logger.error(
            "Internal OCR job failed for invoice %s: %s",
            inv_id,
            type(exc).__name__,
        )
        # Non-2xx causes Catalyst Job Scheduling to mark FAILURE and trigger retries
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="OCR worker failed.",
        ) from exc
