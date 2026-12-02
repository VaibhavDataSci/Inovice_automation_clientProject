"""Abstract base class and data transfer objects for modular OCR providers."""

from abc import ABC, abstractmethod
from typing import Callable, Dict, List, Optional, Any
from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    """Structured representation of an extracted line item from an invoice."""
    page_number: int = 1
    line_number: int = 1
    product_name: str
    hsn_sac: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    list_price: Optional[float] = None
    discount_percent: Optional[float] = None
    discount_amount: Optional[float] = None
    taxable_amount: Optional[float] = None
    net_amount: Optional[float] = None  # Explicit GST-inclusive line net amount when printed
    tax_treatment: str = "taxable_excl_gst"  # taxable_excl_gst | net_incl_gst | ambiguous
    gst_included_in_amount: bool = False
    gst_rate: Optional[float] = None
    gst_components: Dict[str, float] = Field(default_factory=dict)
    gst_corroboration: str = "missing"  # explicit | mathematically_corroborated | missing | uncertain
    gst_evidence: Optional[str] = None
    purchase_price: Optional[float] = None  # GST-inclusive unit purchase price
    sale_price: Optional[float] = None      # Purchase Price * 1.20
    pricing_confidence: str = "uncertain"   # confident | uncertain | missing
    pricing_breakdown: Optional[Dict[str, Any]] = None
    confidence_score: float = 1.0
    field_confidences: Dict[str, str] = Field(default_factory=dict)
    raw_text: str = ""


class ExtractedInvoiceMetadata(BaseModel):
    """Header and summary metadata extracted from an invoice."""
    supplier_name: Optional[str] = None
    supplier_gstin: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_gstin: Optional[str] = None
    total_taxable_amount: Optional[float] = None
    total_tax_amount: Optional[float] = None
    total_invoice_amount: Optional[float] = None
    field_confidences: Dict[str, str] = Field(default_factory=dict)


class ExtractedStoreData(BaseModel):
    """Structured representation of extracted supplier/store details."""
    page_number: int = 1
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    country_source: str = "none"  # "extracted" | "defaulted" | "none"
    pin: Optional[str] = None
    email_id: Optional[str] = None
    phone_no: Optional[str] = None
    mobile_no: Optional[str] = None  # None if missing from invoice
    pan_no: Optional[str] = None
    pan_source: str = "none"  # "extracted" | "derived_from_gstin" | "none"
    gstin: Optional[str] = None
    document_type: Optional[str] = "Tax Invoice"
    document_no: Optional[str] = None
    invoice_date: Optional[str] = None
    confidence_score: float = 1.0
    field_confidences: Dict[str, str] = Field(default_factory=dict)
    raw_header_text: str = ""


class ExtractedPageData(BaseModel):
    """OCR and extraction results for an individual page."""
    page_number: int
    text: str
    avg_confidence: float = 0.0
    metadata: Optional[ExtractedInvoiceMetadata] = None
    store: Optional[ExtractedStoreData] = None
    items: List[ExtractedLineItem] = Field(default_factory=list)
    timings: Dict[str, float] = Field(default_factory=dict)


class ExtractedDocumentResult(BaseModel):
    """Complete document extraction result spanning all pages."""
    engine_name: str
    metadata: ExtractedInvoiceMetadata
    stores: List[ExtractedStoreData] = Field(default_factory=list)
    items: List[ExtractedLineItem] = Field(default_factory=list)
    pages: List[ExtractedPageData] = Field(default_factory=list)
    raw_ocr_summary: Dict[str, Any] = Field(default_factory=dict)
    timings: Dict[str, Any] = Field(default_factory=dict)


class OCRProvider(ABC):
    """Abstract OCR Provider interface for pluggable OCR engines."""

    @abstractmethod
    def extract_document(
        self,
        pdf_bytes: bytes,
        heartbeat_cb: Optional[Callable[[], None]] = None,
    ) -> ExtractedDocumentResult:
        """Process a PDF binary payload and extract structured invoice data."""
        pass

