import uuid
import logging
from typing import List, Optional, Union
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File, Form, HTTPException, status, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from backend.app.config import get_settings
from backend.app.database import get_db, open_db_session
from backend.app.models.invoice import Invoice
from backend.app.models.ocr_job import OcrJob
from backend.app.models.product_row import ProductRow
from backend.app.models.store import StoreInvoiceLink
from backend.app.orm_compat import Session, func
from backend.app.services.storage import StorageOperationError, get_storage_service
from backend.app.services.pdf_validator import validate_pdf_content, PDFValidationError
from backend.app.services.extraction_service import ExtractionService
from backend.app.services.ocr_job_service import (
    enqueue_ocr_job,
    execute_ocr_job_idempotently,
    is_invoice_ocr_active_in_process,
    is_ocr_job_stale,
    recover_stale_ocr_jobs,
)
from backend.app.schemas.invoice import (
    InvoiceResponse,
    InvoiceListResponse,
    UploadItemResult,
    UploadBatchResponse,
    InvoiceStatusUpdate,
)
from backend.app.schemas.ocr_job import AsyncExtractionStatusResponse, OcrJobResponse
from backend.app.schemas.product_row import (
    ProductRowResponse,
    ProductRowListResponse,
    ExtractionSummaryResponse,
)

logger = logging.getLogger("invoice_automation.invoices")
router = APIRouter(prefix="/invoices", tags=["Invoices"])


async def _read_upload_bounded(upload_file: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in 1 MB chunks, aborting early if max_bytes is exceeded."""
    chunks: List[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            max_mb = max_bytes / (1024 * 1024)
            raise PDFValidationError(
                f"File size exceeds maximum allowed limit of {max_mb:.0f} MB.",
                code="FILE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/upload", response_model=UploadBatchResponse, summary="Upload one or multiple supplier PDF invoices")
async def upload_invoices(
    files: List[UploadFile] = File(...),
    allow_duplicate: bool = Form(False),
    batch_id: Optional[str] = Form(None),
    target_status: str = Form("ready_for_ocr"),
    db: Session = Depends(get_db),
):
    """Handles single and multi-file PDF uploads:
    - Verifies actual PDF signature, structural integrity, page count, and size limit.
    - Computes SHA-256 fingerprint for duplicate detection.
    - Prevents accidental overwrites; flags duplicates with metadata.
    - Stores original PDF in persistent storage.
    - Creates database records with lifecycle status ('uploaded', 'queued', 'ready_for_ocr').
    """
    settings = get_settings()
    storage = get_storage_service()
    current_batch_id = batch_id or uuid.uuid4().hex
    results: List[UploadItemResult] = []

    uploaded_count = 0
    duplicate_count = 0
    failed_count = 0

    for upload_file in files:
        filename = upload_file.filename or "unknown.pdf"
        rel_storage_path: Optional[str] = None
        try:
            content = await _read_upload_bounded(upload_file, settings.max_upload_size_bytes)

            # 1. Validate PDF format, integrity, page count, and size
            val_result = validate_pdf_content(content, filename)
            sha256_hash = val_result["sha256"]
            page_count = val_result["page_count"]
            file_size = val_result["file_size"]

            # 2. Check for duplicate SHA-256
            existing_invoice = db.query(Invoice).filter_by(file_hash=sha256_hash).first()
            if existing_invoice and not allow_duplicate:
                duplicate_count += 1
                results.append(
                    UploadItemResult(
                        filename=filename,
                        status="duplicate_warning",
                        existing_invoice_id=existing_invoice.id,
                        existing_invoice=InvoiceResponse.model_validate(existing_invoice),
                        sha256=sha256_hash,
                        error=f"Duplicate file detected. Already uploaded as '{existing_invoice.filename}' on {existing_invoice.created_at.strftime('%Y-%m-%d %H:%M')}.",
                    )
                )
                continue

            # 3. Assign invoice ID upfront so storage keys align cleanly with invoice identity
            invoice_id = uuid.uuid4().hex

            # 4. Save to persistent private storage abstraction (Local or R2)
            rel_storage_path = storage.save_invoice_pdf(
                invoice_id=invoice_id,
                content=content,
                original_filename=filename,
            )

            # 5. Persist record in database
            status_to_assign = target_status if target_status in ("uploaded", "queued", "ready_for_ocr") else "ready_for_ocr"
            new_invoice = Invoice(
                id=invoice_id,
                filename=filename,
                file_path=rel_storage_path,
                file_hash=sha256_hash,
                file_size_bytes=file_size,
                page_count=page_count,
                batch_id=current_batch_id,
                processing_status=status_to_assign,
            )
            db.add(new_invoice)
            db.commit()
            db.refresh(new_invoice)

            uploaded_count += 1
            results.append(
                UploadItemResult(
                    filename=filename,
                    status="uploaded",
                    invoice=InvoiceResponse.model_validate(new_invoice),
                    sha256=sha256_hash,
                )
            )

        except PDFValidationError as e:
            failed_count += 1
            logger.warning("Validation failed for '%s': %s", filename, e.message)
            results.append(
                UploadItemResult(
                    filename=filename,
                    status="failed",
                    error=e.message,
                )
            )
        except Exception as e:
            db.rollback()
            if rel_storage_path:
                try:
                    storage.delete_file(rel_storage_path)
                except Exception:
                    logger.warning(
                        "Could not clean up orphan uploaded object '%s' after database rollback.",
                        rel_storage_path,
                    )
            failed_count += 1
            logger.error("Unexpected error saving '%s': %s", filename, type(e).__name__, exc_info=True)
            results.append(
                UploadItemResult(
                    filename=filename,
                    status="failed",
                    error="Internal server error while saving uploaded invoice.",
                )
            )

    return UploadBatchResponse(
        batch_id=current_batch_id,
        total_files=len(files),
        uploaded_count=uploaded_count,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        items=results,
    )


@router.get("", response_model=InvoiceListResponse, summary="List invoices with filtering and pagination")
def list_invoices(
    status: Optional[str] = Query(None, description="Filter by status: uploaded, queued, ready_for_ocr, failed"),
    batch_id: Optional[str] = Query(None, description="Filter by upload batch ID"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Invoice)

    if status and status != "all":
        query = query.filter(Invoice.processing_status == status)
    if batch_id:
        query = query.filter(Invoice.batch_id == batch_id)

    total = query.count()
    items = query.order_by(Invoice.created_at.desc()).offset(skip).limit(limit).all()

    # Calculate status summary counts across all invoices
    summary_counts = dict(
        db.query(Invoice.processing_status, func.count(Invoice.id))
        .group_by(Invoice.processing_status)
        .all()
    )

    return InvoiceListResponse(
        total=total,
        items=[InvoiceResponse.model_validate(item) for item in items],
        status_summary=summary_counts,
    )


@router.get("/{invoice_id}", response_model=InvoiceResponse, summary="Get invoice details")
def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return InvoiceResponse.model_validate(invoice)


@router.get("/{invoice_id}/file", summary="Stream or download original PDF")
@router.get("/{invoice_id}/pdf", summary="Stream or download original PDF (alias)")
def get_invoice_file(
    invoice_id: str,
    download: bool = Query(False, description="If true, sets attachment header for file download"),
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    storage = get_storage_service()
    try:
        stream_iter, content_length = storage.open_stream(invoice.file_path)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice PDF file missing from storage")
    except StorageOperationError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Unable to retrieve invoice PDF from storage")

    disposition = "attachment" if download else "inline"
    safe_download_name = invoice.filename.replace('"', '\\"')
    headers = {"Content-Disposition": f'{disposition}; filename="{safe_download_name}"'}
    if content_length is not None:
        headers["Content-Length"] = str(content_length)

    return StreamingResponse(
        content=stream_iter,
        media_type="application/pdf",
        headers=headers,
    )


@router.post("/{invoice_id}/retry", response_model=InvoiceResponse, summary="Re-queue an invoice for processing")
def retry_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    # Transition to ready_for_ocr and clear any error message
    invoice.processing_status = "ready_for_ocr"
    invoice.error_message = None
    db.commit()
    db.refresh(invoice)
    logger.info("Invoice '%s' re-queued to 'ready_for_ocr'", invoice_id)
    return InvoiceResponse.model_validate(invoice)


@router.patch("/{invoice_id}/status", response_model=InvoiceResponse, summary="Update invoice status")
def update_invoice_status(invoice_id: str, payload: InvoiceStatusUpdate, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    invoice.processing_status = payload.status
    db.commit()
    db.refresh(invoice)
    return InvoiceResponse.model_validate(invoice)


@router.delete("/{invoice_id}", summary="Delete invoice and associated storage file")
def delete_invoice(invoice_id: str, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    file_path = invoice.file_path
    from backend.app.services.store_repository import StoreRepository

    try:
        StoreRepository(db).handle_invoice_deletion(invoice_id)
        db.delete(invoice)
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Purge physical file / R2 object only after DB transaction commits cleanly
    storage = get_storage_service()
    try:
        storage.delete_file(file_path)
    except Exception:
        logger.warning("Deleted invoice '%s' in DB, but storage cleanup failed for '%s'", invoice_id, file_path)

    logger.info("Deleted invoice '%s' and purged file '%s'", invoice_id, file_path)
    return {"deleted": True, "id": invoice_id}


def _run_local_background_ocr(invoice_id: str, ocr_job_id: str) -> None:
    """Fallback in-process background worker when Catalyst Job Pool IDs are not configured."""
    db = open_db_session()
    try:
        storage = get_storage_service()
        execute_ocr_job_idempotently(
            db,
            storage=storage,
            invoice_id=invoice_id,
            ocr_job_id=ocr_job_id,
        )
    except Exception as exc:
        logger.error("Background OCR job failed for invoice %s: %s", invoice_id, type(exc).__name__)
    finally:
        db.close()


@router.post(
    "/{invoice_id}/extract",
    response_model=Union[ExtractionSummaryResponse, AsyncExtractionStatusResponse],
    summary="Run OCR extraction on an invoice (sync or async Catalyst Job)",
)
def extract_invoice_data(
    invoice_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    async_mode: Optional[bool] = Query(None, alias="async"),
    db: Session = Depends(get_db),
):
    """Executes the open-source Tesseract OCR and extraction pipeline for an invoice.

    - In async mode (CATALYST_OCR_ASYNC_ENABLED=true or ?async=true), enqueues an
      idempotent Catalyst Job Scheduling job and returns HTTP 202 with job status.
    - In sync mode, executes synchronously and returns ExtractionSummaryResponse.
    """
    settings = get_settings()
    use_async = settings.catalyst_ocr_async_enabled if async_mode is None else async_mode

    if not use_async:
        storage = get_storage_service()
        service = ExtractionService()
        return service.extract_invoice(invoice_id=invoice_id, db=db, storage=storage)

    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    catalyst_app = None
    if settings.catalyst_ocr_jobpool_id and settings.catalyst_ocr_appsail_target_id:
        try:
            from backend.app.services.catalyst_context import get_active_catalyst_app

            catalyst_app = get_active_catalyst_app(request)
        except Exception:
            catalyst_app = None

    ocr_job = enqueue_ocr_job(
        db,
        invoice=invoice,
        settings=settings,
        catalyst_app=catalyst_app,
        background_runner=(
            (lambda inv_id, job_id: background_tasks.add_task(_run_local_background_ocr, inv_id, job_id))
            if catalyst_app is None
            else None
        ),
    )

    payload = AsyncExtractionStatusResponse(
        invoice_id=invoice.id,
        processing_status=invoice.processing_status,
        error_message=invoice.error_message,
        async_mode=True,
        job=OcrJobResponse.model_validate(ocr_job),
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=payload.model_dump(mode="json"))


@router.get(
    "/{invoice_id}/extract/status",
    response_model=AsyncExtractionStatusResponse,
    summary="Get asynchronous OCR extraction job status for an invoice",
)
def get_extract_status(
    invoice_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if hasattr(db, "expire_all"):
        db.expire_all()
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    settings = get_settings()
    latest_job = (
        db.query(OcrJob)
        .filter(OcrJob.invoice_id == invoice_id)
        .order_by(OcrJob.created_at.desc())
        .first()
    )
    if (
        latest_job is not None
        and not is_invoice_ocr_active_in_process(invoice_id)
        and is_ocr_job_stale(latest_job, settings=settings)
    ):
        catalyst_app = None
        if settings.catalyst_ocr_jobpool_id and settings.catalyst_ocr_appsail_target_id:
            try:
                from backend.app.services.catalyst_context import get_active_catalyst_app

                catalyst_app = get_active_catalyst_app(request)
            except Exception:
                catalyst_app = None
        recover_stale_ocr_jobs(
            db,
            settings=settings,
            catalyst_app=catalyst_app,
            background_runner=(
                (lambda inv_id, job_id: background_tasks.add_task(_run_local_background_ocr, inv_id, job_id))
                if catalyst_app is None
                else None
            ),
        )
        invoice = db.query(Invoice).filter_by(id=invoice_id).first() or invoice
        latest_job = (
            db.query(OcrJob)
            .filter(OcrJob.invoice_id == invoice_id)
            .order_by(OcrJob.created_at.desc())
            .first()
        )
    return AsyncExtractionStatusResponse(
        invoice_id=invoice.id,
        processing_status=invoice.processing_status,
        error_message=invoice.error_message,
        async_mode=True,
        job=OcrJobResponse.model_validate(latest_job) if latest_job else None,
    )


@router.get("/{invoice_id}/products", response_model=ProductRowListResponse, summary="Get extracted product rows for an invoice")
def get_invoice_products(invoice_id: str, db: Session = Depends(get_db)):
    """Retrieves all product line items extracted from an invoice, ordered by line number."""
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    rows = (
        db.query(ProductRow)
        .filter_by(invoice_id=invoice_id)
        .order_by(ProductRow.line_number.asc())
        .all()
    )
    return ProductRowListResponse(
        total=len(rows),
        invoice_id=invoice_id,
        items=[ProductRowResponse.model_validate(r) for r in rows],
    )

