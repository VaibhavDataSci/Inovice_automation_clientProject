"""Store Export REST API routes — Track 2: 18-Column cust.xlsx Excel Export.

Endpoints:
    POST   /api/export/stores/preview                    Preview export eligibility and blocked stores
    POST   /api/export/stores/generate                   Generate 18-column cust.xlsx workbook
    GET    /api/export/stores/batches                    List historical store export batches
    GET    /api/export/stores/batches/{batch_id}/download Download generated store export workbook (.xlsx)
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from backend.app.orm_compat import Session

from backend.app.database import get_db
from backend.app.api.dependencies.auth import require_authenticated_user
from backend.app.models.auth import User
from backend.app.models.store_export import StoreExportBatch
from backend.app.schemas.store_export import (
    StoreExportGenerateRequest,
    StoreExportPreviewResponse,
    StoreExportBatchResponse,
    StoreExportHistoryResponse,
)
from backend.app.services.store_excel_exporter import StoreExcelExporter
from backend.app.services.storage import StorageOperationError, get_storage_service

logger = logging.getLogger("invoice_automation.store_export_api")
router = APIRouter(prefix="/export/stores", tags=["Store Export"])


@router.post(
    "/preview",
    response_model=StoreExportPreviewResponse,
    summary="Inspect export readiness for supplier stores",
)
def preview_store_export(
    payload: StoreExportGenerateRequest,
    db: Session = Depends(get_db),
):
    """Calculates eligible stores, blocked stores, and explains reasons for any exclusions."""
    exporter = StoreExcelExporter()
    return exporter.get_preview(
        db=db,
        store_ids=payload.store_ids,
        invoice_selections=payload.invoice_selections,
    )


@router.post(
    "/generate",
    response_model=StoreExportBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate 18-column cust.xlsx Excel workbook from approved stores",
)
def generate_store_export(
    payload: StoreExportGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
):
    """Generates the authoritative 18-column cust.xlsx workbook.

    - Clones exact headers, widths, and styles of Client Import sheet.
    - Exports only approved stores satisfying all mandatory constraints.
    - Maintains traceability in StoreExportBatch and StoreExportItem tables.
    """
    exporter = StoreExcelExporter()
    storage = get_storage_service()

    try:
        batch = exporter.export_stores(
            db=db,
            store_ids=payload.store_ids,
            invoice_selections=payload.invoice_selections,
            storage=storage,
            exported_by=payload.exported_by or current_user.email,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )

    download_url = f"/api/export/stores/batches/{batch.id}/download"
    return StoreExportBatchResponse(
        id=batch.id,
        filename=batch.filename,
        store_count=batch.store_count,
        store_ids=batch.store_ids,
        invoice_references=batch.invoice_references,
        exported_by=batch.exported_by,
        created_at=batch.created_at,
        download_url=download_url,
    )


@router.get(
    "/batches",
    response_model=StoreExportHistoryResponse,
    summary="List store export batch history",
)
def list_store_export_batches(
    db: Session = Depends(get_db),
):
    """Retrieves all previously generated store export batches ordered by creation date."""
    batches = (
        db.query(StoreExportBatch)
        .order_by(StoreExportBatch.created_at.desc())
        .all()
    )
    items = []
    for b in batches:
        items.append(
            StoreExportBatchResponse(
                id=b.id,
                filename=b.filename,
                store_count=b.store_count,
                store_ids=b.store_ids,
                invoice_references=b.invoice_references,
                exported_by=b.exported_by,
                created_at=b.created_at,
                download_url=f"/api/export/stores/batches/{b.id}/download",
            )
        )
    return StoreExportHistoryResponse(total=len(items), batches=items)


@router.get(
    "/batches/{batch_id}/download",
    summary="Download generated Store Excel workbook (.xlsx)",
)
def download_store_export_batch(
    batch_id: str,
    db: Session = Depends(get_db),
):
    """Streams the generated 18-column Excel workbook with appropriate MIME headers."""
    batch = db.query(StoreExportBatch).filter_by(id=batch_id).first()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store export batch not found")

    storage = get_storage_service()
    try:
        stream_iter, content_length = storage.open_stream(batch.file_path)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export file missing from storage")
    except StorageOperationError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Unable to retrieve export file from storage")

    safe_filename = batch.filename.replace('"', '\\"')
    headers = {"Content-Disposition": f'attachment; filename="{safe_filename}"'}
    if content_length is not None:
        headers["Content-Length"] = str(content_length)

    return StreamingResponse(
        content=stream_iter,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )
