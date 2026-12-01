"""Export REST API routes — Phase 5: 29-Column Excel Export Engine.

Endpoints:
    POST   /api/export/preview                    Inspect export readiness and blocked rows
    POST   /api/export/generate                   Generate 29-column Excel workbook
    GET    /api/export/batches                    List export history
    GET    /api/export/batches/{batch_id}/download Download generated .xlsx file
"""
import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.api.dependencies.auth import require_authenticated_user
from backend.app.models.auth import User
from backend.app.models.approval import ExportBatch
from backend.app.schemas.export import (
    ExportPreviewRequest,
    ExportPreviewResponse,
    ExportGenerateRequest,
    ExportBatchResponse,
    ExportHistoryResponse,
)
from backend.app.services.excel_exporter import ExcelExporter
from backend.app.services.storage import get_storage_service

logger = logging.getLogger("invoice_automation.export_api")
router = APIRouter(prefix="/export", tags=["Export"])


@router.post(
    "/preview",
    response_model=ExportPreviewResponse,
    summary="Inspect export readiness for selected invoices",
)
def preview_export(
    payload: ExportPreviewRequest,
    db: Session = Depends(get_db),
):
    """Calculates eligible rows, pending rows, and explains why blocked rows cannot be exported."""
    exporter = ExcelExporter()
    return exporter.get_preview(invoice_ids=payload.invoice_ids, db=db)


@router.post(
    "/generate",
    response_model=ExportBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate 29-column Excel workbook from approved rows",
)
def generate_export(
    payload: ExportGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
):
    """Generates the authoritative 29-column Excel workbook.

    - Clears all 992 sample rows.
    - Clones exact headers, widths, and styles of Item Import.
    - Exports only approved rows satisfying all mandatory constraints.
    - Maintains traceability in ExportBatch table.
    """
    exporter = ExcelExporter()
    storage = get_storage_service()

    try:
        batch = exporter.export_invoices(
            invoice_ids=payload.invoice_ids,
            db=db,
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

    download_url = f"/api/export/batches/{batch.id}/download"
    return ExportBatchResponse(
        id=batch.id,
        filename=batch.filename,
        row_count=batch.row_count,
        source_invoice_count=batch.source_invoice_count,
        source_invoice_ids=batch.source_invoice_ids,
        exported_by=batch.exported_by,
        created_at=batch.created_at,
        download_url=download_url,
    )


@router.get(
    "/batches",
    response_model=ExportHistoryResponse,
    summary="List export batch history",
)
def list_export_batches(
    db: Session = Depends(get_db),
):
    """Retrieves all previously generated export batches ordered by creation date."""
    batches = db.query(ExportBatch).order_by(ExportBatch.created_at.desc()).all()
    items = []
    for b in batches:
        items.append(
            ExportBatchResponse(
                id=b.id,
                filename=b.filename,
                row_count=b.row_count,
                source_invoice_count=b.source_invoice_count,
                source_invoice_ids=b.source_invoice_ids,
                exported_by=b.exported_by,
                created_at=b.created_at,
                download_url=f"/api/export/batches/{b.id}/download",
            )
        )
    return ExportHistoryResponse(total=len(items), batches=items)


@router.get(
    "/batches/{batch_id}/download",
    summary="Download generated Excel workbook (.xlsx)",
)
def download_export_batch(
    batch_id: str,
    db: Session = Depends(get_db),
):
    """Streams the generated 29-column Excel workbook with appropriate MIME headers."""
    batch = db.query(ExportBatch).filter_by(id=batch_id).first()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export batch not found")

    storage = get_storage_service()
    try:
        content = storage.get_file(batch.file_path)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export file missing from storage")

    safe_filename = batch.filename.replace('"', '\\"')
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "Content-Length": str(len(content)),
        },
    )

