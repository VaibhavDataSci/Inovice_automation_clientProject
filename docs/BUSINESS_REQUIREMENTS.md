# Business Requirements — Product & Store Automation

## Business Context & Problem Statement
Our client, **Sri Jain Plywoods & Glasses**, receives paper and scanned tax invoices from multiple suppliers. They currently spend significant manual effort entering both:
1. Detailed product line-item information into inventory/ERP master data.
2. Supplier / store contact and tax details into their party/vendor database.

The application automates data ingestion from scanned supplier tax invoices, structures the information, and provides human review and verification before exporting into downstream software via two distinct Excel templates.

---

## Architecture of Two Independent Tracks

```
                        ┌───────────────────────────────┐
                        │   Supplier PDF Invoices       │
                        └──────────────┬────────────────┘
                                       │
                                       ▼
                        ┌───────────────────────────────┐
                        │   Shared Ingestion & OCR      │
                        │   (PDF Storage + Tesseract)   │
                        └──────────────┬────────────────┘
                                       │
                ┌──────────────────────┴──────────────────────┐
                ▼                                             ▼
┌──────────────────────────────┐              ┌──────────────────────────────┐
│   Track 1: Product Details   │              │   Track 2: Store Details     │
├──────────────────────────────┤              ├──────────────────────────────┤
│ • Line item parsing          │              │ • Supplier entity detection  │
│ • Taxable / Qty = Unit Price │              │ • Unique store deduplication │
│ • Combined GST rate %        │              │ • Address, GSTIN, PAN, Phone │
│ • Manual Brand, Group, Price │              │ • Document Type & No         │
│ • Row-by-row human review    │              │ • Store-level human review   │
│ • Export: Item Import        │              │ • Export: Client Import      │
│   (29 columns, Product_Master)              │   (18 columns, cust.xlsx)    │
└──────────────────────────────┘              └──────────────────────────────┘
```

Both tracks share the same upload interface, PDF storage, deduplication, and OCR extraction engine, but operate with **completely independent review, approval, and export workflows**.

---

## Track 1: Product Details Extraction Requirements (Operational Baseline)

1. **Extraction Fields**:
   - Product description / item name.
   - HSN/SAC code (numeric).
   - Quantity and unit of measurement.
   - Line taxable amount.
   - Combined GST rate (CGST+SGST or IGST) based strictly on invoice tax evidence.
   - Cess rate where present.
   - Effective unit purchase price calculated as $\text{taxable\_line\_amount} / \text{quantity}$.
2. **Confirmed Manual-Entry Decisions**:
   - `Brand`: User enters manually.
   - `Group`: User enters manually.
   - `Sale Price`: User enters manually.
   - No automatic markup or inferred defaults.
3. **Product Matching Restriction**:
   - Do NOT match or compare extracted products against the 992 existing sample records in `Product_Master_Data.xlsx`.
4. **Human Review & Approval**:
   - Human approval is mandatory before export.
   - Individual row-level approval gating blocking missing mandatory fields (`Type`, `Product Name`, `Purchase Price`, `Sale Price`, `Brand`, `Group`, `GST Rate`).
5. **Product Excel Export Contract**:
   - Authoritative template: `reference/Product_Master_Data.xlsx`.
   - Exact worksheet name: `Item Import`.
   - Exactly 29 columns (A through AC), preserving original headers, multi-line labels, formatting, and numeric data types.
   - Sample records (rows 2–993) completely excluded.
   - Multiple invoices can be combined into one export workbook.
   - Zero invoice metadata columns injected into this export.

---

## Track 2: Store Details Extraction Requirements (New Specification)

1. **Supplier vs. Buyer Identification Rule**:
   - **Extract the supplier issuing the invoice**, NOT Sri Jain Plywoods & Glasses.
   - **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`) is ALWAYS the buyer. Client details must never be extracted as the store.
   - Recognize supplier details from the header/consignor area, distinct from "Billed To" / "Consignee" / "Buyer" blocks.

2. **Extracted Store Fields**:
   - **Full Name** (Max 50 Chars): Supplier legal / trade name.
   - **Address** (Max 200 Chars): Registered office / dispatch address.
   - **City** (Max 50 Chars): Extracted from address lines or PIN directory.
   - **State** (Max 50 Chars): Extracted or mapped from GSTIN state code (e.g., `33` $\rightarrow$ `Tamil Nadu`).
   - **Country** (Max 50 Chars): Default `India` for domestic GSTIN suppliers.
   - **PIN** (Max 6 Chars, Numeric): 6-digit postal code.
   - **Email ID** (Max 50 Chars): Supplier contact email if present.
   - **Phone No** (Max 12 Chars, Numeric): Landline telephone number.
   - **Mobile No** (Max 10 Chars, Numeric): 10-digit mobile number.
   - **PAN No.** (Max 10 Chars): Derived directly from characters 3–12 of the 15-character GSTIN (`GSTIN[2:12]`) or extracted directly.
   - **GSTIN** (Max 15 Chars): Supplier's 15-character GSTIN.
   - **Document Type** (Max 50 Chars): Invoice document type (e.g. `Tax Invoice`).
   - **Document No.** (Max 20 Chars): Invoice number.
   - **Date of Birth / Anniversary Date**: Blank for commercial entities (never fabricate).
   - **Opening Balance / Credit Allowed / Credit Limit**: Leave blank unless manually entered.

3. **Unique Store Resolution & Deduplication (Critical)**:
   - **One supplier, multiple products**: A supplier invoice may contain 1 to 50+ products, but store details must be extracted **only once per unique supplier**, not once per product.
   - **One supplier, multiple invoices**: Multiple invoices received from the same supplier across different days/months must **NOT create duplicate store records**.
   - **Deduplication Resolution Hierarchy**:
     1. Primary: Match by 15-character `GSTIN`.
     2. Secondary: Match by 10-character `PAN` (derived from GSTIN or extracted).
     3. Tertiary: Match by normalized business name (case-insensitive, whitespace-trimmed, punctuation-stripped).
   - When a new invoice arrives for an already existing store:
     - Associate the invoice to the existing store entity.
     - If the existing store has verified details, do not overwrite them with inferior OCR scans.
     - Allow the user to update the latest Document No. and Date.

4. **Zero Fabrication Policy**:
   - Leave unavailable information blank. Never fabricate phone numbers, email addresses, or default values.
   - The Excel template marks `Mobile No*` as mandatory. If the physical invoice lacks a mobile number, the field must remain blank in extraction, flagged during review, and entered manually by the operator before approval/export.

5. **Independent Store Review & Approval**:
   - Store records have their own dedicated review workspace and approval lifecycle (`pending`, `reviewed`, `approved`).
   - Approving a store record does not depend on approving product rows, and approving product rows does not depend on approving the store record.
   - Mandatory fields required for store approval: `Full Name`, `Address`, `State`, `Country`, `Mobile No`.

6. **Store Excel Export Contract**:
   - Authoritative template: `reference/cust.xlsx`.
   - Exact worksheet name: `Client Import`.
   - Exactly 18 columns (A through R), preserving exact headers, line breaks, character constraints, and column widths.
   - Only approved, non-duplicate store records are exported.
   - Each unique supplier appears exactly once in the export workbook.

---

## Out of Scope
- Direct API integration with Sri Jain Plywoods & Glasses ERP / accounting software (export is strictly via Excel templates).
- Automatic fabrication or external API lookup of missing phone numbers or emails.
- Merging Product and Store data into a single combined worksheet.
