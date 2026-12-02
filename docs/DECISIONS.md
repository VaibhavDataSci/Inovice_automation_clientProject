# Decision Log

Record business/technical decisions with date, rationale, alternatives, and approval status.

## Confirmed business decisions

### Product Details Extraction
- **No product matching:** Do not match extracted rows against the 992 existing product records; the workbook is a template/reference, not a matching dataset.
- **Brand:** Manual user entry.
- **Group:** Manual user entry.
- **Purchase Price:** GST-inclusive unit purchase cost (`(Taxable × (1 + GST/100)) ÷ Qty` or `Net Amt ÷ Qty` when net already includes GST), 2 decimals, half-up rounding (Updated 2026-12-01).
- **Sale Price:** Auto-populated at 20% markup (`Purchase Price × 1.20`) whenever a reliable Purchase Price is established, editable by operator with manual override preservation (Updated 2026-12-01).
- **Human approval:** Required before export.
- **GST:** Combine CGST and SGST percentages; use IGST percentage directly; flag unclear rates.
- **Excel:** Exactly the supplied 29-column template (`Product_Master_Data.xlsx`, sheet `Item Import`); no extra invoice metadata columns.

### Store Details Extraction
- **Supplier vs. Buyer rule:** Extract the details of the supplier issuing the invoice, NEVER Sri Jain Plywoods & Glasses (our client / buyer).
- **Unique store deduplication:** One supplier can have multiple products across multiple invoices. Extract store details only once per unique supplier. Multiple invoices from the same supplier must never create duplicate store records.
- **Deduplication hierarchy:** Primary key = 15-char GSTIN; Secondary key = 10-char PAN (derived or extracted); Tertiary check = suspected duplicate flag for human review (no auto-merge).
- **Explicit PAN Provenance Tracking:**
  - Extract PAN directly when printed on the invoice (`pan_source = "extracted"`).
  - Optionally derive PAN from validated GSTIN (`GSTIN[2:12]`), explicitly labeled as `pan_source = "derived_from_gstin"`.
  - Maintain provenance in data models and UI so extracted and derived values are distinguishable. Never silently treat derived data as directly extracted.
- **Country Default Rule (Updated 2026-11-25):**
  - When Country is not found on the supplier invoice, automatically default to `India`.
  - Track provenance via `country_source` column: `"extracted"` (found on invoice), `"defaulted"` (auto-set), `"manual"` (operator entered).
  - The operator can still edit or change the country.
  - Do not overwrite a country explicitly extracted from the invoice or manually entered by the operator.
- **Multiple Invoice Document References & Operator Selection:**
  - Maintain all invoice-to-store associations via `StoreInvoiceLink`.
  - Do NOT automatically overwrite the `Document No.` field with the latest invoice number.
  - Allow the operator to select the source invoice document reference when preparing the Client Import export.
- **Duplicate Supplier Identification & Review:**
  - GSTIN is the primary matching identifier.
  - PAN is the secondary matching identifier.
  - Name and address matching identifies *suspected duplicates* requiring human review; never automatically merges uncertain records.
  - Conflicting GSTINs always require human review.
- **Mobile No is optional (Updated 2026-11-25):** Mobile No is optional throughout the Store workflow. If missing from the invoice, it remains blank and does not block approval or export. If present, it must still be exactly 10 digits. The operator can add or edit it at any time.
- **Direct Store Excel Export without Mandatory Field Blocking (Updated 2026-11-25):**
  - Store approval and export are not gated on complete supplier profiles.
  - Mandatory field blocking has been removed for Address, State, Country, Mobile No, and Full Name.
  - Incomplete supplier records can be approved and exported directly into `cust.xlsx` (`Client Import`).
  - The client can manually complete or correct missing supplier details directly in Excel.
  - Country defaults to `India` when unavailable on the invoice (with `country_source = "defaulted"`).
  - Full Name remains the primary identifier and is flagged for attention if missing, but does not block export.
  - Unresolved conflicting GSTIN records continue to be blocked from export.
  - Exported cells remain editable and unpassworded.
- **Two independent templates:** Product export uses `Product_Master_Data.xlsx` (29 columns); Store export uses `cust.xlsx` (18 columns, sheet `Client Import`). Both original templates remain unchanged.
- **Independent workflows:** Product and Store extraction have completely independent review, approval, and Excel export workflows.
- **Shared infrastructure:** Both modules reuse the same invoice upload, PDF storage, and OCR infrastructure.

---

## Technical decisions

### Approved Implementation Decisions (Phase 1)

- **Frontend Architecture: React + Vite + Tailwind CSS**
  - Date: 2026-11-13
  - Decision: Build the client user interface using React 19, Vite, TypeScript, and Tailwind CSS. Vite dev server proxies `/api` to the FastAPI backend.
  - Status: Approved & Implemented.

- **Backend Architecture: Python FastAPI + Pydantic + SQLAlchemy 2.0**
  - Date: 2026-11-13
  - Decision: Build the REST API using Python FastAPI with lifespan management and Pydantic validation.
  - Status: Approved & Implemented.

- **Database Engine: SQLite (Local) with PostgreSQL Compatibility**
  - Date: 2026-11-13
  - Decision: Use SQLite for local development and initial client demo (`data/app.db`), keeping models and data types fully standard and compatible with PostgreSQL for cloud deployment.
  - Status: Approved & Implemented.

- **Storage Architecture: Local Persistent Storage with Cloud Abstraction**
  - Date: 2026-11-13
  - Decision: Implement an abstract `StorageService` interface with `LocalStorageService` saving files in `data/storage/pdfs` and `data/storage/exports`.
  - Status: Approved & Implemented.

- **OCR Strategy: Free and Open-Source Engines Only (Phase 3 Integration)**
  - Date: 2026-11-13
  - Decision: Standardize on open-source OCR for Phase 3 benchmarking. Shortlisted engines: PaddleOCR, Docling, and Tesseract OCR.
  - Restriction: Strictly no paid OCR/AI APIs (Azure OpenAI, Gemini, etc.). Modular architecture keeps provider swappable.
  - Status: Approved by owner.

- **Duplicate Detection & Integrity Strategy (Phase 2):**
  - Date: 2026-11-13
  - Decision: Calculate SHA-256 binary hash on uploaded files. If an existing identical hash is detected, issue a warning to the user with the existing invoice details instead of silently overwriting. Allow user to either skip or explicitly upload a duplicate copy.
  - Status: Implemented.

- **PDF Validation Strategy (Phase 2):**
  - Date: 2026-11-13
  - Decision: Validate `%PDF-` binary magic bytes and use PyMuPDF (`pymupdf`) for structural parsing, encryption detection, and page count verification.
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

### Approved Store Details Module Decisions (Phase 1 Finalisation)

- **Authoritative Store Export Template: `reference/cust.xlsx` (`Client Import`, 18 columns)**
  - Date: 2026-11-25
  - Decision: The Store Details export must directly clone `reference/cust.xlsx`, verifying the sheet name is strictly `Client Import` and contains exactly the 18 specified columns (A through R).
  - Status: Approved & Documented.

- **Dual-Model Relationship: `Store` and `StoreInvoiceLink`**
  - Date: 2026-11-25
  - Decision: Establish a separate junction/link entity `StoreInvoiceLink` between `Store` and `Invoice`. When multiple invoices from the same supplier are uploaded, each invoice is linked to the single store without overwriting previous invoice document references.
  - Status: Approved & Documented.

- **Operator Selection of Invoice Document Reference for Export:**
  - Date: 2026-11-25
  - Decision: Because `cust.xlsx` has single columns for `Document Type` (Col L) and `Document No.` (Col M), when an operator exports a store that has multiple linked invoices, the export interface allows the operator to select which source invoice reference is outputted (defaulting to the primary linked invoice).
  - Status: Approved & Documented.

- **Explicit PAN Provenance Tracking:**
  - Date: 2026-11-25
  - Decision: Add `pan_source` enum/string (`"extracted"` | `"derived_from_gstin"` | `"manual"` | `"none"`). If PAN is not printed on the invoice, the system can derive it from `GSTIN[2:12]` but must flag it as `derived_from_gstin`. Never silently treat derived data as directly extracted.
  - Status: Approved & Documented.

- **Suspected Duplicate Matching & Review Policy:**
  - Date: 2026-11-25
  - Decision: GSTIN is the sole automatic primary key match. PAN is secondary. High similarity on name/address triggers a `suspected_duplicate` status, requiring explicit operator review to merge or keep separate. Conflicting GSTINs always require human review.
  - Status: Approved & Documented.

---

### Approved Store Details Module Decisions (Phase 3 Integration)

- **Store Extraction Error Isolation from Product Extraction:**
  - Date: 2026-11-25
  - Decision: Store extraction and persistence are executed strictly after product line-item extraction and commit. If any exception occurs during store extraction or store upsert, only the store transaction is rolled back, leaving product rows intact and committed. Product Details functionality cannot be broken or regressed by store extraction errors.
  - Status: Implemented & Verified (`tests/test_stores.py::TestExtractionIsolation`).

- **Protection of Manually-Edited Stores from Later OCR Runs:**
  - Date: 2026-11-25
  - Decision: If an operator manually edits a Store entity (`is_manually_edited = True`), subsequent OCR extractions from new invoices from that same supplier will only fill previously blank fields and will never overwrite values the human operator corrected.
  - Status: Implemented & Verified (`tests/test_stores.py::TestStoreRepositoryUpsert::test_manually_edited_store_not_overwritten`).

- **SQLAlchemy Metadata Auto-Creation for SQLite:**
  - Date: 2026-11-25
  - Decision: The application uses `Base.metadata.create_all(bind=engine)` on startup to create `stores` and `store_invoice_links` tables automatically without requiring Alembic migration scripts, remaining consistent with existing tables (`invoices`, `product_rows`, `export_batches`).
  - Status: Implemented & Verified.

---

### Approved Store Details Module Decisions (Phase 4 Review & Validation)

- **Dedicated Primary Invoice Selection Endpoint (`/set-primary-invoice/{link_id}`):**
  - Date: 2026-11-25
  - Decision: Provide an explicit REST endpoint `POST /api/stores/{store_id}/set-primary-invoice/{link_id}` that updates `is_primary = True` for the selected link and syncs `store.default_document_no` and `store.default_document_type`. This allows the operator to dynamically select which associated invoice serves as the export Document Reference for multi-invoice suppliers.
  - Status: Implemented & Verified (`tests/test_stores.py::TestPhase4ReviewAndValidation::test_set_primary_invoice_updates_default_document_reference`).

- **Field Confidence and Raw OCR Header Exposure:**
  - Date: 2026-11-25
  - Decision: Expose `field_confidences` (JSON dict of field extraction confidences) and `raw_header_text` in `StoreResponse` so the review workspace can display OCR confidence badges and allow the operator to inspect the raw OCR text snippet during audit.
  - Status: Implemented & Verified.

---

### Approved Store Details Module Decisions (Phase 5 Store Excel Export)

- **Authoritative Template Preservation Architecture (`reference/cust.xlsx`):**
  - Date: 2026-11-25
  - Decision: Clone `reference/cust.xlsx` directly using `openpyxl.load_workbook`. Before writing data, verify that the workbook contains the exact worksheet name `Client Import` and all 18 exact multi-line header labels. Never create the workbook from scratch or alter existing column widths, cell formatting, or header labels.
  - Status: Implemented & Verified (`tests/test_store_export.py::TestTemplatePreservation`).

- **Strict Export Eligibility Gating:**
  - Date: 2026-11-25
  - Decision: Export eligibility requires: (1) `store.review_status == "approved"`, (2) `store.duplicate_status != "conflicting_gstin"`, (3) the 4 mandatory fields (`full_name`, `address`, `state`, `country`) present, (4) any provided `mobile_no` contains exactly 10 numeric digits, and (5) a valid linked invoice reference. Generating an export batch with zero eligible stores is blocked with HTTP 422 Unprocessable Content.
  - Status: Implemented & Verified (`tests/test_store_export.py::TestExportEligibility`).

- **Operator Invoice Reference Selection with Default Fallback:**
  - Date: 2026-11-25
  - Decision: When exporting, the exporter defaults to the store's primary linked invoice reference (`is_primary = True`), but accepts an optional `invoice_selections` mapping `{store_id: invoice_id}` allowing operators to choose any linked invoice for the export row's Document No and Document Type. If an unlinked invoice is specified, it is safely rejected with a descriptive error.
  - Status: Implemented & Verified (`tests/test_store_export.py::TestInvoiceReferenceSelection`).

- **Batch Traceability and Persistent Storage:**
  - Date: 2026-11-25
  - Decision: Persist export batches in `store_export_batches` and item associations in `store_export_items` with full metadata (`store_ids`, `invoice_references`, `exported_by`, `filename`, `file_path`). Save files under `data/storage/store_exports/` with filename pattern `Export_ClientImport_<timestamp>_<id[:8]>.xlsx` via the abstracted `StorageService`.
  - Status: Implemented & Verified (`tests/test_store_export.py::TestStoreExportTraceability`).

---

### Approved Store Details Module Decisions (Phase 6 End-to-End Verification & Handover)

- **Explicit Text Cell Formatting (`@`) for Leading-Zero Preservation:**
  - Date: 2026-11-25
  - Decision: Set `cell.number_format = "@"` on all text, phone, PIN, and identifier columns in `cust.xlsx` (`Client Import`) rows upon write. This guarantees that PINs starting with zero (e.g. `012345`), landlines with STD codes (e.g. `0442345678`), 10-digit mobile numbers (`9876543210`), and invoice document numbers with leading zeros (e.g. `002`) are stored as string cells and explicitly formatted as text, preventing automatic integer truncation by spreadsheet tools or downstream accounting ERP import modules.
  - Status: Implemented & Verified (`tests/test_phase6_verification.py::TestExcelNumberFormattingAndLeadingZeroPreservation`).

- **Store Country Default and Mobile Optionality (Client Change Request):**
  - Date: 2026-11-25
  - Decision: Default missing Country to India and label provenance as `defaulted`; preserve extracted/manual country values. Mobile No is optional and, if present, must contain exactly 10 numeric digits. Reopen, edit, and re-export the same supplier record; retain earlier export files and batches unchanged.
  - Status: Implemented and verified by the current change-request test run.

- **Shared Pipeline, Strict Dual-Track Decoupling:**
  - Date: 2026-11-25
  - Decision: Verify that invoice ingestion, PDF storage, and OCR execution are shared as a single pipeline, while Product Details and Store Details maintain completely isolated database entities, review workspaces, approval gates, and Excel templates (`Product_Master_Data.xlsx` vs `cust.xlsx`). Failures in one workflow never compromise the other.
  - Status: Implemented & Verified (`tests/test_phase6_verification.py::TestDualTrackEndToEnd`).


---

## Decision 12 — Archive Exported Stores vs. Hard-Delete Unexported Stores on Last Invoice Deletion (2026-11-26)
- **Context**: `StoreExportItem.store_id` has a non-null `ForeignKey("stores.id")` for historical audit traceability. Hard-deleting a `Store` that was previously exported would either violate the foreign key constraint (`PRAGMA foreign_keys=ON`) or destroy historical export traceability.
- **Decision**:
  - Add `is_active` boolean flag to `stores` (default `True`).
  - When an invoice is deleted and a `Store` reaches `0` remaining `StoreInvoiceLink` records:
    - Hard-delete the `Store` if it has no `StoreExportItem` history.
    - Archive the `Store` (`is_active = False`) if it has `StoreExportItem` history.
  - Filter all active Store queries, deduplication lookups, status counters, and export previews by `Store.is_active == True`.
- **Rationale**: Preserves 100% of historical `StoreExportBatch` / `StoreExportItem` records and `.xlsx` files while ensuring zero orphaned or stale suppliers appear in active Store Details.

---

## Decision 13 — GST-Inclusive Purchase Price & Automatic 20% Sale Price Calculation (2026-12-01)
- **Context**: Client requested Purchase Price (`Col J`) to always represent the supplier's GST-inclusive unit cost, and Sale Price (`Col K`) to auto-populate with an approved 20% markup (`Purchase Price × 1.20`).
- **Decision**:
  - Centralize calculation in `backend/app/services/pricing_service.py` using `Decimal` (`ROUND_HALF_UP` to 2 decimal places).
  - Support two explicit amount bases (`tax_treatment`):
    - `taxable_excl_gst`: `Purchase Price = (Taxable Amount × (1 + GST Rate / 100)) ÷ Quantity`.
    - `net_incl_gst`: `Purchase Price = Net Amount ÷ Quantity` without double-taxing (e.g. Shree Vari Enterprises `Net Amt`).
  - Never assume 18% GST when rate is missing; flag uncertain/ambiguous tax evidence (`pricing_confidence = "uncertain"`, `review_status = "needs_review"`) with `purchase_price = None`, `sale_price = None`.
  - Track provenance (`purchase_price_source`, `sale_price_source`: `auto_calculated` vs `manual`) and `pricing_breakdown` (JSON) so manual overrides are never overwritten silently.
- **Rationale**: Prevents double-taxation on net-inclusive invoices, prevents IEEE-754 floating-point rounding drift, ensures transparent calculation auditability in the review UI, and preserves operator manual overrides across edits and OCR retries.

---

## Decision 14 — HTTP-Only DB-Backed Session Cookies, Double-Submit CSRF & Closed Single-Company RBAC (2026-12-01)
- **Context**: Preparing the single-company (`1–3` users) application for Docker Compose + Caddy HTTPS production deployment on an Ubuntu VPS without external auth services or storing tokens in `localStorage`.
- **Decision**:
  - Hash passwords with **Argon2id** (`argon2-cffi`).
  - Store persistent sessions in PostgreSQL/SQLite (`user_sessions`) using HMAC-SHA256 hashed opaque tokens (`AUTH_SECRET_KEY`) paired with `HttpOnly`, `SameSite=Lax`, auto-`Secure` (in `ENVIRONMENT=production`) cookies (`invoice_session`).
  - Enforce double-submit CSRF (`invoice_csrf` cookie + `X-CSRF-Token` header verified against the server session) on all state-changing API requests.
  - Restrict account creation and deactivation strictly to `ADMIN` via authenticated endpoints, bootstrap the sole first admin via `python -m backend.app.cli.create_admin`, and support out-of-band admin-issued single-use reset tokens without requiring SMTP.
- **Rationale**: Preserves seamless browser PDF `<iframe src>` preview and `.xlsx` `<a href>` downloads using relative `/api/...` single-origin URLs behind Caddy while preventing XSS token theft, CSRF attacks, brute-force logins, and stale revoked sessions.

---

## Decision 15 — Approved Production Cloud Architecture & Alembic Migrations (2026-12-01)
- **Context**: Preparing the application for managed cloud deployment (**Vercel** frontend + **Render** FastAPI Docker backend + **Render PostgreSQL** + **Cloudflare R2** object storage) with clean schema versioning.
- **Decisions**:
  1. **Database Migrations (`Option A: Alembic`)**: Adopt Alembic (`alembic/`, `0001_initial_schema.py`) with `psycopg[binary]>=3.2.0`, Render `postgres://` URL normalization, timezone-aware `DateTime(timezone=True)` columns, and portable `TRUE`/`FALSE` SQL expressions across `database.py`, preserving SQLite for local dev & tests.
  2. **File Storage (`Option B: Cloudflare R2 / S3-compatible`)**: Implemented in Phase 3 via `StorageService` interface (`S3StorageService` with `boto3`), keeping `LocalStorageService` for local dev/tests.
  3. **Vercel ↔ Render Auth (`Option 1 prod custom subdomains / Option 2 staging cross-origin`)**: Planned for Phase 5 via `VITE_API_BASE_URL`, configurable cookie `domain`/`SameSite`, and authenticated Blob-backed previews/downloads without weakening session/CSRF security.

---

## Decision 16 — Private Cloudflare R2 Storage (`S3StorageService`) & Backend Streaming Proxy (2026-12-01)
- **Context**: Render Web Services use ephemeral container filesystems across deploys/restarts unless attached to persistent storage or external object storage. Phase 3 moves invoice PDFs and Excel export batches to private Cloudflare R2 via `STORAGE_BACKEND=r2` while preserving `LocalStorageService` for local development.
- **Decision**:
  - Keep R2 buckets strictly **private** with zero public `r2.dev` access and stream all PDFs and `.xlsx` files through authenticated FastAPI `StreamingResponse` endpoints (`storage.open_stream`) rather than pre-signed URLs.
  - Organize R2 keys cleanly (`invoices/{invoice_id}/{uuid12}_{stem}.pdf`, `exports/products/{batch_id}.xlsx`, `exports/stores/{batch_id}.xlsx`) while retaining existing `pdfs/`, `exports/`, `store_exports/` keys on `LocalStorageService` for seamless backwards compatibility.
  - Run `extract_invoice_pages()` from `storage.get_file(...)` bytes during upload and OCR retries so OCR works identically without local disk access.
  - Clean up newly uploaded objects in `except Exception` handlers if `db.commit()` fails, and keep existing local `data/storage` files untouched (no silent migration).
- **Rationale**: Prevents unauthenticated bucket URL leakage for confidential GST tax invoices, honors existing `httpOnly` cookie authentication on file endpoints, avoids leaving orphan objects on DB transaction failures, and keeps local SQLite + filesystem development zero-config.

---

## Decision 17 — Production PostgreSQL Enforcement, Controlled Migrations & Native CI-Gated Deploys (2026-12-01)
- **Context**: Moving from local SQLite + filesystem prototypes to managed cloud deployment (Render Docker Web Service + Render PostgreSQL + Cloudflare R2 + Vercel + GitHub Actions) requires guaranteeing production never silently falls back to ephemeral local SQLite or unmigrated schemas.
- **Decisions**:
  - **Strict Production Fail-Fast**: `APP_ENV=production` / `ENVIRONMENT=production` requires an explicit PostgreSQL `DATABASE_URL`, `STORAGE_BACKEND=r2` with complete R2 credentials, >=32-char `AUTH_SECRET_KEY`, and explicit non-wildcard `CORS_ALLOWED_ORIGINS`. Importing `backend.app.database` with SQLite in production raises `ConfigurationError` immediately without creating `data/app.db`.
  - **Defer Physical Deletion of Local SQLite Dev/Test Layer**: Preserve `data/app.db` (`340 KB`), `data/storage/` (`6.7 MB`), `scripts/migrate_sqlite_to_postgres.py`, and temp-file SQLite unit test fixtures untouched until production PostgreSQL is deployed and verified; classify every SQLite reference for client review.
  - **Controlled Schema Migrations**: `render.yaml` executes `alembic upgrade head` strictly inside Render's single `preDeployCommand` hook rather than running migrations automatically per container instance boot.
  - **CI-Gated Native Deploys**: Use a single `.github/workflows/ci.yml` pipeline (`backend`, `docker`, `frontend`, `security`) blocking merges to `main`, paired with Render (`autoDeployTrigger: checksPass`) and Vercel's native GitHub integrations rather than duplicate custom deploy scripts.
  - **Phase 5 Deferrals Kept Clean**: Implemented in Decision 18 below.

---

## Decision 18 — Cross-Origin Auth Cookies, `VITE_API_BASE_URL`, Authenticated Blob Downloads & Log Hygiene (2026-12-02)
- **Context**: Deploying the Vite React SPA on Vercel (`https://app.example.com` or `*.vercel.app`) separately from the FastAPI Docker backend on Render (`https://api.example.com` or `*.onrender.com`) broke relative `/api/...` calls, `<iframe src>` PDF previews (`X-Frame-Options: SAMEORIGIN`), `<a href>` `.xlsx` downloads, and cookie sharing without `AUTH_COOKIE_DOMAIN`.
- **Decisions**:
  - Resolve backend endpoints via `resolveApiUrl()` reading `VITE_API_BASE_URL` cleanly in production while retaining local Vite `/api` proxy when unset.
  - Wire `AUTH_COOKIE_DOMAIN` into `_set_auth_cookies()`, `_clear_auth_cookies()`, and `get_me()`, validate cookie/CORS parent-domain & `SameSite` compatibility at startup, and expose `Content-Disposition` / `Content-Length` via CORS.
  - Replace all direct `/api/...` PDF iframes and `.xlsx` download links with `fetchAuthenticatedBlobUrl()`, `downloadAuthenticatedFile()`, and `openAuthenticatedPdfInNewTab()` using `credentials: 'include'` + `URL.revokeObjectURL()` cleanup, preserving private R2 buckets and `localStorage`-free auth.
  - Strip supplier names, GSTINs, invoice numbers, and user emails from backend operational logs in favor of internal UUIDs and exception class names.

---

## Decision 19 — Zoho Catalyst Native Migration Architecture (`feat/zoho-catalyst-native-migration`, 2026-12-02)
- **Context**: Migrating the complete application off Render, Vercel, PostgreSQL, and Cloudflare R2 onto **Zoho Catalyst** (`SrijainInvoice`, IN Data Center `60098783677` / `108399000000013050`), starting with a trial deployment on `Development` before any paid-plan purchase.
- **Verified Catalyst Feasibility & Architectural Decisions**:
  1. **Compute — AppSail Custom Docker (`backend/Dockerfile.appsail`)**: Chosen over serverless Functions because FastAPI + Tesseract 5.x (`tesseract-ocr`, `tesseract-ocr-eng`, `libglib2.0-0`) requires OS-level packages and persistent streaming; binds dynamically to `X_ZOHO_CATALYST_LISTEN_PORT` (default `9000`).
  2. **Background OCR — Catalyst Job Scheduling targeting AppSail (`ocr_appsail_pool`, `target_type: "AppSail"`)**: Managed Python Job Functions cannot `apt-get install tesseract-ocr`. Using Catalyst Job Scheduling's native `AppSail` job pool (`max_concurrent=2`, `retry_interval=60`, `number_of_retries=2`) preserves Tesseract 5.x + PyMuPDF accuracy and zero extra Zia OCR API fees while running OCR asynchronously out of HTTP request handlers, with idempotency and per-invoice locking tracked in `OcrJobs`.
  3. **Database — Catalyst CloudScale Data Store (`CatalystDataStoreSession`)**: Provisioned all 12 tables (`Invoices`, `ProductRows`, `ExportBatches`, `Stores`, `StoreInvoiceLinks`, `SyntheticMobileAllocations`, `StoreExportBatches`, `StoreExportItems`, `Users`, `UserSessions`, `PasswordResetTokens`, `OcrJobs`) via Zoho MCP with `ROWID` FK cascades (`ON-DELETE-CASCADE`) and unique indexes. Handled Data Store limits explicitly: `"true"`/`"false"` boolean coercion, `row_type`/`alloc_status`/`user_role` reserved-word renaming, non-BMP stripping, `get_paged_rows()` for 55-column `ProductRows` (>20-col ZCQL cap), ISO-8601 UTC string timestamps for microsecond optimistic concurrency, and Stratus overflow for `raw_ocr_data` (>10 KB text limit).
  4. **Storage — Catalyst CloudScale Stratus (`CatalystStratusStorageService`)**: Replaces Cloudflare R2 using a `protected` encrypted bucket (`srijain-invoice-1083990000`) with authenticated FastAPI streaming proxies. Requires one-time console "Start Exploring" activation for Stratus before bucket creation via MCP/API.
  5. **Authentication — Application-Level Auth Inside AppSail (`catalyst_auth: false`)**: Retained Argon2id + Data Store `Users`/`UserSessions`/`PasswordResetTokens` + HTTP-only cookies + CSRF because Catalyst's Slate (`*.onslate.in`) and AppSail (`*.catalystappsail.in`) sit on separate domains where Catalyst `signOut()` does not invalidate backend sessions across origins, and closed single-company admin-issued reset tokens / `ADMIN` vs `CLIENT` RBAC require exact preservation.
  6. **Frontend — Zoho Catalyst Slate**: Added `frontend/public/_redirects` (`/* /index.html 200`), updated `InvoiceList.tsx` to poll async `202` OCR jobs via `/api/invoices/{id}/extract/status`, and preserved `VITE_API_BASE_URL` + authenticated Blob previews/downloads.
  7. **Offline Migration Utility (`scripts/migrate_postgres_r2_to_catalyst.py`)**: Created separate dry-run-by-default migration tool requiring `--execute --approve-migration`, with FK-ordered copy, object upload verification, and checkpoint restartability.

---

## Decision 20 — Phase F Live Catalyst Development Deployment & Runtime Interop Fixes (2026-12-02)
- **Context**: Deploying `srijain-api` (AppSail custom Linux AMD64 Docker, `1024 MB`, port `9000`) and `srijain-web` (Slate React + Vite) into `SrijainInvoice` (`Development`) revealed four live platform behaviors not visible in local unit mocks:
  1. **Non-`CATALYST_` Env Key Requirement**: Catalyst AppSail restricts/overwrites user-defined `CATALYST_*` environment keys. `backend/app/config.py` now accepts plain/`ZOHO_*` aliases (`STRATUS_BUCKET_NAME`, `ZOHO_ORG_ID`, `ZOHO_ENVIRONMENT`, `OCR_JOBPOOL_ID`, `OCR_APPSAIL_TARGET_ID`, `INTERNAL_JOB_SECRET`, `OCR_ASYNC_ENABLED`, `GATEWAY_CORS_MANAGED`) while retaining `CATALYST_*` aliases for test compatibility.
  2. **Catalyst Gateway CORS Handling**: Registering `srijain-web-jfwymcdz.onslate.in` via Catalyst Authorized Domains (`cors: true`) makes ZGS handle `OPTIONS` preflight and inject `Access-Control-Allow-Origin` and `Access-Control-Allow-Credentials: true`. `GATEWAY_CORS_MANAGED=true` disables FastAPI's `CORSMiddleware` to avoid duplicate CORS response headers.
  3. **Python SDK & AppSail Job Target URL**: `zcatalyst_sdk.job_scheduling.JobScheduling.job` is a `@property` (not callable), and Catalyst AppSail job execution requires a leading-slash path (`"/api/internal/jobs/ocr-extract"` — omitting `/` produced HTTP `530`).
  4. **Vite Static Env Replacement**: Vite only statically replaces literal `import.meta.env.VITE_API_BASE_URL` / `import.meta.env.PROD` expressions at build time (not dynamic `import.meta` destructuring); `frontend/src/utils/api.ts` was updated accordingly while keeping Node test compatibility via `try/catch`.
- **Decision**: Reused existing protected Stratus bucket `srijaininvoices`, provisioned non-committed secrets (`AUTH_SECRET_KEY`, `INTERNAL_JOB_SECRET`) directly in AppSail runtime config, bootstrapped initial `ADMIN` (`admin@srijainplywoods.in`, `must_change_password=true`) in Data Store `Users`, and deferred Production deployment pending explicit user sign-off.

---

## Decision 21 — Phase G Async OCR Lease Recovery, Single-Pass Grayscale OCR, Bulk Data Store & Document-Wide GST Extraction (2026-12-02)
- **Context**: Phase F live runs showed Catalyst Job Scheduling timing out AppSail callbacks with HTTP `408` after ~34.3s on 10-page invoices (~62.85s OCR + sequential Data Store persistence), while valid GST rates failed extraction when Tesseract dropped `%` signs, split `CGST`/`SGST` across lines, paired `Disc %` with `GST %`, placed summaries on subsequent pages, or leaked rates across HSN codes.
- **Decisions**:
  1. **Bounded Non-Blocking Worker Handoff & Stale Lease Recovery**: `POST /api/internal/jobs/ocr-extract` releases the short per-invoice claim lock once `OcrJobs` records `job_status="RUNNING"` (`updated_at` lease), runs extraction in a bounded `ThreadPoolExecutor(max_workers=2)` worker (re-initializing `zcatalyst_sdk`'s `threading.local()` request tokens inside the worker thread), refreshes `OcrJob.updated_at` via per-page heartbeats, returns `200 OK` if completed within `ocr_callback_wait_seconds=20.0` or `202 Accepted` so Catalyst never hits HTTP `408`, and recovers expired leases cleanly via `recover_stale_ocr_jobs()` (triggered on `POST /api/internal/jobs/recover-stale`, `GET /extract/status`, and `enqueue_ocr_job`), avoiding an always-waking 5-minute Development cron so scale-to-zero (`min_instances=0`) stays intact.
  2. **Single-Pass Grayscale OCR + Conditional Scan Preprocessing**: Replaced double `image_to_string` + `image_to_data` + PNG roundtrips with single-pass `pymupdf.csGRAY` -> `Image.frombytes` -> `pytesseract.image_to_data` text reconstruction, and gated `autocontrast` + `SHARPEN` behind fast histogram/extrema checks (`(p95 - ext_min) < 140 or p95 < 205` or `w < 1000`) so crisp scans incur zero transform overhead.
  3. **Bulk Data Store Persistence**: Added chunked `Table.insert_rows()` (batch size 100) in `CatalystDataStoreSession._apply_changes()` preserving parent `ROWID` resolution and scoped `_hydrate_loaded_relationships()` only to touched relation tables.
  4. **Document-Wide GST Corroboration & Strict Cross-HSN Isolation**: Grouped pages into per-supplier/per-invoice segments, added strict slab mathematical corroboration (`mathematically_corroborated` recorded on `ExtractedLineItem.gst_corroboration`, `gst_evidence`, and `raw_ocr_data["gst_evidence"]`, keeping `is_approved=False` and retaining original printed tax/taxable amounts), and blocked falling back from an unmatched or uncorroborated HSN onto another HSN's rate.


