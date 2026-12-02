"""Review API routes — Phase 4: Line Item Review, Normalization, Manual Enrichment.

Endpoints:
    PATCH   /api/invoices/{invoice_id}/products/{row_id}         Update a product row
    POST    /api/invoices/{invoice_id}/products/{row_id}/approve  Approve a row
    POST    /api/invoices/{invoice_id}/products/{row_id}/reopen   Reopen an approved row
    DELETE  /api/invoices/{invoice_id}/products/{row_id}          Delete a product row
    POST    /api/invoices/{invoice_id}/products                   Add manual product row
    GET     /api/invoices/{invoice_id}/review-summary             Review progress counts
    POST    /api/invoices/{invoice_id}/mark-reviewed              Mark invoice needs_review / verified
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.orm_compat import Session

from backend.app.database import get_db
from backend.app.api.dependencies.auth import require_authenticated_user
from backend.app.models.auth import User
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.schemas.product_row import (
    ManualProductRowCreate,
    ProductRowResponse,
    ProductRowUpdate,
    ReviewSummaryResponse,
)
from backend.app.services.pricing_service import (
    calculate_sale_price,
    compute_line_pricing,
    round_currency,
)
from backend.app.services.validation_service import (
    recalculate_purchase_price,
    validate_product_row,
)

logger = logging.getLogger("invoice_automation.review")
router = APIRouter(prefix="/invoices", tags=["Review"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_invoice_or_404(invoice_id: str, db: Session) -> Invoice:
    invoice = db.query(Invoice).filter_by(id=invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice


def _get_row_or_404(row_id: str, invoice_id: str, db: Session) -> ProductRow:
    row = db.query(ProductRow).filter_by(id=row_id, invoice_id=invoice_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product row not found")
    return row


def _run_validation(row: ProductRow) -> tuple[dict, list]:
    """Run field-level validation and update the row's validation_warnings in place."""
    statuses, warnings = validate_product_row(
        product_name=row.product_name,
        hsn_sac=row.hsn_sac,
        raw_quantity=row.raw_quantity,
        unit=row.unit,
        purchase_price=row.purchase_price,
        gst_rate=row.gst_rate,
        raw_taxable_amount=row.raw_taxable_amount,
        raw_net_amount=row.raw_net_amount,
        tax_treatment=row.tax_treatment,
        gst_included_in_amount=bool(row.gst_included_in_amount),
        purchase_price_source=row.purchase_price_source,
        brand=row.brand,
        group_name=row.group_name,
        sale_price=row.sale_price,
        row_type=row.type,
    )
    row.validation_warnings = warnings
    return statuses, warnings


# ---------------------------------------------------------------------------
# PATCH — update a product row
# ---------------------------------------------------------------------------

@router.patch(
    "/{invoice_id}/products/{row_id}",
    response_model=ProductRowResponse,
    summary="Update (correct) a product row field",
)
def update_product_row(
    invoice_id: str,
    row_id: str,
    payload: ProductRowUpdate,
    db: Session = Depends(get_db),
):
    """Apply partial corrections to an extracted product row.

    - Only modifies fields present in the payload.
    - NEVER overwrites raw_* audit fields.
    - Recalculates purchase_price when raw_quantity or raw_taxable_amount changes.
    - Sets is_manually_edited = True.
    - Re-runs field validation and updates validation_warnings.
    """
    _get_invoice_or_404(invoice_id, db)
    row = _get_row_or_404(row_id, invoice_id, db)

    # Optimistic concurrency conflict check (Step 5: Multi-user protection)
    if payload.expected_updated_at and row.updated_at:
        row_time = row.updated_at.replace(tzinfo=timezone.utc) if row.updated_at.tzinfo is None else row.updated_at
        exp_time = payload.expected_updated_at.replace(tzinfo=timezone.utc) if payload.expected_updated_at.tzinfo is None else payload.expected_updated_at
        if (row_time - exp_time).total_seconds() > 0.05:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Conflict detected: This line item was modified by another operator. Please refresh before saving.",
            )

    update_data = payload.model_dump(exclude_unset=True)

    # Apply each editable field (guard: never overwrite raw_ columns unless explicitly corrected)
    allowed_fields = {
        "product_name", "hsn_sac", "unit", "purchase_price", "gst_rate",
        "brand", "group_name", "sale_price", "type", "item_code", "print_name",
        "cess_rate", "description", "tax_treatment",
    }

    recalculate_requested = bool(update_data.pop("recalculate_prices", False))
    explicit_pp = "purchase_price" in update_data
    explicit_sp = "sale_price" in update_data
    calc_inputs_changed = bool(
        {"raw_quantity", "raw_taxable_amount", "raw_net_amount", "gst_rate", "tax_treatment"} & set(update_data.keys())
    )

    for field, value in update_data.items():
        if field == "raw_quantity":
            row.raw_quantity = value
        elif field == "raw_taxable_amount":
            row.raw_taxable_amount = value
        elif field == "raw_net_amount":
            row.raw_net_amount = value
        elif field == "tax_treatment":
            row.tax_treatment = value
            row.gst_included_in_amount = (value == "net_incl_gst")
        elif field in allowed_fields:
            setattr(row, field, value)

    # Track manual overrides accurately without overwriting them silently
    if explicit_pp and not recalculate_requested:
        if row.purchase_price is not None:
            row.purchase_price = round_currency(row.purchase_price)
            row.purchase_price_source = "manual"
        else:
            row.purchase_price_source = "missing"
        # Update auto-calculated sale_price only if operator has NOT manually overridden sale_price
        if not explicit_sp and row.sale_price_source != "manual":
            if row.purchase_price is not None and row.purchase_price >= 0:
                row.sale_price = calculate_sale_price(row.purchase_price)
                row.sale_price_source = "auto_calculated"
            else:
                row.sale_price = None
                row.sale_price_source = "missing"

        if not calc_inputs_changed:
            if row.purchase_price is not None and row.gst_rate is not None:
                row.pricing_confidence = "confident"
            row.pricing_breakdown = {
                "formula": "Manual Purchase Price",
                "tax_treatment": row.tax_treatment or ("net_incl_gst" if row.gst_included_in_amount else "taxable_excl_gst"),
                "gst_included_in_amount": bool(row.gst_included_in_amount),
                "taxable_amount": row.raw_taxable_amount,
                "net_amount": row.raw_net_amount,
                "gst_rate": row.gst_rate,
                "quantity": row.raw_quantity,
                "purchase_price": row.purchase_price,
                "sale_markup_percent": 20.0,
                "sale_price": row.sale_price,
                "notes": (
                    f"Operator verified Purchase Price = ₹{row.purchase_price:.2f}"
                    if row.purchase_price is not None
                    else "Purchase Price cleared by operator."
                ),
            }

    if explicit_sp and not recalculate_requested:
        if row.sale_price is not None:
            row.sale_price = round_currency(row.sale_price)
            row.sale_price_source = "manual"
        else:
            row.sale_price = None
            row.sale_price_source = "missing"

    # Recompute formula pricing when inputs change or explicit recalculation is requested
    if calc_inputs_changed or recalculate_requested:
        pricing = compute_line_pricing(
            quantity=row.raw_quantity,
            taxable_amount=row.raw_taxable_amount,
            net_amount=row.raw_net_amount,
            gst_rate=row.gst_rate,
            tax_treatment=row.tax_treatment,
            gst_included_in_amount=bool(row.gst_included_in_amount),
            gst_confidence="confident" if row.gst_rate is not None else "missing",
        )
        row.tax_treatment = pricing.tax_treatment
        row.gst_included_in_amount = pricing.gst_included_in_amount
        row.pricing_confidence = pricing.pricing_confidence
        row.pricing_breakdown = pricing.breakdown

        # Update Purchase Price unless manually overridden (or reset via recalculate_prices)
        if not explicit_pp and (recalculate_requested or row.purchase_price_source != "manual"):
            row.purchase_price = pricing.purchase_price
            row.purchase_price_source = pricing.purchase_price_source

        # Update Sale Price unless manually overridden (or reset via recalculate_prices)
        if not explicit_sp and (recalculate_requested or row.sale_price_source != "manual"):
            if row.purchase_price_source == "manual" and row.purchase_price is not None:
                row.sale_price = calculate_sale_price(row.purchase_price)
                row.sale_price_source = "auto_calculated" if row.sale_price is not None else "missing"
            else:
                row.sale_price = pricing.sale_price
                row.sale_price_source = pricing.sale_price_source

    row.is_manually_edited = True
    row.updated_at = datetime.now(timezone.utc)

    # Re-validate
    _run_validation(row)

    # If row was previously approved, reopen it on significant edit
    significant_fields = {
        "product_name", "hsn_sac", "raw_quantity", "unit",
        "purchase_price", "sale_price", "gst_rate",
        "raw_taxable_amount", "raw_net_amount", "tax_treatment",
    }
    if row.is_approved and bool(significant_fields & set(update_data.keys())):
        row.is_approved = False
        row.approved_at = None
        row.approved_by = None
        row.review_status = "needs_review"
        logger.info("Row %s reopened due to field edit after approval.", row_id)

    db.commit()
    db.refresh(row)
    logger.info("Updated row %s (invoice %s), fields: %s", row_id, invoice_id, list(update_data.keys()))
    return ProductRowResponse.model_validate(row)


# ---------------------------------------------------------------------------
# POST — approve a row
# ---------------------------------------------------------------------------

@router.post(
    "/{invoice_id}/products/{row_id}/approve",
    response_model=ProductRowResponse,
    summary="Approve a product row for export",
)
def approve_product_row(
    invoice_id: str,
    row_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
):
    """Mark a product row as approved for export.

    Blocks approval if mandatory fields (product_name, hsn_sac, qty, unit,
    purchase_price, gst_rate, brand, group_name, sale_price) are missing or invalid.
    """
    _get_invoice_or_404(invoice_id, db)
    row = _get_row_or_404(row_id, invoice_id, db)

    statuses, warnings = _run_validation(row)

    # Hard-block statuses: cannot approve if any mandatory field is missing/invalid
    blocking_fields = {
        "type", "product_name", "hsn_sac", "raw_quantity", "unit",
        "purchase_price", "gst_rate", "brand", "group_name", "sale_price",
    }
    blocked = {
        f: statuses[f]
        for f in blocking_fields
        if statuses.get(f) in ("missing", "invalid")
    }

    if blocked:
        db.commit()  # persist refreshed validation_warnings
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Cannot approve row: mandatory fields are missing or invalid.",
                "blocked_fields": blocked,
                "warnings": warnings,
            },
        )

    row.is_approved = True
    row.approved_at = datetime.now(timezone.utc)
    row.approved_by = current_user.email
    row.review_status = "verified"
    row.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(row)
    logger.info("Row %s (invoice %s) approved.", row_id, invoice_id)
    return ProductRowResponse.model_validate(row)


# ---------------------------------------------------------------------------
# POST — reopen an approved row
# ---------------------------------------------------------------------------

@router.post(
    "/{invoice_id}/products/{row_id}/reopen",
    response_model=ProductRowResponse,
    summary="Reopen an approved product row for editing",
)
def reopen_product_row(
    invoice_id: str,
    row_id: str,
    db: Session = Depends(get_db),
):
    _get_invoice_or_404(invoice_id, db)
    row = _get_row_or_404(row_id, invoice_id, db)

    row.is_approved = False
    row.approved_at = None
    row.approved_by = None
    row.review_status = "needs_review"
    row.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(row)
    logger.info("Row %s (invoice %s) reopened.", row_id, invoice_id)
    return ProductRowResponse.model_validate(row)


# ---------------------------------------------------------------------------
# DELETE — remove a product row
# ---------------------------------------------------------------------------

@router.delete(
    "/{invoice_id}/products/{row_id}",
    summary="Delete an extracted or manually added product row",
)
def delete_product_row(
    invoice_id: str,
    row_id: str,
    db: Session = Depends(get_db),
):
    _get_invoice_or_404(invoice_id, db)
    row = _get_row_or_404(row_id, invoice_id, db)

    db.delete(row)
    db.commit()
    logger.info("Deleted row %s from invoice %s.", row_id, invoice_id)
    return {"deleted": True, "id": row_id, "invoice_id": invoice_id}


# ---------------------------------------------------------------------------
# POST — add a manual product row
# ---------------------------------------------------------------------------

@router.post(
    "/{invoice_id}/products",
    response_model=ProductRowResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a manually created product row to an invoice",
)
def add_manual_product_row(
    invoice_id: str,
    payload: ManualProductRowCreate,
    db: Session = Depends(get_db),
):
    """Create a new product row that was not extracted by OCR.

    - Assigns the next line_number after the last existing row.
    - Runs validation immediately.
    - Sets is_manually_edited = True.
    """
    _get_invoice_or_404(invoice_id, db)

    # Determine next line number
    last_row = (
        db.query(ProductRow)
        .filter_by(invoice_id=invoice_id)
        .order_by(ProductRow.line_number.desc())
        .first()
    )
    next_line = (last_row.line_number + 1) if last_row else 1

    # Compute GST-inclusive purchase price and 20% sale price if not manually supplied
    pricing = compute_line_pricing(
        quantity=payload.raw_quantity,
        taxable_amount=payload.raw_taxable_amount,
        net_amount=payload.raw_net_amount,
        gst_rate=payload.gst_rate,
        tax_treatment=payload.tax_treatment,
        gst_included_in_amount=(payload.tax_treatment == "net_incl_gst"),
        gst_confidence="confident" if payload.gst_rate is not None else "missing",
    )

    if payload.purchase_price is not None:
        purchase_price = round_currency(payload.purchase_price)
        pp_source = "manual"
    else:
        purchase_price = pricing.purchase_price
        pp_source = pricing.purchase_price_source

    if payload.sale_price is not None:
        sale_price = round_currency(payload.sale_price)
        sp_source = "manual"
    else:
        sale_price = calculate_sale_price(purchase_price) if purchase_price is not None else None
        sp_source = "auto_calculated" if sale_price is not None else "missing"

    row = ProductRow(
        invoice_id=invoice_id,
        page_number=payload.page_number,
        line_number=payload.line_number if payload.line_number is not None else next_line,
        type=payload.type,
        product_name=payload.product_name,
        hsn_sac=payload.hsn_sac,
        raw_quantity=payload.raw_quantity,
        unit=payload.unit,
        purchase_price=purchase_price,
        gst_rate=payload.gst_rate,
        raw_taxable_amount=payload.raw_taxable_amount,
        raw_net_amount=payload.raw_net_amount,
        tax_treatment=pricing.tax_treatment,
        gst_included_in_amount=pricing.gst_included_in_amount,
        purchase_price_source=pp_source,
        sale_price_source=sp_source,
        pricing_confidence="confident" if payload.purchase_price is not None else pricing.pricing_confidence,
        pricing_breakdown=pricing.breakdown,
        brand=payload.brand,
        group_name=payload.group_name,
        sale_price=sale_price,
        is_manually_edited=True,
        review_status="needs_review",
    )

    db.add(row)
    db.flush()  # get ID before validation

    _run_validation(row)
    db.commit()
    db.refresh(row)
    logger.info("Manual row %s added to invoice %s.", row.id, invoice_id)
    return ProductRowResponse.model_validate(row)


# ---------------------------------------------------------------------------
# GET — review summary
# ---------------------------------------------------------------------------

@router.get(
    "/{invoice_id}/review-summary",
    response_model=ReviewSummaryResponse,
    summary="Get review progress summary for an invoice",
)
def get_review_summary(
    invoice_id: str,
    db: Session = Depends(get_db),
):
    _get_invoice_or_404(invoice_id, db)

    rows = db.query(ProductRow).filter_by(invoice_id=invoice_id).all()
    total = len(rows)
    approved = sum(1 for r in rows if r.is_approved)
    pending = sum(1 for r in rows if r.review_status == "pending")
    needs_review = sum(1 for r in rows if r.review_status == "needs_review")

    # Count rows missing any mandatory field
    missing_mandatory = 0
    for r in rows:
        if not (r.brand and r.group_name and r.sale_price is not None):
            missing_mandatory += 1

    return ReviewSummaryResponse(
        invoice_id=invoice_id,
        total_rows=total,
        approved_rows=approved,
        pending_rows=pending,
        needs_review_rows=needs_review,
        missing_mandatory=missing_mandatory,
        all_approved=(total > 0 and approved == total),
    )


# ---------------------------------------------------------------------------
# POST — mark invoice reviewed / verified
# ---------------------------------------------------------------------------

@router.post(
    "/{invoice_id}/mark-reviewed",
    response_model=dict,
    summary="Mark an invoice as needs_review or verified",
)
def mark_invoice_reviewed(
    invoice_id: str,
    db: Session = Depends(get_db),
):
    """Toggle invoice status between 'needs_review' and 'verified'.

    Sets status to 'verified' only if all rows are approved.
    Otherwise sets 'needs_review'.
    """
    invoice = _get_invoice_or_404(invoice_id, db)
    rows = db.query(ProductRow).filter_by(invoice_id=invoice_id).all()

    all_approved = rows and all(r.is_approved for r in rows)
    if all_approved:
        invoice.processing_status = "verified"
        new_status = "verified"
    else:
        invoice.processing_status = "needs_review"
        new_status = "needs_review"

    invoice.updated_at = datetime.now(timezone.utc)
    db.commit()
    logger.info("Invoice %s marked as '%s'.", invoice_id, new_status)
    return {
        "invoice_id": invoice_id,
        "processing_status": new_status,
        "total_rows": len(rows),
        "approved_rows": sum(1 for r in rows if r.is_approved),
    }

