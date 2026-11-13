"""Tesseract OCR Provider implementing the OCRProvider interface."""

import io
import time
from typing import Dict, Any, List
from PIL import Image
import pymupdf
import pytesseract

from backend.app.services.ocr.base import OCRProvider, ExtractedDocumentResult
from backend.app.services.ocr.parser import InvoiceParser


class TesseractOCRProvider(OCRProvider):
    """Zero-paid-API OCR Provider using local Tesseract 5.5.4 + PyMuPDF."""

    def __init__(self, dpi: int = 200):
        self.dpi = dpi
        self.parser = InvoiceParser()

    def extract_document(self, pdf_bytes: bytes) -> ExtractedDocumentResult:
        """Process PDF bytes through Tesseract OCR and extract structured invoice information."""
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

                # 3. Tesseract OCR execution
                tess_text = pytesseract.image_to_string(img)
                tess_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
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

        # Parse raw OCR outputs into structured invoice models
        result = self.parser.parse_document(
            pages_raw=pages_raw,
            engine_name="Tesseract 5.5.4 + PyMuPDF",
        )
        return result

