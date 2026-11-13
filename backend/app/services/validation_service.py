"""Validation service for extracted product rows.

Implements field-level validation separate from OCR confidence scores.
Returns GREEN / YELLOW / RED status per field based on business rules.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

VALID_GST_RATES = {0.0, 5.0, 12.0, 18.0, 28.0}
VALID_ROW_TYPES = {"Product", "Service"}
_HSN_RE = re.compile(r"^\d{4,8}$")


def _status(value: Any, check: bool, uncertain: bool = False) -> str:
    """Return 'valid', 'uncertain', or 'missing'/'invalid' depending on checks."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return "missing"
    if not check:
        return "invalid"
    if uncertain:
        return "uncertain"
    return "valid"


def validate_product_row(
    *,
    product_name: Optional[str],
    hsn_sac: Optional[str],
    raw_quantity: Optional[float],
    unit: Optional[str],
    purchase_price: Optional[float],
    gst_rate: Optional[float],
    raw_taxable_amount: Optional[float],
    brand: Optional[str] = None,
    group_name: Optional[str] = None,
    sale_price: Optional[float] = None,
    row_type: Optional[str] = "Product",
) -> Tuple[Dict[str, str], List[str]]:
    """Validate all product row fields.

    Returns:
        (field_statuses, warnings) where field_statuses maps each field name to
        'valid' | 'uncertain' | 'missing' | 'invalid', and warnings is a list of
        human-readable messages.
    """
    statuses: Dict[str, str] = {}
    warnings: List[str] = []

    # --- Product Name ---
    statuses["product_name"] = _status(
        product_name,
        isinstance(product_name, str) and len(product_name.strip()) >= 2,
    )
    if statuses["product_name"] != "valid":
        warnings.append("Product name is missing or too short.")

    # --- HSN / SAC ---
    hsn_clean = (hsn_sac or "").strip()
    if not hsn_clean:
        statuses["hsn_sac"] = "missing"
        warnings.append("HSN/SAC is missing.")
    elif _HSN_RE.match(hsn_clean):
        statuses["hsn_sac"] = "valid"
    else:
        statuses["hsn_sac"] = "invalid"
        warnings.append(f"HSN/SAC '{hsn_sac}' must be 4–8 digits.")

    # --- Quantity ---
    if raw_quantity is None:
        statuses["raw_quantity"] = "missing"
        warnings.append("Quantity is missing.")
    elif raw_quantity <= 0:
        statuses["raw_quantity"] = "invalid"
        warnings.append("Quantity must be a positive number.")
    else:
        statuses["raw_quantity"] = "valid"

    # --- Unit ---
    statuses["unit"] = _status(unit, isinstance(unit, str) and len(unit.strip()) >= 1)
    if statuses["unit"] != "valid":
        warnings.append("Unit of measurement is missing.")

    # --- GST Rate ---
    if gst_rate is None:
        statuses["gst_rate"] = "missing"
        warnings.append("GST rate is missing.")
    elif gst_rate not in VALID_GST_RATES:
        statuses["gst_rate"] = "invalid"
        warnings.append(f"GST rate {gst_rate}% is not a standard slab (0/5/12/18/28).")
    else:
        statuses["gst_rate"] = "valid"

    # --- Raw Taxable Amount ---
    if raw_taxable_amount is None:
        statuses["raw_taxable_amount"] = "missing"
        warnings.append("Taxable amount is missing.")
    elif raw_taxable_amount <= 0:
        statuses["raw_taxable_amount"] = "invalid"
        warnings.append("Taxable amount must be positive.")
    else:
        statuses["raw_taxable_amount"] = "valid"

    # --- Purchase Price ---
    # Must equal taxable_amount / quantity if both present, within rounding tolerance
    if purchase_price is None:
        statuses["purchase_price"] = "missing"
        warnings.append("Purchase price is missing.")
    elif purchase_price < 0:
        statuses["purchase_price"] = "invalid"
        warnings.append("Purchase price cannot be negative.")
    else:
        # Cross-check against taxable/qty formula
        if (
            raw_taxable_amount is not None
            and raw_quantity is not None
            and raw_quantity > 0
        ):
            expected = raw_taxable_amount / raw_quantity
            diff_pct = abs(purchase_price - expected) / max(expected, 0.01) * 100
            if diff_pct < 2.0:
                statuses["purchase_price"] = "valid"
            elif diff_pct < 10.0:
                statuses["purchase_price"] = "uncertain"
                warnings.append(
                    f"Purchase price {purchase_price:.2f} differs from "
                    f"taxable/qty={expected:.2f} by {diff_pct:.1f}%."
                )
            else:
                statuses["purchase_price"] = "invalid"
                warnings.append(
                    f"Purchase price {purchase_price:.2f} significantly differs from "
                    f"taxable/qty={expected:.2f} ({diff_pct:.1f}% gap)."
                )
        else:
            # Cannot cross-check — flag uncertain
            statuses["purchase_price"] = "uncertain"
            warnings.append(
                "Purchase price cannot be verified (qty or taxable amount missing)."
            )

    # --- Type (Col 1: Product / Service) ---
    clean_type = (row_type or "").strip()
    if not clean_type:
        statuses["type"] = "missing"
        warnings.append("Type (Product / Service) is missing.")
    elif clean_type not in VALID_ROW_TYPES:
        statuses["type"] = "invalid"
        warnings.append(f"Type '{row_type}' must be 'Product' or 'Service' (do not confuse with Col X Category).")
    else:
        statuses["type"] = "valid"

    # --- Manual-entry mandatory fields (always YELLOW if missing at export time) ---
    statuses["brand"] = "valid" if (brand and brand.strip()) else "missing"
    if statuses["brand"] == "missing":
        warnings.append("Brand is required (manual entry).")

    statuses["group_name"] = "valid" if (group_name and group_name.strip()) else "missing"
    if statuses["group_name"] == "missing":
        warnings.append("Group is required (manual entry).")

    statuses["sale_price"] = "valid" if (sale_price is not None and sale_price >= 0) else "missing"
    if statuses["sale_price"] == "missing":
        warnings.append("Sale Price is required (manual entry).")

    return statuses, warnings


def recalculate_purchase_price(
    raw_taxable_amount: Optional[float],
    raw_quantity: Optional[float],
) -> Optional[float]:
    """Recalculate purchase price from taxable amount and quantity.

    Returns None if either value is unavailable or quantity is zero.
    Never fabricates a value.
    """
    if raw_taxable_amount is None or raw_quantity is None or raw_quantity <= 0:
        return None
    return round(raw_taxable_amount / raw_quantity, 4)


def normalize_gst(
    cgst: Optional[float] = None,
    sgst: Optional[float] = None,
    igst: Optional[float] = None,
    total_gst: Optional[float] = None,
) -> Optional[float]:
    """Normalize split GST components into a single combined percentage.

    Rules:
        - CGST + SGST → combined (avoids double-counting both same slabs)
        - IGST → direct rate
        - explicit total → direct rate
        - Returns None if unable to determine

    Does NOT snap to nearest slab — validation handles that.
    """
    if total_gst is not None and total_gst >= 0:
        return round(total_gst, 2)
    if igst is not None and igst >= 0:
        return round(igst, 2)
    if cgst is not None and sgst is not None:
        combined = round(cgst + sgst, 2)
        return combined
    if cgst is not None:
        # Only CGST present — might mean total is 2× (incomplete data)
        return None
    if sgst is not None:
        return None
    return None

