import { ProductRow, ProductRowUpdate } from '../types';

export interface WorkingPricing {
  taxTreatment: string;
  gstIncludedInAmount: boolean;
  purchasePrice: number | null;
  salePrice: number | null;
  purchasePriceSource: string;
  salePriceSource: string;
  pricingConfidence: string;
  breakdown: NonNullable<ProductRow['pricing_breakdown']> | null;
}

export function roundCurrency(val: number): number {
  return Math.round((val + Number.EPSILON) * 100) / 100;
}

export function parseNumericInput(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const num = typeof value === 'number' ? value : parseFloat(String(value).trim());
  return Number.isFinite(num) ? num : null;
}

export function computeWorkingPricing(
  row: ProductRow,
  edits?: ProductRowUpdate
): WorkingPricing {
  const recalculate = edits?.recalculate_prices === true;

  const qty = parseNumericInput(
    edits?.raw_quantity !== undefined ? edits.raw_quantity : row.raw_quantity
  );
  const taxable = parseNumericInput(
    edits?.raw_taxable_amount !== undefined ? edits.raw_taxable_amount : row.raw_taxable_amount
  );
  const netAmt = parseNumericInput(
    edits?.raw_net_amount !== undefined ? edits.raw_net_amount : row.raw_net_amount
  );
  const gst = parseNumericInput(
    edits?.gst_rate !== undefined ? edits.gst_rate : row.gst_rate
  );

  const explicitTreatment =
    edits?.tax_treatment !== undefined ? edits.tax_treatment : row.tax_treatment;

  const gstIncludedInAmount =
    explicitTreatment === 'net_incl_gst'
      ? true
      : explicitTreatment === 'taxable_excl_gst' || explicitTreatment === 'ambiguous'
        ? false
        : Boolean(
            row.gst_included_in_amount ||
              (netAmt !== null && netAmt > 0 && (taxable === null || taxable <= 0))
          );

  const taxTreatment =
    explicitTreatment || (gstIncludedInAmount ? 'net_incl_gst' : 'taxable_excl_gst');

  const hasFormulaInputEdits = Boolean(
    edits &&
      (edits.raw_quantity !== undefined ||
        edits.raw_taxable_amount !== undefined ||
        edits.raw_net_amount !== undefined ||
        edits.gst_rate !== undefined ||
        edits.tax_treatment !== undefined ||
        recalculate)
  );

  // Formula-derived GST-inclusive Purchase Price
  let autoPP: number | null = null;
  if (taxTreatment !== 'ambiguous' && qty !== null && qty > 0) {
    if ((taxTreatment === 'net_incl_gst' || gstIncludedInAmount) && netAmt !== null && netAmt > 0) {
      autoPP = roundCurrency(netAmt / qty);
    } else if (taxable !== null && taxable > 0 && gst !== null && gst >= 0) {
      autoPP = roundCurrency((taxable * (1 + gst / 100)) / qty);
    }
  }

  // Effective Purchase Price (preserve manual override unless Reset to Auto)
  let purchasePrice: number | null;
  let purchasePriceSource: string;
  if (edits?.purchase_price !== undefined) {
    purchasePrice = parseNumericInput(edits.purchase_price);
    purchasePriceSource = purchasePrice !== null ? 'manual' : 'missing';
  } else if (!recalculate && row.purchase_price_source === 'manual') {
    purchasePrice = row.purchase_price ?? null;
    purchasePriceSource = 'manual';
  } else if (autoPP !== null) {
    purchasePrice = autoPP;
    purchasePriceSource = 'auto_calculated';
  } else if (!hasFormulaInputEdits && row.purchase_price !== null && row.purchase_price !== undefined) {
    purchasePrice = row.purchase_price;
    purchasePriceSource = row.purchase_price_source || 'auto_calculated';
  } else {
    purchasePrice = null;
    purchasePriceSource = taxTreatment === 'ambiguous' ? 'uncertain' : 'missing';
  }

  // Effective Sale Price (+20% markup unless manually overridden)
  let salePrice: number | null;
  let salePriceSource: string;
  if (edits?.sale_price !== undefined) {
    salePrice = parseNumericInput(edits.sale_price);
    salePriceSource = salePrice !== null ? 'manual' : 'missing';
  } else if (!recalculate && row.sale_price_source === 'manual') {
    salePrice = row.sale_price ?? null;
    salePriceSource = 'manual';
  } else if (purchasePrice !== null && purchasePrice >= 0) {
    salePrice = roundCurrency(purchasePrice * 1.2);
    salePriceSource = 'auto_calculated';
  } else {
    salePrice = null;
    salePriceSource = taxTreatment === 'ambiguous' ? 'uncertain' : 'missing';
  }

  // Effective pricing confidence
  let pricingConfidence: string;
  if (taxTreatment === 'ambiguous') {
    pricingConfidence = 'uncertain';
  } else if (autoPP !== null && (gstIncludedInAmount || (gst !== null && gst >= 0))) {
    pricingConfidence = 'confident';
  } else if (
    purchasePrice !== null &&
    purchasePrice >= 0 &&
    purchasePriceSource === 'manual' &&
    gst !== null &&
    gst >= 0
  ) {
    pricingConfidence = 'confident';
  } else if (!hasFormulaInputEdits && row.pricing_confidence) {
    pricingConfidence = row.pricing_confidence;
  } else {
    pricingConfidence = 'missing';
  }

  // Live calculation breakdown
  const canReuseSavedBreakdown =
    !hasFormulaInputEdits &&
    edits?.purchase_price === undefined &&
    edits?.sale_price === undefined &&
    row.pricing_breakdown !== null &&
    row.pricing_breakdown !== undefined &&
    row.purchase_price === purchasePrice;

  let breakdown: NonNullable<ProductRow['pricing_breakdown']> | null = null;
  if (canReuseSavedBreakdown) {
    breakdown = row.pricing_breakdown!;
  } else if (autoPP !== null && qty !== null && qty > 0) {
    if (gstIncludedInAmount && netAmt !== null) {
      breakdown = {
        formula: 'Net Amount ÷ Quantity',
        tax_treatment: taxTreatment,
        gst_included_in_amount: true,
        net_amount: roundCurrency(netAmt),
        gst_rate: gst ?? undefined,
        quantity: qty,
        purchase_price: autoPP,
        sale_markup_percent: 20,
        sale_price: roundCurrency(autoPP * 1.2),
        notes: `Net Amount (already incl. GST) ₹${roundCurrency(netAmt).toFixed(2)} ÷ Qty ${qty} = ₹${autoPP.toFixed(2)}`,
      };
    } else if (taxable !== null && gst !== null) {
      const multiplier = (1 + gst / 100).toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
      breakdown = {
        formula: '(Taxable Amount × (1 + GST% / 100)) ÷ Quantity',
        tax_treatment: taxTreatment,
        gst_included_in_amount: false,
        taxable_amount: roundCurrency(taxable),
        gst_rate: gst,
        quantity: qty,
        purchase_price: autoPP,
        sale_markup_percent: 20,
        sale_price: roundCurrency(autoPP * 1.2),
        notes: `(₹${roundCurrency(taxable).toFixed(2)} × ${multiplier}) ÷ Qty ${qty} = ₹${autoPP.toFixed(2)} (incl. ${gst}% GST)`,
      };
    }
  } else if (purchasePrice !== null && purchasePriceSource === 'manual') {
    breakdown = {
      formula: 'Manual Purchase Price',
      tax_treatment: taxTreatment,
      gst_included_in_amount: gstIncludedInAmount,
      gst_rate: gst ?? undefined,
      quantity: qty ?? undefined,
      purchase_price: purchasePrice,
      sale_markup_percent: 20,
      sale_price: salePrice ?? undefined,
      notes: `Manual Purchase Price: ₹${purchasePrice.toFixed(2)}`,
    };
  } else {
    breakdown = row.pricing_breakdown ?? null;
  }

  return {
    taxTreatment,
    gstIncludedInAmount,
    purchasePrice,
    salePrice,
    purchasePriceSource,
    salePriceSource,
    pricingConfidence,
    breakdown,
  };
}
