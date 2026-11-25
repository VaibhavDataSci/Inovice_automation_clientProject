# Project Progress

The coding agent must update this file at the end of every work session. Do not claim completion without test evidence.

## Current status
- **Active Module**: Store Details Extraction Module (Track 2)
- **Current Phase**: Phase 1 — Requirements and Documentation Finalisation (**COMPLETED**)
- **Baseline Status**:
  - **Track 1 (Product Details Extraction)**: Fully operational. 103 backend automated tests passing (100% green). Frontend production build passes. 29-column `Item Import` Excel export active.
  - **Track 2 (Store Details Extraction)**: Phase 1 completed. All 10 technical and data specifications finalized in repository documentation. User clarifications on PAN provenance, country non-defaulting, multi-invoice selection, and duplicate review integrated. Ready for Phase 2 (Store Extraction OCR Prototype) approval.
- **Last updated**: 2026-11-25

---

## Confirmed Requirements

### Unified Platform & Shared Ingestion
- Client: **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`).
- Scanned supplier tax-invoice PDFs; batch and multipage support.
- Offline Tesseract 5.5.4 + PyMuPDF hybrid OCR engine shared between Product and Store pipelines.
- Persistent file storage with SHA-256 duplicate warning.

### Track 1: Product Details Extraction (Operational)
- Product line items extracted with HSN, quantity, unit, taxable amount, and evidence-based GST rates.
- Effective purchase price formula: $\text{taxable} / \text{qty}$.
- Brand, Group, Sale Price manually entered by operator.
- No matching against the 992 existing product records.
- Human approval required before export.
- Exact 29-column supplied Excel template (`Product_Master_Data.xlsx`, sheet `Item Import`).

### Track 2: Store Details Extraction (New Module)
- Extract details of the **supplier issuing the invoice**, NOT Sri Jain Plywoods & Glasses (buyer).
- Extract available supplier details: Full Name, Address, City, State, Country, PIN, Email ID, Phone No, Mobile No, PAN, GSTIN, Document Type, Document No.
- **Explicit PAN Provenance**: Extract directly when printed (`extracted`); optionally derive from validated GSTIN (`derived_from_gstin`). Maintain provenance so extracted and derived values are distinguishable.
- **Country Non-Defaulting**: Unavailable country remains blank; never auto-populate "India" based on template default.
- **Multiple Invoice Document References**: Link all invoices to the store; do not auto-overwrite Document No; allow operator to select source invoice for export.
- **Duplicate Supplier Identification**: GSTIN is primary; PAN is secondary; name/address similarity flags *suspected duplicate* for human review (never auto-merge). Conflicting GSTINs always require human review.
- **Zero Fabrication**: Leave unavailable information blank. Never invent phone numbers, dates of birth, or credit limits.
- Mandatory fields in template: `Full Name*`, `Address*`, `State*`, `Country*`, `Mobile No*`. Operator enters missing mandatory fields during review before approval.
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

### Track 2: Store Details Extraction (In Progress)
- [x] Phase 0 — Repository audit & architecture understanding
- [x] Phase 1 — Requirements and documentation finalisation
- [ ] Phase 2 — Store extraction OCR prototype
- [ ] Phase 3 — Integration into the existing application
- [ ] Phase 4 — Store review and validation workflow
- [ ] Phase 5 — Store Excel export
- [ ] Phase 6 — End-to-end testing and regression verification

---

## Session log

### Phase 1: Requirements and Documentation Finalisation (2026-11-25)
- **10 Core Specifications Finalized**:
  1. *Database Models*: `Store`, `StoreInvoiceLink`, `StoreExportBatch`, `StoreExportItem` with foreign keys, indexes, and concurrency timestamps.
  2. *Pydantic Schemas*: `ExtractedStoreData`, `StoreResponse`, `StoreUpdate`, `StoreReviewSummary`, `StoreExportPreviewResponse`, `StoreExportGenerateRequest`.
  3. *REST API Contracts*: Fully specified endpoints for store retrieval, review, manual edits, approval, duplicate resolution, and Excel export.
  4. *Store Extraction DTO*: `ExtractedStoreData` designed with explicit provenance tracking (`pan_source`: `extracted` vs `derived_from_gstin`).
  5. *Store & Invoice Association*: Junction entity `StoreInvoiceLink` preserving all linked invoices without overwriting `document_no`.
  6. *Duplicate Resolution Logic*: GSTIN primary, PAN secondary. Name/address similarity flags `suspected_duplicate` for human review (zero auto-merge). Conflicting GSTINs require human confirmation.
  7. *Independent Statuses*: Decoupled lifecycles (`pending`, `needs_review`, `approved`) between Product and Store tracks.
  8. *Approval Lifecycle*: 5 mandatory fields (`Full Name*`, `Address*`, `State*`, `Country*`, `Mobile No*`) strictly gated before approval.
  9. *Exact Excel Mapping*: Authoritative 18-column mapping table for `cust.xlsx` (`Client Import`) with exact cell types.
  10. *Store Export Architecture*: `StoreExcelExporter` template cloner, operator invoice selection, and export batch history.
- **Clarification Compliance**:
  - PAN: Directly extracted when printed; derived from `GSTIN[2:12]` tagged with `pan_source = "derived_from_gstin"`.
  - Country: Left blank when not printed on invoice (non-defaulting policy).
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
