"""Pydantic schemas for asynchronous Catalyst OCR job dispatch and status tracking."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class OcrJobResponse(BaseModel):
    id: str
    invoice_id: str
    catalyst_job_id: Optional[str] = None
    job_name: str
    job_status: str
    attempt_count: int = 0
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class AsyncExtractionStatusResponse(BaseModel):
    invoice_id: str
    processing_status: str
    error_message: Optional[str] = None
    async_mode: bool = True
    job: Optional[OcrJobResponse] = None
