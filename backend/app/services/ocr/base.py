"""Abstract base class and data transfer objects for modular OCR providers."""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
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
    gst_rate: Optional[float] = None
    gst_components: Dict[str, float] = Field(default_factory=dict)
    gst_evidence: Optional[str] = None
    purchase_price: Optional[float] = None  # Calculated effective unit price: taxable / qty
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


class ExtractedPageData(BaseModel):
    """OCR and extraction results for an individual page."""
    page_number: int
    text: str
    avg_confidence: float = 0.0
    metadata: Optional[ExtractedInvoiceMetadata] = None
    items: List[ExtractedLineItem] = Field(default_factory=list)


class ExtractedDocumentResult(BaseModel):
    """Complete document extraction result spanning all pages."""
    engine_name: str
    metadata: ExtractedInvoiceMetadata
    items: List[ExtractedLineItem] = Field(default_factory=list)
    pages: List[ExtractedPageData] = Field(default_factory=list)
    raw_ocr_summary: Dict[str, Any] = Field(default_factory=dict)


class OCRProvider(ABC):
    """Abstract OCR Provider interface for pluggable OCR engines."""

    @abstractmethod
    def extract_document(self, pdf_bytes: bytes) -> ExtractedDocumentResult:
        """Process a PDF binary payload and extract structured invoice data."""
        pass

