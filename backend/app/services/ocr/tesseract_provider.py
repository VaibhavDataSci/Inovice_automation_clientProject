"""Tesseract OCR Provider implementing the OCRProvider interface."""

import inspect
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from PIL import Image, ImageFilter, ImageOps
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


def _reconstruct_text_from_tess_data(tess_data: Dict[str, Any]) -> Tuple[str, float]:
    """Reconstruct reading-order text and mean confidence from single-pass image_to_data output."""
    texts = tess_data.get("text") or []
    confs = tess_data.get("conf") or []
    blocks = tess_data.get("block_num") or []
    pars = tess_data.get("par_num") or []
    lines = tess_data.get("line_num") or []

    grouped_lines: Dict[Tuple[int, int, int], List[str]] = {}
    conf_scores: List[int] = []

    for idx, raw_word in enumerate(texts):
        word = str(raw_word or "").strip()
        if idx < len(confs):
            raw_conf = str(confs[idx]).strip()
            if raw_conf and raw_conf != "-1":
                try:
                    c_val = int(float(raw_conf))
                    if c_val >= 0:
                        conf_scores.append(c_val)
                except ValueError:
                    pass
        if not word:
            continue
        key = (
            int(blocks[idx]) if idx < len(blocks) else 0,
            int(pars[idx]) if idx < len(pars) else 0,
            int(lines[idx]) if idx < len(lines) else 0,
        )
        grouped_lines.setdefault(key, []).append(word)

    output_lines: List[str] = []
    prev_block_par: Optional[Tuple[int, int]] = None
    for (b_num, p_num, _), words in grouped_lines.items():
        if prev_block_par is not None and (b_num, p_num) != prev_block_par:
            output_lines.append("")
        output_lines.append(" ".join(words))
        prev_block_par = (b_num, p_num)

    avg_conf = round(sum(conf_scores) / len(conf_scores), 1) if conf_scores else 0.0
    return "\n".join(output_lines), avg_conf


def _histogram_percentiles(hist: List[int], total_pixels: int) -> Tuple[int, int]:
    """Compute approximate 5th and 95th percentile intensities from a 256-bin histogram."""
    if total_pixels <= 0 or len(hist) < 256:
        return 0, 255
    p5_target = max(1, int(total_pixels * 0.05))
    p95_target = max(1, int(total_pixels * 0.95))
    cum = 0
    p5 = 0
    p95 = 255
    found_p5 = False
    for val, count in enumerate(hist[:256]):
        cum += count
        if not found_p5 and cum >= p5_target:
            p5 = val
            found_p5 = True
        if cum >= p95_target:
            p95 = val
            break
    return p5, p95


def _preprocess_grayscale_image(img: Image.Image) -> Tuple[Image.Image, bool]:
    """Apply lightweight adaptive contrast/upscaling only for low-contrast or small scans."""
    applied = False
    w, h = img.size
    hist = img.histogram()
    _, p95 = _histogram_percentiles(hist, w * h)
    ext_min, _ = img.getextrema()

    # Crisp black-on-white documents often have >95% white background, so check min pixel vs p95.
    if (p95 - ext_min) < 140 or p95 < 205:
        img = ImageOps.autocontrast(img, cutoff=1)
        img = img.filter(ImageFilter.SHARPEN)
        applied = True

    # Very low pixel width scan (<1000px): gentle upscale helps small "%" / GST digits
    if w < 1000 and w > 0:
        scale = min(2.0, 1400.0 / float(w))
        img = img.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.LANCZOS)
        applied = True

    return img, applied


class TesseractOCRProvider(OCRProvider):
    """Zero-paid-API OCR Provider using local single-pass grayscale Tesseract + PyMuPDF."""

    def __init__(self, dpi: int = 200):
        self.dpi = dpi
        self.parser = InvoiceParser()
        self.store_extractor = StoreExtractor()

    def extract_document(
        self,
        pdf_bytes: bytes,
        heartbeat_cb: Optional[Callable[[], None]] = None,
    ) -> ExtractedDocumentResult:
        """Process PDF bytes through single-pass grayscale Tesseract OCR and extract invoice data.

        Track 1: Product line items + document-wide GST summary parsed by InvoiceParser.
        Track 2: Supplier/store details extracted by StoreExtractor per page, then deduplicated.
        Both tracks reuse the same single-pass OCR output — no double-OCR.
        """
        settings = get_settings()
        page_timeout = max(5, int(settings.ocr_page_timeout_seconds))
        semaphore = _get_ocr_semaphore(settings.ocr_max_concurrency)

        pdf_inspection_ms = 0.0
        page_rendering_ms = 0.0
        image_preprocessing_ms = 0.0
        tesseract_ocr_ms = 0.0
        per_page_ocr_ms: List[Dict[str, Any]] = []
        pages_raw: List[Dict[str, Any]] = []

        with semaphore:
            t_open0 = time.perf_counter()
            doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            pdf_inspection_ms += (time.perf_counter() - t_open0) * 1000.0

            try:
                for page_idx in range(doc.page_count):
                    page = doc[page_idx]
                    t_page0 = time.perf_counter()

                    # 1. PyMuPDF embedded text layer inspection
                    t_txt0 = time.perf_counter()
                    mupdf_text = page.get_text()
                    pdf_inspection_ms += (time.perf_counter() - t_txt0) * 1000.0

                    # 2. Direct grayscale pixmap -> PIL 'L' image (avoids PNG encode/decode)
                    t_rnd0 = time.perf_counter()
                    pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csGRAY)
                    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
                    render_ms = (time.perf_counter() - t_rnd0) * 1000.0
                    page_rendering_ms += render_ms

                    # 3. Adaptive lightweight preprocessing for dim/small scans only
                    t_pre0 = time.perf_counter()
                    img, pre_applied = _preprocess_grayscale_image(img)
                    pre_ms = (time.perf_counter() - t_pre0) * 1000.0
                    image_preprocessing_ms += pre_ms

                    # 4. Single-pass Tesseract OCR (text + word confidences in one invocation)
                    t_ocr0 = time.perf_counter()
                    tess_data = pytesseract.image_to_data(
                        img,
                        output_type=pytesseract.Output.DICT,
                        timeout=page_timeout,
                    )
                    tess_text, avg_conf = _reconstruct_text_from_tess_data(tess_data)
                    ocr_ms = (time.perf_counter() - t_ocr0) * 1000.0
                    tesseract_ocr_ms += ocr_ms

                    total_page_ms = (time.perf_counter() - t_page0) * 1000.0
                    per_page_ocr_ms.append(
                        {
                            "page_number": page_idx + 1,
                            "render_ms": round(render_ms, 2),
                            "preprocess_ms": round(pre_ms, 2),
                            "preprocessed": pre_applied,
                            "ocr_ms": round(ocr_ms, 2),
                            "total_ms": round(total_page_ms, 2),
                        }
                    )

                    pages_raw.append(
                        {
                            "page_number": page_idx + 1,
                            "text": tess_text,
                            "mupdf_text": mupdf_text,
                            "avg_confidence": avg_conf,
                            "time_sec": round(total_page_ms / 1000.0, 3),
                        }
                    )

                    if heartbeat_cb is not None:
                        try:
                            heartbeat_cb()
                        except Exception:
                            pass
            finally:
                doc.close()

        # --- Track 1: Parse product line items & document-wide GST ---
        t_parse0 = time.perf_counter()
        result = self.parser.parse_document(
            pages_raw=pages_raw,
            engine_name="Tesseract 5.5.4 + PyMuPDF (single-pass gray)",
        )
        total_parse_wall_ms = (time.perf_counter() - t_parse0) * 1000.0
        parser_timings = dict(result.timings or {})
        gst_extraction_ms = float(parser_timings.get("gst_extraction_ms", 0.0))
        text_parsing_ms = float(
            parser_timings.get("text_parsing_ms", max(0.0, total_parse_wall_ms - gst_extraction_ms))
        )

        # --- Track 2: Extract store details per page, then deduplicate ---
        t_store0 = time.perf_counter()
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

        unique_stores = StoreDeduplicator.deduplicate(per_page_stores)
        result.stores = [entry["store"] for entry in unique_stores]
        supplier_extraction_ms = (time.perf_counter() - t_store0) * 1000.0

        result.timings = {
            **parser_timings,
            "pdf_inspection_ms": round(pdf_inspection_ms, 2),
            "page_rendering_ms": round(page_rendering_ms, 2),
            "image_preprocessing_ms": round(image_preprocessing_ms, 2),
            "tesseract_ocr_ms": round(tesseract_ocr_ms, 2),
            "text_parsing_ms": round(text_parsing_ms, 2),
            "gst_extraction_ms": round(gst_extraction_ms, 2),
            "supplier_extraction_ms": round(supplier_extraction_ms, 2),
            "per_page_ocr": per_page_ocr_ms,
        }
        return result
