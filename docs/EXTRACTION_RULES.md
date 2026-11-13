# OCR and Extraction Rules

## General
Supplier invoice layouts vary. Use document content, labels, table structure, and page context rather than fixed coordinates tied to one supplier. Support scanned PDFs, single/multipage files, multiple line items, and batch uploads.

## Invoice-level fields
Extract and retain internally: supplier name, supplier GSTIN, invoice number, invoice date, buyer name, buyer GSTIN. Keep each product row linked to its source invoice. Do not add these fields to the Excel export.

## Product-level fields
Extract when present and sufficiently clear: product description/name, HSN/SAC, quantity, unit, original rate/list price, discount percentage, net purchase/taxable line amount, GST rate, cess rate.

## Purchase Price
Target Purchase Price is the effective per-unit purchase price before GST. If discounted taxable line amount and quantity are clear, calculate:
`effective unit purchase price = taxable line amount / quantity`
Only calculate when unambiguous. Do not blindly copy list price if a distinct net purchase price is shown. Do not map supplier purchase discount to the client's Sale Discount field. Flag ambiguity for review.

## GST normalization
- CGST 9% + SGST 9% = GST 18%.
- IGST 18% = GST 18%.
- CGST 2.5% + SGST 2.5% = GST 5%.
- Direct GST 12% = GST 12%.

Normalize the percentage per product line using line details and tax summaries as appropriate. Never add tax amounts to percentages. If only a total tax amount is visible and the rate cannot be reliably established, flag it for manual verification. Do not guess.

## Cess
Extract the rate only when explicitly available. If absent, leave optional fields blank or flag for manual entry if the actual template requires it.

## Uncertainty and failure
Represent fields as confident, uncertain, or missing. Never fabricate a value. On OCR failure, preserve the PDF, show an actionable error, allow a genuine retry, and do not display fake product rows or mark the invoice processed.

## Reconciliation
Where sufficient data exists, compare line totals/tax totals with invoice totals. Flag discrepancies; do not silently alter values to force a match.
