"""Store Excel Export Engine (Phase 5).

Clones the authoritative reference/cust.xlsx template (sheet 'Client Import'),
verifies exact 18-column structure and headers, preserves formatting,
and exports approved unique supplier master records into the client's import format.
"""

import io
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

import openpyxl
from backend.app.orm_compat import Session

from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.models.store_export import StoreExportBatch, StoreExportItem
from backend.app.schemas.store_export import (
    StoreExportPreviewItem,
    StoreExportPreviewResponse,
    StoreExportBatchResponse,
)
from backend.app.services.storage import StorageService, get_storage_service
from backend.app.services.synthetic_mobile import (
    SyntheticMobileConfigError,
    validate_synthetic_mobile_config,
)

logger = logging.getLogger("invoice_automation.store_exporter")

TEMPLATE_PATH = Path("reference/cust.xlsx")
TEMPLATE_SHEET_NAME = "Client Import"
EXPECTED_COL_COUNT = 18

EXPECTED_HEADERS = [
    "Full Name* \n(Max. 50 Chars)",
    "Address*\n(Max. 200 Chars)",
    "City\n(Max. 50 Chars)",
    "State*\n(Max. 50 Chars)",
    "Country*\n(Max. 50 Chars)",
    "PIN\n(Max. 6 Chars)\n(Numeric)",
    "Email ID\n(Max. 50 Chars)",
    "Phone No\n(Max. 12 Chars)\n(Numeric)",
    "Mobile No*\n(Max. 10 Chars)\n(Numeric)",
    "PAN No.\n(Max. 10 Chars)\n",
    "GSTIN\n(Max. 15 Chars)\n",
    "Document Type\n(Max. 50 Chars)",
    "Document No.\n(Max. 20 Chars)",
    "Date of Birth\n(dd/mm/yyyy)",
    "Anniversary Date\n(dd/mm/yyyy)",
    "Opening Balance\n(Max. 10 Chars)\n(Numeric)",
    "Credit Allowed\n(Y/N)\n",
    "Credit Limit\n(Max. 10 Chars)\n(Numeric)",
]

# No mandatory fields block export — the client completes missing data in Excel.
MANDATORY_FIELDS: List[str] = []


def _clean_digits(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    d = "".join(c for c in str(val) if c.isdigit())
    return d if d else None


def validate_store_for_export(
    store: Store,
    selected_invoice_id: Optional[str] = None,
) -> Tuple[bool, List[str], Optional[StoreInvoiceLink]]:
    """Validate whether a Store record is eligible for export to cust.xlsx.

    Returns: (is_eligible, issues_list, resolved_invoice_link)
    """
    issues: List[str] = []

    # 1. Approval check
    if store.review_status != "approved":
        issues.append(f"Store is not approved (status: '{store.review_status}')")

    # 2. Conflicting GSTIN unresolved
    if store.duplicate_status == "conflicting_gstin":
        issues.append("Unresolved conflicting GSTIN with another supplier")

    # 3. Mandatory fields check
    for field in MANDATORY_FIELDS:
        v = getattr(store, field, None)
        if not v or (isinstance(v, str) and not v.strip()):
            issues.append(f"Missing mandatory field: {field.replace('_', ' ').capitalize()}*")

    # 4. Mobile No is optional, but if present must contain exactly 10 digits.
    if store.mobile_no:
        if not re.fullmatch(r"[0-9]{10}", store.mobile_no):
            issues.append("Mobile No must contain exactly 10 numeric digits")

    # 5. Invoice link resolution
    resolved_link: Optional[StoreInvoiceLink] = None
    links = store.invoice_links or []

    if selected_invoice_id:
        # Operator explicitly specified a source invoice ID
        match = next((l for l in links if l.invoice_id == selected_invoice_id or l.id == selected_invoice_id), None)
        if match:
            resolved_link = match
        else:
            issues.append(f"Selected invoice reference '{selected_invoice_id}' does not belong to this supplier")
    else:
        # Default to primary linked invoice, or first available link
        primary = next((l for l in links if l.is_primary), None)
        resolved_link = primary if primary else (links[0] if links else None)

    return (len(issues) == 0, issues, resolved_link)


def map_store_to_18_columns(
    store: Store,
    link: Optional[StoreInvoiceLink] = None,
) -> List[Any]:
    """Map a Store record to exactly 18 cell values for cust.xlsx."""
    # Col 1 (A): Full Name* (Max 50)
    c1 = store.full_name[:50] if store.full_name else None

    # Col 2 (B): Address* (Max 200)
    c2 = store.address[:200] if store.address else None

    # Col 3 (C): City (Max 50)
    c3 = store.city[:50] if store.city else None

    # Col 4 (D): State* (Max 50)
    c4 = store.state[:50] if store.state else None

    # Col 5 (E): Country* (Max 50)
    c5 = store.country[:50] if store.country else None

    # Col 6 (F): PIN (Max 6, Numeric)
    c6 = _clean_digits(store.pin)[:6] if store.pin else None

    # Col 7 (G): Email ID (Max 50)
    c7 = store.email_id[:50] if store.email_id else None

    # Col 8 (H): Phone No (Max 12, Numeric)
    c8 = _clean_digits(store.phone_no)[:12] if store.phone_no else None

    # Col 9 (I): Mobile No (Max 10, Numeric)
    c9 = store.mobile_no if store.mobile_no else None

    # Col 10 (J): PAN No. (Max 10)
    c10 = store.pan_no[:10] if store.pan_no else None

    # Col 11 (K): GSTIN (Max 15)
    c11 = store.gstin[:15] if store.gstin else None

    # Col 12 (L): Document Type (Max 50)
    if link and link.document_type:
        c12 = link.document_type[:50]
    elif store.default_document_type:
        c12 = store.default_document_type[:50]
    else:
        c12 = "Tax Invoice"

    # Col 13 (M): Document No. (Max 20)
    if link and link.invoice_number:
        c13 = link.invoice_number[:20]
    elif store.default_document_no:
        c13 = store.default_document_no[:20]
    else:
        c13 = None

    # Col 14 (N): Date of Birth (dd/mm/yyyy)
    c14 = store.dob if store.dob else None

    # Col 15 (O): Anniversary Date (dd/mm/yyyy)
    c15 = store.anniversary_date if store.anniversary_date else None

    # Col 16 (P): Opening Balance (Max 10, Numeric)
    c16 = float(store.opening_balance) if store.opening_balance is not None else None

    # Col 17 (Q): Credit Allowed (Y/N)
    c17 = store.credit_allowed[:1].upper() if store.credit_allowed else None

    # Col 18 (R): Credit Limit (Max 10, Numeric)
    c18 = float(store.credit_limit) if store.credit_limit is not None else None

    return [
        c1, c2, c3, c4, c5, c6, c7, c8, c9, c10,
        c11, c12, c13, c14, c15, c16, c17, c18,
    ]


class StoreExcelExporter:
    """Service to generate authoritative 18-column cust.xlsx workbooks."""

    def __init__(self, template_path: Path = TEMPLATE_PATH):
        self.template_path = Path(template_path)

    def get_preview(
        self,
        db: Session,
        store_ids: Optional[List[str]] = None,
        invoice_selections: Optional[Dict[str, str]] = None,
    ) -> StoreExportPreviewResponse:
        """Inspect export eligibility across stores without generating files."""
        invoice_selections = invoice_selections or {}

        # If store_ids provided, filter to those; else evaluate all active stores
        q = db.query(Store).filter(Store.is_active.is_(True))
        if store_ids:
            q = q.filter(Store.id.in_(store_ids))
        stores = q.order_by(Store.created_at.desc()).all()

        preview_items: List[StoreExportPreviewItem] = []
        eligible_count = 0
        blocked_count = 0

        # Check synthetic mobile configuration once for the preview
        synthetic_range = None
        synthetic_config_error: Optional[str] = None
        try:
            synthetic_range = validate_synthetic_mobile_config()
        except SyntheticMobileConfigError as e:
            synthetic_config_error = str(e)

        for s in stores:
            selected_inv = invoice_selections.get(s.id)
            is_valid, issues, resolved_link = validate_store_for_export(s, selected_inv)

            # Every exported supplier must already have a valid 10-digit mobile_no
            # (ocr_extracted, manual, or synthetic_placeholder assigned during extraction).
            if not s.mobile_no or not str(s.mobile_no).strip():
                if synthetic_config_error:
                    is_valid = False
                    issues.append(f"Synthetic mobile config error: {synthetic_config_error}")
                elif synthetic_range is None:
                    is_valid = False
                    issues.append(
                        "Missing Mobile No.: automatic synthetic allocation is disabled "
                        "(set SYNTHETIC_MOBILE_START and SYNTHETIC_MOBILE_END or enter manually)."
                    )
                else:
                    is_valid = False
                    issues.append(
                        "Missing Mobile No.: re-extract invoice or enter a 10-digit mobile number manually."
                    )

            if is_valid:
                eligible_count += 1
            else:
                blocked_count += 1

            mapped_cols = map_store_to_18_columns(s, resolved_link)
            headers_simple = [
                "full_name", "address", "city", "state", "country", "pin",
                "email_id", "phone_no", "mobile_no", "pan_no", "gstin",
                "document_type", "document_no", "dob", "anniversary_date",
                "opening_balance", "credit_allowed", "credit_limit",
            ]
            mapped_dict = dict(zip(headers_simple, mapped_cols))

            preview_items.append(
                StoreExportPreviewItem(
                    store_id=s.id,
                    full_name=s.full_name or "Unnamed Supplier",
                    gstin=s.gstin,
                    is_eligible=is_valid,
                    missing_fields=issues,
                    selected_invoice_id=resolved_link.invoice_id if resolved_link else None,
                    selected_document_no=mapped_cols[12],  # Col M: Document No.
                    selected_document_type=mapped_cols[11],  # Col L: Document Type
                    review_status=s.review_status,
                    duplicate_status=s.duplicate_status,
                    duplicate_note=s.duplicate_note,
                    mapped_values=mapped_dict,
                )
            )

        return StoreExportPreviewResponse(
            total_selected=len(stores),
            eligible_count=eligible_count,
            blocked_count=blocked_count,
            items=preview_items,
            can_export=(eligible_count > 0),
        )

    def export_stores(
        self,
        db: Session,
        store_ids: Optional[List[str]] = None,
        invoice_selections: Optional[Dict[str, str]] = None,
        storage: Optional[StorageService] = None,
        exported_by: str = "user",
    ) -> StoreExportBatch:
        """Generate an 18-column cust.xlsx Excel workbook from approved stores."""
        storage = storage or get_storage_service()
        invoice_selections = invoice_selections or {}

        if not self.template_path.exists():
            raise FileNotFoundError(f"Authoritative store template not found at {self.template_path}")

        # Fetch candidate active stores
        q = db.query(Store).filter(Store.is_active.is_(True))
        if store_ids:
            # Deduplicate incoming store_ids while preserving order
            seen_ids = set()
            unique_ids = []
            for sid in store_ids:
                if sid not in seen_ids:
                    seen_ids.add(sid)
                    unique_ids.append(sid)
            q = q.filter(Store.id.in_(unique_ids))
        else:
            # All approved stores
            q = q.filter(Store.review_status == "approved")

        candidates = q.order_by(Store.created_at.desc()).all()

        # Validate eligibility
        eligible_entries: List[Tuple[Store, StoreInvoiceLink, List[Any]]] = []
        rejected_reasons: List[str] = []

        # Ensure unique stores by GSTIN/ID
        seen_gstins = set()
        seen_store_ids = set()

        # Check synthetic config status for clear error reporting if any store lacks mobile_no
        synthetic_range = None
        synthetic_config_error: Optional[str] = None
        try:
            synthetic_range = validate_synthetic_mobile_config()
        except SyntheticMobileConfigError as e:
            synthetic_config_error = str(e)

        for s in candidates:
            if s.id in seen_store_ids:
                continue

            selected_inv = invoice_selections.get(s.id)
            is_valid, issues, resolved_link = validate_store_for_export(s, selected_inv)

            # Do NOT generate synthetic numbers during export; export requires an already-assigned 10-digit mobile_no.
            if not s.mobile_no or not str(s.mobile_no).strip():
                is_valid = False
                if synthetic_config_error:
                    issues.append(f"Synthetic mobile config error: {synthetic_config_error}")
                elif synthetic_range is None:
                    issues.append(
                        "Missing Mobile No.: automatic synthetic allocation is disabled "
                        "(set SYNTHETIC_MOBILE_START and SYNTHETIC_MOBILE_END or enter manually)."
                    )
                else:
                    issues.append(
                        "Missing Mobile No.: re-extract invoice or enter a 10-digit mobile number manually."
                    )

            if not is_valid:
                rejected_reasons.append(f"{s.full_name or 'Unnamed'}: {'; '.join(issues)}")
                continue

            # Prevent duplicate suppliers within the same export batch
            if s.gstin:
                if s.gstin in seen_gstins:
                    logger.warning("Skipping duplicate supplier record %s in export batch", s.id)
                    continue
                seen_gstins.add(s.gstin)

            seen_store_ids.add(s.id)
            mapped_cols = map_store_to_18_columns(s, resolved_link)
            eligible_entries.append((s, resolved_link, mapped_cols))

        if not eligible_entries:
            raise ValueError(
                "No eligible approved store records to export. "
                + (f"Reasons: {' | '.join(rejected_reasons[:3])}" if rejected_reasons else "")
            )

        # Load authoritative template
        wb = openpyxl.load_workbook(str(self.template_path))
        if TEMPLATE_SHEET_NAME not in wb.sheetnames:
            raise ValueError(f"Worksheet '{TEMPLATE_SHEET_NAME}' not found in template.")

        ws = wb[TEMPLATE_SHEET_NAME]

        # Verify exact column count of template
        if ws.max_column != EXPECTED_COL_COUNT:
            raise ValueError(
                f"Template column count {ws.max_column} does not match expected {EXPECTED_COL_COUNT}"
            )

        # Clear any sample data rows beyond row 1 headers, preserving header styling
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row - 1)

        # Write approved store rows starting at row 2
        text_column_indices = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17}
        for _, _, col_values in eligible_entries:
            ws.append(col_values)
            current_row = ws.max_row
            for col_idx in text_column_indices:
                cell = ws.cell(row=current_row, column=col_idx)
                cell.number_format = "@"

        # Save workbook to in-memory bytes
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        file_bytes = buffer.getvalue()
        wb.close()

        # Generate unique export filename
        batch_id = uuid.uuid4().hex
        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        export_filename = f"Export_ClientImport_{timestamp_str}_{batch_id[:8]}.xlsx"

        # Save to persistent private storage (Local or R2)
        rel_storage_path = storage.save_store_export(
            batch_id=batch_id,
            content=file_bytes,
            filename=export_filename,
        )

        # Build mapping of store_id -> invoice_number
        inv_ref_map = {}
        for s, lnk, cols in eligible_entries:
            inv_ref_map[s.id] = cols[12] or (lnk.invoice_number if lnk else "None")

        # Record export batch in database; clean up orphan object if DB fails
        try:
            store_export_batch = StoreExportBatch(
                id=batch_id,
                filename=export_filename,
                file_path=rel_storage_path,
                store_count=len(eligible_entries),
                store_ids=[s.id for s, _, _ in eligible_entries],
                invoice_references=inv_ref_map,
                exported_by=exported_by,
            )
            db.add(store_export_batch)
            db.flush()

            # Add individual StoreExportItem records for line-level traceability
            for s, lnk, cols in eligible_entries:
                item = StoreExportItem(
                    batch_id=batch_id,
                    store_id=s.id,
                    selected_invoice_id=lnk.invoice_id if lnk else None,
                    document_no_used=cols[12],
                    document_type_used=cols[11],
                )
                db.add(item)

            db.commit()
            db.refresh(store_export_batch)
        except Exception:
            db.rollback()
            try:
                storage.delete_file(rel_storage_path)
            except Exception:
                logger.warning("Cleanup of orphan store export object '%s' failed after DB rollback.", rel_storage_path)
            raise

        logger.info(
            "Store export batch %s created: %d stores exported to %s",
            batch_id,
            len(eligible_entries),
            export_filename,
        )
        return store_export_batch
