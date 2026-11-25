# Implementation Plan — Store Details Extraction Module

This plan establishes the sequential, phase-wise implementation for introducing the new Store Details Extraction module while preserving existing Product Details functionality.

Work must proceed **one approved phase at a time**. After each phase, a detailed completion report must be provided and explicit user approval obtained before starting the next phase.

---

## Phase 0 — Repository Audit & Architecture Understanding
**Objective:** Inspect existing codebase, reference files, dependencies, tests, and documentation. Establish source-of-truth documentation across the repository.
- Inspect `reference/cust.xlsx` and verify sheet name `Client Import`, 18 columns, formatting, and constraints.
- Inspect `reference/IMG_20261104_0002_NEW.pdf` supplier header sections across all 10 pages.
- Align all project documentation (`AGENTS.md`, `PROJECT.md`, `BUSINESS_REQUIREMENTS.md`, `TECHNICAL_ARCHITECTURE.md`, `EXTRACTION_RULES.md`, `EXCEL_MAPPING.md`, `IMPLEMENTATION_PLAN.md`, `DECISIONS.md`, `PROGRESS.md`, `TEST_PLAN.md`).
- Document any architectural gaps, conflicts, or questions.
- **Gate:** Factual audit report delivered, reference templates verified, documentation synchronized. **No production code changes in Phase 0.** Wait for user approval.

---

## Phase 1 — Requirements & Documentation Finalisation
**Objective:** Finalize all data contracts, entity relationships, API specifications, and validation rules for the Store module.
- Finalize `Store` database schema fields, constraints, and relationships.
- Finalize unique store deduplication algorithm (GSTIN $\rightarrow$ PAN $\rightarrow$ normalized name).
- Define REST API schemas and endpoint contracts for Store retrieval, updates, approval, and export.
- Define front-end component specifications and user interaction wireframes.
- **Gate:** Complete schema and API contracts approved by user.

---

## Phase 2 — Store Extraction OCR Prototype
**Objective:** Develop and benchmark supplier entity extraction heuristics against sample supplier invoices.
- Build extraction heuristics for supplier legal name, physical address, city, state, PIN, phone numbers, mobile numbers, email, PAN, and GSTIN.
- Validate state mapping from GSTIN state codes (e.g. `33` $\rightarrow$ `Tamil Nadu`).
- Validate PAN derivation from GSTIN (`GSTIN[2:12]`).
- Test against all 7 reference supplier layouts across the 10-page sample PDF.
- Measure and report field-level extraction accuracy and missing values.
- Verify that Sri Jain Plywoods & Glasses (buyer) is never extracted as a supplier.
- **Gate:** Extraction prototype test report delivered with 100% precision on supplier vs. buyer identification.

---

## Phase 3 — Integration into the Existing Application
**Objective:** Integrate Store extraction into the primary application backend and database.
- Implement `Store` and `StoreInvoiceLink` SQLAlchemy models with database migration.
- Extend `ExtractionService` to execute store extraction alongside product extraction during OCR.
- Implement `StoreResolutionService` enforcing deduplication across multiple invoices and multi-page documents.
- Ensure re-extracting an invoice is idempotent and does not create duplicate store records.
- Run complete test suite to verify 0 regressions in Product Details extraction.
- **Gate:** Automated integration tests passing; backend stores unique suppliers correctly without duplicates.

---

## Phase 4 — Store Review & Validation Workflow
**Objective:** Implement human review, manual data entry, and approval gating for store records.
- Implement Store REST API routes: `GET /api/stores`, `GET /api/stores/{id}`, `PATCH /api/stores/{id}`, `POST /api/stores/{id}/approve`, `POST /api/stores/{id}/reopen`.
- Implement server-side validation enforcing mandatory fields (`Full Name`, `Address`, `State`, `Country`, `Mobile No`) prior to approval.
- Implement front-end `StoreReviewWorkspace.tsx`:
  - List of unique supplier cards/rows.
  - Inline editing of address, phone, mobile, email, and tax details.
  - Linked invoice drawer showing invoices associated with each store.
  - Validation status indicators (GREEN for complete, YELLOW for missing manual fields like Mobile No).
- **Gate:** Operator can review, edit, and approve store profiles; approval is blocked when mandatory fields are missing.

---

## Phase 5 — Store Excel Export
**Objective:** Build and verify the authoritative 18-column Excel export engine for store data.
- Implement `StoreExcelExporter` cloning `reference/cust.xlsx`.
- Enforce worksheet name `Client Import`, exactly 18 columns, exact headers, and data formatting.
- Implement export endpoints: `POST /api/export/stores/preview`, `POST /api/export/stores/generate`, `GET /api/export/stores/download/{id}`.
- Implement front-end `StoreExportDashboard.tsx` with selection checklist and batch history.
- Ensure each approved supplier appears exactly once in the export workbook.
- Verify exported workbooks open cleanly in Excel without warnings.
- **Gate:** Generated `cust.xlsx` export validated against openpyxl; columns, headers, and types match 100%.

---

## Phase 6 — End-to-End Testing & Regression Verification
**Objective:** Comprehensive end-to-end testing, cross-module regression verification, and documentation wrap-up.
- Test full multi-invoice workflow for both Product and Store tracks.
- Verify that uploading multiple invoices from the same supplier extracts products per line item and stores per unique entity.
- Run complete automated test suite covering both Product and Store pipelines.
- Verify frontend TypeScript production build (`npm run build`).
- Update `docs/PROGRESS.md`, `docs/DECISIONS.md`, and technical documentation.
- Prepare deployment verification report for client handover.
- **Gate:** 100% tests passing; zero regressions in Product extraction; Store extraction fully operational.
