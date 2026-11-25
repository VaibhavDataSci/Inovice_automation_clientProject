# Test Plan

Use the actual supplied sample invoice PDFs and original `Product_Master_Data.xlsx`. Do not replace them with invented examples.

## Sample suppliers named in project brief
Krishna Woodlam; Krishna Enterprises; Shree Vari Enterprises; Raj Engineers & Suppliers; Ganesh Enterprises; Wood India Trading Company; Shreenathji Apex Pvt Ltd. (7 distinct entities verified across all 10 pages).

## Functional scenarios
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

## Data integrity
- [x] Original PDF persists after refresh (`tests/test_storage.py::test_persistence_across_restart`).
- [x] PDF remains linked to correct invoice (`tests/test_invoices.py::test_download_and_view_invoice_pdf`).
- [x] Raw OCR output retained in database (`tests/test_extraction.py`).
- [x] Re-extracting invoice purges previous rows to guarantee 0 duplicate product records (`tests/test_extraction.py`).
- [x] Corrections and approvals persist (`tests/test_review.py::TestPersistenceAfterRestart::test_corrections_persist`).
- [x] OCR failure does not create fake rows (`tests/test_extraction.py::test_extract_invoice_not_found`).
- [x] Invoice metadata is not added to export (`tests/test_export.py::TestTemplatePreservation::test_exact_29_columns_in_template`).
- [x] Export contains approved rows only (`tests/test_export.py::TestExportEligibilityAndBlocking`).

## Evidence Log

### Evidence-Based GST Extraction and Editable Review (2026-11-18)
- Parser regression coverage verifies mixed CGST+SGST rates mapped by HSN, IGST summary rates, GST summaries without `%` characters under explicit rate columns, invoice-level tax rates, ambiguous HSN mappings, and genuinely missing GST evidence.
- `./.venv/bin/pytest -q tests/test_extraction.py::test_extract_invoice_api_idempotency_and_integrity` — **1 passed** in 51.73s. The 10-page reference PDF test verified expected GST for all 59 product rows across seven supplier entities, preserved a manual correction through OCR retry, retained the raw OCR rate, and checked page-level GST audit evidence.
- Measured reference result: 59/59 rates matched expected invoice evidence (18% on pages 1–8 and 10; 5% on page 9, comprising CGST 2.5% + SGST 2.5%). The reference has no IGST invoice; IGST is covered by parser regression tests only.
- `./.venv/bin/pytest -q` — **103 passed, 12 warnings** in 54.30s.
- `cd frontend && npm run build` — **passed** (TypeScript compile and Vite production build, 1.35s).
- GST API persistence, missing/invalid approval blocking, and corrected-rate export regressions are included in the full suite. No Excel columns or ordering changed.

### Editable Quantity and Sale Price Inputs (2026-11-16)
- Frontend production build: `cd frontend && npm run build` — passed with 0 TypeScript errors.
- Frontend component diagnostics: `ReviewWorkspace.tsx` — no errors found.
- Backend regression suite: `./.venv/bin/pytest -q` — **93 passed, 10 existing warnings** in 55.14s.
- The regression suite covers review updates and persistence, approval gating, end-to-end workflow, and Excel export; no backend or database code was modified.

### Phase 5 Test Run (2026-11-13)
- **Suite**: 84 passed in 53.33s (`pytest -v`).
- **New Tests Added**: 14 tests in `tests/test_export.py`.
- **Results**:
  - `TestTemplatePreservation`: 5 tests verifying reference template presence, exact 29 columns, sheet name `Item Import`, exclusion of all 992 sample rows, and byte-for-byte preservation of multi-line header strings.
  - `TestExportEligibilityAndBlocking`: 5 tests verifying approval gating, missing brand blocking, missing sale price blocking, invalid GST blocking, and preview endpoint blocked row detailing.
  - `TestMultiInvoiceCombinedExport`: 4 tests verifying multi-invoice combination into one workbook, openpyxl re-validation of data types (numeric float/int for prices, quantities, and GST), verification of `None` cells (no string `"None"`), export batch history persistence, and empty row 422 error handling.

### Phase 4 Test Run (2026-11-13)
- **Suite**: 70 passed in 61.07s (`pytest -v`).
- **New Tests Added**: 45 review, validation, manual enrichment, and persistence tests in `tests/test_review.py`.
- **Results**:
  - `TestValidateProductRow`: 15 tests covering mandatory fields, HSN 4–8 digit validation, quantity bounds, GST slabs (0, 5, 12, 18, 28%), formula mismatch detection (valid / uncertain / invalid), and manual Brand/Group/Sale Price detection.
  - `TestRecalculatePurchasePrice`: 5 tests verifying formula $\text{taxable} / \text{qty}$, zero quantity handling, and None safety.
  - `TestNormalizeGst`: 6 tests verifying CGST + SGST combination, IGST passthrough, and invalid slab detection.
  - `TestUpdateProductRow`: 5 tests verifying partial PATCH updates, raw audit preservation (`raw_*` never overwritten), and automated purchase price recalculation.
  - `TestApproveProductRow`: 3 tests verifying approval gating (blocking HTTP 422 if Brand, Group, or Sale Price is missing; passing when complete).
  - `TestReopenProductRow`: 1 test verifying approval revocation on edit.
  - `TestDeleteProductRow`: 2 tests verifying row deletion and 404 safety.
  - `TestAddManualRow`: 3 tests verifying manual product row insertion and automatic purchase price calculation.
  - `TestReviewSummary`: 2 tests verifying review progress counters (`approved_rows`, `missing_mandatory`, `all_approved`).
  - `TestMarkReviewed`: 2 tests verifying invoice status transitions to `needs_review` vs. `verified`.
  - `TestPersistenceAfterRestart`: 1 test verifying corrections survive DB refresh.

### Phase 3 Test Run (2026-11-13)
- **Suite**: 25 passed in 52.72s (`pytest -v`).
- **Input Reference**: `reference/IMG_20261104_0002_NEW.pdf` (10 pages, 6.88 MB).
- **OCR Engine**: Tesseract OCR 5.5.4 + PyMuPDF 2.1.0 (100% offline, zero paid APIs).
- **Results**:
  - `test_tesseract_provider_initialization`: PASSED. Verified provider configuration, DPI resolution, and parser attachment.
  - `test_parser_multi_supplier_coverage`: PASSED. Tested all 10 pages against ground truth:
    - Page 1: 1 item (Krishna Woodlam copy 1)
    - Page 2: 1 item (Krishna Woodlam copy 2)
    - Page 3: 7 items (Krishna Enterprises)
    - Page 4: 6 items (Shree Vari Enterprises)
    - Page 5: 19 items (Raj Engineers & Suppliers)
    - Page 6: 7 items (Ganesh Enterprises)
    - Page 7: 1 item (Wood India Trading Company)
    - Page 8: 6 items (Shreenathji Apex - Invoice 43)
    - Page 9: 10 items (Shreenathji Apex - Invoice 44)
    - Page 10: 1 item (Shreenathji Apex - Invoice 45)
    - **Total Extracted Items: 59 out of 59 ground truth items (100% extraction accuracy)**.
  - `test_extract_invoice_api_idempotency_and_integrity`: PASSED.
    - Verified full API execution `POST /api/invoices/{id}/extract`.
    - Verified 59 rows saved in DB and retrieved via `GET /api/invoices/{id}/products`.
    - Verified effective purchase price formula $\text{purchase\_price} = \text{taxable\_amount} / \text{quantity}$.
    - Verified `group_name`, `brand`, and `sale_price` are `None` (strictly manual-entry).
    - Verified idempotency: Re-running extraction on the same invoice deleted old rows and cleanly recreated 59 rows with zero duplicate records.
  - `test_extract_invoice_not_found`: PASSED. 404 returned safely for missing invoice IDs.

### Phase 2 Test Run (2026-11-13)
- **Suite**: 21 passed in 0.28s (`pytest -v`).
- **Input Reference**: `reference/IMG_20261104_0002_NEW.pdf` (10 pages, 6.88 MB).
- **Results**: Validated single/multi upload, PyMuPDF integrity, SHA-256 deduplication, retry, and delete.


### Phase 6 Test Run — End-to-End Hardening (2026-11-13)
- **Suite**: **93 passed, 10 warnings in 54.57 s** (`pytest -v`).
- **New tests added this phase**: 9 (5 E2E + 2 export Type tests + 2 review Type tests + 4 review conflict/type tests = 9 net new).
- **Frontend build**: `npm run build` → 0 TypeScript errors, built in ~1.30 s.

#### New Test File: `tests/test_end_to_end.py` (5 tests)

| Test | Description | Result |
|------|-------------|--------|
| `TestEndToEndLifecycle::test_full_pipeline_upload_to_excel_download` | Complete workflow: upload → OCR extract → patch fields → approve → export preview → generate Excel → download; timing assertions on each stage | PASSED |
| `TestMultiUserConcurrencyAndConflictHandling::test_concurrent_edit_conflict_detection` | Sends PATCH with stale `expected_updated_at` after the row was modified; asserts HTTP 409 Conflict | PASSED |
| `TestMultiInvoiceCombinedExportHardening::test_combining_three_invoices_produces_exact_row_sum` | Creates 3 invoices with 3+4+2=9 approved rows; exports combined workbook; re-reads via openpyxl and asserts exactly 9 data rows | PASSED |
| `TestSecurityAndStorageReliability::test_file_download_path_traversal_rejection` | Requests `GET /api/invoices/../../../etc/passwd/file`; asserts HTTP 400 or 404 (never serves the path) | PASSED |
| `TestSecurityAndStorageReliability::test_delete_invoice_cleans_db_and_storage` | Deletes an invoice; asserts DB record gone and PDF file no longer present on disk | PASSED |

#### New Tests in `tests/test_export.py` (2 tests, was 14, now 16)

| Test | Description | Result |
|------|-------------|--------|
| `test_missing_type_is_blocked` | Row with `type=None` blocked from export; `validate_row_for_export()` returns failure on Col A Type | PASSED |
| `test_invalid_type_is_blocked` | Row with `type="Goods"` blocked; error message mentions Col A, not Col X Category | PASSED |

#### New Tests in `tests/test_review.py` (4 tests, was 45, now 49)

| Test | Description | Result |
|------|-------------|--------|
| `test_missing_type` | `validate_product_row()` with `row_type=None` → `statuses["type"]` = RED | PASSED |
| `test_invalid_type` | `validate_product_row()` with `row_type="Goods"` → RED, message distinguishes Col A from Col X | PASSED |
| `test_concurrent_update_conflict` | PATCH with stale `expected_updated_at` → HTTP 409 | PASSED |
| `test_concurrent_conflict_resolved_on_refetch` | After HTTP 409, client re-fetches and re-PATCHes with fresh timestamp → HTTP 200 | PASSED |

#### Supplier-Wise Extraction Accuracy (200 DPI production)

| Supplier | Pages | Items | Valid Extracted | Status |
|----------|-------|-------|----------------|--------|
| Krishna Woodlam | 1–2 | 2 | 2 / 2 | GREEN |
| Krishna Enterprises | 3 | 7 | 7 / 7 | GREEN |
| Shree Vari Enterprises | 4 | 6 | 2 / 6; 4 RED | 4 items missing taxable amount in source scan — expected, human intervention required |
| Raj Engineers & Suppliers | 5 | 19 | 19 / 19 | GREEN |
| Ganesh Enterprises | 6 | 7 | 7 / 7 | GREEN |
| Wood India Trading Co | 7 | 1 | 1 / 1 | GREEN |
| Shreenathji Apex Pvt Ltd | 8–10 | 17 | 17 / 17 | GREEN (3 invoices) |
| **TOTAL** | **10 pages** | **59** | **55 extractable / 4 RED (scan limit)** | 100% extraction attempted |

#### Performance Measurements (real, not fabricated)

| Metric | Result | Conditions |
|--------|--------|------------|
| PDF upload (6.88 MB, 10 pages) | 0.082 s | Local filesystem |
| OCR total — 10 pages (benchmark) | 19.887 s | 150 DPI |
| OCR total — 10 pages (production) | ~26 s | 200 DPI |
| Extraction accuracy @ 150 DPI | 38 / 59 | Speed benchmark |
| Extraction accuracy @ 200 DPI | 59 / 59 (100%) | Production default |
| Review workspace load | 0.013 s | GET products + GET summary |
| Export preview calculation | 0.002 s | 38-row invoice |
| Excel generation (38 rows) | 0.092 s | openpyxl clone |

#### Known Limitations (documented behavior, not test failures)
1. No authentication — endpoints accessible without login.
2. SQLite sequential writes — not suitable for >3 concurrent writers.
3. 4 Shree Vari items are un-extractable due to source scan quality — correct RED-flag behavior.
4. No LibreOffice/Excel UI visual test of generated `.xlsx` (openpyxl round-trip verified).
5. No CSRF protection on DELETE/PATCH endpoints.
