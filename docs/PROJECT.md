# Project — Supplier Invoice to Excel Automation

## Objective
Build a working web application that reduces manual entry of supplier tax-invoice product details. Users upload scanned supplier PDFs; the application extracts and structures available data; a human reviews/corrects/approves it; and approved product rows are exported into the supplied 29-column Excel template.

This is an operational workflow, not an OCR demo or static dashboard.

## Workflow
1. Upload one or more scanned supplier PDF invoices.
2. Persist the original PDFs.
3. Process single-page and multipage invoices using OCR/document extraction.
4. Normalize different supplier layouts.
5. Map available values into the 29-column Excel template.
6. Highlight missing, uncertain, or inconsistent fields.
7. Allow human correction and manual entry.
8. Require approval before export.
9. Export selected approved product rows together in one workbook: one row per product line, exactly 29 columns.

## Expected workload
Approximately 2 invoices/day or 60/month, with variation. Support batch uploads and multipage invoices.

## Source references
The project specification identifies:
- `IMG_20261104_0002_NEW.pdf`: sample supplier tax invoices from different suppliers/layouts.
- `Product_Master_Data.xlsx`: authoritative Excel output template.

Use the actual source documents when available. The workbook's real headers, order, formatting, and data types take precedence over a textual recreation.

## Suppliers named in the source specification
Krishna Enterprises; Shree Vari Enterprises; Raj Engineers & Suppliers; Ganesh Enterprises; Wood India Trading Company; Shreenathji Apex. Do not assume these are the only suppliers.

## Product principles
Accuracy, traceability, and human control take priority over automatic completion. Never guess missing invoice values. Preserve source documents and raw OCR output. Associate each extracted product row with its source invoice.
