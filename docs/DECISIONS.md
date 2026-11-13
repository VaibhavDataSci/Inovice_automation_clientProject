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
  - Benchmarking Findings:
    - *Tesseract 5.5.4:* 2.6 s/page, 320 MB RSS RAM footprint, 26 MB binary footprint, 0 external API calls, high accuracy on scanned Indian tax invoice tables and GSTINs.
    - *PaddleOCR:* Heavy dependencies (~1.5 GB), wheel downloads failed due to mirror timeouts, high risk of disk exhaustion given ~2.2 GB host storage constraint.
    - *Docling:* Required `torch>=2.14` and heavy vision/HuggingFace models (~1.8 GB disk), exceeding local capacity with `[Errno 28] No space left on device`.
  - Rationale: Best combination of zero cost, lightweight footprint, offline operation, and high accuracy for scanned Indian tax invoices.
  - Status: Approved & Implemented.

- **Ground Truth Supplier Count: 7 Distinct Supplier Entities**
  - Date: 2026-11-13
  - Decision: The 10-page reference document (`reference/IMG_20261104_0002_NEW.pdf`) contains exactly 7 distinct supplier entities. "Krishna Woodlam" (Pages 1–2, GSTIN `33GLBPK2092G1ZA`) and "Krishna Enterprises" (Page 3, GSTIN `33ALLPD1123F1ZT`) are confirmed separate legal entities.
  - Status: Verified from GSTIN and physical address fields.

- **Effective Unit Purchase Price Calculation:**
  - Date: 2026-11-13
  - Decision: Compute effective purchase price as `taxable_amount / quantity`. This is used for all suppliers regardless of list price / discount column layout.
  - Rationale: Ensures the purchase price stored is what was actually paid, not the pre-discount list price.
  - Status: Confirmed and enforced in parser.

- **Idempotent Extraction & Duplicate Prevention Policy:**
  - Date: 2026-11-13
  - Decision: Prior to saving extracted rows for an invoice, purge any existing `ProductRow` records associated with `invoice.id`.
  - Rationale: Ensures retry actions and multiple OCR runs do not create duplicate line items in the database.
  - Status: Implemented.

---

### Approved Review, Validation & Manual Enrichment Decisions (Phase 4)

- **Field-Level Validation Independent of OCR Confidence:**
  - Date: 2026-11-13
  - Decision: Field accuracy validation relies strictly on domain rules and mathematical consistency rather than raw OCR confidence numbers.
  - Rationale: High OCR character confidence can still yield semantic errors (e.g. valid letters in an HSN column or incorrect discount column alignment).
  - Visual Rules:
    - GREEN: Extracted successfully, conforms to format constraints, and passes mathematical cross-checks.
    - YELLOW: Uncertain value or mandatory manual-entry fields (Brand, Group, Sale Price) awaiting operator input.
    - RED: Missing mandatory field or severe discrepancy (>10% formula gap).
  - Status: Implemented in `validation_service.py`.

- **Strict Preservation of Raw Extraction Audit Fields:**
  - Date: 2026-11-13
  - Decision: Under no circumstances should user edits or review corrections overwrite `raw_quantity`, `raw_list_price`, `raw_discount_percent`, `raw_taxable_amount`, or `raw_ocr_data`.
  - Rationale: Preserves complete audit traceability between the source scanned tax invoice, original OCR interpretation, and human operator corrections.
  - Status: Enforced in `ProductRow` model and `review.py` PATCH router.

- **Automated Purchase Price Recalculation:**
  - Date: 2026-11-13
  - Decision: Effective Unit Purchase Price = `taxable_line_amount / quantity`. If the reviewer modifies either quantity or taxable amount, the purchase price dynamically updates unless explicitly locked by the user.
  - Status: Implemented on both backend (`validation_service.py`) and frontend (`ReviewWorkspace.tsx`).

- **Mandatory Field Approval Gating:**
  - Date: 2026-11-13
  - Decision: The row approval endpoint (`POST /products/{id}/approve`) returns HTTP 422 if any mandatory 29-column field is missing or invalid, including Brand, Group, Sale Price, and Type.
  - Rationale: Ensures unverified or incomplete records cannot transition to approved state or be exported into the 29-column master data sheet.
  - Status: Implemented.

---

### Approved Excel Export Decisions (Phase 5)

- **Authoritative Template Cloning & Sample Data Exclusion:**
  - Date: 2026-11-13
  - Decision: Load `reference/Product_Master_Data.xlsx` directly using `openpyxl`, verify the sheet name is strictly `Item Import` and column count is 29, delete rows 2 through 993 (`delete_rows(2, max_row - 1)`), and write approved product records starting at row 2.
  - Rationale: Guarantees 100% fidelity of the 29 header cells while ensuring sample records are completely excluded from exported workbooks.
  - Status: Implemented in `ExcelExporter`.

- **Multi-Invoice Combined Workbook Generation:**
  - Date: 2026-11-13
  - Decision: When an operator selects multiple invoices for export, all eligible approved product rows are combined into ONE single Excel workbook.
  - Rationale: Reduces file clutter for bulk ERP / inventory imports and matches the user workflow where multiple invoices are ingested in a daily or weekly batch.
  - Status: Implemented.

- **Zero Invoice Metadata Columns in Excel:**
  - Date: 2026-11-13
  - Decision: Under no circumstances will invoice-level metadata (Supplier Name, GSTIN, Invoice Number, Invoice Date, Buyer Details) be injected as additional columns in the Excel workbook.
  - Rationale: The receiving software expects exactly the 29-column schema of `Item Import`. Injecting extra columns breaks downstream software import parsers.
  - Traceability: Maintained internally via `ExportBatch` database records.
  - Status: Implemented.

- **Pre-Export Inspection & Transparent Blocked-Row Reporting:**
  - Date: 2026-11-13
  - Decision: `POST /api/export/preview` inspects all rows of selected invoices before workbook generation, returning an itemized list of blocked rows and specific failure reasons.
  - Status: Implemented.

---

### Approved Hardening Decisions (Phase 6)

- **Type (Col A) Mandatory Field — Distinct from Col X Product Type:**
  - Date: 2026-11-13
  - Decision: `Type` (Column A) must be one of `{"Product", "Service"}`. This field is mandatory and must be explicitly validated in both approval gating and export eligibility. It must never be confused with Col X (`Product Type` = `"General"` / `"Apparel"` / `"Footwear"`).
  - Rationale: Phase 5 validation missed this field; Phase 6 fix restores the full set of 7 mandatory fields.
  - Status: Implemented in `excel_exporter.py`, `validation_service.py`, `review.py`, and `ReviewWorkspace.tsx`.

- **Optimistic Concurrency via `expected_updated_at` Timestamp:**
  - Date: 2026-11-13
  - Decision: The `ProductRowUpdate` schema carries an optional `expected_updated_at` timestamp. If provided, the server compares it against the row's current `updated_at`. If the row was modified after the client's last-seen timestamp, the server returns HTTP 409 Conflict (instead of silently overwriting).
  - Rationale: SQLite does not support row-level locking. For 2–3 simultaneous users, optimistic concurrency prevents silent data loss.
  - Limitation: If `expected_updated_at` is omitted (e.g., older clients), the update proceeds without conflict detection. Clients must opt in.
  - Status: Implemented in `review.py` and `ReviewWorkspace.tsx`.

- **Authentication Deferred — Documented Known Limitation:**
  - Date: 2026-11-13
  - Decision: No authentication or authorization system is implemented in the initial client demonstration release. All invoice files are accessible via their ID without login. This is a known limitation.
  - Rationale: Authentication is out of scope for the local demo; the application runs on a trusted local network. Must be addressed before production or internet-facing deployment.
  - Status: Documented. Must be implemented before production.

- **SQLite Acceptable for 2–3 Concurrent Users; PostgreSQL Migration Path Available:**
  - Date: 2026-11-13
  - Decision: SQLite is sufficient for the client's stated scale (~2 invoices/day, 2–3 users). The SQLAlchemy models are 100% PostgreSQL-compatible; migration requires only changing the database URL in `.env`.
  - Status: Documented.

- **Backup/Restore Utility:**
  - Date: 2026-11-13
  - Decision: `scripts/backup_restore.py` provides timestamped `tar.gz` backups of `data/app.db` and `data/storage/`. Simple and dependency-free.
  - Status: Implemented and tested.
