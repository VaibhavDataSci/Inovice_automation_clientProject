"""Invoice extraction service coordinating OCR and database persistence."""

import inspect
import logging
import time
from typing import Callable, Optional
from backend.app.orm_compat import Session
from fastapi import HTTPException

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.services.storage import StorageService
from backend.app.services.ocr import OCRProvider, TesseractOCRProvider
from backend.app.services.pricing_service import compute_line_pricing, calculate_sale_price
from backend.app.services.store_repository import StoreRepository
from backend.app.schemas.product_row import ExtractionSummaryResponse, ProductRowResponse

logger = logging.getLogger(__name__)


class ExtractionService:
    """Coordinates invoice file retrieval, OCR execution, and row persistence."""

    def __init__(self, ocr_provider: Optional[OCRProvider] = None):
        self.ocr_provider = ocr_provider or TesseractOCRProvider()
        self.store_repo: Optional[StoreRepository] = None  # injected per-request

    def extract_invoice(
        self,
        invoice_id: str,
        db: Session,
        storage: StorageService,
        heartbeat_cb: Optional[Callable[[], None]] = None,
    ) -> ExtractionSummaryResponse:
        """Run OCR extraction pipeline on an invoice, replacing any previous rows idempotently."""
        t_pipeline0 = time.perf_counter()
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not invoice:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Update status to processing
        invoice.processing_status = "processing"
        invoice.error_message = None
        db.commit()

        try:
            # 1. Retrieve PDF bytes from storage abstraction
            t_dl0 = time.perf_counter()
            pdf_bytes = storage.get_file(invoice.file_path)
            stratus_download_ms = (time.perf_counter() - t_dl0) * 1000.0
            if heartbeat_cb is not None:
                try:
                    heartbeat_cb()
                except Exception:
                    pass

            # 2. Execute OCR before replacing persisted rows so failed retries are non-destructive.
            extract_sig = inspect.signature(self.ocr_provider.extract_document)
            if "heartbeat_cb" in extract_sig.parameters:
                result = self.ocr_provider.extract_document(pdf_bytes, heartbeat_cb=heartbeat_cb)
            else:
                result = self.ocr_provider.extract_document(pdf_bytes)

            # Keep reviewer GST and manual price corrections when replacing rows on a successful retry.
            t_row_prep0 = time.perf_counter()
            previous_rows = (
                db.query(ProductRow)
                .filter(ProductRow.invoice_id == invoice.id)
                .all()
            )
            manual_gst_by_location = {
                (row.page_number, row.line_number): row.gst_rate
                for row in previous_rows
                if row.gst_rate != row.raw_gst_rate
            }
            manual_pp_by_location = {
                (row.page_number, row.line_number): row.purchase_price
                for row in previous_rows
                if getattr(row, "purchase_price_source", None) == "manual" and row.purchase_price is not None
            }
            manual_sp_by_location = {
                (row.page_number, row.line_number): row.sale_price
                for row in previous_rows
                if getattr(row, "sale_price_source", None) == "manual" and row.sale_price is not None
            }

            # 3. Update Invoice metadata and totals
            if result.metadata.supplier_name:
                invoice.supplier_name = result.metadata.supplier_name
            if result.metadata.supplier_gstin:
                invoice.supplier_gstin = result.metadata.supplier_gstin
            if result.metadata.invoice_number:
                invoice.invoice_number = result.metadata.invoice_number
            if result.metadata.invoice_date:
                invoice.invoice_date = result.metadata.invoice_date
            if result.metadata.buyer_name:
                invoice.buyer_name = result.metadata.buyer_name
            if result.metadata.buyer_gstin:
                invoice.buyer_gstin = result.metadata.buyer_gstin

            invoice.total_taxable_amount = result.metadata.total_taxable_amount
            invoice.total_tax_amount = result.metadata.total_tax_amount
            invoice.total_invoice_amount = result.metadata.total_invoice_amount
            invoice.raw_ocr_data = {
                "engine": result.engine_name,
                "summary": result.raw_ocr_summary,
                "page_count": len(result.pages),
                "pages": [
                    {
                        "page_number": page.page_number,
                        "text": page.text,
                        "avg_confidence": page.avg_confidence,
                    }
                    for page in result.pages
                ],
                "gst_evidence": [
                    {
                        "page_number": item.page_number,
                        "line_number": item.line_number,
                        "hsn_sac": item.hsn_sac,
                        "gst_rate": item.gst_rate,
                        "gst_components": item.gst_components,
                        "corroboration": getattr(item, "gst_corroboration", "missing"),
                        "evidence": item.gst_evidence,
                    }
                    for item in result.items
                ],
            }

            # Replace rows only after successful OCR and capture of existing corrections.
            db.query(ProductRow).filter(ProductRow.invoice_id == invoice.id).delete(
                synchronize_session=False
            )

            # 4. Persist extracted product rows
            persisted_rows = []
            for item in result.items:
                loc = (item.page_number, item.line_number)
                effective_gst = manual_gst_by_location.get(loc, item.gst_rate)
                gst_conf = "confident" if loc in manual_gst_by_location else item.field_confidences.get("gst_rate", "missing")

                # Recompute pricing if reviewer previously corrected GST rate
                if loc in manual_gst_by_location:
                    pricing = compute_line_pricing(
                        quantity=item.quantity,
                        taxable_amount=item.taxable_amount,
                        net_amount=item.net_amount,
                        gst_rate=effective_gst,
                        tax_treatment=item.tax_treatment,
                        gst_included_in_amount=item.gst_included_in_amount,
                        gst_confidence=gst_conf,
                    )
                    calc_pp = pricing.purchase_price
                    calc_sp = pricing.sale_price
                    calc_conf = pricing.pricing_confidence
                    calc_breakdown = pricing.breakdown
                    calc_tax_treatment = pricing.tax_treatment
                    calc_gst_included = pricing.gst_included_in_amount
                    calc_pp_source = pricing.purchase_price_source
                    calc_sp_source = pricing.sale_price_source
                else:
                    calc_pp = item.purchase_price
                    calc_sp = item.sale_price
                    calc_conf = item.pricing_confidence
                    calc_breakdown = item.pricing_breakdown
                    calc_tax_treatment = item.tax_treatment
                    calc_gst_included = item.gst_included_in_amount
                    calc_pp_source = "auto_calculated" if calc_pp is not None else ("uncertain" if calc_conf == "uncertain" else "missing")
                    calc_sp_source = "auto_calculated" if calc_sp is not None else ("uncertain" if calc_conf == "uncertain" else "missing")

                # Never overwrite manual price corrections silently
                if loc in manual_pp_by_location:
                    calc_pp = manual_pp_by_location[loc]
                    calc_pp_source = "manual"
                    if loc not in manual_sp_by_location:
                        calc_sp = calculate_sale_price(calc_pp)
                        calc_sp_source = "auto_calculated" if calc_sp is not None else "missing"
                if loc in manual_sp_by_location:
                    calc_sp = manual_sp_by_location[loc]
                    calc_sp_source = "manual"

                # Compile validation warnings
                warnings = ["Manual entry required: Brand, Group"]
                if not item.hsn_sac:
                    warnings.append("HSN/SAC missing")
                if not item.taxable_amount and not item.net_amount:
                    warnings.append("Taxable / Net amount missing")
                if effective_gst is None and not calc_gst_included:
                    warnings.append("GST rate missing or uncertain; manual verification required")
                if calc_pp is None:
                    warnings.append("Purchase Price could not be confidently determined; verify tax/amount/quantity")
                if calc_sp is None:
                    warnings.append("Sale Price could not be auto-calculated; manual entry required")

                needs_human_verify = (
                    calc_conf != "confident"
                    or calc_pp is None
                    or (effective_gst is None and not calc_gst_included)
                )

                row = ProductRow(
                    invoice_id=invoice.id,
                    page_number=item.page_number,
                    line_number=item.line_number,
                    type="Product",
                    group_name=None,  # Strictly manual-entry
                    brand=None,       # Strictly manual-entry
                    product_name=item.product_name,
                    print_name=item.product_name,
                    unit=item.unit,
                    purchase_price=calc_pp,
                    sale_price=calc_sp,
                    hsn_sac=item.hsn_sac,
                    gst_rate=effective_gst,
                    sale_discount_pct=item.discount_percent,
                    raw_quantity=item.quantity,
                    raw_list_price=item.list_price,
                    raw_discount_percent=item.discount_percent,
                    raw_discount_amount=item.discount_amount,
                    raw_taxable_amount=item.taxable_amount,
                    raw_net_amount=item.net_amount,
                    raw_gst_rate=item.gst_rate,
                    tax_treatment=calc_tax_treatment,
                    gst_included_in_amount=calc_gst_included,
                    purchase_price_source=calc_pp_source,
                    sale_price_source=calc_sp_source,
                    pricing_confidence=calc_conf,
                    pricing_breakdown=calc_breakdown,
                    review_status="needs_review" if needs_human_verify else "pending",
                    is_approved=False,
                    validation_warnings=warnings,
                )
                db.add(row)
                persisted_rows.append(row)

            product_row_creation_ms = (time.perf_counter() - t_row_prep0) * 1000.0
            ocr_timings = dict(getattr(result, "timings", None) or {})
            timings_payload = {
                "stratus_download_ms": round(stratus_download_ms, 2),
                "pdf_inspection_ms": round(float(ocr_timings.get("pdf_inspection_ms", 0.0)), 2),
                "page_rendering_ms": round(float(ocr_timings.get("page_rendering_ms", 0.0)), 2),
                "image_preprocessing_ms": round(float(ocr_timings.get("image_preprocessing_ms", 0.0)), 2),
                "tesseract_ocr_ms": round(float(ocr_timings.get("tesseract_ocr_ms", 0.0)), 2),
                "text_parsing_ms": round(float(ocr_timings.get("text_parsing_ms", 0.0)), 2),
                "gst_extraction_ms": round(float(ocr_timings.get("gst_extraction_ms", 0.0)), 2),
                "product_row_creation_ms": round(product_row_creation_ms, 2),
                "supplier_extraction_ms": round(float(ocr_timings.get("supplier_extraction_ms", 0.0)), 2),
                "datastore_persistence_ms": 0.0,
                "per_page_ocr": ocr_timings.get("per_page_ocr", []),
            }
            invoice.raw_ocr_data = {
                **(invoice.raw_ocr_data or {}),
                "timings": timings_payload,
            }

            invoice.processing_status = "extracted"
            t_db_prod0 = time.perf_counter()
            db.commit()
            db.refresh(invoice)
            datastore_persistence_ms = (time.perf_counter() - t_db_prod0) * 1000.0

            # --- Track 2: Persist store/supplier records ---
            # Runs AFTER product rows are committed; failure is isolated.
            store_extraction_error: str | None = None
            stores_upserted = 0
            try:
                t_db_store0 = time.perf_counter()
                store_repo = StoreRepository(db)
                for store_data in result.stores:
                    if store_data.full_name or store_data.gstin:
                        store_repo.upsert_from_extraction(store_data, invoice.id)
                        stores_upserted += 1
                db.commit()
                store_persist_ms = (time.perf_counter() - t_db_store0) * 1000.0
                timings_payload["supplier_extraction_ms"] = round(
                    timings_payload["supplier_extraction_ms"], 2
                )
                datastore_persistence_ms += store_persist_ms
                logger.info(
                    "Store extraction: upserted %d store(s) for invoice %s",
                    stores_upserted,
                    invoice_id,
                )
            except Exception as store_exc:
                # Store failure must NOT roll back product rows already committed
                db.rollback()
                store_extraction_error = type(store_exc).__name__
                logger.warning(
                    "Store extraction failed for invoice %s (product rows preserved): %s",
                    invoice_id,
                    type(store_exc).__name__,
                )

            timings_payload["datastore_persistence_ms"] = round(datastore_persistence_ms, 2)
            timings_payload["total_pipeline_ms"] = round(
                (time.perf_counter() - t_pipeline0) * 1000.0, 2
            )
            logger.info(
                "OCR timings invoice=%s pages=%d rows=%d stores=%d dl=%.1fms render=%.1fms ocr=%.1fms parse=%.1fms gst=%.1fms db=%.1fms total=%.1fms",
                invoice_id,
                len(result.pages),
                len(persisted_rows),
                stores_upserted,
                timings_payload["stratus_download_ms"],
                timings_payload["page_rendering_ms"],
                timings_payload["tesseract_ocr_ms"],
                timings_payload["text_parsing_ms"],
                timings_payload["gst_extraction_ms"],
                timings_payload["datastore_persistence_ms"],
                timings_payload["total_pipeline_ms"],
            )

            # Build response
            return ExtractionSummaryResponse(
                invoice_id=invoice.id,
                status=invoice.processing_status,
                supplier_name=invoice.supplier_name,
                supplier_gstin=invoice.supplier_gstin,
                invoice_number=invoice.invoice_number,
                invoice_date=invoice.invoice_date,
                buyer_name=invoice.buyer_name,
                buyer_gstin=invoice.buyer_gstin,
                total_taxable_amount=invoice.total_taxable_amount,
                total_tax_amount=invoice.total_tax_amount,
                total_invoice_amount=invoice.total_invoice_amount,
                total_items_extracted=len(persisted_rows),
                items=[ProductRowResponse.model_validate(r) for r in persisted_rows],
            )

        except Exception as exc:
            db.rollback()
            logger.error("Error extracting invoice %s: %s", invoice_id, type(exc).__name__)
            invoice.processing_status = "failed"
            invoice.error_message = f"Extraction failed ({type(exc).__name__})."
            db.commit()
            raise HTTPException(
                status_code=500,
                detail="Extraction pipeline failed.",
            )

