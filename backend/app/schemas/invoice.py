from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class InvoiceResponse(BaseModel):
    id: str
    filename: str
    file_path: str
    file_hash: Optional[str] = None
    file_size_bytes: Optional[int] = None
    page_count: int = 1
    batch_id: Optional[str] = None

    # Supplier & invoice metadata
    supplier_name: Optional[str] = None
    supplier_gstin: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_gstin: Optional[str] = None

    # Financial totals
    total_taxable_amount: Optional[float] = None
    total_tax_amount: Optional[float] = None
    total_invoice_amount: Optional[float] = None

    # Status tracking
    processing_status: str
    error_message: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InvoiceListResponse(BaseModel):
    total: int
    items: List[InvoiceResponse]
    status_summary: Dict[str, int] = Field(default_factory=dict)


class UploadItemResult(BaseModel):
    filename: str
    status: str = Field(description="'uploaded', 'duplicate_warning', 'failed'")
    invoice: Optional[InvoiceResponse] = None
    existing_invoice_id: Optional[str] = None
    existing_invoice: Optional[InvoiceResponse] = None
    error: Optional[str] = None
    sha256: Optional[str] = None


class UploadBatchResponse(BaseModel):
    batch_id: str
    total_files: int
    uploaded_count: int
    duplicate_count: int
    failed_count: int
    items: List[UploadItemResult]


class InvoiceStatusUpdate(BaseModel):
    status: str = Field(pattern="^(uploaded|queued|ready_for_ocr|processing|extracted|needs_review|verified|failed)$")
