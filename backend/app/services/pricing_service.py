"""Centralized GST-inclusive Purchase Price and 20% markup Sale Price calculation service.

Enforces consistent financial rounding (2 decimal places, ROUND_HALF_UP),
explicit tax-treatment interpretation, and zero assumption/fabrication when tax
information is missing or ambiguous.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

SALE_MARKUP_RATE = Decimal("0.20")
SALE_MARKUP_MULTIPLIER = Decimal("1.20")
ALLOWED_TAX_TREATMENTS = {"taxable_excl_gst", "net_incl_gst", "ambiguous"}


def round_currency(value: float | Decimal | int) -> float:
    """Round a monetary amount to 2 decimal places using standard half-up rounding."""
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _to_decimal(value: Optional[float | int | Decimal]) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def calculate_sale_price(purchase_price: Optional[float]) -> Optional[float]:
    """Calculate Sale Price with approved 20% markup over GST-inclusive Purchase Price.

    Returns None if purchase_price is None or negative.
    """
    pp_dec = _to_decimal(purchase_price)
    if pp_dec is None or pp_dec < Decimal("0"):
        return None
    return round_currency(pp_dec * SALE_MARKUP_MULTIPLIER)


@dataclass
class PricingResult:
    """Complete result of line-item GST-inclusive pricing & sale markup computation."""
    purchase_price: Optional[float] = None
    sale_price: Optional[float] = None
    tax_treatment: str = "taxable_excl_gst"  # taxable_excl_gst | net_incl_gst | ambiguous
    gst_included_in_amount: bool = False
    pricing_confidence: str = "missing"      # confident | uncertain | missing
    purchase_price_source: str = "missing"   # auto_calculated | uncertain | missing
    sale_price_source: str = "missing"       # auto_calculated | uncertain | missing
    warnings: List[str] = field(default_factory=list)
    breakdown: Dict[str, Any] = field(default_factory=dict)


def compute_line_pricing(
    *,
    quantity: Optional[float],
    taxable_amount: Optional[float] = None,
    net_amount: Optional[float] = None,
    gst_rate: Optional[float] = None,
    tax_treatment: Optional[str] = None,
    gst_included_in_amount: Optional[bool] = None,
    gst_confidence: Optional[str] = None,
) -> PricingResult:
    """Compute GST-inclusive Purchase Price and 20% markup Sale Price for a single product line.

    Rules:
    - Case 1/2/4 (taxable_excl_gst):
      Purchase Price = (Taxable Amount * (1 + GST Rate / 100)) / Quantity
    - Case 3 (net_incl_gst):
      Purchase Price = Net Amount / Quantity  (GST NOT added again)
    - Sale Price = Purchase Price * 1.20 (when reliable Purchase Price is established)
    - Ambiguous/missing GST rate, missing/zero quantity, or conflicting net vs taxable+GST:
      Never guesses or assumes 18%; returns None and flags for human review.
    """
    warnings: List[str] = []
    qty_dec = _to_decimal(quantity)
    taxable_dec = _to_decimal(taxable_amount)
    net_dec = _to_decimal(net_amount)
    gst_dec = _to_decimal(gst_rate)

    # Determine effective tax treatment basis
    is_net_inclusive = (
        tax_treatment == "net_incl_gst"
        or gst_included_in_amount is True
        or (net_dec is not None and net_dec > Decimal("0") and tax_treatment != "ambiguous")
    )

    if tax_treatment == "ambiguous":
        warnings.append("Tax treatment is ambiguous; manual pricing verification required.")
        return PricingResult(
            purchase_price=None,
            sale_price=None,
            tax_treatment="ambiguous",
            gst_included_in_amount=bool(gst_included_in_amount),
            pricing_confidence="uncertain",
            purchase_price_source="uncertain",
            sale_price_source="uncertain",
            warnings=warnings,
            breakdown={
                "formula": None,
                "tax_treatment": "ambiguous",
                "gst_included_in_amount": bool(gst_included_in_amount),
                "taxable_amount": round_currency(taxable_dec) if taxable_dec is not None else None,
                "net_amount": round_currency(net_dec) if net_dec is not None else None,
                "gst_rate": float(gst_dec) if gst_dec is not None else None,
                "quantity": float(qty_dec) if qty_dec is not None else None,
                "purchase_price": None,
                "sale_markup_percent": 20.0,
                "sale_price": None,
                "notes": "Ambiguous tax basis; verify invoice amount and GST rate manually.",
            },
        )

    # Guard against missing/zero/negative quantity
    if qty_dec is None or qty_dec <= Decimal("0"):
        msg = "Quantity is missing." if qty_dec is None else "Quantity must be greater than zero."
        warnings.append(f"{msg} Cannot compute unit Purchase Price.")
        effective_treatment = "net_incl_gst" if is_net_inclusive else "taxable_excl_gst"
        return PricingResult(
            purchase_price=None,
            sale_price=None,
            tax_treatment=effective_treatment,
            gst_included_in_amount=is_net_inclusive,
            pricing_confidence="missing" if qty_dec is None else "uncertain",
            purchase_price_source="missing" if qty_dec is None else "uncertain",
            sale_price_source="missing" if qty_dec is None else "uncertain",
            warnings=warnings,
            breakdown={
                "formula": None,
                "tax_treatment": effective_treatment,
                "gst_included_in_amount": is_net_inclusive,
                "taxable_amount": round_currency(taxable_dec) if taxable_dec is not None else None,
                "net_amount": round_currency(net_dec) if net_dec is not None else None,
                "gst_rate": float(gst_dec) if gst_dec is not None else None,
                "quantity": float(qty_dec) if qty_dec is not None else None,
                "purchase_price": None,
                "sale_markup_percent": 20.0,
                "sale_price": None,
                "notes": msg,
            },
        )

    # ------------------------------------------------------------------
    # Case 3: GST-inclusive Net Amount explicitly provided on product line
    # ------------------------------------------------------------------
    if is_net_inclusive:
        effective_net = net_dec if (net_dec is not None and net_dec > Decimal("0")) else taxable_dec
        if effective_net is None or effective_net <= Decimal("0"):
            warnings.append("GST-inclusive Net Amount is missing or non-positive.")
            return PricingResult(
                purchase_price=None,
                sale_price=None,
                tax_treatment="net_incl_gst",
                gst_included_in_amount=True,
                pricing_confidence="missing",
                purchase_price_source="missing",
                sale_price_source="missing",
                warnings=warnings,
                breakdown={
                    "formula": "Net Amount (Incl. GST) ÷ Quantity",
                    "tax_treatment": "net_incl_gst",
                    "gst_included_in_amount": True,
                    "taxable_amount": round_currency(taxable_dec) if taxable_dec is not None else None,
                    "net_amount": None,
                    "gst_rate": float(gst_dec) if gst_dec is not None else None,
                    "quantity": float(qty_dec),
                    "purchase_price": None,
                    "sale_markup_percent": 20.0,
                    "sale_price": None,
                    "notes": "GST-inclusive Net Amount is missing.",
                },
            )

        # Cross-check Net Amount against Taxable Amount + GST if both are present
        if (
            taxable_dec is not None
            and taxable_dec > Decimal("0")
            and gst_dec is not None
            and gst_dec >= Decimal("0")
            and net_dec is not None
            and net_dec > Decimal("0")
        ):
            expected_net = taxable_dec * (Decimal("1") + gst_dec / Decimal("100"))
            diff = abs(net_dec - expected_net)
            tolerance = max(Decimal("1.00"), expected_net * Decimal("0.02"))
            if diff > tolerance:
                warnings.append(
                    f"Net Amount (₹{round_currency(net_dec):.2f}) conflicts with "
                    f"Taxable + {float(gst_dec):g}% GST (₹{round_currency(expected_net):.2f}); "
                    "manual verification required."
                )
                return PricingResult(
                    purchase_price=None,
                    sale_price=None,
                    tax_treatment="ambiguous",
                    gst_included_in_amount=True,
                    pricing_confidence="uncertain",
                    purchase_price_source="uncertain",
                    sale_price_source="uncertain",
                    warnings=warnings,
                    breakdown={
                        "formula": "Net Amount (Incl. GST) ÷ Quantity",
                        "tax_treatment": "ambiguous",
                        "gst_included_in_amount": True,
                        "taxable_amount": round_currency(taxable_dec),
                        "net_amount": round_currency(net_dec),
                        "gst_rate": float(gst_dec),
                        "quantity": float(qty_dec),
                        "purchase_price": None,
                        "sale_markup_percent": 20.0,
                        "sale_price": None,
                        "notes": warnings[-1],
                    },
                )

        pp = round_currency(effective_net / qty_dec)
        sp = calculate_sale_price(pp)
        net_rounded = round_currency(effective_net)
        gst_label = f"{float(gst_dec):g}% GST" if gst_dec is not None else "GST"
        note = (
            f"Net Amount ₹{net_rounded:,.2f} already includes {gst_label} "
            f"→ ₹{net_rounded:,.2f} ÷ {float(qty_dec):g} = ₹{pp:.2f} (tax not added again)"
        )
        return PricingResult(
            purchase_price=pp,
            sale_price=sp,
            tax_treatment="net_incl_gst",
            gst_included_in_amount=True,
            pricing_confidence="confident",
            purchase_price_source="auto_calculated",
            sale_price_source="auto_calculated",
            warnings=[],
            breakdown={
                "formula": "Net Amount (Incl. GST) ÷ Quantity",
                "tax_treatment": "net_incl_gst",
                "gst_included_in_amount": True,
                "taxable_amount": round_currency(taxable_dec) if taxable_dec is not None else None,
                "net_amount": net_rounded,
                "gst_rate": float(gst_dec) if gst_dec is not None else None,
                "quantity": float(qty_dec),
                "purchase_price": pp,
                "sale_markup_percent": 20.0,
                "sale_price": sp,
                "notes": note,
            },
        )

    # ------------------------------------------------------------------
    # Cases 1, 2, 4: Taxable amount excludes GST -> apply line GST rate
    # ------------------------------------------------------------------
    if taxable_dec is None or taxable_dec <= Decimal("0"):
        warnings.append("Taxable amount is missing or non-positive; cannot compute Purchase Price.")
        return PricingResult(
            purchase_price=None,
            sale_price=None,
            tax_treatment="taxable_excl_gst",
            gst_included_in_amount=False,
            pricing_confidence="missing",
            purchase_price_source="missing",
            sale_price_source="missing",
            warnings=warnings,
            breakdown={
                "formula": "(Taxable Amount × (1 + GST Rate / 100)) ÷ Quantity",
                "tax_treatment": "taxable_excl_gst",
                "gst_included_in_amount": False,
                "taxable_amount": None,
                "net_amount": None,
                "gst_rate": float(gst_dec) if gst_dec is not None else None,
                "quantity": float(qty_dec),
                "purchase_price": None,
                "sale_markup_percent": 20.0,
                "sale_price": None,
                "notes": "Taxable amount is missing.",
            },
        )

    if gst_dec is None or gst_confidence == "uncertain" or gst_dec < Decimal("0") or gst_dec > Decimal("100"):
        reason = (
            "GST rate is missing or uncertain"
            if (gst_dec is None or gst_confidence == "uncertain")
            else f"GST rate ({float(gst_dec)}%) is out of valid bounds"
        )
        warnings.append(f"{reason}; cannot compute GST-inclusive Purchase Price (never assumes 18%).")
        return PricingResult(
            purchase_price=None,
            sale_price=None,
            tax_treatment="taxable_excl_gst",
            gst_included_in_amount=False,
            pricing_confidence="uncertain",
            purchase_price_source="uncertain",
            sale_price_source="uncertain",
            warnings=warnings,
            breakdown={
                "formula": "(Taxable Amount × (1 + GST Rate / 100)) ÷ Quantity",
                "tax_treatment": "taxable_excl_gst",
                "gst_included_in_amount": False,
                "taxable_amount": round_currency(taxable_dec),
                "net_amount": None,
                "gst_rate": float(gst_dec) if gst_dec is not None else None,
                "quantity": float(qty_dec),
                "purchase_price": None,
                "sale_markup_percent": 20.0,
                "sale_price": None,
                "notes": warnings[-1],
            },
        )

    gst_multiplier = Decimal("1") + (gst_dec / Decimal("100"))
    inclusive_total = taxable_dec * gst_multiplier
    pp = round_currency(inclusive_total / qty_dec)
    sp = calculate_sale_price(pp)
    taxable_rounded = round_currency(taxable_dec)
    inclusive_rounded = round_currency(inclusive_total)

    note = (
        f"(₹{taxable_rounded:,.2f} + {float(gst_dec):g}% GST = ₹{inclusive_rounded:,.2f}) "
        f"÷ {float(qty_dec):g} = ₹{pp:.2f}"
    )
    return PricingResult(
        purchase_price=pp,
        sale_price=sp,
        tax_treatment="taxable_excl_gst",
        gst_included_in_amount=False,
        pricing_confidence="confident",
        purchase_price_source="auto_calculated",
        sale_price_source="auto_calculated",
        warnings=[],
        breakdown={
            "formula": "(Taxable Amount × (1 + GST Rate / 100)) ÷ Quantity",
            "tax_treatment": "taxable_excl_gst",
            "gst_included_in_amount": False,
            "taxable_amount": taxable_rounded,
            "net_amount": inclusive_rounded,
            "gst_rate": float(gst_dec),
            "quantity": float(qty_dec),
            "purchase_price": pp,
            "sale_markup_percent": 20.0,
            "sale_price": sp,
            "notes": note,
        },
    )
