# Decision Log

Record business/technical decisions with date, rationale, alternatives, and approval status.

## Confirmed business decisions
- **No product matching:** Do not match extracted rows against the 992 existing product records; the workbook is a template/reference, not a matching dataset.
- **Brand:** Manual user entry.
- **Group:** Manual user entry.
- **Sale Price:** Manual user entry; no assumed markup.
- **Human approval:** Required before export.
- **GST:** Combine CGST and SGST percentages; use IGST percentage directly; flag unclear rates.
- **Excel:** Exactly the supplied 29-column template; no extra invoice metadata columns.

## Technical decisions
No specific framework, storage, OCR, database, queue, or hosting provider is approved by this document. Inspect the existing repository and propose options with trade-offs before changing architecture or introducing paid services.
