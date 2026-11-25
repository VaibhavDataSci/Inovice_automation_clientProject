# Decision Log

Record business/technical decisions with date, rationale, alternatives, and approval status.

## Confirmed business decisions

### Product Details Extraction
- **No product matching:** Do not match extracted rows against the 992 existing product records; the workbook is a template/reference, not a matching dataset.
- **Brand:** Manual user entry.
- **Group:** Manual user entry.
- **Sale Price:** Manual user entry; no assumed markup.
- **Human approval:** Required before export.
- **GST:** Combine CGST and SGST percentages; use IGST percentage directly; flag unclear rates.
- **Excel:** Exactly the supplied 29-column template (`Product_Master_Data.xlsx`, sheet `Item Import`); no extra invoice metadata columns.

### Store Details Extraction
- **Supplier vs. Buyer rule:** Extract the details of the supplier issuing the invoice, NEVER Sri Jain Plywoods & Glasses (our client / buyer).
- **Unique store deduplication:** One supplier can have multiple products across multiple invoices. Extract store details only once per unique supplier. Multiple invoices from the same supplier must never create duplicate store records.
- **Deduplication hierarchy:** Primary key = 15-char GSTIN; Secondary key = 10-char PAN (derived or extracted); Tertiary key = normalized business name.
- **Document Type & No.:** Document Type and Document No. represent invoice type (e.g. "Tax Invoice") and invoice number.
- **No data fabrication:** Leave unavailable information blank. Never invent phone numbers, emails, or credit limits.
- **Mandatory store fields:** Mobile No is marked mandatory in the template (`Mobile No*`). If missing from the physical invoice, it must remain blank in extraction, flagged during review, and entered manually by the operator before approval/export.
- **Two independent templates:** Product export uses `Product_Master_Data.xlsx` (29 columns); Store export uses `cust.xlsx` (18 columns, sheet `Client Import`). Both original templates remain unchanged.
- **Independent workflows:** Product and Store extraction have completely independent review, approval, and Excel export workflows.
- **Shared infrastructure:** Both modules reuse the same invoice upload, PDF storage, and OCR infrastructure.

---

## Technical decisions

### Approved Implementation Decisions (Phase 1)

- **Frontend Architecture: React + Vite + Tailwind CSS**
  - Date: 2026-11-13
  - Decision: Build the client user interface using React 19, Vite, TypeScript, and Tailwind CSS. Vite dev server proxies `/api` to the FastAPI backend.
  - Rationale: High performance, fast HMR, rich ecosystem, easy integration with PDF.js for side-by-side invoice preview.
  - Status: Approved & Implemented.

- **Backend Architecture: Python FastAPI + Pydantic + SQLAlchemy 2.0**
  - Date: 2026-11-13
  - Decision: Build the REST API using Python FastAPI with lifespan management and Pydantic validation.
  - Rationale: Native compatibility with Python PDF (`pymupdf`) and Excel (`openpyxl`) toolchains; robust async handling and automatic OpenAPI documentation.
  - Status: Approved & Implemented.

- **Database Engine: SQLite (Local) with PostgreSQL Compatibility**
  - Date: 2026-11-13
  - Decision: Use SQLite for local development and initial client demo (`data/app.db`), keeping models and data types fully standard and compatible with PostgreSQL for cloud deployment.
  - Rationale: Zero configuration, zero infrastructure cost, ACID durability, lightweight.
  - Status: Approved & Implemented.

- **Storage Architecture: Local Persistent Storage with Cloud Abstraction**
  - Date: 2026-11-13
  - Decision: Implement an abstract `StorageService` interface with `LocalStorageService` saving files in `data/storage/pdfs` and `data/storage/exports`.
  - Rationale: Ensures local persistence during development/demonstrations while enabling seamless future migration to AWS S3, Google Cloud Storage, or Azure Blob without changing business logic.
  - Status: Approved & Implemented.

- **OCR Strategy: Free and Open-Source Engines Only (Phase 3 Integration)**
  - Date: 2026-11-13
  - Decision: Standardize on open-source OCR for Phase 3 benchmarking. Shortlisted engines: PaddleOCR, Docling, and Tesseract OCR.
  - Restriction: Strictly no paid OCR/AI APIs (Azure OpenAI, Gemini, etc.). Modular architecture keeps provider swappable.
  - Status: Approved by owner.

- **Duplicate Detection & Integrity Strategy (Phase 2):**
  - Date: 2026-11-13
  - Decision: Calculate SHA-256 binary hash on uploaded files. If an existing identical hash is detected, issue a warning to the user with the existing invoice details instead of silently overwriting. Allow user to either skip or explicitly upload a duplicate copy.
  - Rationale: Prevents accidental re-processing while preserving full audit traceability.
  - Status: Implemented.

- **PDF Validation Strategy (Phase 2):**
  - Date: 2026-11-13
  - Decision: Validate `%PDF-` binary magic bytes and use PyMuPDF (`pymupdf`) for structural parsing, encryption detection, and page count verification.
  - Rationale: Protects against masquerading files, corrupt data, or password-protected invoices early before queuing.
  - Status: Implemented.

- **Authoritative Template Schema:**
  - Date: 2026-11-13
  - Decision: Preserve `reference/Product_Master_Data.xlsx` template, the `Item Import` sheet name, and all 29 columns using `openpyxl`.
  - Status: Confirmed & Implemented in schema definition.

---

### Approved Extraction & Benchmarking Decisions (Phase 3)

- **Selected OCR Engine: Tesseract 5.5.4 + PyMuPDF Hybrid Architecture**
  - Date: 2026-11-13
  - Decision: Adopt native Tesseract 5.5.4 alongside PyMuPDF (`pymupdf`) for invoice text extraction, page rendering, and word-level confidence scoring.
  - Status: Approved & Implemented.

- **Ground Truth Supplier Count: 7 Distinct Supplier Entities**
  - Date: 2026-11-13
  - Decision: The 10-page reference document (`reference/IMG_20261104_0002_NEW.pdf`) contains exactly 7 distinct supplier entities. "Krishna Woodlam" (Pages 1–2, GSTIN `33GLBPK2092G1ZA`) and "Krishna Enterprises" (Page 3, GSTIN `33ALLPD1123F1ZT`) are confirmed separate legal entities.
  - Status: Verified from GSTIN and physical address fields.

- **Effective Unit Purchase Price Calculation:**
  - Date: 2026-11-13
  - Decision: Compute effective purchase price as `taxable_amount / quantity`. This is used for all suppliers regardless of list price / discount column layout.
  - Status: Confirmed and enforced in parser.

- **Idempotent Extraction & Duplicate Prevention Policy:**
  - Date: 2026-11-13
  - Decision: Prior to saving extracted rows for an invoice, purge any existing `ProductRow` records associated with `invoice.id`.
  - Status: Implemented.

---

### Approved Review, Validation & Manual Enrichment Decisions (Phase 4)

- **Field-Level Validation Independent of OCR Confidence:**
  - Date: 2026-11-13
  - Decision: Field accuracy validation relies strictly on domain rules and mathematical consistency rather than raw OCR confidence numbers.
  - Status: Implemented in `validation_service.py`.

- **Strict Preservation of Raw Extraction Audit Fields:**
  - Date: 2026-11-13
  - Decision: User edits or review corrections must never overwrite `raw_quantity`, `raw_list_price`, `raw_discount_percent`, `raw_taxable_amount`, or `raw_ocr_data`.
  - Status: Enforced.

- **Mandatory Field Approval Gating:**
  - Date: 2026-11-13
  - Decision: The row approval endpoint returns HTTP 422 if any mandatory 29-column field is missing or invalid.
  - Status: Implemented.

---

### Approved Excel Export Decisions (Phase 5)

- **Authoritative Template Cloning & Sample Data Exclusion:**
  - Date: 2026-11-13
  - Decision: Load `reference/Product_Master_Data.xlsx` directly using `openpyxl`, verify sheet `Item Import` and 29 columns, delete sample rows 2 through 993, and write approved product records.
  - Status: Implemented.

- **Multi-Invoice Combined Workbook Generation:**
  - Date: 2026-11-13
  - Decision: Multiple selected invoices combine into ONE single Excel workbook.
  - Status: Implemented.

- **Zero Invoice Metadata Columns in Excel:**
  - Date: 2026-11-13
  - Decision: Invoice-level metadata will not be injected as additional columns into the 29-column product export.
  - Status: Implemented.

---

### Approved Hardening Decisions (Phase 6)

- **Type (Col A) Mandatory Field — Distinct from Col X Product Type:**
  - Date: 2026-11-13
  - Decision: `Type` (Column A) must be one of `{"Product", "Service"}`. Mandatory field enforced in approval gating and export eligibility.
  - Status: Implemented.

- **Optimistic Concurrency via `expected_updated_at` Timestamp:**
  - Date: 2026-11-13
  - Decision: `ProductRowUpdate` carries `expected_updated_at` timestamp. Returns HTTP 409 Conflict on stale update.
  - Status: Implemented.

---

### Approved Store Details Module Decisions (New)

- **Authoritative Store Export Template: `reference/cust.xlsx` (`Client Import`, 18 columns)**
  - Date: 2026-11-25
  - Decision: The Store Details export must directly clone `reference/cust.xlsx`, verifying the sheet name is strictly `Client Import` and contains exactly the 18 specified columns (A through R).
  - Rationale: Downstream ERP party/vendor import requires this exact template schema.
  - Status: Approved & Documented.

- **Unique Store Resolution & Cross-Invoice Deduplication Strategy:**
  - Date: 2026-11-25
  - Decision: Store records must be stored in a dedicated `stores` table with unique resolution. The system checks: (1) `gstin`, (2) `pan_no`, (3) normalized legal name. If a match is found, the invoice is linked to the existing store; no duplicate store record is created.
  - Rationale: Sri Jain Plywoods & Glasses receives repeat invoices from regular suppliers. Duplicate store entries would corrupt party ledgers in accounting software.
  - Status: Approved & Documented.

- **Supplier vs. Buyer Identification Policy:**
  - Date: 2026-11-25
  - Decision: Buyer details (`SRI JAIN PLYWOODS & GLASSES`, GSTIN `33AAEFJ6707B1ZU`) must be strictly excluded from store extraction. Only the issuing supplier details are extracted.
  - Status: Approved & Documented.

- **Mandatory Mobile Number Manual Completion Policy:**
  - Date: 2026-11-25
  - Decision: Column I (`Mobile No*`) is marked mandatory in `cust.xlsx`. If the supplier's printed invoice does not contain a mobile number, the extraction engine must leave it blank (`None`). During review, the operator must manually enter a valid 10-digit mobile number before the store can be approved and exported.
  - Rationale: Adheres strictly to the core principle: never fabricate invoice data.
  - Status: Approved & Documented.

- **Independent Store Approval & Export Lifecycle:**
  - Date: 2026-11-25
  - Decision: Store records have an independent approval lifecycle (`pending`, `approved`) and an independent export dashboard producing `cust.xlsx` workbooks. Approving/exporting stores does not block or require approving/exporting product items.
  - Status: Approved & Documented.
