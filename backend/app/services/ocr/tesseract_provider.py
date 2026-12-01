"""Tesseract OCR Provider implementing the OCRProvider interface."""

import io
import threading
import time
from typing import Dict, Any, List
from PIL import Image
import pymupdf
import pytesseract

from backend.app.config import get_settings
from backend.app.services.ocr.base import OCRProvider, ExtractedDocumentResult
from backend.app.services.ocr.parser import InvoiceParser
from backend.app.services.ocr.store_extractor import StoreExtractor, StoreDeduplicator

_OCR_SEMAPHORE_LOCK = threading.Lock()
_OCR_SEMAPHORE: threading.Semaphore | None = None
_OCR_SEMAPHORE_LIMIT: int | None = None


def _get_ocr_semaphore(max_concurrency: int) -> threading.Semaphore:
    global _OCR_SEMAPHORE, _OCR_SEMAPHORE_LIMIT
    limit = max(1, int(max_concurrency))
    with _OCR_SEMAPHORE_LOCK:
        if _OCR_SEMAPHORE is None or _OCR_SEMAPHORE_LIMIT != limit:
            _OCR_SEMAPHORE = threading.Semaphore(limit)
            _OCR_SEMAPHORE_LIMIT = limit
        return _OCR_SEMAPHORE


class TesseractOCRProvider(OCRProvider):
    """Zero-paid-API OCR Provider using local Tesseract 5.5.4 + PyMuPDF."""

    def __init__(self, dpi: int = 200):
        self.dpi = dpi
        self.parser = InvoiceParser()
        self.store_extractor = StoreExtractor()

    def extract_document(self, pdf_bytes: bytes) -> ExtractedDocumentResult:
        """Process PDF bytes through Tesseract OCR and extract structured invoice information.

        Track 1: Product line items extracted by InvoiceParser.
        Track 2: Supplier/store details extracted by StoreExtractor per page, then deduplicated.
        Both tracks reuse the same OCR text — no double-OCR.
        """
        settings = get_settings()
        page_timeout = max(5, int(settings.ocr_page_timeout_seconds))
        semaphore = _get_ocr_semaphore(settings.ocr_max_concurrency)

        with semaphore:
            doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            pages_raw: List[Dict[str, Any]] = []

            try:
                for page_idx in range(doc.page_count):
                    page = doc[page_idx]
                    t0 = time.time()

                    # 1. PyMuPDF embedded text layer
                    mupdf_text = page.get_text()

                    # 2. Render page pixmap to image for Tesseract OCR
                    pix = page.get_pixmap(dpi=self.dpi)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))

                    # 3. Tesseract OCR execution with bounded per-page timeout
                    tess_text = pytesseract.image_to_string(img, timeout=page_timeout)
                    tess_data = pytesseract.image_to_data(
                        img, output_type=pytesseract.Output.DICT, timeout=page_timeout
                    )
                    tess_time = round(time.time() - t0, 2)

                    # Calculate average word confidence
                    conf_scores = [
                        int(c)
                        for c in tess_data.get("conf", [])
                        if str(c).strip() != "" and int(c) != -1
                    ]
                    avg_conf = (
                        round(sum(conf_scores) / len(conf_scores), 1)
                        if conf_scores
                        else 0.0
                    )

                    pages_raw.append(
                        {
                            "page_number": page_idx + 1,
                            "text": tess_text,
                            "mupdf_text": mupdf_text,
                            "avg_confidence": avg_conf,
                            "time_sec": tess_time,
                        }
                    )
            finally:
                doc.close()

        # --- Track 1: Parse product line items ---
        result = self.parser.parse_document(
            pages_raw=pages_raw,
            engine_name="Tesseract 5.5.4 + PyMuPDF",
        )

        # --- Track 2: Extract store details per page, then deduplicate ---
        per_page_stores = []
        for p in pages_raw:
            try:
                store_data = self.store_extractor.extract_store_from_page(
                    tess_text=p["text"],
                    mupdf_text=p.get("mupdf_text", ""),
                    page_num=p["page_number"],
                )
                per_page_stores.append(store_data)
            except Exception:
                # Store extraction failure must never break product extraction
                pass

        # Deduplicate into unique suppliers (preserving all invoice links)
        unique_stores = StoreDeduplicator.deduplicate(per_page_stores)
        result.stores = [entry["store"] for entry in unique_stores]

        return result
