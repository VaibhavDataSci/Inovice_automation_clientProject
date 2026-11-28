"""Pydantic schemas for the Store Details API (Track 2)."""

from datetime import datetime
from typing import Optional, List, Dict
from pydantic import BaseModel, Field, ConfigDict, field_validator


# ---------------------------------------------------------------------------
# Invoice Link (nested inside StoreResponse)
# ---------------------------------------------------------------------------

class StoreInvoiceLinkResponse(BaseModel):
    id: str
    invoice_id: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    document_type: Optional[str] = None
    is_primary: bool = False
    filename: Optional[str] = None
    file_hash: Optional[str] = None
    linked_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Full Store Response
# ---------------------------------------------------------------------------

class StoreResponse(BaseModel):
    id: str
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    pin: Optional[str] = None
    email_id: Optional[str] = None
    phone_no: Optional[str] = None
    mobile_no: Optional[str] = None
    pan_no: Optional[str] = None
    pan_source: str = "none"
    country_source: Optional[str] = None
    mobile_source: str = "none"
    gstin: Optional[str] = None
    default_document_type: Optional[str] = None
    default_document_no: Optional[str] = None
    dob: Optional[str] = None
    anniversary_date: Optional[str] = None
    opening_balance: Optional[float] = None
    credit_allowed: Optional[str] = None
    credit_limit: Optional[float] = None

    review_status: str
    duplicate_status: str
    duplicate_note: Optional[str] = None
    is_manually_edited: bool = False

    # Validation helpers for the UI
    validation_statuses: Dict[str, str] = Field(default_factory=dict)
    blocking_fields: List[str] = Field(default_factory=list)
    mobile_config_warning: Optional[str] = None

    # Extraction confidence and raw OCR header text
    field_confidences: Dict[str, str] = Field(default_factory=dict)
    raw_header_text: Optional[str] = None

    linked_invoices: List[StoreInvoiceLinkResponse] = Field(default_factory=list)

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Store List Response
# ---------------------------------------------------------------------------

class StoreListResponse(BaseModel):
    total: int
    items: List[StoreResponse]
    status_summary: Dict[str, int] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# PATCH — Partial Update
# ---------------------------------------------------------------------------

class StoreUpdate(BaseModel):
    """Partial update payload. Only send fields to change."""
    full_name: Optional[str] = Field(None, max_length=50)
    address: Optional[str] = Field(None, max_length=200)
    city: Optional[str] = Field(None, max_length=50)
    state: Optional[str] = Field(None, max_length=50)
    country: Optional[str] = Field(None, max_length=50)
    pin: Optional[str] = Field(None, max_length=6)
    email_id: Optional[str] = Field(None, max_length=50)
    phone_no: Optional[str] = Field(None, max_length=12)
    mobile_no: Optional[str] = Field(None, max_length=10)
    pan_no: Optional[str] = Field(None, max_length=10)
    gstin: Optional[str] = Field(None, max_length=15)
    default_document_type: Optional[str] = Field(None, max_length=50)
    default_document_no: Optional[str] = Field(None, max_length=50)
    dob: Optional[str] = None
    anniversary_date: Optional[str] = None
    opening_balance: Optional[float] = None
    credit_allowed: Optional[str] = Field(None, max_length=1)
    credit_limit: Optional[float] = None

    # Optimistic concurrency
    expected_updated_at: Optional[datetime] = Field(
        None,
        description="Timestamp when the record was last loaded by the client. "
                    "Server rejects if the record was modified since.",
    )

    @field_validator("mobile_no")
    @classmethod
    def validate_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        if len(v) != 10 or not v.isascii() or not v.isdigit():
            raise ValueError("Mobile number must be exactly 10 numeric digits")
        return v

    @field_validator("pin")
    @classmethod
    def validate_pin(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        digits = "".join(c for c in v if c.isdigit())
        if digits and (len(digits) < 6 or digits[0] == "0"):
            raise ValueError("PIN must be a valid 6-digit Indian PIN code")
        return digits if digits else None


# ---------------------------------------------------------------------------
# Resolve Duplicate
# ---------------------------------------------------------------------------

class ResolveDuplicateRequest(BaseModel):
    action: str = Field(
        ...,
        description="'merge_into' | 'keep_separate'",
    )
    target_store_id: Optional[str] = Field(
        None,
        description="Required when action='merge_into': the Store ID to merge this store into.",
    )

    @field_validator("action")
    @classmethod
    def validate_action(cls, v: str) -> str:
        if v not in ("merge_into", "keep_separate"):
            raise ValueError("action must be 'merge_into' or 'keep_separate'")
        return v
