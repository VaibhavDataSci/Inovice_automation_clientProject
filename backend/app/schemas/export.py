"""Pydantic schemas for 29-Column Excel Export Engine (Phase 5)."""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict


class ExportPreviewRequest(BaseModel):
    """Request payload to inspect export eligibility of selected invoices."""
    invoice_ids: List[str] = Field(..., min_length=1, description="List of invoice IDs to export")


class BlockedRowDetail(BaseModel):
    """Details for a line item that cannot be exported."""
    row_id: str
    invoice_id: str
    invoice_filename: str
    line_number: int
    product_name: Optional[str] = None
    missing_fields: List[str]


class ExportPreviewResponse(BaseModel):
    """Detailed preview of export readiness across selected invoices."""
    total_selected_invoices: int
    total_product_rows: int
    approved_rows: int
    pending_rows: int
    blocked_rows_count: int
    blocked_rows: List[BlockedRowDetail] = Field(default_factory=list)
    eligible_rows_count: int
    can_export: bool


class ExportGenerateRequest(BaseModel):
    """Request to generate the 29-column Excel workbook from approved rows."""
    invoice_ids: List[str] = Field(..., min_length=1, description="List of invoice IDs to export")
    exported_by: Optional[str] = "user"


class ExportBatchResponse(BaseModel):
    """Summary of a generated export batch."""
    id: str
    filename: str
    row_count: int
    source_invoice_count: int
    source_invoice_ids: List[str]
    exported_by: Optional[str] = None
    created_at: datetime
    download_url: str

    model_config = ConfigDict(from_attributes=True)


class ExportHistoryResponse(BaseModel):
    """List of previously generated export batches."""
    total: int
    batches: List[ExportBatchResponse]

