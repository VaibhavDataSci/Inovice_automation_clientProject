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
│ • Taxable / Qty = Unit Price │              │ • Unique store resolution    │
│ • Combined GST rate %        │              │ • Address, GSTIN, PAN, Phone │
│ • Manual Brand, Group, Price │              │ • Multi-invoice associations │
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

## Track 2: Store Details Extraction Requirements

### 1. Supplier vs. Buyer Identification Rule
- **Extract the supplier issuing the invoice**, NOT Sri Jain Plywoods & Glasses.
- **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`) is ALWAYS the buyer. Client details must never be extracted as the store.
- Recognize supplier details from the header/consignor area, distinct from "Billed To" / "Consignee" / "Buyer" blocks.

### 2. Extracted Store Fields & Data Policies
- **Full Name** (Max 50 Chars): Supplier legal / trade name. Mandatory in template (`*`).
- **Address** (Max 200 Chars): Registered office / dispatch address. Mandatory in template (`*`).
- **City** (Max 50 Chars): Extracted from address lines or PIN directory. Optional.
- **State** (Max 50 Chars): Extracted from address or mapped from GSTIN state code (e.g., `33` $\rightarrow$ `Tamil Nadu`). Mandatory in template (`*`).
- **Country** (Max 50 Chars):
  - **Clarification Rule**: Do **NOT** automatically populate "India" merely because the template identifies it as a default.
  - Follow the core extraction rule: unavailable information remains blank.
  - If the printed invoice explicitly mentions "India", extract it. Otherwise, leave it blank in extraction and require operator review/entry before approval. Mandatory in template (`*`).
- **PIN** (Max 6 Chars, Numeric): 6-digit postal code. Optional.
- **Email ID** (Max 50 Chars): Supplier contact email if present. Optional.
- **Phone No** (Max 12 Chars, Numeric): Landline telephone number. Optional.
- **Mobile No** (Max 10 Chars, Numeric):
  - 10-digit mobile number. Mandatory in template (`*`).
  - **No Fabrication**: If the physical invoice lacks a mobile number, leave blank in extraction and flag for operator manual entry during review.
- **PAN No.** (Max 10 Chars):
  - **Clarification Rule**:
    1. Extract PAN directly when printed on the invoice (label source: `extracted`).
    2. If not printed, PAN may optionally be derived from a validated GSTIN (`GSTIN[2:12]`), but it **must be explicitly labelled as a derived value** (source: `derived_from_gstin`).
    3. Maintain extraction provenance so OCR-extracted and derived values are distinguishable.
    4. Never silently treat derived data as directly extracted information.
- **GSTIN** (Max 15 Chars): Supplier's 15-character GSTIN.
- **Document Type** (Max 50 Chars): Invoice document type (e.g. `Tax Invoice`).
- **Document No.** (Max 20 Chars): Invoice document number.
- **Date of Birth / Anniversary Date**: Blank for commercial entities (never fabricate).
- **Opening Balance / Credit Allowed / Credit Limit**: Leave blank unless manually entered.

### 3. Multiple Invoice Document References & Selection
- **Preserve All Associations**: When multiple invoices are received from the same supplier, the application maintains all invoice-to-store associations internally via a link record.
- **No Overwriting**: The system must **NOT** automatically overwrite the `Document No.` field with the latest invoice number.
- **Operator Selection for Export**: When preparing the Client Import export, the operator can view all linked invoices and select which source invoice document reference to include in the export row (defaulting to the primary/first linked invoice unless changed).

### 4. Duplicate Supplier Identification & Conflict Review
- **Primary Identifier**: GSTIN (15 alphanumeric characters). Invoices with identical GSTIN belong to the same supplier.
- **Secondary Identifier**: Validated PAN (10 alphanumeric characters). Invoices sharing the same PAN belong to the same legal entity.
- **Suspected Matches (Human Review Required)**:
  - Name and address similarity matching identifies *suspected duplicates* (e.g., similar trade names or matching street addresses with missing GSTIN).
  - The system must **NOT automatically merge uncertain records**. It must flag them as "Suspected Duplicate" for human review.
- **Conflicting GSTINs**:
  - If an invoice matches a supplier name but has a conflicting GSTIN, it must **never** be merged automatically.
  - Conflicting GSTINs always require human operator review and explicit disambiguation.

### 5. Independent Review, Approval & Export Lifecycles
- Store records have their own dedicated review workspace and approval lifecycle (`pending`, `reviewed`, `approved`).
- Product and Store lifecycles are completely decoupled:
  - An invoice's products can be approved and exported while its store details are still pending review (or vice versa).
- **Mandatory Fields for Store Approval**:
  - `Full Name*`, `Address*`, `State*`, `Country*`, `Mobile No*`.
  - Approval is blocked (HTTP 422) if any of these 5 fields is missing.

### 6. Store Excel Export Contract (`cust.xlsx`)
- Authoritative template: `reference/cust.xlsx`.
- Exact worksheet name: `Client Import`.
- Exactly 18 columns (A through R), preserving exact headers, line breaks, character constraints, and column formatting.
- Only approved unique store records are exported.
- Each unique supplier appears exactly once in the export workbook.

---

## Out of Scope
- Direct API push into proprietary client ERP/accounting software.
- Fabricating phone numbers, email addresses, or default countries.
- Merging Product and Store data into a single combined worksheet.
