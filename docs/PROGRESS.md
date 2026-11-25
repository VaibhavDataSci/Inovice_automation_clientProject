# Project Progress

The coding agent must update this file at the end of every work session. Do not claim completion without test evidence.

## Current status
- **Active Module**: Store Details Extraction Module (Track 2)
- **Current Phase**: Phase 0 — Repository Audit & Architecture Understanding (**COMPLETED**)
- **Baseline Status**:
  - **Track 1 (Product Details Extraction)**: Fully operational. 103 backend automated tests passing (100% green). Frontend production build passes. 29-column `Item Import` Excel export active.
  - **Track 2 (Store Details Extraction)**: Phase 0 completed. Repository audited, `reference/cust.xlsx` (18 columns, `Client Import`) verified, documentation aligned across all docs, dual-track architecture established. Ready for Phase 1 (Requirements and Documentation Finalisation) approval.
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
- **Unique Store Identification**: One supplier can have multiple products across multiple invoices. Extract store details once per unique supplier. Deduplicate using GSTIN (primary), PAN (secondary), and normalized name (tertiary).
- Multiple invoices from the same supplier must **never** create duplicate store records.
- Document Type and Document No. represent invoice type (e.g. "Tax Invoice") and invoice number.
- **Zero Fabrication**: Leave unavailable information blank. Never invent phone numbers, dates of birth, or credit limits.
- Mandatory fields in template: `Full Name*`, `Address*`, `State*`, `Country*`, `Mobile No*`. If Mobile No is absent from the invoice, operator manually enters it during review.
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
- [ ] Phase 1 — Requirements and documentation finalisation
- [ ] Phase 2 — Store extraction OCR prototype
- [ ] Phase 3 — Integration into the existing application
- [ ] Phase 4 — Store review and validation workflow
- [ ] Phase 5 — Store Excel export
- [ ] Phase 6 — End-to-end testing and regression verification

---

## Session log

### Phase 0: Store Details Extraction Audit & Architecture Alignment (2026-11-25)
- **Repository Audit & Reference Verification**:
  - Inspected `reference/cust.xlsx` using openpyxl: Confirmed sheet name `Client Import`, exactly 18 columns (A through R), row 1 height 47.25 pt, exact headers with constraints and line breaks.
  - Inspected `reference/Product_Master_Data.xlsx`: Confirmed sheet name `Item Import`, 29 columns (A through AC), 992 sample rows to exclude.
  - Inspected `reference/IMG_20261104_0002_NEW.pdf`: Confirmed 10 pages containing scanned tax invoices across 7 distinct supplier entities.
- **Documentation Alignment**:
  - Updated `AGENTS.md`: Established permanent operating instructions covering dual-track workflows, supplier vs. buyer distinction, unique store resolution, zero data fabrication, and independent Excel exports.
  - Updated `docs/PROJECT.md`: Documented the unified platform architecture supporting both Product Master Data and Store Master Data tracks.
  - Updated `docs/BUSINESS_REQUIREMENTS.md`: Formulated detailed business requirements for Store extraction, cross-invoice deduplication, and template adherence.
  - Updated `docs/TECHNICAL_ARCHITECTURE.md`: Designed the Store database model, deduplication resolution service, REST endpoints, and UI extension architecture.
  - Updated `docs/EXTRACTION_RULES.md`: Established supplier vs. buyer identification rules, regex heuristics for 18 store fields, state code mapping, PAN derivation (`GSTIN[2:12]`), and reference supplier ground truth.
  - Updated `docs/EXCEL_MAPPING.md`: Created complete 18-column mapping table for `cust.xlsx` (`Client Import`) alongside the existing 29-column table.
  - Updated `docs/IMPLEMENTATION_PLAN.md`: Formulated the 7-phase methodology (Phases 0 through 6) with explicit quality gates.
  - Updated `docs/DECISIONS.md`: Logged all confirmed architectural and business decisions for the Store module.
  - Updated `docs/TEST_PLAN.md`: Expanded test strategy to include store unit, deduplication, review, and 18-column export verification.
- **Zero Production Code Changes**:
  - No changes made to production application code or database schemas in Phase 0.
- **Verification**:
  - Existing test suite executed: 103 backend automated tests passing (0 failures).
  - Frontend production build: `npm run build` completed with 0 errors.

---

### Evidence-Based GST Extraction and Editable Review (2026-11-18)
- Replaced implicit supplier/HSN GST defaults with evidence-based parsing of explicitly labeled line rates and invoice/HSN tax summaries. CGST+SGST rates are combined; IGST rates are used directly; ambiguous or unsupported rates remain empty and are flagged for review.
- Added summary-to-line mapping by HSN and, where needed, a uniquely matching taxable amount. Preserved OCR page text, tax components, and GST evidence in invoice audit data.
- Made GST editable as a decimal text field in the review workspace. Verified a manual correction is persisted and survives OCR retry without changing the saved original OCR rate.
- Approval continues to block missing or invalid GST. Export uses the corrected row rate; the 29-column workbook mapping and ordering were not changed.
- Reference verification: the 10-page PDF spans seven supplier entities and 59 product rows. The regression verified 59/59 line-item GST rates against the reference evidence: 18% on pages 1–8 and 10; 5% (CGST 2.5% + SGST 2.5%) on page 9.
- Validation:
  - `./.venv/bin/pytest -q tests/test_extraction.py::test_extract_invoice_api_idempotency_and_integrity` — **1 passed** in 51.73s.
  - `./.venv/bin/pytest -q` — **103 passed, 12 warnings** in 54.30s.
  - `cd frontend && npm run build` — **passed**, TypeScript and Vite production build (1.35s).

---

### Phase 6 — End-to-End Hardening & Deployment Verification (2026-11-13)
- Type Field (Col A) bug fix and optimistic concurrency control implemented.
- Full E2E test suite added (`tests/test_end_to_end.py`).
- Backup/restore utility created (`scripts/backup_restore.py`).
- 93 automated tests passing.
