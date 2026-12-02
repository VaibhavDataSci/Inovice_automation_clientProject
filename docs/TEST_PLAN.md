# Test Plan — Product & Store Automation

Use the actual supplied sample invoice PDFs (`reference/IMG_20261104_0002_NEW.pdf`), original `Product_Master_Data.xlsx`, and original `cust.xlsx`. Do not replace them with invented mock examples.

## Sample Suppliers Named in Project Brief (Ground Truth)
Krishna Woodlam; Krishna Enterprises; Shree Vari Enterprises; Raj Engineers & Suppliers; Ganesh Enterprises; Wood India Trading Company; Shreenathji Apex Pvt Ltd. (7 distinct legal entities verified across all 10 pages).

---

## 1. Track 1: Product Details Functional Scenarios (Verified & Operational)
- [x] Single-page PDF upload (`tests/test_invoices.py::test_single_pdf_upload`).
- [x] Multipage PDF upload (`tests/test_invoices.py::test_multipage_real_sample_upload` with 10-page sample).
- [x] Multiple PDFs in one batch (`tests/test_invoices.py::test_multiple_pdf_batch_upload`).
- [x] Different supplier layouts and multiple product rows (`tests/test_extraction.py::test_parser_multi_supplier_coverage`).
- [x] CGST + SGST, IGST, and direct GST rate normalization (`tests/test_extraction.py`).
- [x] Discounted line and effective unit purchase price (`tests/test_extraction.py::test_parser_multi_supplier_coverage`).
- [x] Genuine retry without duplicate rows (`tests/test_extraction.py::test_extract_invoice_api_idempotency_and_integrity`).
- [x] Raw OCR output retained and linked to source invoice (`tests/test_extraction.py`).
- [x] Edit extracted field (`tests/test_review.py::TestUpdateProductRow`).
- [x] Manual Brand, Group, Sale Price (`tests/test_review.py::TestApproveProductRow`).
- [x] Add/remove product row (`tests/test_review.py::TestAddManualRow`, `tests/test_review.py::TestDeleteProductRow`).
- [x] Block unapproved row from export (`tests/test_review.py::TestApproveProductRow::test_approve_blocked_when_brand_missing`, `test_approve_blocked_when_sale_price_missing`).
- [x] Combine multiple invoices in one workbook (`tests/test_export.py::TestMultiInvoiceCombinedExport::test_multi_invoice_export_row_count`).
- [x] Exactly 29 columns and correct header order (`tests/test_export.py::TestTemplatePreservation::test_exact_29_columns_in_template`, `test_exact_header_text_and_ordering`).
- [x] Numeric fields are numeric cells (`tests/test_export.py::TestMultiInvoiceCombinedExport::test_exported_workbook_data_integrity`).
- [x] Workbook opens in Excel or compatible software (`tests/test_export.py::TestMultiInvoiceCombinedExport::test_exported_workbook_data_integrity`).

---

- [x] **GST-Inclusive Purchase Price & 20% Sale Price Suite** (`tests/test_gst_pricing.py`):
  - Krishna Woodlam (₹3,150, 18% GST, qty 9 $\rightarrow$ ₹413.00 purchase, ₹495.60 sale).
  - Krishna Enterprises (7 lines calculated independently at 18% GST).
  - Shree Vari Enterprises (explicit GST-inclusive Net Amount $\div$ qty without double-taxing).
  - Shreenathji Apex (5% GST on Inv `40/26-27`, 18% GST on Inv `43/26-27` & `45/26-27`).
  - Mixed GST rates across product lines in one invoice (5%, 12%, 18%).
  - Generic GST-inclusive column detection and conflicting Net vs Taxable+GST ambiguity handling.
  - Missing/ambiguous tax evidence (never assumes 18%; sets prices to `None` and blocks approval until resolved).
  - Zero/negative/missing quantity guard and `ROUND_HALF_UP` 2-decimal precision.
  - Manual price override preservation across input edits, OCR re-extraction retries, and explicit reset-to-auto + 29-col export verification.

## 2. Track 2: Store Details Test Specifications

### A. Extraction & Entity Resolution Tests (Phase 2 — COMPLETED)

- [x] **GSTIN format validation** (`test_validate_gstin_valid`, `test_validate_gstin_invalid`):
  - Valid GSTINs for all 7 reference suppliers pass.
  - Short, long, invalid state-code, and malformed GSTINs rejected.
- [x] **PAN derivation from GSTIN** (`test_derive_pan_from_gstin`):
  - `derive_pan_from_gstin("33GLBPK2092G1ZA")` → `"GLBPK2092G"`.
  - Invalid GSTIN returns `None`.
- [x] **Buyer exclusion logic** (`test_buyer_exclusion_logic`):
  - `is_buyer_text(BUYER_GSTIN)` → True.
  - `is_buyer_text("SRI JAIN PLYWOODS & GLASSES")` → True.
  - `is_buyer_text("KRISHNA WOODLAM")` → False.
- [x] **Supplier vs. Buyer Identification** (`test_buyer_never_extracted_as_supplier`):
  - `Sri Jain Plywoods & Glasses` GSTIN `33AAEFJ6707B1ZU` and PAN `AAEFJ6707B` are strictly excluded from supplier extraction across all 10 pages.
- [x] **Supplier name identification accuracy** (`test_supplier_identification_accuracy`):
  - All 10 pages correctly identify the supplying entity name.
- [x] **PAN provenance tracking** (`test_pan_provenance_tracking`):
  - Page 4 (Shree Vari Enterprises): PAN `AABFS8390L` with `pan_source = "extracted"`.
  - Pages 1–3, 5–10: `pan_source = "derived_from_gstin"`.
- [x] **Country defaulting and provenance** (`test_country_defaults_to_india_with_provenance`):
  - Page 7 (Wood India Trading Company): `country = "India"` with `country_source = "extracted"`.
  - All other pages: `country = "India"` with `country_source = "defaulted"` and no OCR country confidence.
- [x] **Supplier mobile extraction** (`test_mobile_is_extracted_from_supplier_not_buyer`):
  - Extract a supplier-side mobile number and ensure the buyer's mobile number is not used.
- [x] **All 10 pages extracted** (`test_all_ten_pages_extracted`):
  - `len(extracted_pages) == 10`.

### B. Unique Store Resolution & Deduplication Tests (Phase 2 — COMPLETED)

- [x] **Multi-page deduplication** (`test_deduplication_yields_seven_unique_stores`):
  - 10 input pages → exactly **7 unique store records**.
  - Krishna Woodlam (P1 + P2) → 1 store, 1 invoice link (invoice `002`).
  - Shreenathji Apex (P8 + P9 + P10) → 1 store, 3 invoice links (`43/26-27`, `40/26-27`, `45/26-27`).

### C. Store Review, Manual Enrichment & Approval Gating Tests (Phase 3 — COMPLETED)
- [x] **Field Editing** (`tests/test_stores.py::TestStoreAPI::test_patch_store_updates_field`):
  - Verify that editing address, mobile, phone, or tax details persists in the database.
  - Verify `is_manually_edited` flag is set (`test_patch_store_marks_manually_edited`).
  - Verify manually edited fields are not overwritten by subsequent OCR runs (`test_manually_edited_store_not_overwritten`).
- [x] **Approval Gating** (`tests/test_stores.py::TestStoreAPI::test_approve_store_missing_mandatory_fields_returns_422`):
  - Approval requires Full Name, Address, State, and Country only; a blank Mobile No does not block approval.
  - An optional Mobile No is rejected unless it contains exactly 10 numeric digits.
- [x] **Optimistic Concurrency**:
  - `PATCH /api/stores/{id}` validates `expected_updated_at` against current record timestamp, preventing concurrent overwrite conflicts.

### D. Store Excel Export Engine Tests — `cust.xlsx` (Phase 5 — COMPLETED)
- [x] **Authoritative Template Preservation** (`tests/test_store_export.py::TestTemplatePreservation`):
  - Verify exported workbook clones `reference/cust.xlsx`.
  - Confirms exact worksheet name `Client Import`.
  - Confirms exactly 18 columns (A through R) in exact order.
  - Confirms header cells match multi-line text and parenthesized constraints.
  - Verifies template sample rows are not exported.
- [x] **Field Mapping Accuracy** (`tests/test_store_export.py::TestFieldMapping`):
  - All 18 columns mapped correctly to matching template headers.
  - Optional fields left blank (`None`) when unavailable.
  - Country defaulting and provenance verified by extraction/repository tests; Store export maps the persisted value.
- [x] **Export Eligibility & Uniqueness** (`tests/test_store_export.py::TestExportEligibility`, `TestMultiStoreExport`):
  - Only approved stores are exported; unapproved stores are blocked.
  - Missing mandatory fields (Full Name, Address, State, Country) block export.
  - Blank Mobile No exports as a blank cell; malformed present values block export.
  - Mobile No text formatting preserves leading zeros.
  - Unresolved `conflicting_gstin` blocks export.
  - Attempting export with 0 eligible stores raises `ValueError` / returns HTTP 422.
  - Each approved supplier entity appears exactly once in the export workbook.
- [x] **Invoice Reference Selection & Association** (`tests/test_store_export.py::TestInvoiceReferenceSelection`):
  - Default primary invoice reference used when no override is specified.
  - Operator-selected invoice override correctly reflected in Document Type and Document No.
  - Selecting an invoice not linked to the store is rejected.
- [x] **REST API & Traceability Flow** (`tests/test_store_export.py::TestStoreExportAPI`, `TestStoreExportTraceability`):
  - `POST /api/export/stores/preview` returns correct breakdown of eligible vs blocked stores.
  - `POST /api/export/stores/generate` creates batch, exports file, and returns batch metadata.
  - `GET /api/export/stores/batches` lists historical exports.
  - `GET /api/export/stores/batches/{id}/download` serves the generated `.xlsx` file.
  - `StoreExportBatch` and `StoreExportItem` records persist in database.
- [x] **Product Export Regression Guard** (`tests/test_store_export.py::TestProductExportRegressionGuard`):
  - Product Master Data template (`reference/Product_Master_Data.xlsx`) remains unaltered with exactly 29 columns and sheet `Item Import`.
- [x] **Post-export Mobile No edit and history preservation**:
  - Reopen an approved/exported store, add a mobile number without re-uploading the invoice, approve and export again.
  - The second export includes the value, the original export remains byte-for-byte unchanged, and no duplicate Store is created.
- [x] **Legacy Store country migration**:
  - A blank Country is defaulted to India/provenance `defaulted`; existing populated country values remain unchanged.

### E. Cross-Track Regression Test (Phase 6 — COMPLETED)
- [x] **Phase 2 prototype baseline**: `.venv/bin/pytest -q` → **113 passed, 0 failed**.
- [x] **Phase 3 integration**: `.venv/bin/pytest -q` → **157 passed, 0 failed**.
- [x] **Phase 4 UI review & validation**: `.venv/bin/pytest -q` → **163 passed, 0 failed** in 67.71s.
- [x] **Phase 5 Store Excel export**: `.venv/bin/pytest -q` → **189 passed, 0 failed** in 71.31s.
- [x] **Phase 6 End-to-End & Regression**: `.venv/bin/pytest -q` → **207 passed, 0 failed** in 70.32s (100% green; zero regressions).

---

## Data Integrity Baseline
- [x] Original PDF persists after restart (`tests/test_storage.py::test_persistence_across_restart`).
- [x] PDF remains linked to correct invoice (`tests/test_invoices.py::test_download_and_view_invoice_pdf`).
- [x] Raw OCR output retained in database (`tests/test_extraction.py`, `tests/test_phase6_verification.py`).
- [x] Re-extracting invoice purges previous product rows to guarantee 0 duplicate product records (`tests/test_extraction.py`).
- [x] Corrections and approvals persist (`tests/test_review.py::TestPersistenceAfterRestart::test_corrections_persist`).
- [x] Invoice metadata is not added to product export (`tests/test_export.py::TestTemplatePreservation::test_exact_29_columns_in_template`).
- [x] Export contains approved rows only (`tests/test_export.py::TestExportEligibilityAndBlocking`).
- [x] Store export contains approved stores only and preserves 18-column `cust.xlsx` (`tests/test_store_export.py`).
- [x] Leading zeros in PIN, Phone No, Mobile No, and Document No are preserved as Text format `@` (`tests/test_phase6_verification.py::TestExcelNumberFormattingAndLeadingZeroPreservation`).
- [x] Complete dual-track end-to-end lifecycle verified without requiring duplicate invoice uploads (`tests/test_phase6_verification.py::TestDualTrackEndToEnd`).

---

## Current Test Execution Log
- `./.venv/bin/pytest -q` — **207 passed, 18 warnings** in 70.32s (Phase 6 — 2026-11-25).
  - 18 Phase 6 End-to-End & Regression tests in `tests/test_phase6_verification.py`: 18/18 passed.
  - 26 Store Excel export tests in `tests/test_store_export.py`: 26/26 passed.
  - 50 Store database, repository, API, and validation tests in `tests/test_stores.py`: 50/50 passed.
  - 10 Store extraction prototype tests in `tests/test_store_extraction.py`: 10/10 passed.
  - 103 existing Product Details tests: 103/103 passed (zero regressions).
- `cd frontend && npm run build` — **passed with 0 errors** in 1.53s (`tsc -b && vite build`).


---

## Cascade Invoice Deletion Test Coverage (`tests/test_cascade_deletion.py`)
- Single-invoice deletion removes `ProductRow`, `StoreInvoiceLink`, and active `Store` record.
- Multi-invoice supplier deletion removes only the deleted invoice's `ProductRow` and `StoreInvoiceLink`, retains the `Store` and remaining links, leaves unrelated stores untouched, and deterministically reassigns the primary invoice when the primary is deleted.
- Deleting the final remaining invoice removes the supplier from active Store Details.
- Historical `ExportBatch`, `StoreExportBatch`, `StoreExportItem`, and generated `.xlsx` files remain intact and downloadable unchanged; export previews exclude deleted invoices, products, and archived stores.
- Repeated deletion requests return `404` safely.
- Simulated DB failure rolls back the transaction cleanly, preserving all DB records and the physical PDF file.
- Re-uploading a new invoice for a previously deleted/archived supplier creates a fresh active `Store` record cleanly.


---

## Synthetic Mobile Identifier Test Coverage (`tests/test_synthetic_mobile.py`)
- Configuration disabled by default; validation of allowed first digits (`1–5`), rejection of `6–9`/`0`, non-10-digit bounds, inverted ranges, and partial configuration.
- Missing configuration blocks export of suppliers lacking `mobile_no` with HTTP 422 while allowing exports of suppliers that already have actual `mobile_no`.
- Sequential allocation, collision avoidance against pre-existing actual/manual numbers, persistence across repeated exports, and `@` text formatting in `cust.xlsx`.
- Concurrency test (`ThreadPoolExecutor`) verifying 10 parallel allocations produce 10 unique sequential 10-digit identifiers starting with `1–5`.
- Manual replacement and OCR replacement permanently retire the old synthetic identifier (`status='retired'`), prevent reuse, and leave previous export workbooks unchanged.


---

## Client Authentication & Security Test Coverage (`tests/test_auth.py`)
- Argon2id password hashing (`$argon2id$`) and timing-equalized invalid email / wrong password rejection (`HTTP 401`).
- Unauthenticated access blocked (`HTTP 401`) across all invoice, PDF file, review, product, store, and Excel export routes while `/` and `/api/health` stay public.
- Successful login sets `HttpOnly`, `SameSite=Lax` session cookie (`Secure` in `ENVIRONMENT=production`) and restores session via `GET /api/auth/me`.
- Server-side session revocation on logout (`POST /api/auth/logout`) and session expiry (`HTTP 401`).
- Double-submit CSRF enforcement (`HTTP 403` on missing/mismatched `X-CSRF-Token` for unsafe methods).
- Brute-force login rate limiting & DB account lockout (`HTTP 429` + `Retry-After`).
- RBAC enforcement: `CLIENT` users blocked from `/api/auth/admin/*` (`HTTP 403`) while able to run full invoice/product/store/export workflows.
- Admin user creation, deactivation (immediate session revocation + login rejection), self-deactivation guard, password change, and single-use password reset token confirmation + reuse rejection.
- One-time initial admin CLI bootstrap (`backend.app.cli.create_admin`) preventing creation of multiple initial administrators.
- Idempotent `migrate_auth_schema` verifying existing business data remains intact.


---

## PostgreSQL & Alembic Migration Test Coverage (`tests/test_postgresql_alembic.py`)
- Render URL normalization (`postgres://`, `postgresql://` → `postgresql+psycopg://`, SQLite preserved).
- Alembic `upgrade head` → `downgrade base` → `upgrade head` + idempotent startup helpers on SQLite (`render_as_batch=True`) and live PostgreSQL 18.
- Full relational integrity on PostgreSQL: `users`, `user_sessions`, `invoices`, `product_rows` (JSON + cascade delete), `stores`, `store_invoice_links` (`uq_store_invoice_link`, primary reassignment, archival on last invoice deletion), `synthetic_mobile_allocations` (allocation, retirement, permanent non-reuse), and `export_batches` / `store_export_batches` / `store_export_items`.
- Transactional SQLite-to-PostgreSQL migration dry-run & execution integrity verification (`scripts/migrate_sqlite_to_postgres.py`) on disposable databases.
- End-to-end FastAPI HTTP endpoints (`login`, `GET /api/invoices`, `GET /api/stores`, `PATCH`, `approve`, `export`, `DELETE`) running against PostgreSQL.


---

## Docker Containerization Verification (Phase 2)
- Built `backend/Dockerfile` with `.dockerignore` (`933.72 kB` context) verified clean of `.env`, `data/`, `.git/`, `reference/*.pdf`, `.venv/`, `frontend/`, and running as non-root `appuser` (`uid=10001`).
- Verified `tesseract 5.5.0` (`eng`/`osd` tessdata) and `TesseractOCRProvider` PDF OCR execution inside the running Linux container.
- Verified Render dynamic `PORT=10000` binding (`127.0.0.1:8010->10000/tcp`), container `HEALTHCHECK=healthy`, `GET /api/health`, and `HTTP 401` on unauthenticated `/api/invoices`.
- Verified `alembic upgrade head`, `alembic current` (`0001 (head)`), `alembic check` (`No new upgrade operations detected`), and all 5 live PostgreSQL tests against the Docker Compose `postgres:16-alpine` service.


---

## Cloudflare R2 File Storage Verification (Phase 3 — `tests/test_r2_storage.py`)
- **Storage Factory & Config**: Verifies `STORAGE_BACKEND=local` defaults to `LocalStorageService`, `STORAGE_BACKEND=r2` builds `S3StorageService` with auto-derived `https://<account>.r2.cloudflarestorage.com`, and missing `R2_*` credentials raise `StorageConfigurationError` safely without leaking secret keys.
- **CRUD, Streaming & Key Validation**: Verifies `put_object`, `get_object`, chunked `open_stream`, `head_object`, `delete_object`, `head_bucket` healthchecks, filename sanitization, path traversal blocking, and `StorageOperationError` wrapping of S3 `ClientError`/`BotoCoreError`.
- **End-to-End FastAPI R2 Workflow**: Verifies login/CSRF, invoice upload (`invoices/{id}/...`), PDF streaming (`GET /api/invoices/{id}/file`), OCR retry (`POST /api/invoices/{id}/extract`), 29-column product export (`exports/products/{batch_id}.xlsx`), 18-column store export (`exports/stores/{batch_id}.xlsx`), unauthenticated 401 enforcement, invoice deletion cleanup preserving exports, missing-object 404 handling, and orphan R2 object cleanup when `db.commit()` fails.
- **PostgreSQL 16 + R2 & Docker Parity**: Verified **14 passed, 0 failed** across `tests/test_postgresql_alembic.py` + `tests/test_r2_storage.py` against live Compose `postgres:16-alpine`, Docker image `boto3==1.44.17` runtime checks, and **295 passed, 4 skipped (live-Postgres env-gated), 0 failed** on the full SQLite regression suite.


---

## Production Deployment & CI/CD Verification (Phase 4 — `tests/test_production_readiness.py`)
- **Production Config & SQLite Refusal**: Verifies `APP_ENV=production` rejects missing/default `DATABASE_URL` fallback, rejects explicit `sqlite:///...` URLs on subprocess import without creating `.db` files, rejects `STORAGE_BACKEND=local`, rejects short `AUTH_SECRET_KEY`, rejects wildcard/missing `CORS_ALLOWED_ORIGINS`, and accepts complete valid production configuration.
- **Security & Reliability Controls**: Verifies HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/auth/*`), automatic disabling of `/docs`, `/redoc`, and `/openapi.json` in production, early-abort bounded upload chunking (`_read_upload_bounded`), and Tesseract per-page timeout + concurrency semaphore enforcement.
- **CI/Render Configs & Complete Post-Edit Suite**: Validated `render.yaml` and `.github/workflows/ci.yml` YAML/job schemas; verified Docker container non-root `appuser`, Tesseract 5.5.0 (`eng`), excluded files, `/api/health`, live PostgreSQL 16 Alembic upgrade/downgrade/upgrade/check (`0001`), **309 passed, 0 failed, 0 skipped** across the full pytest suite (SQLite + PostgreSQL 16 combined), frontend `typecheck` / `lint` / `build` / `npm audit` (0 high vulnerabilities), and `data/app.db` untouched.


---

## Cross-Origin Frontend & Backend Integration Verification (Phase 5)
- **Backend Cross-Origin & Security Suite (`tests/test_phase5_cross_origin.py`)**:
  - Verifies `AUTH_COOKIE_DOMAIN` set on `login`, `get_me`, and `logout` cookies (`Domain=.example.com`); verifies `validate_production_config()` rejects `.onrender.com`/`.vercel.app` public suffixes, scheme/port in domain, CORS parent-domain mismatch, invalid `SameSite`, and `SameSite=none` without `Secure=true`.
  - Verifies credentialed CORS preflight & `Access-Control-Allow-Credentials`, CSRF enforcement (`403` without `X-CSRF-Token`), authenticated PDF streaming, 29-column Product `.xlsx` download, 18-column Store `.xlsx` download, and `401` blocking after logout across origins.
  - Verifies PII redaction in `caplog` (no user email, supplier name, GSTIN, or invoice number emitted).
- **Frontend Unit Tests (`frontend/tests/api.test.ts`, Node `--experimental-strip-types --test`)**:
  - **7 passed, 0 failed**: covers `resolveApiUrl` (dev proxy vs `VITE_API_BASE_URL`, `/api/api` dedupe, missing prod config safety), CSRF + `credentials: 'include'` injection, `fetchAuthenticatedBlobUrl` (PDF/Excel Blob + `401` expiry + HTML misroute guard), `downloadAuthenticatedFile` (`URL.revokeObjectURL` cleanup), and `frontend/vercel.json` validation.
- **Full Combined Post-Edit Suite**: **313 passed, 0 failed, 0 skipped** in `65.09s` (SQLite + live Compose PostgreSQL 16), plus frontend `typecheck`, `lint`, `test`, `build` (`1.38s`), and `npm audit --omit=dev --audit-level=high` (`0` vulnerabilities).
