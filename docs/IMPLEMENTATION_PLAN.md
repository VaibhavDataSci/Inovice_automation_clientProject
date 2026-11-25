# Implementation Plan — Store Details Extraction Module

This plan establishes the sequential, phase-wise implementation for introducing the new Store Details Extraction module while preserving existing Product Details functionality.

Work must proceed **one approved phase at a time**. After each phase, a detailed completion report must be provided and explicit user approval obtained before starting the next phase.

---

## Phase 0 — Repository Audit & Architecture Understanding (**COMPLETED**)
**Objective:** Inspect existing codebase, reference files, dependencies, tests, and documentation. Establish source-of-truth documentation across the repository.
- Inspected `reference/cust.xlsx` and verified sheet name `Client Import`, 18 columns, formatting, and constraints.
- Inspected `reference/IMG_20261104_0002_NEW.pdf` supplier header sections across all 10 pages.
- Aligned all project documentation (`AGENTS.md`, `PROJECT.md`, `BUSINESS_REQUIREMENTS.md`, `TECHNICAL_ARCHITECTURE.md`, `EXTRACTION_RULES.md`, `EXCEL_MAPPING.md`, `IMPLEMENTATION_PLAN.md`, `DECISIONS.md`, `PROGRESS.md`, `TEST_PLAN.md`).
- Documented baseline status: 103 backend automated tests passing, 0 errors in frontend build.
- **Gate Result:** Approved by user. Proceeded to Phase 1.

---

## Phase 1 — Requirements & Documentation Finalisation (**COMPLETED**)
**Objective:** Finalize all data contracts, entity relationships, API specifications, and validation rules for the Store module.
- **Database Models & Relationships**: Designed `Store`, `StoreInvoiceLink`, `StoreExportBatch`, and `StoreExportItem` with foreign keys, indexes, and concurrency timestamps.
- **Pydantic Schemas**: Finalized `ExtractedStoreData`, `StoreResponse`, `StoreUpdate`, `StoreReviewSummary`, `StoreExportPreviewResponse`, and `StoreExportGenerateRequest`.
- **REST API Contracts**: Specified endpoints, request/response models, query parameters, and error status codes for Store review and export.
- **Store Extraction Data Structure**: Built `ExtractedStoreData` with explicit provenance tracking (`pan_source`: `"extracted"`, `"derived_from_gstin"`, `"none"`).
- **Store Master & Invoice Association Logic**: Multi-invoice links preserved in `StoreInvoiceLink`; no auto-overwriting of `Document No.`; operator selection during export.
- **Duplicate Identification & Review Logic**: GSTIN primary, PAN secondary. Name/address fuzzy matching flags `suspected_duplicate` for operator review (no auto-merge). Conflicting GSTINs flagged.
- **Independent Product & Store Statuses**: Decoupled lifecycles; product rows and store records review/approve independently.
- **Review & Approval Lifecycle**: 4 mandatory approval fields (`Full Name`, `Address`, `State`, `Country`); Mobile No is optional but validated when supplied.
- **Exact Client Import Excel Mapping**: 18-column mapping table for `cust.xlsx` (`Client Import`) with Country provenance and optional Mobile No.
- **Store Export & History Architecture**: Openpyxl cloner for `cust.xlsx`, selection checklist, and batch history tracking.
- **Gate Result:** Factual specification completed in documentation. No production code modified. Ready for user approval to begin Phase 2.

---

## Phase 2 — Store Extraction OCR Prototype (**COMPLETED**)
**Objective:** Develop and benchmark supplier entity extraction heuristics against sample supplier invoices.
- Build extraction heuristics for supplier legal name, physical address, city, state, PIN, phone numbers, mobile numbers, email, PAN, and GSTIN.
- Validate explicit PAN provenance: tag as `extracted` when printed, or `derived_from_gstin` when derived from `GSTIN[2:12]`.
- Validate Country defaults to India with `defaulted` provenance when not printed.
- Validate state mapping from GSTIN state codes (e.g. `33` $\rightarrow$ `Tamil Nadu`).
- Test against all 7 reference supplier layouts across the 10-page sample PDF.
- Measure and report field-level extraction accuracy and missing values.
- Verify that Sri Jain Plywoods & Glasses (buyer) is strictly excluded with 100% precision.
- **Gate:** Extraction prototype test report delivered with 100% precision on supplier vs. buyer identification (10/10 tests passed).

---

## Phase 3 — Integration into the Existing Application (**COMPLETED**)
**Objective:** Integrate Store extraction into the primary application backend, database, REST API, and frontend.
- [x] Phase 3A: Implement `Store` and `StoreInvoiceLink` SQLAlchemy models with automatic table creation; implement `StoreRepository` with GSTIN/PAN deduplication, name similarity detection, and invoice link management.
- [x] Phase 3B: Extend `ExtractionService` and `tesseract_provider.py` to execute store extraction alongside product extraction during OCR, with error isolation protecting product rows.
- [x] Phase 3C: Implement 7 REST API endpoints in `/api/stores/*` (list, get, patch, approve, reopen, resolve-duplicate, delete).
- [x] Phase 3D: Implement frontend `StoreWorkspace.tsx` and tabbed navigation in `App.tsx` (`Product Details` vs `Store Details`).
- [x] Run complete test suite: 157 passed (100% green), 0 regressions on Product Details extraction.
- **Gate:** Integration tests passing (44/44 in `tests/test_stores.py`); backend stores unique suppliers correctly without duplicates; frontend builds cleanly.

---

## Phase 4 — Store Review & Validation Workflow (**COMPLETED**)
**Objective:** Implement human review, manual data entry, and approval gating for store records.
- [x] Implement Store REST API routes: `GET /api/stores`, `GET /api/stores/{id}`, `PATCH /api/stores/{id}`, `POST /api/stores/{id}/approve`, `POST /api/stores/{id}/reopen`, `POST /api/stores/{id}/set-primary-invoice/{link_id}`.
- [x] Implement server-side validation enforcing 4 mandatory fields (`Full Name`, `Address`, `State`, `Country`) and validating Mobile No only when present.
- [x] Implement enhanced front-end `StoreWorkspace.tsx`:
  - Split master-detail layout with supplier cards and filter tabs.
  - Inline editing of address, phone, mobile, email, tax details, and export document reference.
  - Linked invoice drawer showing all invoices associated with each store, with PDF inspection links.
  - Primary invoice radio selection for multi-invoice suppliers.
  - Validation status indicators and mandatory field warnings.
  - Duplicate resolution controls (`keep_separate` and `merge_into`).
  - Raw OCR header audit drawer.
- **Gate:** Operator can review, edit, disambiguate, and approve store profiles; approval is strictly blocked when mandatory fields are missing or invalid (50/50 tests passing in `tests/test_stores.py`).

---

## Phase 5 — Store Excel Export (**COMPLETED**)
**Objective:** Build and verify the authoritative 18-column Excel export engine for store data.
- [x] Implement `StoreExcelExporter` cloning `reference/cust.xlsx` (`backend/app/services/store_excel_exporter.py`).
- [x] Enforce worksheet name `Client Import`, exactly 18 columns, exact headers, and data formatting.
- [x] Implement export endpoints: `POST /api/export/stores/preview`, `POST /api/export/stores/generate`, `GET /api/export/stores/batches`, `GET /api/export/stores/batches/{id}/download`.
- [x] Implement front-end `StoreExportDashboard.tsx` with selection checklist, batch history, and mapped values preview drawer.
- [x] Ensure each approved supplier appears exactly once in the export workbook (deduplication in export batch).
- [x] Strict export eligibility gating: unapproved stores, stores with unresolved conflicting GSTINs, or missing mandatory fields are blocked.
- [x] Operator invoice reference selection: preserves multi-invoice associations, allows overriding default source invoice.
- [x] Database traceability: `StoreExportBatch` and `StoreExportItem` entities track export history and invoice references used.
- [x] Verify exported workbooks open cleanly in Excel/openpyxl without warnings.
- **Gate:** Generated `cust.xlsx` export validated against openpyxl; columns, headers, and types match 100% (26/26 tests passing in `tests/test_store_export.py`).

---

## Phase 6 — End-to-End Testing & Regression Verification (**COMPLETED**)
**Objective:** Comprehensive end-to-end testing, cross-module regression verification, client handover documentation, and deployment readiness.
- [x] Test full dual-track end-to-end workflow: single invoice upload -> shared OCR -> independent product & store review and enrichment -> approval gating -> dual independent Excel exports -> openpyxl content validation.
- [x] Multi-invoice and supplier deduplication testing: multiple invoices from same supplier, distinct suppliers in same batch, same GSTIN name variations, PAN fallback, conflicting GSTINs, manual duplicate resolution actions (`keep_separate`, `merge_into`).
- [x] Critical Excel number-format validation: verified leading-zero preservation on PIN (`012345`), Phone No (`0442345678`), Mobile No (`9876543210` 10 digits), Document No (`002`); explicit text number format `@` applied without truncation; empty cells contain no string `"None"`; numeric fields (`Opening Balance`, `Credit Limit`) remain numeric floats.
- [x] Failure, error isolation & recovery testing: invalid/corrupted/0-byte PDF uploads, store/product error isolation during OCR, unapproved/incomplete store export blocking (HTTP 422), nonexistent batch downloads (HTTP 404).
- [x] Data integrity, raw OCR retention, edit protection, and security: PDF storage persistence, raw OCR text retention, manual edits protected against later OCR overwrite, no credentials/secrets in Git.
- [x] Author comprehensive client handover documentation (`docs/CLIENT_HANDOVER.md`).
- [x] Run complete automated test suite: **207 passed, 0 failed (100% green)** in 70.32s; zero regressions across Product Details and Store Details.
- [x] Verify frontend production build: `npm run build` cleanly passed in 1.53s with 0 TypeScript errors.
- **Gate:** 100% tests passing; zero regressions in Product extraction; Store extraction fully operational; client handover guide delivered.
