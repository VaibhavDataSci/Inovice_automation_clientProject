"""29-Column Excel Export Engine (Phase 5).

Clones the authoritative reference/Product_Master_Data.xlsx template,
clears all 992 sample rows, preserves the exact 29-column headers/styles/sheet name,
and populates approved product rows from single or multiple supplier invoices.
"""
import io
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

import openpyxl
from backend.app.orm_compat import Session

from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.approval import ExportBatch
from backend.app.schemas.export import (
    BlockedRowDetail,
    ExportPreviewResponse,
    ExportBatchResponse,
)
from backend.app.services.storage import StorageService, get_storage_service

logger = logging.getLogger("invoice_automation.exporter")

VALID_GST_RATES = {0.0, 5.0, 12.0, 18.0, 28.0}
VALID_ROW_TYPES = {"Product", "Service"}
TEMPLATE_PATH = Path("reference/Product_Master_Data.xlsx")
TEMPLATE_SHEET_NAME = "Item Import"
EXPECTED_COL_COUNT = 29


def validate_row_for_export(row: ProductRow) -> Tuple[bool, List[str]]:
    """Verify that a ProductRow meets all mandatory conditions for Excel export."""
    issues = []

    if not row.is_approved:
        issues.append("Row is not approved by user")

    # Mandatory Field 1 (Col A): Type* (Product / Service)
    clean_type = (row.type or "").strip()
    if not clean_type:
        issues.append("Missing mandatory Type (Col 1: Product / Service)")
    elif clean_type not in VALID_ROW_TYPES:
        issues.append(f"Invalid Type '{row.type}' (Col 1 must be 'Product' or 'Service', distinct from Col X Category)")

    # Mandatory Field 2 (Col B): Group*
    if not row.group_name or not row.group_name.strip():
        issues.append("Missing mandatory Group (manual entry)")

    # Mandatory Field 3 (Col C): Brand*
    if not row.brand or not row.brand.strip():
        issues.append("Missing mandatory Brand (manual entry)")

    # Mandatory Field 4 (Col E): Product Name*
    if not row.product_name or not row.product_name.strip():
        issues.append("Missing mandatory Product Name")

    # Mandatory Field 5 (Col J): Purchase Price*
    if row.purchase_price is None or row.purchase_price < 0:
        issues.append("Missing or invalid Purchase Price")

    # Mandatory Field 6 (Col K): Sale Price*
    if row.sale_price is None or row.sale_price < 0:
        issues.append("Missing or invalid Sale Price (manual entry)")

    # Mandatory Field 7 (Col O): GST Rate (%)*
    if row.gst_rate is None or row.gst_rate not in VALID_GST_RATES:
        issues.append(f"Missing or invalid GST Rate ({row.gst_rate}%)")

    return len(issues) == 0, issues


def map_row_to_29_columns(row: ProductRow) -> List[Any]:
    """Map a ProductRow instance to the exact 29-column sequence of Item Import."""
    # Col 1: Type* (Product / Service)
    c1 = (row.type or "Product").strip()

    # Col 2: Group* (Max. 50 Chars)
    c2 = (row.group_name or "").strip()[:50]

    # Col 3: Brand* (Max. 50 Chars)
    c3 = (row.brand or "").strip()[:50]

    # Col 4: Item Code (Max. 50 Chars)
    c4 = (row.item_code.strip()[:50]) if row.item_code else None

    # Col 5: Product Name* (Max. 50 Chars)
    c5 = (row.product_name or "").strip()[:50]

    # Col 6: Print Name (Max. 50 Chars)
    c6 = (row.print_name.strip()[:50]) if row.print_name else c5

    # Col 7: Unit (Max. 10 Chars)
    c7 = (row.unit or "PCS").strip()[:10]

    # Col 8: Opening Stock (Numeric)
    c8 = float(row.opening_stock) if row.opening_stock is not None else None

    # Col 9: Opening Stock Value (Numeric)
    c9 = float(row.opening_stock_value) if row.opening_stock_value is not None else None

    # Col 10: Purchase Price* (Numeric)
    c10 = round(float(row.purchase_price), 2) if row.purchase_price is not None else 0.0

    # Col 11: Sale Price* (Numeric)
    c11 = round(float(row.sale_price), 2) if row.sale_price is not None else 0.0

    # Col 12: Min. Sale Price (Numeric)
    c12 = round(float(row.min_sale_price), 2) if row.min_sale_price is not None else None

    # Col 13: M.R.P. (Numeric)
    c13 = round(float(row.mrp), 2) if row.mrp is not None else None

    # Col 14: HSN/SAC (Max. 8 Chars) (Numeric)
    c14 = str(row.hsn_sac).strip()[:8] if row.hsn_sac else None

    # Col 15: GST Rate (%)* (Numeric)
    c15 = float(row.gst_rate) if row.gst_rate is not None else 0.0

    # Col 16: Sale Discount (%) (Numeric)
    c16 = float(row.sale_discount_pct) if row.sale_discount_pct is not None else None

    # Col 17: Reorder Level (Numeric)
    c17 = float(row.reorder_level) if row.reorder_level is not None else None

    # Col 18: Description (Max. 250 Chars)
    c18 = (row.description.strip()[:250]) if row.description else None

    # Col 19: Print Description (Y/N)
    c19 = (row.print_description or "N").strip()

    # Col 20: One Click Sale (Y/N)
    c20 = (row.one_click_sale or "N").strip()

    # Col 21: Enable Tracking (Y/N)
    c21 = (row.enable_tracking or "N").strip()

    # Col 22: Print Serial (Y/N)
    c22 = (row.print_serial or "N").strip()

    # Col 23: Not For Sale (Y/N)
    c23 = (row.not_for_sale or "N").strip()

    # Col 24: Product Type (General/Apparel/Footwear)
    c24 = (row.product_type_category or "General").strip()

    # Col 25: Cess Rate (Numeric)
    c25 = float(row.cess_rate) if row.cess_rate is not None else 0.0

    # Col 26: Print Expiry Date (Y/N)
    c26 = (row.print_expiry_date or "N").strip()

    # Col 27: Sale Price 2 (Numeric)
    c27 = float(row.sale_price_2) if row.sale_price_2 is not None else None

    # Col 28: Sale Price 3 (Numeric)
    c28 = float(row.sale_price_3) if row.sale_price_3 is not None else None

    # Col 29: Serial No / Barcode (Max. 20 Chars)
    c29 = (row.barcode.strip()[:20]) if row.barcode else None

    return [
        c1, c2, c3, c4, c5, c6, c7, c8, c9, c10,
        c11, c12, c13, c14, c15, c16, c17, c18, c19, c20,
        c21, c22, c23, c24, c25, c26, c27, c28, c29,
    ]


class ExcelExporter:
    """Service to generate exact 29-column Excel workbooks."""

    def __init__(self, template_path: Path = TEMPLATE_PATH):
        self.template_path = Path(template_path)

    def get_preview(self, invoice_ids: List[str], db: Session) -> ExportPreviewResponse:
        """Inspect export readiness across selected invoices without generating files."""
        invoices = db.query(Invoice).filter(Invoice.id.in_(invoice_ids)).all()
        inv_map = {inv.id: inv.filename for inv in invoices}

        rows = (
            db.query(ProductRow)
            .filter(ProductRow.invoice_id.in_(invoice_ids))
            .order_by(ProductRow.invoice_id, ProductRow.line_number)
            .all()
        )

        total_rows = len(rows)
        approved_rows = 0
        pending_rows = 0
        blocked_details: List[BlockedRowDetail] = []
        eligible_count = 0

        for row in rows:
            if row.is_approved:
                approved_rows += 1
            else:
                pending_rows += 1

            is_valid, issues = validate_row_for_export(row)
            if is_valid:
                eligible_count += 1
            else:
                blocked_details.append(
                    BlockedRowDetail(
                        row_id=row.id,
                        invoice_id=row.invoice_id,
                        invoice_filename=inv_map.get(row.invoice_id, "Unknown"),
                        line_number=row.line_number,
                        product_name=row.product_name,
                        missing_fields=issues,
                    )
                )

        return ExportPreviewResponse(
            total_selected_invoices=len(invoices),
            total_product_rows=total_rows,
            approved_rows=approved_rows,
            pending_rows=pending_rows,
            blocked_rows_count=len(blocked_details),
            blocked_rows=blocked_details,
            eligible_rows_count=eligible_count,
            can_export=(eligible_count > 0),
        )

    def export_invoices(
        self,
        invoice_ids: List[str],
        db: Session,
        storage: Optional[StorageService] = None,
        exported_by: str = "user",
    ) -> ExportBatch:
        """Generate a 29-column Excel workbook from approved rows of selected invoices."""
        storage = storage or get_storage_service()

        if not self.template_path.exists():
            raise FileNotFoundError(f"Authoritative template not found at {self.template_path}")

        # Query all rows for selected invoices
        rows = (
            db.query(ProductRow)
            .filter(ProductRow.invoice_id.in_(invoice_ids))
            .order_by(ProductRow.invoice_id, ProductRow.line_number)
            .all()
        )

        eligible_rows = []
        for r in rows:
            is_valid, _ = validate_row_for_export(r)
            if is_valid:
                eligible_rows.append(r)

        if not eligible_rows:
            raise ValueError("No eligible approved product rows to export.")

        # Load authoritative template
        wb = openpyxl.load_workbook(str(self.template_path))
        if TEMPLATE_SHEET_NAME not in wb.sheetnames:
            raise ValueError(f"Worksheet '{TEMPLATE_SHEET_NAME}' not found in template.")

        ws = wb[TEMPLATE_SHEET_NAME]

        # Verify exact column count of template
        if ws.max_column != EXPECTED_COL_COUNT:
            raise ValueError(f"Template column count {ws.max_column} does not match {EXPECTED_COL_COUNT}")

        # CLEAR all 992 sample rows, preserving row 1 headers & styling
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row - 1)

        # Write approved product rows starting at row 2
        for row_data in eligible_rows:
            col_values = map_row_to_29_columns(row_data)
            ws.append(col_values)

        # Verify that sample rows were not retained
        expected_total_rows = 1 + len(eligible_rows)
        if ws.max_row != expected_total_rows:
            logger.warning("Workbook max_row=%d differs from expected %d", ws.max_row, expected_total_rows)

        # Save workbook to in-memory bytes
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        file_bytes = buffer.getvalue()
        wb.close()

        # Generate unique export filename
        batch_id = uuid.uuid4().hex
        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        export_filename = f"Export_MasterData_{timestamp_str}_{batch_id[:8]}.xlsx"

        # Save to persistent private storage (Local or R2)
        rel_storage_path = storage.save_product_export(
            batch_id=batch_id,
            content=file_bytes,
            filename=export_filename,
        )

        # Record export batch in database; remove uploaded object if DB transaction fails
        try:
            export_batch = ExportBatch(
                id=batch_id,
                filename=export_filename,
                file_path=rel_storage_path,
                row_count=len(eligible_rows),
                source_invoice_count=len(invoice_ids),
                source_invoice_ids=invoice_ids,
                exported_by=exported_by,
            )
            db.add(export_batch)
            db.commit()
            db.refresh(export_batch)
        except Exception:
            db.rollback()
            try:
                storage.delete_file(rel_storage_path)
            except Exception:
                logger.warning("Cleanup of orphan export object '%s' failed after DB rollback.", rel_storage_path)
            raise

        logger.info(
            "Export batch %s created: %d rows from %d invoices saved to %s",
            batch_id,
            len(eligible_rows),
            len(invoice_ids),
            rel_storage_path,
        )
        return export_batch

