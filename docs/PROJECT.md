# Project — Unified Invoice Automation Platform (Product & Store Extraction)

## Objective
Build and maintain a production web application for **Sri Jain Plywoods & Glasses** that automates the extraction, verification, and Excel export of both:
1. **Product Line Items**: Extracted from supplier tax invoices and exported to the authoritative 29-column `Product_Master_Data.xlsx` (`Item Import` sheet).
2. **Store / Supplier Master Details**: Extracted from supplier tax invoices, deduplicated per unique supplier entity, and exported to the authoritative 18-column `cust.xlsx` (`Client Import` sheet).

This is a unified operational application supporting two independent data pipelines sharing the same document ingestion, PDF storage, and OCR infrastructure.

## Core Workflows

### 1. Ingestion & Shared OCR (Common Pipeline)
1. Upload one or more scanned supplier PDF invoices (batch & multi-page support).
2. Persist original PDFs securely in local storage with SHA-256 deduplication and PyMuPDF binary integrity checks.
3. Process documents using native offline Tesseract 5.5.4 + PyMuPDF hybrid OCR.
4. Extract raw text, header metadata, line items, tax breakdowns, and supplier/buyer entity blocks.

### 2. Product Details Extraction Track
1. Parse line items, HSN/SAC codes, quantities, units, taxable amounts, and evidence-based GST rates.
2. Calculate GST-inclusive unit purchase price (`(taxable × (1 + gst/100)) ÷ qty` or `net_amount ÷ qty` when net already includes GST) and auto-populate `Sale Price` at 20% markup (`Purchase Price × 1.20`).
3. Side-by-side human review workspace with interactive PDF page jumping, calculation breakdown, and manual override preservation.
4. Enforce mandatory manual enrichment for `Brand` and `Group` (and review of flagged uncertain pricing).
5. Require explicit human approval per line item.
6. Export approved rows into the exact 29-column template (`Item Import`).

### 3. Store Details Extraction Track (New Module)
1. Extract supplier entity details: business name, address lines, city, state, country, PIN code, email, phone/mobile numbers, PAN, GSTIN, document type, and invoice document number.
2. **Supplier Identification Rule**: Always extract the issuing **supplier**; never extract our client **Sri Jain Plywoods & Glasses** (buyer).
3. **Unique Store Resolution & Deduplication**:
   - One supplier can have dozens of products across multiple invoices.
   - Extract store details **once per unique supplier**, not once per product or invoice.
   - Deduplicate across invoices by GSTIN (15 chars, primary key), PAN (10 chars, secondary), and normalized legal/trade name.
   - Re-uploading invoices from an already existing supplier updates or links to the existing store profile without creating duplicate records.
4. **Document Fields**: Document Type and Document No. reflect the invoice type (e.g. "Tax Invoice") and invoice number.
5. **No Fabrication**: Leave missing fields blank, except Country defaults to `India` when absent; record whether Country was extracted or defaulted. Never invent contact numbers, dates of birth, or credit limits.
6. **Independent Review & Approval**: Dedicated Store Review workspace to verify supplier details and enter missing required data. Mobile No is optional and may be added during review or after export by reopening the approved Store.
7. **Store Excel Export**: Export approved unique store records into the exact 18-column template (`cust.xlsx`, sheet `Client Import`).

## Expected Workload
- Approximately 2 invoices/day (~60/month), with seasonal variation.
- Support multi-page scanned PDFs (e.g., 10-page batches) and bulk multi-file uploads.

## Source Reference Documents
1. `reference/IMG_20261104_0002_NEW.pdf`: 10-page scanned supplier tax invoices from 7 distinct supplier entities (Krishna Woodlam, Krishna Enterprises, Shree Vari Enterprises, Raj Engineers & Suppliers, Ganesh Enterprises, Wood India Trading Company, Shreenathji Apex Pvt Ltd).
2. `reference/Product_Master_Data.xlsx`: Authoritative Product Master Data template (sheet `Item Import`, exactly 29 columns A–AC).
3. `reference/cust.xlsx`: Authoritative Store Master Data template (sheet `Client Import`, exactly 18 columns A–R).

## Product Principles
- **Accuracy & Traceability**: Raw OCR output and source document associations are permanently retained.
- **Strict Separation of Pipelines**: Product line items and store entities have independent review, approval, and export cycles.
- **Human Authority**: Human approval is required before exporting either product rows or store records.
- **Zero Fabrication**: Never guess or synthesize unverified values.
- **Preservation of Existing Features**: Adding Store Details must never modify or regress working Product Details functionality.
