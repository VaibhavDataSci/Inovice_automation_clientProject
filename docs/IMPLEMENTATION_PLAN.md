# Phase-wise Implementation Plan

## Phase 0 — Repository audit (no code changes)
Inspect source, dependencies, scripts, env variable names, integrations, tests, database schema, storage, OCR, and export. Run existing build/tests where possible. Classify features as implemented, partial, mocked, or missing. Update architecture and progress docs.
**Gate:** factual architecture map, known blockers, and setup gaps documented. No code changes unless separately approved.

## Phase 1 — Foundation
Make the app runnable; test database connectivity; configure/test persistent PDF storage; verify access rules and environment handling; document migrations and platform-only settings.
**Gate:** app starts from documented steps; database works; test PDF persists and can be retrieved after refresh; errors are actionable; no secrets committed.

## Phase 2 — Invoice upload and lifecycle
Implement single/multiple PDF upload, file validation, multipage support, persistent metadata/status, queue, and genuine retry.
**Gate:** multiple real PDFs upload; remain available after refresh/re-login; page counts are correct; retry is real and duplicate-safe.

## Phase 3 — OCR extraction
Inspect sample layouts; extract invoice metadata and product rows across pages; preserve raw OCR and page provenance; handle low-quality scans and failures.
**Gate:** test each supplied supplier sample; compare to PDFs; report field-level accuracy and missed/extra rows; no fabricated data or silent omissions.

## Phase 4 — Normalization and validation
Normalize labels; apply documented purchase-price and GST rules; validate numeric values and totals where possible; assign confidence/review states.
**Gate:** tests cover tax and price rules; unclear rates are flagged; amounts are not confused with percentages; supplier discount is not mapped to Sale Discount.

## Phase 5 — Human review and approval
Build side-by-side preview, editable rows, field-level status highlighting, manual Brand/Group/Sale Price, row add/remove, per-row approval, and correction audit.
**Gate:** corrections persist; uncertain/missing fields are highlighted; unapproved rows cannot export.

## Phase 6 — Excel export
Inspect actual template; map exactly 29 columns; validate required fields/cell types; combine selected invoices; store export history.
**Gate:** workbook has exact 29 headers/order; one row per approved product line; numeric cells remain numeric; multiple invoices combine; no extra metadata; workbook opens.

## Phase 7 — End-to-end hardening and deployment
Test full workflow, sample suppliers, multipage/poor scans, mixed GST, failure/retry, persistence, access control, backups, costs, and deployment.
**Gate:** representative real-invoice workflow passes; measured accuracy and limitations documented; no critical data-loss/silent-failure issue; deployment/recovery steps tested.

## Phase gate rule
Do not begin the next phase until current acceptance criteria are met, test evidence is reported, `PROGRESS.md` is updated, and the user approves moving on.
