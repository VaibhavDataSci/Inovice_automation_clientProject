"""Pydantic schemas for Product Rows and Extraction responses."""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, field_validator


class ProductRowResponse(BaseModel):
    id: str
    invoice_id: str
    page_number: int
    line_number: int

    # 29-Column Fields
    type: str = "Product"
    group_name: Optional[str] = None
    brand: Optional[str] = None
    item_code: Optional[str] = None
    product_name: Optional[str] = None
    print_name: Optional[str] = None
    unit: Optional[str] = None
    opening_stock: Optional[float] = None
    opening_stock_value: Optional[float] = None
    purchase_price: Optional[float] = None  # Effective unit purchase price
    sale_price: Optional[float] = None
    min_sale_price: Optional[float] = None
    mrp: Optional[float] = None
    hsn_sac: Optional[str] = None
    gst_rate: Optional[float] = None
    sale_discount_pct: Optional[float] = None
    reorder_level: Optional[float] = None
    description: Optional[str] = None
    print_description: Optional[str] = "N"
    one_click_sale: Optional[str] = "N"
    enable_tracking: Optional[str] = "N"
    print_serial: Optional[str] = "N"
    not_for_sale: Optional[str] = "N"
    product_type_category: Optional[str] = "General"
    cess_rate: Optional[float] = None
    print_expiry_date: Optional[str] = "N"
    sale_price_2: Optional[float] = None
    sale_price_3: Optional[float] = None
    barcode: Optional[str] = None

    # Internal Audit and Review Fields
    raw_quantity: Optional[float] = None
    raw_list_price: Optional[float] = None
    raw_discount_percent: Optional[float] = None
    raw_discount_amount: Optional[float] = None
    raw_taxable_amount: Optional[float] = None
    raw_net_amount: Optional[float] = None
    raw_gst_rate: Optional[float] = None
    tax_treatment: Optional[str] = None
    gst_included_in_amount: bool = False
    purchase_price_source: str = "auto_calculated"
    sale_price_source: str = "auto_calculated"
    pricing_confidence: str = "uncertain"
    pricing_breakdown: Optional[Dict[str, Any]] = None
    review_status: str = "pending"
    is_approved: bool = False
    validation_warnings: Optional[List[str]] = None
    is_manually_edited: bool = False

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductRowListResponse(BaseModel):
    total: int
    invoice_id: str
    items: List[ProductRowResponse]


class FieldValidationStatus(BaseModel):
    """Per-field validation status for the review UI."""
    product_name: str = "missing"
    hsn_sac: str = "missing"
    raw_quantity: str = "missing"
    unit: str = "missing"
    purchase_price: str = "missing"
    gst_rate: str = "missing"
    raw_taxable_amount: str = "missing"
    brand: str = "missing"
    group_name: str = "missing"
    sale_price: str = "missing"


class ProductRowUpdate(BaseModel):
    """Partial update payload for a product row (review workspace edits)."""
    product_name: Optional[str] = None
    hsn_sac: Optional[str] = None
    raw_quantity: Optional[float] = None
    unit: Optional[str] = None
    purchase_price: Optional[float] = None
    gst_rate: Optional[float] = None
    raw_taxable_amount: Optional[float] = None
    raw_net_amount: Optional[float] = None
    tax_treatment: Optional[str] = None
    brand: Optional[str] = None
    group_name: Optional[str] = None
    sale_price: Optional[float] = None
    type: Optional[str] = None
    recalculate_prices: Optional[bool] = Field(
        None,
        description="If true, resets manual price overrides and recalculates Purchase Price and Sale Price automatically.",
    )
    # Additional optional 29-col fields that users may fill in
    item_code: Optional[str] = None
    print_name: Optional[str] = None
    cess_rate: Optional[float] = None
    description: Optional[str] = None
    expected_updated_at: Optional[datetime] = Field(
        None, description="Optimistic concurrency control: timestamp when row was loaded by client"
    )


class ManualProductRowCreate(BaseModel):
    """Create a manually added product row (not from OCR)."""
    product_name: str = Field(..., min_length=1, max_length=100)
    hsn_sac: Optional[str] = None
    raw_quantity: Optional[float] = None
    unit: Optional[str] = None
    purchase_price: Optional[float] = None
    gst_rate: Optional[float] = None
    raw_taxable_amount: Optional[float] = None
    raw_net_amount: Optional[float] = None
    tax_treatment: Optional[str] = None
    brand: Optional[str] = None
    group_name: Optional[str] = None
    sale_price: Optional[float] = None
    type: str = "Product"
    page_number: int = 1
    line_number: Optional[int] = None


class ReviewSummaryResponse(BaseModel):
    """Counts for the review workspace status bar."""
    invoice_id: str
    total_rows: int
    approved_rows: int
    pending_rows: int
    needs_review_rows: int
    missing_mandatory: int  # rows missing brand/group/sale_price or other mandatory fields
    all_approved: bool


class ExtractionSummaryResponse(BaseModel):
    invoice_id: str
    status: str
    supplier_name: Optional[str] = None
    supplier_gstin: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_gstin: Optional[str] = None
    total_taxable_amount: Optional[float] = None
    total_tax_amount: Optional[float] = None
    total_invoice_amount: Optional[float] = None
    total_items_extracted: int = 0
    items: List[ProductRowResponse] = Field(default_factory=list)

