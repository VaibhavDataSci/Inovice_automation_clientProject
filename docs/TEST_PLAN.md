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
- [x] **Country non-defaulting** (`test_country_non_defaulting`):
  - Page 7 (Wood India Trading Company): `country = "India"` (explicitly printed).
  - All other pages: `country = None` (not defaulted).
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
  - Attempting to approve a store with missing `Full Name`, `Address`, `State`, `Country`, or `Mobile No` is rejected with HTTP 422 and returns blocking fields.
  - Supplying missing `Mobile No` (10 digits) and `Country` enables successful approval (`test_approve_store_success`).
  - Mobile numbers with invalid formats (< 10 digits) are blocked (`test_validate_invalid_mobile_format`).
- [x] **Optimistic Concurrency**:
  - `PATCH /api/stores/{id}` validates `expected_updated_at` against current record timestamp, preventing concurrent overwrite conflicts.

### D. Store Excel Export Engine Tests — `cust.xlsx` (Phase 5 — Upcoming)
- [ ] **Authoritative Template Preservation**:
  - Verify exported workbook clones `reference/cust.xlsx`.
  - Confirms exact worksheet name `Client Import`.
  - Confirms exactly 18 columns (A through R) in exact order.
  - Confirms header cells match multi-line text and parenthesized constraints.
- [ ] **Export Eligibility & Uniqueness**:
  - Only approved stores are exported; unapproved stores are blocked.
  - Each approved supplier entity appears exactly once in the export workbook.
- [ ] **Data Types & Integrity**:
  - Numeric cells for PIN, Phone, Mobile No, Opening Balance, Credit Limit.
  - Absence of string `"None"` cells.
  - Exported `.xlsx` opens cleanly in openpyxl without corruption warnings.

### E. Cross-Track Regression Test (Phase 3 — COMPLETED)
- [x] **Phase 2 prototype baseline**: `.venv/bin/pytest -q` → **113 passed, 0 failed**.
- [x] **Phase 3 integration**: Full test run verifying that introducing Store Details database tables, routes, and endpoints causes 0 regressions in Product Details extraction, approval, or 29-column export: `.venv/bin/pytest -q` → **157 passed, 0 failed** in 69.22s.

---

## Data Integrity Baseline
- [x] Original PDF persists after restart (`tests/test_storage.py::test_persistence_across_restart`).
- [x] PDF remains linked to correct invoice (`tests/test_invoices.py::test_download_and_view_invoice_pdf`).
- [x] Raw OCR output retained in database (`tests/test_extraction.py`).
- [x] Re-extracting invoice purges previous product rows to guarantee 0 duplicate product records (`tests/test_extraction.py`).
- [x] Corrections and approvals persist (`tests/test_review.py::TestPersistenceAfterRestart::test_corrections_persist`).
- [x] Invoice metadata is not added to product export (`tests/test_export.py::TestTemplatePreservation::test_exact_29_columns_in_template`).
- [x] Export contains approved rows only (`tests/test_export.py::TestExportEligibilityAndBlocking`).

---

## Current Test Execution Log
- `./.venv/bin/pytest -q` — **157 passed, 13 warnings** in 69.22s (Phase 3 — 2026-11-25).
  - 44 new Store database, repository, API, and validation tests in `tests/test_stores.py`: 44/44 passed.
  - 10 Phase 2 prototype tests in `tests/test_store_extraction.py`: 10/10 passed.
  - 103 existing Product Details tests: 103/103 passed (zero regressions).
- `cd frontend && npm run build` — **passed with 0 errors** in 1.35s (`tsc -b && vite build`).
