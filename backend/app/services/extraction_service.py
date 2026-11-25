"""Invoice extraction service coordinating OCR and database persistence."""

import logging
from typing import Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.services.storage import StorageService
from backend.app.services.ocr import OCRProvider, TesseractOCRProvider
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
    ) -> ExtractionSummaryResponse:
        """Run OCR extraction pipeline on an invoice, replacing any previous rows idempotently."""
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not invoice:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Update status to processing
        invoice.processing_status = "processing"
        invoice.error_message = None
        db.commit()

        try:
            # 1. Retrieve PDF bytes from storage abstraction
            pdf_bytes = storage.get_file(invoice.file_path)

            # 2. Execute OCR before replacing persisted rows so failed retries are non-destructive.
            result = self.ocr_provider.extract_document(pdf_bytes)

            # Keep reviewer GST corrections when replacing rows on a successful retry.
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
                # Compile validation warnings
                warnings = ["Manual entry required: Brand, Group, Sale Price"]
                if not item.hsn_sac:
                    warnings.append("HSN/SAC missing")
                if not item.taxable_amount:
                    warnings.append("Taxable amount missing")
                if item.gst_rate is None:
                    warnings.append("GST rate missing or uncertain; manual correction required")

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
                    purchase_price=item.purchase_price,
                    sale_price=None,  # Strictly manual-entry
                    hsn_sac=item.hsn_sac,
                    gst_rate=manual_gst_by_location.get(
                        (item.page_number, item.line_number),
                        item.gst_rate,
                    ),
                    sale_discount_pct=item.discount_percent,
                    raw_quantity=item.quantity,
                    raw_list_price=item.list_price,
                    raw_discount_percent=item.discount_percent,
                    raw_discount_amount=item.discount_amount,
                    raw_taxable_amount=item.taxable_amount,
                    raw_gst_rate=item.gst_rate,
                    review_status="pending",
                    is_approved=False,
                    validation_warnings=warnings,
                )
                db.add(row)
                persisted_rows.append(row)

            invoice.processing_status = "extracted"
            db.commit()
            db.refresh(invoice)

            # --- Track 2: Persist store/supplier records ---
            # Runs AFTER product rows are committed; failure is isolated.
            store_extraction_error: str | None = None
            stores_upserted = 0
            try:
                store_repo = StoreRepository(db)
                for store_data in result.stores:
                    if store_data.full_name or store_data.gstin:
                        store_repo.upsert_from_extraction(store_data, invoice.id)
                        stores_upserted += 1
                db.commit()
                logger.info(
                    "Store extraction: upserted %d store(s) for invoice %s",
                    stores_upserted,
                    invoice_id,
                )
            except Exception as store_exc:
                # Store failure must NOT roll back product rows already committed
                db.rollback()
                store_extraction_error = str(store_exc)
                logger.warning(
                    "Store extraction failed for invoice %s (product rows preserved): %s",
                    invoice_id,
                    store_exc,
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
            logger.exception(f"Error extracting invoice {invoice_id}: {exc}")
            invoice.processing_status = "failed"
            invoice.error_message = str(exc)
            db.commit()
            raise HTTPException(
                status_code=500,
                detail=f"Extraction pipeline failed: {str(exc)}",
            )

