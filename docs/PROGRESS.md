# Project Progress

The coding agent must update this file at the end of every work session. Do not claim completion without test evidence.

## Current status
- **Active Module**: Authentication & Unified Platform (Track 1 + Track 2)
- **Current Phase**: Secure Client Authentication Implementation (**COMPLETED**)
- **Baseline Status**:
  - **Authentication & Access Control**: Enabled application-wide with `ADMIN` and `CLIENT` roles, Argon2id password hashing (`argon2-cffi`), PostgreSQL/SQLite persistent DB sessions (`user_sessions`), HTTP-only `invoice_session` cookies, double-submit `invoice_csrf` + `X-CSRF-Token` verification, login brute-force rate limiting + DB lockout, single-use admin-issued password reset tokens, and one-time initial-admin CLI setup (`python -m backend.app.cli.create_admin`). All sensitive invoice, product, store, PDF, and export endpoints are protected; only `/`, `/api/health`, `/api/auth/login`, and `/api/auth/password-reset/confirm` remain public.
  - **Track 1 (Product Details Extraction)**: Fully operational. Centralized `pricing_service.py` computes GST-inclusive unit Purchase Price (`(Taxable × (1 + GST/100)) ÷ Qty` or `Net Amt ÷ Qty` when net already includes GST, using `Decimal` `ROUND_HALF_UP` to 2 decimal places) and auto-populates `Sale Price = Purchase Price × 1.20`. 29-column `Item Import` export preserved intact.
  - **Track 2 (Store Details Extraction)**: Fully operational and preserved without regressions.
  - **Full test suite**: **285 tests passing (100% green)** across 14 test modules (including 14 dedicated security & workflow tests in `tests/test_auth.py`).
  - **Frontend build**: Production build passes cleanly with 0 TypeScript errors (`tsc -b && vite build` in 1.43s).
  - **Status**: **All Phases (0 to 6), Change Requests & Authentication Implementation Completed**.
- **Last updated**: 2026-12-01

---

## Confirmed Requirements

### Unified Platform & Shared Ingestion
- Client: **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`).
- Scanned supplier tax-invoice PDFs; batch and multipage support.
- Offline Tesseract 5.5.4 + PyMuPDF hybrid OCR engine shared between Product and Store pipelines.
- Persistent file storage with SHA-256 duplicate warning.

### Track 1: Product Details Extraction (Operational)
- Product line items extracted with HSN, quantity, unit, taxable amount, explicit net amount (when provided), and evidence-based GST rates (never defaulting to 18%).
- GST-inclusive Purchase Price formula: $(\text{Taxable} \times (1 + \frac{\text{GST}}{100})) / \text{Qty}$ or $\text{Net Amt} / \text{Qty}$ (when already GST-inclusive), rounded to 2 decimal places (`ROUND_HALF_UP`).
- Automatic Sale Price formula: $\text{Purchase Price} \times 1.20$ (20% markup), editable with manual override preservation (`auto_calculated` vs `manual`).
- Brand and Group manually entered by operator.
- No matching against the 992 existing product records.
- Human approval required before export.
- Exact 29-column supplied Excel template (`Product_Master_Data.xlsx`, sheet `Item Import`).

### Track 2: Store Details Extraction (New Module)
- Extract details of the **supplier issuing the invoice**, NOT Sri Jain Plywoods & Glasses (buyer).
- Extract available supplier details: Full Name, Address, City, State, Country, PIN, Email ID, Phone No, Mobile No, PAN, GSTIN, Document Type, Document No.
- **Explicit PAN Provenance**: Extract directly when printed (`extracted`); optionally derive from validated GSTIN (`derived_from_gstin`). Maintain provenance so extracted and derived values are distinguishable.
- **Country Defaulting**: Missing Country defaults to `India` with `country_source = "defaulted"`; extracted and manually entered values retain distinct provenance.
- **Multiple Invoice Document References**: Link all invoices to the store; do not auto-overwrite Document No; allow operator to select source invoice for export.
- **Duplicate Supplier Identification**: GSTIN is primary; PAN is secondary; name/address similarity flags *suspected duplicate* for human review (never auto-merge). Conflicting GSTINs always require human review.
- **Zero Fabrication**: Leave unavailable information blank. Never invent phone numbers, dates of birth, or credit limits.
- Store approval fields: Full Name, Address, State, Country. Mobile No is optional; if present, it must contain exactly 10 numeric digits.
- Existing stores with blank Country are defaulted safely on startup; populated Country values are preserved.
- An approved Store can be reopened to add Mobile No; subsequent exports create new immutable historical files without duplicate supplier records.
- Independent review, approval, and Excel export workflows.
- Exact 18-column supplied Excel template (`reference/cust.xlsx`, sheet `Client Import`).

---

## Phase Checklists

### Track 1: Product Details Extraction (Completed)
- [x] Phase 0 — Repository audit
- [x] Phase 1 — Foundation
- [x] Phase 2 — Invoice upload
- [x] Phase 3 — OCR extraction
- [x] Phase 4 — Normalization, validation & Human review workspace
- [x] Phase 5 — Exact 29-column Excel export engine
- [x] Phase 6 — End-to-end hardening/deployment

### Track 2: Store Details Extraction (Completed)
- [x] Phase 0 — Repository audit & architecture understanding
- [x] Phase 1 — Requirements and documentation finalisation
- [x] Phase 2 — Store extraction OCR prototype
- [x] Phase 3 — Integration into the existing application
- [x] Phase 4 — Store review and validation workflow
- [x] Phase 5 — Store Excel export
- [x] Phase 6 — End-to-end testing and regression verification

---

## Session log

### Secure Client Authentication Implementation (2026-12-01)

#### Features & Security Controls Delivered
- **Models & Migration (`backend/app/models/auth.py`, `backend/app/database.py::migrate_auth_schema`)**:
  - Added `users` (`ADMIN | CLIENT`, Argon2id hashes, lockout counters), `user_sessions` (HMAC-SHA256 hashed tokens, bound `csrf_token`, expiry & revocation), and `password_reset_tokens` (single-use, short-lived hashed tokens).
  - Idempotent migration creates auth tables cleanly without altering existing `invoices`, `product_rows`, `stores`, or export history.
- **Auth Service, Dependencies & Routes (`backend/app/services/auth_service.py`, `backend/app/api/dependencies/auth.py`, `backend/app/api/routes/auth.py`, `backend/app/main.py`)**:
  - HTTP-only `invoice_session` cookie (`SameSite=Lax`, auto `Secure=True` in production) and double-submit `invoice_csrf` + `X-CSRF-Token` validation on all unsafe methods.
  - Dual sliding-window IP/email rate limiting + persistent DB per-account lockout (`HTTP 429` + `Retry-After`) and timing-equalized failed login responses (`HTTP 401`).
  - Protected all `invoices`, `review`, `export`, `stores`, `store_export`, PDF streaming/download, and Excel export download endpoints; kept only `/`, `/api/health`, `/api/auth/login`, and `/api/auth/password-reset/confirm` public.
  - Admin endpoints (`GET/POST /api/auth/admin/users`, `deactivate`, `activate`, `reset-password`, `reset-token`) restricted strictly to `ADMIN` (`HTTP 403` for `CLIENT`).
  - Immediate session revocation on logout, account deactivation, password change, and password reset.
- **Initial Admin CLI & Config (`backend/app/cli/create_admin.py`, `backend/app/config.py`, `.env.example`)**:
  - Added `python -m backend.app.cli.create_admin` reading credentials from interactive `getpass` or `INITIAL_ADMIN_*` env vars, refusing creation of multiple initial admins, with no default credentials in source code.
  - Enforces strong `AUTH_SECRET_KEY` (>= 32 chars) when `ENVIRONMENT=production`; single-origin Docker Compose + Caddy compatible.
- **Frontend Auth UI (`frontend/src/utils/api.ts`, `frontend/src/components/LoginPage.tsx`, `frontend/src/components/AccountAndUsersModals.tsx`, `frontend/src/App.tsx`, and all component API calls)**:
  - Clean Login page (email, password show/hide toggle, error & session-expired notices, reset-token confirmation tab), session restoration on refresh (`GET /api/auth/me`), logout button, Change Password modal, and Admin Users management modal.
  - Zero tokens or passwords stored in `localStorage` or `sessionStorage`.

#### Test Results
- **Backend Test Suite (`.venv/bin/pytest -q`)**: **285 passed, 0 failed** (19 warnings) in 163.77s across all 14 test modules (all existing suites executed with real authentication & CSRF enabled, plus 14 new security/auth tests in `tests/test_auth.py`).
- **Frontend Production Build (`npm --prefix frontend run build`)**: `tsc -b && vite build` passed cleanly with 0 errors in 1.43s.

---

### Change Request — GST-Inclusive Purchase Price & Automatic 20% Sale Price Calculation (2026-12-01)

#### Features & Safeguards Delivered
- **Centralized Pricing Engine (`backend/app/services/pricing_service.py`)**:
  - Uses `Decimal` (`ROUND_HALF_UP` to 2 decimal places) to compute GST-inclusive Purchase Price and 20% Sale Price markup (`Purchase Price × 1.20`) per product line independently.
  - Handles `taxable_excl_gst` (`(Taxable × (1 + GST/100)) ÷ Qty`) and `net_incl_gst` (`Net Amt ÷ Qty` without double-taxing, e.g., Shree Vari Enterprises), plus net-vs-taxable reconciliation.
  - Missing or ambiguous tax rate/basis never assumes 18% GST and sets `purchase_price = None`, `sale_price = None`, `pricing_confidence = "uncertain"`.
- **OCR Parser & Persistence (`parser.py`, `product_row.py`, `database.py`, `extraction_service.py`, `review.py`, `validation_service.py`)**:
  - Fixed `_parse_shree_vari` to extract true `taxable_amount`, `net_amount` (`Net Amt`), and line-level CGST/SGST (`9% + 9% = 18%`).
  - Enhanced `_parse_generic_table` and `_detect_page_tax_context` for generic GST-inclusive columns and multi-rate invoices.
  - Added idempotent SQLite startup migration `migrate_product_pricing_columns` (`raw_net_amount`, `tax_treatment`, `gst_included_in_amount`, `purchase_price_source`, `sale_price_source`, `pricing_confidence`, `pricing_breakdown`).
  - Preserves manual price overrides (`manual`) across input edits and OCR re-extraction retries, with optional explicit `recalculate_prices` reset.
- **Product Review UI (`ReviewWorkspace.tsx`, `ExpandedProductEditor.tsx`, `types.ts`)**:
  - Auto-populates both Purchase Price and Sale Price (`+20%`), displays calculation breakdown card, detected GST rate & tax basis badge, `Auto` vs `Manual` provenance badges, and flags uncertain rows for human verification.

#### Test Results
- **Automated Tests**: 271 passed (100% green) across 13 test modules (including 23 dedicated tests in `tests/test_gst_pricing.py` covering Krishna Woodlam, Krishna Enterprises, Shree Vari Enterprises, Shreenathji Apex, all 59 extracted rows & 29-col Excel export, and idempotent legacy DB pricing backfill).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.67s.

### Bug Fix — Legacy DB Pricing Backfill & UI Auto-Calculation State (2026-12-01)

#### Root Causes Fixed
1. **Unmigrated Legacy `product_rows` Records (`backend/app/database.py`, `backend/app/models/product_row.py`)**:
   - `migrate_product_pricing_columns()` previously only executed `ALTER TABLE ADD COLUMN` with defaults (`pricing_confidence = 'uncertain'`, `pricing_breakdown = NULL`), leaving existing DB rows (e.g., Krishna Woodlam `802 GL PBDL` at `Purchase Price = 350.0`, `Sale Price = NULL`) untouched.
   - Added idempotent `backfill_legacy_product_pricing(bind)` invoked by `migrate_product_pricing_columns(bind)` to recalculate non-approved rows where `pricing_breakdown is None` (handling both SQL `NULL` and JSON `'null'` via `JSON(none_as_null=True)`), preserving manual price overrides and re-running validation warnings.
   - Re-extracted live database invoice `4c333ca99df240a0870069a2f526bb06` (`reference/IMG_20261104_0002_NEW.pdf`); verified all 59 rows populated with `0` missing `purchase_price`, `0` missing `sale_price`, and `0` uncertain rows.
2. **Frontend Auto-Preview vs Manual Override State (`frontend/src/utils/pricing.ts`, `frontend/src/components/ReviewWorkspace.tsx`, `frontend/src/components/ExpandedProductEditor.tsx`)**:
   - Extracted shared `computeWorkingPricing(row, edits)` helper. `ReviewWorkspace.tsx` no longer writes auto-calculated `purchase_price`/`sale_price` into `editStates` when input fields (`raw_quantity`, `raw_taxable_amount`, `raw_net_amount`, `gst_rate`, `tax_treatment`) change, preventing `PATCH` requests from falsely marking auto-calculated prices as `"manual"`.
   - `ExpandedProductEditor.tsx` and `ReviewWorkspace.tsx` now read live `workingPricing` state for tax basis badges, uncertain warnings, Reset to Auto previews, `Net Amount` vs `Taxable Amount` input selection, and live Calculation Breakdown cards.
3. **Manual Purchase Price Confidence (`backend/app/api/routes/review.py`)**:
   - Manual `purchase_price` updates now set `pricing_confidence = "confident"` (when `gst_rate` is present) and refresh `pricing_breakdown`, and `raw_net_amount`, `tax_treatment`, and `sale_price` trigger reopening on previously approved rows.

---

### Change Request — Unique Synthetic Mobile Number Generation (2026-11-28)

#### Features & Safeguards Delivered
- **Configuration (`backend/app/config.py`)**:
  - Added `SYNTHETIC_MOBILE_PREFIXES` (`1,2,3,4,5`), `SYNTHETIC_MOBILE_START`, and `SYNTHETIC_MOBILE_END` (disabled by default until client configures approved range).
  - Enforced strict validation: 10 digits, allowed first digits `1–5` only (never `6–9` or `0`), valid start/end ordering, and no overlap with disallowed prefixes.
- **Allocator & Provenance (`backend/app/services/synthetic_mobile.py`, `backend/app/models/store.py`)**:
  - Added `stores.mobile_source` (`ocr_extracted`, `manual`, `synthetic_placeholder`, `none`) and `synthetic_mobile_allocations` table (`mobile_no` PK, `status` = `active | retired`).
  - Concurrency-safe sequential allocation (`threading.Lock` + DB PK + nested savepoints) checking against all real and synthetic numbers.
  - Replaced synthetic identifiers (manual or OCR) are permanently retired and never reused.
- **Store Export & UI (`backend/app/services/store_excel_exporter.py`, `frontend/src/components/StoreWorkspace.tsx`)**:
  - Missing configuration blocks export of suppliers lacking Mobile No with HTTP 422 while allowing exports of suppliers that already have valid 10-digit numbers.
  - Allocated synthetic numbers persist on `Store` and export as `@` text in `cust.xlsx`.
  - UI clearly distinguishes `Synthetic Placeholder` from `Extracted from supplier invoice` and `Manually entered`.

#### Test Results
- **Automated Tests**: 244 passed (100% green) across 12 test modules (including 16 new tests in `tests/test_synthetic_mobile.py`).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.33s.

---

### Critical Bug Fix — Cascade Invoice Deletion Across Product & Store Details (2026-11-26)

#### Issues Resolved
1. **Stale Store Records & Missing Cascade**:
   - Added `is_active` lifecycle flag to `Store` (`backend/app/models/store.py`) and startup migration/cleanup (`cleanup_store_invoice_links` in `backend/app/database.py`).
   - Implemented `StoreRepository.handle_invoice_deletion(invoice_id)` executed transactionally inside `DELETE /api/invoices/{invoice_id}` before storage file purge.
   - Multi-invoice suppliers retain their `Store` and remaining associations; if the deleted invoice was primary, the earliest remaining association (`linked_at` ascending) is promoted to primary and updates `default_document_no`/`default_document_type`.
   - When 0 active associations remain, unexported stores are hard-deleted and previously exported stores are archived (`is_active = False`) so historical `StoreExportBatch`/`StoreExportItem` records and `.xlsx` files remain intact while disappearing from all active Store lists, counts, previews, and deduplication lookups.
2. **Frontend Stale Selections & Counts**:
   - Added `dataVersion` propagation in `App.tsx` to `ExportDashboard`, `StoreWorkspace`, and `StoreExportDashboard`.
   - `ExportDashboard.tsx` now prunes deleted/ineligible invoice IDs from `selectedInvoiceIds` and refreshes export previews automatically.
   - `StoreWorkspace.tsx` and `StoreExportDashboard.tsx` refresh active stores, status counts, selected store panels, and export previews immediately after deletion.

#### Test Results
- **Automated Tests**: 228 passed (100% green) across 11 test modules (including 5 new tests in `tests/test_cascade_deletion.py`).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.39s.
- **Dev Database**: 0 active orphan stores remaining.

---

### Bug Fix — Store Details PDF Preview and Duplicate Invoice References (2026-11-26)

#### Issues Resolved
1. **Issue 1 — View PDF returns Not Found**:
   - Resolved URL mismatch by adding `@router.get("/{invoice_id}/pdf")` as an explicit decorator alias for `get_invoice_file()` in `invoices.py`, and updated frontend to `/api/invoices/${lnk.invoice_id}/file`.
   - Enabled SQLite foreign key enforcement (`PRAGMA foreign_keys = ON;`) on engine connection.
   - Added startup migration utility `cleanup_store_invoice_links()` in `database.py` and invoked in `main.py` lifespan to remove orphan links.
   - Explicitly delete linked `StoreInvoiceLink` records prior to deleting an invoice in `delete_invoice()`.
   - Guarded Store API `_build_response()` to exclude orphan links and populate original `filename` and `file_hash`.
2. **Issue 2 — Duplicate Associated Invoice Options**:
   - Prevented duplicate links in `StoreRepository.upsert_from_extraction()` when uploading identical file hashes.
   - Implemented document-reference grouping (`useMemo`) in `StoreWorkspace.tsx` so identical document numbers/dates render as a single selectable radio option.
   - If multiple source files exist for that document reference, rendered a `(X source files)` badge alongside individual `View PDF` buttons for each source file, maintaining complete auditability without duplicate clutter.

#### Test Results
- **Automated Tests**: 223 passed (100% green) across all 10 test modules.
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors.
- **Dev Database**: 0 orphan links remaining.

---

### UI Enhancement — Expanded Product Details Editing Workspace (2026-11-26)

#### Features & Improvements Delivered
- **"Expand Editor" Toolbar & Row Action**:
  - Added a clearly visible "Expand Editor" button in the right-side product panel toolbar in `ReviewWorkspace.tsx`.
  - Added individual row-level expand icon buttons in the compact review table, enabling instant jump to any specific product in the expanded editor.
- **Large Expanded Workspace Component (`ExpandedProductEditor.tsx`)**:
  - Built a near-full-screen modal workspace giving maximum horizontal and vertical space for comfortable review and editing.
  - Organized product fields into 4 structured, spacious cards:
    1. *Product Information*: Type (Product/Service selector), HSN/SAC code, and full-width multi-line Product Description textarea (rows=3) without truncation.
    2. *Quantity & Packaging*: Invoiced Quantity (monospaced, right-aligned) and Unit of Measurement.
    3. *Pricing & Taxation*: Taxable Line Amount, Purchase Price (with auto-recalculation formula badge Taxable ÷ Qty), GST Rate (with standard rate validation), and Sale Price (prominently styled for mandatory entry).
    4. *Classification (Mandatory Manual Entry)*: Brand and Group fields highlighted in an accent container for ERP Item Import compliance.
  - Generous input heights (`h-11`), readable typography, field-level validation indicators, and "Modified" dirty badges.
- **Product Navigation & Unsaved Changes Protection**:
  - Added "Previous Product" and "Next Product" navigation buttons.
  - Prominent "Product X of Y" counter (e.g. `Product 12 of 59`).
  - Quick jump dropdown selector listing all products with status indicators (`✓` Approved / `!` Incomplete).
  - Unsaved changes confirmation dialog: warns before navigating to another product or closing, offering "Save & Continue", "Discard & Continue", or "Stay on Item".
- **Integrated Invoice Reference**:
  - Embedded invoice PDF viewer alongside the expanded form with page navigation and automatic page synchronization based on the active product's `page_number`.
  - "Hide Invoice / Show Invoice" toggle button allowing operators to switch between a 60/40 split view and a 100% full-width form.
  - "Pop Out PDF" button to open the full invoice PDF in a new browser tab.
- **Save & Direct Approval Actions**:
  - Dedicated "Save Changes" action with loading indicator and keyboard shortcut (`Ctrl+S` / `Cmd+S`).
  - Integrated "Approve Product" / "Reopen Product" button directly in the modal footer.
  - Discard Edits / Cancel action to revert local changes for the current item.
- **Preserved Existing Workflows**:
  - Compact table, bulk Brand/Group modal, status counters, Mark Reviewed, and 29-column Excel export remain 100% operational.
- **Verification & Testing**:
  - Frontend production build: `npm run build` passes cleanly with 0 errors in 1.37s.
  - Full backend test suite: 218/218 tests passing (100% green).

#### Features & Improvements Delivered
- **Critical Excel Number Formatting & Leading-Zero Guarantee**:
  - Implemented explicit text number format `@` for text/identifier/phone/PIN columns in `StoreExcelExporter`.
  - Validated that values with leading zeros (PIN `012345`, Phone `0442345678`, Mobile `9876543210` 10 digits, Document No `002`) remain string cells (`type='s'`) with text format `@` without truncation or auto-cast to integer.
  - Confirmed optional/blank cells remain empty without string `"None"`.
  - Confirmed numeric fields (`Opening Balance`, `Credit Limit`) remain numeric floats.
- **Dual-Track End-to-End Lifecycle Verification (`tests/test_phase6_verification.py`)**:
  - Upload invoice PDF -> shared ingestion & OCR -> dual independent review & manual enrichment -> dual approval gating -> independent 29-col (`Product_Master_Data.xlsx`) and 18-col (`cust.xlsx`) Excel exports -> download & openpyxl structure inspection.
  - Verified complete separation of concerns: Product export has zero store metadata columns; Store export has zero product line items.
- **Multi-Invoice & Supplier Deduplication Verification**:
  - Verified multiple invoices from same supplier link to 1 Store record without duplication.
  - Verified distinct suppliers in the same batch resolve to separate Store records.
  - Verified slight supplier name variations with matching GSTIN deduplicate into a single store.
  - Verified PAN-matching fallback when GSTIN is missing.
  - Verified conflicting GSTINs flag `conflicting_gstin` for operator review.
  - Verified manual duplicate resolution actions (`keep_separate` and `merge_into`).
- **Failure, Error Isolation & Recovery Scenarios**:
  - Verified graceful rejection of non-PDF, 0-byte, and corrupted uploads.
  - Verified store extraction failure does not crash or corrupt product extraction (error isolation).
  - Verified export gating blocks unapproved or incomplete stores with HTTP 422.
  - Verified missing export batch downloads return HTTP 404.
- **Client Handover Documentation (`docs/CLIENT_HANDOVER.md`)**:
  - Authored comprehensive client operational guide detailing application startup, invoice upload, dual-track review, approval rules, export generation, error resolution table, and known limitations.
- **Testing & Verification Summary**:
  - 18 new comprehensive Phase 6 verification tests in `tests/test_phase6_verification.py`.
  - Full test suite: **207 passed, 0 failed (100% green)** in 70.32s across 10 test modules.
  - Zero regressions on Track 1 (103/103 product tests passing).
  - Frontend production build: `npm run build` completed in 1.53s with **0 TypeScript errors**.

### Phase 5: Store Excel Export Using cust.xlsx (2026-11-25)

#### Features & Improvements Delivered
- **Excel Template Preservation (`reference/cust.xlsx`)**:
  - Inspected template using openpyxl: verified worksheet name `Client Import` and exact 18-column structure (Columns A through R) with multi-line headers and parenthesized constraints.
  - Verified no sample records exist in template (`max_row == 1`); preserved original styles, widths, and cell formatting.
  - Enforced strict cloning architecture: `StoreExcelExporter` clones `reference/cust.xlsx` into `data/storage/store_exports/Export_ClientImport_<timestamp>_<id[:8]>.xlsx` via `StorageService`.
- **Database Models & Schemas**:
  - `StoreExportBatch` (`backend/app/models/store_export.py`): tracks `id`, `filename`, `file_path`, `store_count`, `store_ids` (JSON), `invoice_references` (JSON), `exported_by`, `created_at`.
  - `StoreExportItem` (`backend/app/models/store_export.py`): tracks `id`, `batch_id`, `store_id`, `selected_invoice_id`, `document_no_used`, `document_type_used`.
  - Pydantic schemas (`backend/app/schemas/store_export.py`): `StoreExportPreviewItem`, `StoreExportPreviewResponse`, `StoreExportGenerateRequest`, `StoreExportBatchResponse`, `StoreExportHistoryResponse`.
- **Backend Service (`backend/app/services/store_excel_exporter.py`)**:
  - `validate_store_for_export(store, selected_invoice_id)`: Enforces `approved` review status, 0 `conflicting_gstin`, 4 mandatory fields (`full_name`, `address`, `state`, `country`), validates an optional 10-digit mobile number, and requires a valid linked invoice reference.
  - `map_store_to_18_columns(store, link)`: Exact field-to-column mapping adhering to `docs/EXCEL_MAPPING.md`.
  - `get_preview(db, store_ids, invoice_selections)`: Previews eligible vs blocked counts, blocking reasons, and mapped values.
  - `export_stores(db, store_ids, invoice_selections, storage, exported_by)`: Clones template, validates worksheet `Client Import` and 18 headers, writes approved store rows, records batch and items, saves via storage service.
  - Deduplication: One row per unique approved supplier entity in an export workbook.
- **REST API Endpoints (`backend/app/api/routes/store_export.py`)**:
  - `POST /api/export/stores/preview`: Validates selection and returns item-level eligibility breakdown.
  - `POST /api/export/stores/generate`: Generates export file, writes audit trail, returns HTTP 200 or HTTP 422 if 0 eligible stores.
  - `GET /api/export/stores/batches`: Lists historical batches with store counts, dates, and download links.
  - `GET /api/export/stores/batches/{batch_id}/download`: Serves exported `.xlsx` file with `Content-Disposition: attachment`.
- **Frontend Export UI (`frontend/src/components/StoreExportDashboard.tsx` & `StoreWorkspace.tsx`)**:
  - Sub-tab switcher in Store Details: "Review & Verification" and "Excel Export (cust.xlsx)".
  - Selection checklist with "Select All Eligible", search/filter, and eligibility status badges (`Eligible`, `Unapproved`, `Missing Fields`).
  - Statistics overview cards: Total Suppliers, Eligible for Export, Blocked (Unapproved / Incomplete), Total Export Batches.
  - Interactive Preview Table with source invoice selector dropdown per supplier and "View Mapped Values" slide-over drawer showing exact 18 Excel columns.
  - "Generate Client Import (.xlsx)" primary action with instant download trigger and toast notification.
  - Historical Export Batches panel with batch ID, timestamp, store count, and one-click "Download Excel" button.
- **Testing & Verification**:
  - Created automated tests in `tests/test_store_export.py` covering template preservation, 18-column mapping, optional mobile export, export eligibility gating, invoice reference override, multi-store export, API endpoints, database traceability, and product export regression guard.
  - Full test suite: **189 passed, 0 failed** in 71.31s (100% green; zero regressions on Product Details).
  - Frontend production build: `npm run build` completed in 1.41s with **0 errors**.

### Phase 4: Store Review & Validation UI Enhancement (2026-11-25)

#### Features & Improvements Delivered
- **Enhanced Store Review Workspace (`frontend/src/components/StoreWorkspace.tsx`)**:
  - *Field-Level Review & Confidence Badges*: Displays OCR extraction confidence levels (`High`, `Medium`, `Low`, `Missing`) next to extracted fields.
  - *PAN Provenance Display*: Clear badge distinguishing directly extracted PAN (`Extracted on Invoice`) from derived values (`Derived from GSTIN chars 3–12`).
  - *Mandatory Field Validation*: Enforces Full Name, Address, State, and Country. Mobile No is not a mandatory field.
  - *Mobile No Validation*: When entered, requires exactly 10 numeric digits; a missing mobile does not block approval.
  - *Country Defaulting*: Missing Country defaults to India with `defaulted` provenance; extracted/manual values are preserved distinctly.
  - *Supplier Identity Verification & Disambiguation*: Prominent warning banner on `conflicting_gstin` and `suspected_duplicate` records with actions to either `Confirm as Distinct Supplier` (`keep_separate`) or `Merge Into Target` (`merge_into`) with dropdown selector.
  - *Invoice Association Review & Primary Document Selection*: Displays every associated invoice with invoice number, date, document type, and direct "View PDF" link. Radio button allows operator to set which invoice acts as the default Document Reference for export (`POST /api/stores/{id}/set-primary-invoice/{link_id}`).
  - *Raw OCR Header Snippet*: Expandable/collapsible drawer allowing operators to cross-check extracted data against the raw OCR text.
  - *Approval Gating & Reopen Lifecycle*: Gated "Approve Store Profile" button with blocking summary list; "Reopen Store for Editing" for approved profiles; dirty state indicator with save/discard controls.
- **Backend & API Enhancements**:
  - `POST /api/stores/{store_id}/set-primary-invoice/{link_id}` endpoint implemented in `backend/app/api/routes/stores.py` and `StoreRepository`.
  - Exposed `field_confidences` and `raw_header_text` in `StoreResponse` schema (`backend/app/schemas/store.py`).
  - Added TypeScript definitions for `field_confidences` and `raw_header_text` in `frontend/src/types.ts`.
- **Testing & Verification**:
  - Added 6 new automated tests in `tests/test_stores.py::TestPhase4ReviewAndValidation` (total 50 tests in file).
  - Full test suite: **163 passed, 0 failed** in 67.71s (100% green; zero regressions on Track 1).
  - Frontend production build: `npm run build` completed in 1.28s with **0 errors**.

---

### Phase 3: Store Details Database, API, and Frontend Integration (2026-11-25)

#### Architecture & Code Artifacts Created / Modified
- **Phase 3A — Database & Repository**:
  - `backend/app/models/store.py`: `Store` (all 18 `cust.xlsx` fields + metadata) and `StoreInvoiceLink` (many-to-one junction with `UniqueConstraint("store_id", "invoice_id")`).
  - `backend/app/models/__init__.py`: Exported `Store` and `StoreInvoiceLink`.
  - `backend/app/schemas/store.py`: Pydantic schemas (`StoreResponse`, `StoreListResponse`, `StoreUpdate`, `StoreInvoiceLinkResponse`, `ResolveDuplicateRequest`).
  - `backend/app/services/store_repository.py`: `StoreRepository` implementing GSTIN-primary/PAN-secondary dedup, name-similarity duplicate detection, invoice link management, field-level validation status computation, approval checks, and duplicate resolution (`keep_separate`, `merge_into`).
- **Phase 3B — Extraction Pipeline Integration**:
  - `backend/app/services/ocr/tesseract_provider.py`: Runs Track 2 store extraction alongside Track 1 product extraction using shared OCR text. Store extraction is error-isolated.
  - `backend/app/services/extraction_service.py`: Persists extracted store entities via `StoreRepository.upsert_from_extraction()`. Preserves product rows on store extraction failure.
- **Phase 3C — REST API**:
  - `backend/app/api/routes/stores.py`: Implemented 7 endpoints: `GET /api/stores`, `GET /api/stores/{id}`, `PATCH /api/stores/{id}`, `POST /api/stores/{id}/approve`, `POST /api/stores/{id}/reopen`, `POST /api/stores/{id}/resolve-duplicate`, `DELETE /api/stores/{id}`.
  - `backend/app/main.py`: Registered `stores_router` under `/api`.
- **Phase 3D — Frontend Integration**:
  - `frontend/src/types.ts`: Added `Store`, `StoreInvoiceLink`, `StoreListResponse`, `StoreUpdate` interfaces.
  - `frontend/src/components/StoreWorkspace.tsx`: Complete Store Review & Approval workspace with store list, detailed editor, status filter tabs, mandatory-field badges, duplicate resolution UI, and linked-invoice view.
  - `frontend/src/App.tsx`: Tabbed navigation switching between "Product Details" (`ExportDashboard`) and "Store Details" (`StoreWorkspace`).

#### Verification & Test Results
- `tests/test_stores.py`: **44/44 passed** (covering schema, upsert, dedup, validation, API endpoints, buyer exclusion, failure isolation).
- Full regression suite: `.venv/bin/pytest -q` → **157 passed, 0 failed** in 69.22s.
- Frontend build: `cd frontend && npm run build` → **0 errors, build completed in 1.35s**.
- Zero regressions on Track 1 (Product Details Extraction).

---

### Phase 2: Store Extraction OCR Prototype (2026-11-25)

#### Prototype Files Created / Modified
- `backend/app/services/ocr/base.py` — Added `ExtractedStoreData` dataclass with field-level confidence map, PAN provenance (`pan_source`), and `raw_header_text`.
- `backend/app/services/ocr/store_extractor.py` — Full prototype implementing:
  - `validate_gstin(gstin)`: 15-char format, state code 01–38, PAN component checks.
  - `derive_pan_from_gstin(gstin)`: Returns `GSTIN[2:12]` only for validated GSTINs.
  - `is_buyer_text(text)`: Flags any text matching the buyer's GSTIN, PAN, or name.
  - `StoreExtractor.extract_store_from_page()`: Segments supplier header from buyer block; extracts all 13 supplier fields.
  - `StoreDeduplicator.deduplicate()`: Groups pages by GSTIN (primary), PAN (secondary), name similarity; flags conflicting GSTINs; preserves all invoice links.
- `tests/test_store_extraction.py` — Store extraction tests covering GSTIN validation, PAN provenance, buyer exclusion, supplier identification, country defaulting provenance, mobile source separation, and deduplication.

#### Benchmark Results — All 10 Pages of `reference/IMG_20261104_0002_NEW.pdf`

| Page | Supplier Name | GSTIN | PAN (Provenance) | Invoice No | Date | Mobile | Phone | Country |
|-----:|:---|:---|:---|:---|:---|:---|:---|:---|
| 1 | KRISHNA WOODLAM | 33GLBPK2092G1ZA | GLBPK2092G (derived) | 002 | — | 9856776543 | — | — |
| 2 | KRISHNA WOODLAM | 33GLBPK2092G1ZA | GLBPK2092G (derived) | 002 | 1-Apr-26 | 9856776543 | — | — |
| 3 | KRISHNA ENTERPRISES | 33ALLPD1123F1ZT | ALLPD1123F (derived) | 3/26-27 | 01-04-2026 | 9551496663 | — | — |
| 4 | SHREE VARI ENTERPRISES | 33AABFS8390L1ZS | AABFS8390L (**extracted**) | 31 | 03/04/2026 | 9789137137 | — | — |
| 5 | RAJ ENGINEERS & SUPPLIERS | 33AAOPY5921E1ZG | AAOPY5921E (derived) | 22381 | 2-Apr-26 | — | 04425258137 | — |
| 6 | GANESH ENTERPRISES | 33CAUPS4374R1Z1 | CAUPS4374R (derived) | CAG-26/27-16 | 1-Apr-26 | 9381884107 | 04425343039 | — |
| 7 | WOOD INDIA TRADING COMPANY | 33AADFW4373K1ZX | AADFW4373K (derived) | WITCO/008/26-27 | 3-Apr-26 | — | — | India |
| 8 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 43/26-27 | 3-Apr-26 | — | — | — |
| 9 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 40/26-27 | 3-Apr-26 | — | — | — |
| 10 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 45/26-27 | 3-Apr-26 | — | — | — |

#### Deduplication Report
- 10 pages → **7 unique stores** (100% correct)
- Krishna Woodlam (P1 + P2) consolidated to 1 store with invoice `002`.
- Shreenathji Apex (P8 + P9 + P10) consolidated to 1 store with 3 invoices: `43/26-27`, `40/26-27`, `45/26-27`.
- Sri Jain Plywoods & Glasses buyer block excluded on 10/10 pages (zero leakage).

#### PAN Provenance Report
- Page 4 (Shree Vari Enterprises): `PAN: AABFS8390L` — `pan_source = "extracted"` (explicitly printed on invoice).
- Pages 1–3, 5–10: PAN derived from GSTIN chars 3–12 — `pan_source = "derived_from_gstin"`.

#### Country Provenance
- Page 7 (Wood India Trading Company): `country = "India"` with source `extracted`.
- Pages 1–6, 8–10: `country = "India"` with source `defaulted`; the default is not recorded as OCR evidence.

#### Missing Mandatory Fields (operator must complete before approval)
- Mobile No remains blank for suppliers where no supplier-side mobile was found; it is optional.

#### Known Limitations
- P1 invoice date: Not reliably extracted (OCR noise in grid header). Date obtained from P2 for the same invoice.
- Address extraction on P7 (WITCO) includes reference column text due to complex two-column table layout.

#### Test Results
- `tests/test_store_extraction.py`: **10/10 passed**
- Full test suite: `.venv/bin/pytest -q` → **113 passed, 0 failed** (67.72s)
- Zero regressions on Track 1 (Product Details Extraction).

---


- **10 Core Specifications Finalized**:
  1. *Database Models*: `Store`, `StoreInvoiceLink`, `StoreExportBatch`, `StoreExportItem` with foreign keys, indexes, and concurrency timestamps.
  2. *Pydantic Schemas*: `ExtractedStoreData`, `StoreResponse`, `StoreUpdate`, `StoreReviewSummary`, `StoreExportPreviewResponse`, `StoreExportGenerateRequest`.
  3. *REST API Contracts*: Fully specified endpoints for store retrieval, review, manual edits, approval, duplicate resolution, and Excel export.
  4. *Store Extraction DTO*: `ExtractedStoreData` designed with explicit provenance tracking (`pan_source`: `extracted` vs `derived_from_gstin`).
  5. *Store & Invoice Association*: Junction entity `StoreInvoiceLink` preserving all linked invoices without overwriting `document_no`.
  6. *Duplicate Resolution Logic*: GSTIN primary, PAN secondary. Name/address similarity flags `suspected_duplicate` for human review (zero auto-merge). Conflicting GSTINs require human confirmation.
  7. *Independent Statuses*: Decoupled lifecycles (`pending`, `needs_review`, `approved`) between Product and Store tracks.
  8. *Approval Lifecycle*: Full Name, Address, State, and Country are required; Mobile No is optional but validated when supplied.
  9. *Exact Excel Mapping*: Authoritative 18-column mapping table for `cust.xlsx` (`Client Import`) with exact cell types.
  10. *Store Export Architecture*: `StoreExcelExporter` template cloner, operator invoice selection, and export batch history.
- **Clarification Compliance**:
  - PAN: Directly extracted when printed; derived from `GSTIN[2:12]` tagged with `pan_source = "derived_from_gstin"`.
  - Country: Default to India when not printed, with provenance `defaulted`.
  - Multi-invoice doc no: Preserved internally; operator selects which invoice reference to export.
  - Suspected duplicates: Flagged for operator review; no automatic merges.
- **Zero Production Code Changes**:
  - Documentation and architecture updated; no production code modified.
- **Verification**:
  - Automated test suite: 103 backend automated tests passing (100% green).
  - Frontend production build: `npm run build` completed with 0 errors.

---

### Phase 0: Store Details Extraction Audit & Architecture Alignment (2026-11-25)
- Inspected `reference/cust.xlsx`: Verified sheet `Client Import`, exactly 18 columns, formatting, and constraints.
- Inspected `reference/Product_Master_Data.xlsx`: Verified sheet `Item Import`, 29 columns.
- Inspected `reference/IMG_20261104_0002_NEW.pdf`: Verified 10 pages across 7 distinct suppliers.
- Aligned repository documentation to establish dual-track architecture as source of truth.

---

### Evidence-Based GST Extraction and Editable Review (2026-11-18)
- Replaced implicit supplier/HSN GST defaults with evidence-based parsing of line rates and summaries.
- Verified 59/59 line-item rates across 10 pages. 103 backend automated tests passing.
