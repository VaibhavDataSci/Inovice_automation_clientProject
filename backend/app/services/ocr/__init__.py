"""OCR service module providing pluggable extraction providers."""

from backend.app.services.ocr.base import (
    OCRProvider,
    ExtractedLineItem,
    ExtractedInvoiceMetadata,
    ExtractedPageData,
    ExtractedDocumentResult,
)
from backend.app.services.ocr.tesseract_provider import TesseractOCRProvider
from backend.app.services.ocr.parser import InvoiceParser

__all__ = [
    "OCRProvider",
    "ExtractedLineItem",
    "ExtractedInvoiceMetadata",
    "ExtractedPageData",
    "ExtractedDocumentResult",
    "TesseractOCRProvider",
    "InvoiceParser",
]

