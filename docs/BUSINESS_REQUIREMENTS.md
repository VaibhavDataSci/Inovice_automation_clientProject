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
│ • GST-incl. Purchase Price   │              │ • Unique store resolution    │
│ • Combined GST rate %        │              │ • Address, GSTIN, PAN, Phone │
│ • Auto +20% Sale Price       │              │ • Multi-invoice associations │
│ • Manual Brand & Group       │              │ • Store-level human review   │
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
   - Line taxable amount (`raw_taxable_amount`) and explicit GST-inclusive net line amount (`raw_net_amount`) when present.
   - Combined GST rate (CGST+SGST or IGST) based strictly on invoice tax evidence (never hardcoding 18%).
   - Cess rate where present.
   - **GST-Inclusive Unit Purchase Price** (2 decimals, half-up rounding):
     - If taxable amount excludes GST: $(\text{taxable\_line\_amount} \times (1 + \frac{\text{gst\_rate}}{100})) / \text{quantity}$.
     - If invoice provides GST-inclusive Net Amount (e.g., Shree Vari Enterprises): $\text{net\_line\_amount} / \text{quantity}$ (never double-taxing).
     - If tax rate, amount basis, or quantity is missing/ambiguous: leave `purchase_price = None` and flag for human verification.
   - **Automatic Sale Price** (2 decimals, half-up rounding):
     - $\text{Sale Price} = \text{Purchase Price} \times 1.20$ (20% markup on GST-inclusive Purchase Price) whenever a reliable Purchase Price is established.
2. **Confirmed Manual-Entry & Override Decisions**:
   - `Brand`: User enters manually (required before approval).
   - `Group`: User enters manually (required before approval).
   - `Purchase Price` & `Sale Price`: Auto-populated with explicit calculation breakdown and provenance (`auto_calculated` vs `manual`); operator edits are preserved and never overwritten silently.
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
  - If the supplier invoice explicitly states a country, preserve that extracted value and mark its provenance as `extracted`.
  - Otherwise, default Country to `India` and mark its provenance as `defaulted`, not OCR-extracted.
  - Operators can edit Country; mark operator-entered values as `manual` and never overwrite them with later OCR.
  - On startup, update legacy Store records with blank Country to `India` and `defaulted`, without changing populated values.
- **PIN** (Max 6 Chars, Numeric): 6-digit postal code. Optional.
- **Email ID** (Max 50 Chars): Supplier contact email if present. Optional.
- **Phone No** (Max 12 Chars, Numeric): Landline telephone number. Optional.
- **Mobile No** (Max 10 Chars, Numeric):
  - Extract a supplier mobile number only when printed on the supplier portion of the invoice. Never use the buyer's number.
  - If unavailable, leave blank. Mobile No is optional for review, approval, and export.
  - If entered or extracted, it must contain exactly 10 numeric digits. Preserve it as text in Excel, including leading zeros.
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
- **Direct Store Excel Export Policy (Updated 2026-11-25)**:
  - The client completes and corrects missing supplier information directly inside Excel.
  - Mandatory-field blocking for store approval and export has been removed for `Address`, `State`, `Country`, `Mobile No`, and `Full Name`.
  - Incomplete supplier records can be approved and directly exported into `cust.xlsx`.
  - If a Mobile No is present, it must still be validated to contain exactly 10 numeric digits.
  - If Full Name cannot be extracted, it is flagged for operator attention, but does not prevent export if the operator chooses to export.
  - Unresolved conflicting GSTIN records continue to be blocked from export.
- **Post-export editing**: Reopen an approved Store to edit fields and re-approve it. A subsequent export creates a new batch and file; prior batches and files remain immutable. The existing Store and invoice associations are reused.

### 6. Store Excel Export Contract (`cust.xlsx`)
- Authoritative template: `reference/cust.xlsx`.
- Exact worksheet name: `Client Import`.
- Exactly 18 columns (A through R), preserving exact headers, line breaks, character constraints, and column formatting.
- Exported cells remain editable and unprotected.
- Only approved unique store records are exported.
- Each unique supplier appears exactly once in the export workbook.

---

## Out of Scope
- Direct API push into proprietary client ERP/accounting software.
- Inventing contact details or unsupported country values; the approved `India` default remains in scope.
- Merging Product and Store data into a single combined worksheet.


---

## 9. Invoice Deletion, Active Data Lifecycle & Historical Export Preservation

- **Active Data vs. Historical Exports**:
  - Active Product Details and active Store Details are strictly derived from currently retained invoices.
  - Historical `ExportBatch` (Product) and `StoreExportBatch` / `StoreExportItem` (Store) records and their generated `.xlsx` workbooks are immutable audit artifacts and must never be deleted or altered when a source invoice is deleted.
- **Cascade Invoice Deletion Rules**:
  1. Deleting an invoice removes all associated `ProductRow` and `StoreInvoiceLink` records within one database transaction.
  2. Multi-invoice suppliers retain their `Store` record and remaining associations; if the primary invoice is deleted, the earliest remaining association (`linked_at` ascending) becomes primary and updates `default_document_no`/`default_document_type`.
  3. When a supplier's last active invoice is deleted, the supplier is removed from active Store Details (hard-deleted if never exported, or archived via `is_active = False` if referenced by historical `StoreExportItem` audit records).


---

## 10. Unique Synthetic Mobile Identifier Generation (`cust.xlsx` Export)

- **Priority**: Actual `ocr_extracted` and `manual` 10-digit mobile numbers always take priority and are never overwritten by synthetic identifiers.
- **Numbering Convention**: Synthetic 10-digit identifiers are allocated **sequentially** within a client-approved range (`SYNTHETIC_MOBILE_START` to `SYNTHETIC_MOBILE_END`) and may start **only** with `1`, `2`, `3`, `4`, or `5` (never `6`, `7`, `8`, `9`, or `0`).
- **Disabled by Default**: Configuration is disabled until the client sets `SYNTHETIC_MOBILE_START` and `SYNTHETIC_MOBILE_END`. If an export includes any supplier missing a mobile number while unconfigured, the export is blocked with a configuration error. Exports where all selected suppliers already have valid 10-digit mobile numbers proceed normally.
- **Persistence & Permanent Retirement**: Assigned synthetic identifiers are persisted on `stores.mobile_no` (`mobile_source = 'synthetic_placeholder'`) and `synthetic_mobile_allocations`, reused across subsequent exports, and permanently retired (never reused) if replaced by a manual or OCR-extracted number.

---

## 11. Client Authentication & Access Control

- **Single-Company Closed Access**: Built for **Sri Jain Plywoods & Glasses** (1–3 users initially). Public self-registration, social/OAuth login, and multi-tenant isolation are explicitly out of scope.
- **Role-Based Access**:
  - `ADMIN`: Full operational access plus user account management (create users, activate/deactivate accounts, issue single-use password reset tokens, reset user passwords).
  - `CLIENT`: Full invoice upload, OCR extraction, Product/Store review, approval, PDF access, and Excel export access; blocked from admin user-management endpoints (`HTTP 403`).
- **Session Security**:
  - Passwords hashed with Argon2id (`argon2-cffi`).
  - Persistent server-managed sessions backed by `user_sessions` (SQLite/PostgreSQL compatible) and HTTP-only session cookies (`invoice_session`) with `SameSite=Lax` and automatic `Secure=True` in production.
  - CSRF protection (`invoice_csrf` cookie + `X-CSRF-Token` header verified against the server session) on all state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`).
  - Brute-force protection combining IP/account rate limiting and persistent DB account lockout (`HTTP 429` + `Retry-After`).
  - Immediate session revocation on logout, account deactivation, password change, and password reset.
- **Protected Resources**: All invoice, product, store, export, batch history, and PDF streaming/download endpoints reject unauthenticated requests (`HTTP 401`). Only `/`, `/api/health`, `/api/auth/login`, and `/api/auth/password-reset/confirm` are public.
- **Initial Administrator Setup**: Provisioned securely once via CLI (`python -m backend.app.cli.create_admin`) using interactive prompts or environment variables, blocking creation of multiple initial administrators.
