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

## 2. Track 2: Store Details Test Specifications (Upcoming Implementation)

### A. Extraction & Entity Resolution Tests
- [ ] **Supplier vs. Buyer Identification**:
  - Test that `Sri Jain Plywoods & Glasses` and GSTIN `33AAEFJ6707B1ZU` are strictly excluded from supplier extraction across all sample pages.
  - Verify supplier name is correctly assigned to the external consignor entity.
- [ ] **Address & Location Extraction**:
  - Test physical address extraction, truncation to max 200 chars, and exclusion of GSTIN/Phone labels.
  - Test 6-digit PIN code extraction regex.
  - Test State mapping from GSTIN state code (e.g. `33` $\rightarrow$ `Tamil Nadu`).
  - Test default Country = `"India"`.
- [ ] **Contact & Tax Identification Extraction**:
  - Test Phone number extraction (landlines) vs. Mobile number extraction (10-digit).
  - Test PAN derivation from GSTIN (`GSTIN[2:12]`).
  - Test Email extraction regex.
  - Test Document Type (`"Tax Invoice"`) and Document No. extraction.
- [ ] **Zero Fabrication**:
  - Verify that when an invoice lacks mobile number or email, the field is extracted as `None` (blank), never synthesized.

### B. Unique Store Resolution & Deduplication Tests
- [ ] **Per-Invoice Deduplication**:
  - An invoice with 19 product line items (Page 5, Raj Engineers) must produce exactly **1** store record.
- [ ] **Multi-Page Deduplication**:
  - A 2-page invoice (Pages 1 & 2, Krishna Woodlam) must produce exactly **1** store record.
- [ ] **Cross-Invoice Deduplication**:
  - Uploading 3 distinct invoices from `Shreenathji Apex Pvt Ltd` (Pages 8, 9, 10) must resolve to the **same single Store profile** (0 duplicate records).
- [ ] **Idempotency on Re-Extraction**:
  - Re-extracting an invoice must link to the existing store without creating duplicate records or modifying user-verified data.

### C. Store Review, Manual Enrichment & Approval Gating Tests
- [ ] **Field Editing**:
  - Verify that editing address, mobile, phone, or tax details persists in the database.
- [ ] **Approval Gating**:
  - Attempting to approve a store with missing `Full Name`, `Address`, `State`, `Country`, or `Mobile No` must be rejected with HTTP 422.
  - Supplying missing `Mobile No` manually via review workspace enables successful approval.
- [ ] **Optimistic Concurrency**:
  - Stale `expected_updated_at` timestamps on store edits must return HTTP 409 Conflict.

### D. Store Excel Export Engine Tests (`cust.xlsx`)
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

### E. Cross-Track Regression Test
- [ ] Full test run verifying that introducing Store Details extraction, tables, and endpoints causes 0 regressions in Product Details extraction, approval, or 29-column export.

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
- `./.venv/bin/pytest -q` — **103 passed, 12 warnings** in 54.30s.
- `cd frontend && npm run build` — **passed** with 0 errors.
