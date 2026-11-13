# Business Requirements

## Problem and outcome
The client manually reads supplier tax invoices and enters product details into existing business software. The application should reduce repetitive data entry by extracting invoice data, structuring it, and allowing a person to verify it before Excel export.

## User workflow
Users must be able to upload one or more PDFs, view processing status, compare original invoice pages with extracted data, correct fields, enter missing information, approve product rows, and export approved rows.

## Invoice-level metadata (store internally)
- Supplier name and GSTIN
- Invoice number and date
- Buyer name and GSTIN

Keep this metadata associated with product rows internally. Do not add it as extra columns to the 29-column product export.

## Product-level extraction when present
- Product description/name
- HSN/SAC
- Quantity
- Unit of measurement
- Original rate/list price
- Discount percentage, where available
- Net purchase amount/taxable line amount
- GST rate
- Cess rate, where available

Support multiple product rows and multipage invoices.

## Confirmed manual-entry decisions
- Brand: user enters manually.
- Group: user enters manually.
- Sale Price: user enters manually.
Do not infer these fields or calculate Sale Price using an assumed markup.

## Product matching restriction
Do not compare extracted products against the existing 992 product records in the sample workbook. Do not implement product matching or automatic duplicate matching.

## Review and approval
- Human approval is mandatory before export.
- Highlight the specific field needing attention.
- Preserve raw OCR output for audit.
- Allow edits to extracted fields, manual completion, and correction of descriptions, quantities, prices, and GST.
- Allow adding/removing incorrectly extracted rows.
- Support approval of individual product rows.

## Export
- One combined workbook can contain rows from multiple selected invoices.
- One row per product line.
- Exactly 29 columns using the supplied workbook's exact headers, order, formatting, and data types.
- No extra or missing columns.
- Numeric values must be numeric cells.
- Do not export unapproved rows or rows with incomplete mandatory fields.
- Do not add invoice metadata columns.

## Out of scope unless approved
HiTech import integration; matching against 992 existing products; automatic Brand/Group assignment; guessed Sale Price markup; invented defaults.
