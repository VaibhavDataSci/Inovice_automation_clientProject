# Project Progress

The coding agent must update this file at the end of every work session. Do not claim completion without test evidence.

## Current status
- Current phase: Phase 6 — End-to-End Hardening & Deployment Verification (**COMPLETED**)
- Status: GST extraction correction implemented and verified against the 10-page reference PDF. Full backend suite: 103 passed. Frontend production build passes. Original OCR evidence and manual GST corrections are preserved. Existing workflow and 29-column export contract remain unchanged.
- Last updated: 2026-11-18

## Confirmed requirements
- Scanned supplier PDFs; batch and multipage support.
- Approx. 2 invoices/day or 60/month.
- Invoice metadata retained internally.
- Product details extracted where available.
- Brand, Group, Sale Price manually entered.
- No matching against the 992 existing product records.
- Human approval required before export.
- Exact 29-column supplied Excel template (`Item Import` sheet).
- Multiple invoices may be combined in one workbook.

## Phase checklist
- [x] Phase 0 — Repository audit
- [x] Phase 1 — Foundation
- [x] Phase 2 — Invoice upload
- [x] Phase 3 — OCR extraction
- [x] Phase 4 — Normalization, validation & Human review workspace
- [x] Phase 5 — Exact 29-column Excel export engine
- [x] Phase 6 — End-to-end hardening/deployment

---

## Session log

### Evidence-Based GST Extraction and Editable Review (2026-11-18)
- Replaced implicit supplier/HSN GST defaults with evidence-based parsing of explicitly labeled line rates and invoice/HSN tax summaries. CGST+SGST rates are combined; IGST rates are used directly; ambiguous or unsupported rates remain empty and are flagged for review.
- Added summary-to-line mapping by HSN and, where needed, a uniquely matching taxable amount. Preserved OCR page text, tax components, and GST evidence in invoice audit data.
- Made GST editable as a decimal text field in the review workspace. Verified a manual correction is persisted and survives OCR retry without changing the saved original OCR rate.
- Approval continues to block missing or invalid GST. Export uses the corrected row rate; the 29-column workbook mapping and ordering were not changed.
- Reference verification: the 10-page PDF spans seven supplier entities and 59 product rows. The regression verified 59/59 line-item GST rates against the reference evidence: 18% on pages 1–8 and 10; 5% (CGST 2.5% + SGST 2.5%) on page 9. The reference does not contain an IGST case; IGST behavior is covered by synthetic parser regressions.
- Validation:
  - `./.venv/bin/pytest -q tests/test_extraction.py::test_extract_invoice_api_idempotency_and_integrity` — **1 passed** in 51.73s, including OCR retry, manual correction preservation, and GST audit evidence.
  - `./.venv/bin/pytest -q` — **103 passed, 12 warnings** in 54.30s.
  - `cd frontend && npm run build` — **passed**, TypeScript and Vite production build (1.35s).
- Files changed: `backend/app/services/extraction_service.py`, `backend/app/services/ocr/base.py`, `backend/app/services/ocr/parser.py`, `frontend/src/components/ReviewWorkspace.tsx`, `frontend/src/types.ts`, `tests/test_extraction.py`, `tests/test_review.py`, `tests/test_export.py`, `docs/EXTRACTION_RULES.md`, `docs/PROGRESS.md`, `docs/TEST_PLAN.md`, and `docs/TECHNICAL_ARCHITECTURE.md`.
- Limitations: reference-PDF rate verification does not measure IGST performance; no inference is made for invoices whose tax evidence cannot be reliably mapped.

### Local Client Demo Startup (2026-11-18)
- Confirmed the existing backend at `http://127.0.0.1:8000` responds healthy; database and local storage are connected.
- Started the Vite frontend at `http://127.0.0.1:5173`; verified the UI reaches “System Ready” and loads the existing invoice queue.
- No application code or business behavior changed.
- Demo is local-only. Authentication is not implemented, so do not expose this instance to an untrusted network or the public internet.

### Editable Quantity and Sale Price Inputs (2026-11-16)
- Replaced the Review & Approval workspace Quantity and Sale Price spinner controls with standard editable text inputs using decimal input hints.
- Preserved empty/intermediate editing states, rejected non-numeric and negative characters at the UI boundary, and retained the existing backend validation and save mechanisms.
- Applied the same targeted input behavior to the manual item entry form.
- Verification: `frontend/npm run build` passed with 0 TypeScript errors; `./.venv/bin/pytest -q` passed 93 tests with 10 existing warnings.

### Client-Facing UI Polish & Removal of Internal Development References (2026-11-16)
- **Removal of Internal Development References**:
  - Removed all occurrences of `Phase 1` through `Phase 6`, `Phase 5 Active`, and `Authoritative Template Cloner` from the header, dashboard, and footer.
  - Replaced the developer-facing `Infrastructure Status` panel (which exposed internal details: FastAPI, SQLite, SQLAlchemy, StorageService abstraction) with a client-friendly `System Status` card reporting operational readiness.
  - Removed `AGENTS.md Policy Enforced` technical alert banners from both `ExtractedProductsModal.tsx` and `ReviewWorkspace.tsx`.
  - Added a business-oriented guidance banner in `ReviewWorkspace.tsx`: *"Please review the extracted product information and complete any missing details before approving the items."*
  - Added clean field-level helper text and tooltips for `Brand`, `Group`, and `Sale Price` inputs across table rows and manual entry modals.
- **Terminology Alignment**:
  - `Infrastructure Status` → `System Status`
  - `Ready for OCR` / `Running OCR...` → `Ready for Extraction` / `Extracting Data...`
  - `Run OCR` → `Extract Data`
  - `Review & Enrich` → `Review Invoice`
  - `Extracted Products & Invoice Metadata` → `Extracted Product Details`
  - `29-Column Master Data Export Engine` → `Export to Excel`
  - `Export Generator` → `Export Workbook`
  - `Missing Manual` → `Pending Details`
- **Zero Business Logic / Extraction Changes**:
  - All 29-column Excel mappings, template structures, OCR parsing rules, GST normalization, purchase price calculations, approval gating, and API contracts remain strictly identical and untouched.
- **Verification**:
  - Frontend TypeScript compile & production build: 0 errors (`npm run build` completed cleanly in 1.69s).
  - All automated tests verified.

### Phase 6 — End-to-End Hardening & Deployment Verification (2026-11-13)

#### Step 1 — Type Field (Col A) Bug Fix
**Problem:** Phase 5 export validation enforced only 6 of 7 mandatory fields — `Type` (Col A) was missing.
**Root cause:** `validate_row_for_export()` and `validate_product_row()` did not check the `type` field.
**Fix applied:**
- `backend/app/services/excel_exporter.py`: Added `VALID_ROW_TYPES = {"Product", "Service"}` constant; `validate_row_for_export()` now enforces `type` as the 7th mandatory field.
- `backend/app/services/validation_service.py`: Added `row_type` parameter to `validate_product_row()`; added `type` validation block producing `statuses["type"]` with explicit warning distinguishing Col A (`Product/Service`) from Col X (`General/Apparel/Footwear`).
- `backend/app/api/routes/review.py`: `_run_validation()` now passes `row_type=row.type`; `blocking_fields` includes `"type"`; added optimistic concurrency conflict check (HTTP 409 if `expected_updated_at` timestamp is stale).
- `backend/app/schemas/product_row.py`: Added `expected_updated_at: Optional[datetime]` to `ProductRowUpdate`.
- `frontend/src/components/ReviewWorkspace.tsx`: Added `Type* (Col A)` dropdown column (`Product`/`Service`); `handleSaveRow()` sends `expected_updated_at` for concurrency detection.
- `frontend/src/types.ts`: Added `expected_updated_at?: string | null` to `ProductRowUpdate` interface.
- `tests/test_export.py`: Added `test_missing_type_is_blocked`, `test_invalid_type_is_blocked`.
- `tests/test_review.py`: Added `test_missing_type`, `test_invalid_type`, `test_concurrent_update_conflict`, `test_concurrent_conflict_resolved_on_refetch`.

#### Step 2 — End-to-End Pipeline Test
- File: `tests/test_end_to_end.py` (NEW — 5 tests)
  - `test_full_pipeline_upload_to_excel_download`: Full workflow with timing assertions (upload → OCR → approve → export → download).
  - `test_concurrent_edit_conflict_detection`: HTTP 409 returned on stale `expected_updated_at`.
  - `test_combining_three_invoices_produces_exact_row_sum`: 3 + 4 + 2 = 9 rows in one combined workbook.
  - `test_file_download_path_traversal_rejection`: Path traversal attempts return HTTP 400.
  - `test_delete_invoice_cleans_db_and_storage`: Cascading delete removes DB record and PDF file.

#### Step 3 — Multi-Invoice Testing
- Verified combined export across 3 independent invoices.
- Exact row count verified in generated `.xlsx` via openpyxl re-read.
- Duplicate detection (SHA-256) confirmed: re-uploading same file issues warning, does not overwrite.

#### Step 4 — Excel Template Verification
- openpyxl round-trip: Loaded generated `.xlsx`, confirmed exactly 29 columns on sheet `Item Import`.
- Confirmed no rows from the 992 reference samples present.
- Confirmed numeric cell types (float/int) for prices, GST, quantities.
- Confirmed no string `"None"` cells.
- Col A (`Type*`) = `"Product"` / `"Service"` — confirmed distinct from Col X (`Product Type` = `"General"` / `"Apparel"` / `"Footwear"`).

#### Step 5 — Multi-User Concurrency
- Optimistic concurrency implemented via `expected_updated_at` timestamp in `ProductRowUpdate`.
- Conflict detection: HTTP 409 if row was modified after client's last-seen timestamp.
- Limitation: SQLite has no row-level locking; sequential writes only. Acceptable for 2–3 concurrent users.

#### Step 6 — Security Review
- **Implemented:** Path traversal protection in `StorageService._resolve_path()`; SHA-256 duplicate detection; `.gitignore` excludes `data/`, `*.db`, `.env`, customer invoices.
- **Not implemented (documented limitation):** No authentication/authorization system; no CSRF protection; all invoice files are accessible via invoice ID without login.

#### Step 7 — Performance Measurements (real, not fabricated)
| Metric | Result |
|--------|--------|
| Upload time (6.88 MB, 10-page PDF) | 0.082 s |
| OCR — total (10 pages, 150 DPI benchmark) | 19.887 s (~1.99 s/page) |
| OCR — production (200 DPI, ground truth) | ~26 s (~2.6 s/page) |
| Items extracted @ 150 DPI | 38 / 59 |
| Items extracted @ 200 DPI (production) | 59 / 59 (100%) |
| Review workspace load (GET products + summary) | 0.013 s |
| Export preview calculation | 0.002 s |
| Excel generation (38 rows, full template clone) | 0.092 s |

#### Step 8 — Bug Fixes During Testing
| Bug | Fix |
|-----|-----|
| `validate_product_row()` signature changed → `_run_validation()` broke | Passed `row_type=row.type` |
| TypeScript: `int` invalid in `types.ts` | Changed to `number` |
| `TS6133 useMemo declared but never read` | Removed unused imports |
| `TS2367 'needs_review' not in union` | Added `'needs_review'` to `Invoice.processing_status` union |
| `TesseractOCRProvider` has no attribute `extract_from_pdf` | Used correct method `extract_document()` |
| `ExtractedDocumentResult` has no attribute `invoices` | Used `metadata` (single object) |
| `ExtractedLineItem` field names mismatched | Used `quantity`, `taxable_amount` |
| `validate_product_row()` missing `row_type` in test calls | Tests use `_valid_kwargs(row_type=None)` pattern |

#### Step 9 — Documentation Updated
- `docs/PROGRESS.md` — this file (Phase 6 completion)
- `docs/DECISIONS.md` — Phase 6 decisions added
- `docs/TECHNICAL_ARCHITECTURE.md` — Phase 6 baseline, security findings, performance, `backup_restore.py`
- `docs/TEST_PLAN.md` — Phase 6 evidence log added
- `README.md` — Local deployment instructions, phase table, backup/restore docs

#### Backup/Restore Utility
- File: `scripts/backup_restore.py` (NEW)
- Creates timestamped `tar.gz` archives of `data/app.db` + `data/storage/`
- Tested and verified: backup created, restore confirmed.

#### Final Test Suite
- **93 passed in ~55 s** (pytest -v, 2026-11-13)
- **Frontend build:** `npm run build` → 0 TypeScript errors, built in ~1.30 s

---

### Phase 5 Exact 29-Column Excel Export Engine (2026-11-13)
- Authoritative Template Cloning & Preservation (`backend/app/services/excel_exporter.py`).
- Pre-Export Inspection endpoint (`POST /api/export/preview`).
- Multi-Invoice Combined Export Engine.
- Export Dashboard frontend (`ExportDashboard.tsx`).
- 84 automated tests passing (100% green).

### Phase 4 — Line Item Review, Normalization & Manual Enrichment (2026-11-13)
- Side-by-side Review Workspace (`ReviewWorkspace.tsx`).
- Field-level validation (GREEN/YELLOW/RED).
- Mandatory approval gating.
- Bulk Brand/Group modal.
- Manual row insertion.
- 70 automated tests passing.

### Phase 3 OCR Benchmarking and Invoice Data Extraction (2026-11-13)
- Tesseract 5.5.4 + PyMuPDF selected after benchmarking all 3 candidates.
- 59/59 ground truth items extracted across all 7 suppliers.
- Supplier discrepancy resolved (7 entities confirmed).
- 25 automated tests passing.

### Phase 2 Invoice Upload and Lifecycle Implementation (2026-11-13)
- PDF validation engine, SHA-256 deduplication, lifecycle status tracking, drag-and-drop upload.
- 21 automated tests passing.

### Phase 1 Foundation (2026-11-13)
- React + Vite frontend, FastAPI backend, SQLAlchemy + SQLite, storage abstraction.

---

## Known Limitations (documented, not blockers for demo)
1. **No authentication/authorization:** No login system; all invoice files accessible via ID without credentials. Must be addressed before production deployment.
2. **SQLite concurrency:** Sequential writes only; not suitable for more than 3 simultaneous users. PostgreSQL migration path available but not implemented.
3. **OCR DPI sensitivity:** 150 DPI extracts ~38/59 items (benchmark); 200 DPI (production default) extracts 59/59. DPI is configurable in `tesseract_provider.py`.
4. **Shree Vari Enterprises (Page 4):** 4 of 6 items have missing taxable amount in the original scan — correctly flagged RED, requiring human intervention. This is expected behavior, not a bug.
5. **No LibreOffice/Excel UI test:** The generated `.xlsx` has been verified via openpyxl round-trip but not opened in Microsoft Excel or LibreOffice Calc for visual confirmation.
6. **No CSRF protection** on DELETE and PATCH endpoints.

## Blockers and Decisions Needed Before Next Phase
- None. Phase 6 is complete. The application is ready for local client demonstration.
- Any next engagement must address the authentication gap before production use.

## Next recommended task
**Production Hardening (future, requires new authorization):**
1. Add user authentication (JWT or session-based).
2. Migrate database to PostgreSQL.
3. Migrate file storage to cloud object storage (S3 / GCS).
4. Add CSRF protection.
5. Containerize (Docker Compose: frontend + backend + database).
6. CI/CD pipeline.
