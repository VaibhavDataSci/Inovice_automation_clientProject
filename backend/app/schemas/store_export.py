"""Pydantic schemas for Store Export (Track 2 — cust.xlsx)."""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class StoreExportPreviewItem(BaseModel):
    store_id: str
    full_name: str
    gstin: Optional[str] = None
    is_eligible: bool
    missing_fields: List[str] = Field(default_factory=list)
    selected_invoice_id: Optional[str] = None
    selected_document_no: Optional[str] = None
    selected_document_type: Optional[str] = None
    review_status: str
    duplicate_status: str
    duplicate_note: Optional[str] = None
    mapped_values: Dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class StoreExportPreviewResponse(BaseModel):
    total_selected: int
    eligible_count: int
    blocked_count: int
    items: List[StoreExportPreviewItem] = Field(default_factory=list)
    can_export: bool


class StoreExportGenerateRequest(BaseModel):
    store_ids: Optional[List[str]] = Field(
        None,
        description="List of Store IDs to export. If omitted or empty, exports all currently approved stores.",
    )
    invoice_selections: Dict[str, str] = Field(
        default_factory=dict,
        description="Optional mapping of store_id -> invoice_id to override source invoice reference for export.",
    )
    exported_by: Optional[str] = "user"


class StoreExportBatchResponse(BaseModel):
    id: str
    filename: str
    store_count: int
    store_ids: List[str] = Field(default_factory=list)
    invoice_references: Optional[Dict[str, str]] = Field(default_factory=dict)
    exported_by: Optional[str] = None
    created_at: datetime
    download_url: str

    model_config = ConfigDict(from_attributes=True)


class StoreExportHistoryResponse(BaseModel):
    total: int
    batches: List[StoreExportBatchResponse] = Field(default_factory=list)
