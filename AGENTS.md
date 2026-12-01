# AGENTS.md — Persistent instructions for coding agents

Read this file at the start of every session. This repository is a real business application, not a demo.

## Unified Application Architecture & Scope
This application automates data extraction from supplier tax invoices received by **Sri Jain Plywoods & Glasses**. It contains two independent extraction and export workflows sharing the same underlying ingestion, PDF storage, and OCR infrastructure:
1. **Product Details Extraction**: Extracts line-item product data from invoices, enriches via human review, and exports into the authoritative 29-column Excel template (`Product_Master_Data.xlsx`, sheet `Item Import`).
2. **Store Details Extraction**: Extracts supplier/store master data from invoices, resolves unique suppliers, enriches via human review, and exports into the authoritative 18-column Excel template (`cust.xlsx`, sheet `Client Import`).

## Read these files before each task
1. `docs/PROJECT.md`
2. `docs/BUSINESS_REQUIREMENTS.md`
3. `docs/TECHNICAL_ARCHITECTURE.md`
4. `docs/IMPLEMENTATION_PLAN.md`
5. `docs/PROGRESS.md`
6. `docs/DECISIONS.md`
7. For relevant tasks: `docs/EXTRACTION_RULES.md`, `docs/EXCEL_MAPPING.md`, `docs/TEST_PLAN.md`

If a file or source attachment is unavailable, say so. Do not invent its contents.

## Working contract
- **Follow approved business requirements**: Implement only the agreed-upon phase and scope.
- **Inspect existing code before modifying**: Understand data structures, services, routes, and UI components first.
- **Preserve existing working functionality**: Do not break or regress existing Product Details extraction, review, validation, or 29-column export.
- **Supplier vs. Buyer rule**: Always extract the details of the **supplier** issuing the invoice. **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`) is our client / the buyer — never extract client details as the store/supplier.
- **Unique store identification & duplicate prevention**: One supplier can have multiple products across multiple invoices. Extract store details once per unique supplier. Deduplicate suppliers across invoices using GSTIN (primary) and PAN (secondary). Name and address matching identifies *suspected duplicates* for human review; never automatically merge uncertain records. Conflicting GSTINs always require human review.
- **Multiple invoice references**: Maintain all invoice-to-store associations internally. Never automatically overwrite the Document No. field with the latest invoice number. Allow the operator to select the source invoice when preparing the Client Import export.
- **Explicit PAN provenance**: Extract PAN directly when printed on the invoice (`pan_source = "extracted"`). PAN may optionally be derived from a validated GSTIN, but it must be explicitly labelled as `derived_from_gstin`. Maintain provenance so extracted and derived values are distinguishable. Never silently treat derived data as directly extracted information.
- **Country defaulting rule**: Country defaults to `India` when not found on the supplier invoice. Track provenance via `country_source` field (`extracted`, `defaulted`, `manual`). Do not overwrite a country explicitly extracted from the invoice or manually entered by the operator. Do not falsely label `India` as OCR-extracted when it was auto-defaulted.
- **Never fabricate invoice data**: Leave unavailable information blank. Never invent supplier phone numbers, mobile numbers, email addresses, dates of birth, PAN, GST rates, Brand, Group, Sale Price, stock values, or defaults.
- **Manual-entry fields**: Brand, Group, and Sale Price in Product Details remain mandatory manual-entry fields. For Store Details, missing fields do not block approval or export; the operator can complete or correct missing details either in the review interface or directly inside Excel. Country defaults to `India` when not found on the invoice.
- **Direct Store Export without Mandatory Blocking**: Store approval and export are not blocked by missing fields (Address, State, Country, Mobile No, Full Name). Mobile No is optional for approval; if present, it must be exactly 10 numeric digits. For Store Excel export (`cust.xlsx`), if a supplier lacks an actual (`ocr_extracted` or `manual`) mobile number, a unique 10-digit synthetic placeholder (starting only with `1, 2, 3, 4, 5`) is allocated sequentially only when `SYNTHETIC_MOBILE_START` and `SYNTHETIC_MOBILE_END` are configured; if unconfigured, export of suppliers missing Mobile No is blocked with a clear configuration error. Replaced synthetic identifiers are permanently retired (`SyntheticMobileAllocation.status = 'retired'`) and never reused. Incomplete store records with valid/allocated mobile numbers can be approved and exported directly into `cust.xlsx` for manual completion in Excel. Only unresolved conflicting GSTINs block export.
- **Do not match against existing product records**: Do not compare extracted product items against the 992 sample records in `Product_Master_Data.xlsx`.
- **Preserve raw provenance**: Keep original PDFs, raw OCR text, source invoice linkages, and audit trails intact.
- **Human approval is mandatory**: No product row or store record may be exported without explicit operator approval.
- **Two independent authoritative Excel templates**:
  1. Product Export: Exactly the 29-column template (`Product_Master_Data.xlsx`, sheet `Item Import`).
  2. Store Export: Exactly the 18-column template (`cust.xlsx`, sheet `Client Import`).
  - Do not add invoice metadata columns to the 29-column product export.
  - Do not alter the column structures, sheet names, or header labels of the original templates.
- **Independent workflows**: Product and Store extraction have completely independent review workspaces, approval states, and Excel export batches.
- **Cascade Invoice Deletion & Historical Export Preservation**: Deleting an invoice permanently removes its `ProductRow` records and `StoreInvoiceLink` associations in a single database transaction. If a linked `Store` has remaining active invoices, retain the Store and reassign primary invoice deterministically (`linked_at` ascending) if the primary was deleted. If no active invoice associations remain, remove the Store from active Store Details (hard-delete if unexported; archive via `is_active = False` if referenced by historical `StoreExportItem` records). Never delete or alter historical `ExportBatch`, `StoreExportBatch`, or generated `.xlsx` files when a source invoice is deleted.
- **Do not commit secrets, customer invoices, or production data**.
- **Authentication & Access Control**: All invoice, product, store, PDF, and export endpoints require an active authenticated session (`invoice_session` HTTP-only cookie) and CSRF validation (`X-CSRF-Token`) on unsafe methods. Only `ADMIN` users may manage accounts. No public registration, social login, or hardcoded credentials in source code.
- **Stop and ask a focused question** if any requirement is ambiguous or conflicting.
- **Work one approved phase at a time**: Follow the phase-wise development plan and obtain user approval before starting the next phase.

## Required task cycle
### Before coding
1. Read the relevant documentation.
2. Inspect relevant source files, tests, and current Git status.
3. State the phase and exact task scope.
4. Explain the proposed approach, files likely to change, dependencies, risks, and acceptance criteria.
5. Ask for approval if the work changes scope, business rules, architecture, or incurs external service costs.

### While coding
- Implement only the approved scope.
- Use real integrations; do not substitute mock behavior and call it complete.
- Add/update tests.
- Handle failures visibly and safely.
- Keep server-side validation for important business rules.

### After coding
1. Run relevant tests, type checks, lint, and build commands available in the repo.
2. Report exact commands and results honestly.
3. Update `docs/PROGRESS.md`.
4. Update `docs/DECISIONS.md` when a decision changes.
5. Update technical/business docs if behavior changed.
6. List files changed, known issues, untested areas, and next step.
7. Stop and wait for approval before starting the next phase.

## Definition of done
Code generation or a rendered UI is not proof of completion. A task is done only when acceptance criteria are tested, results are reported, docs are updated, and remaining limitations are explicit.

## Session handoff
At the end of every session, update `docs/PROGRESS.md` with current phase, work completed, changed files, tests/results, blockers, decisions needed, and one recommended next task. At the next session, reread docs and inspect the working tree; do not rely only on chat history.

## Git discipline
Check `git status` first. Use feature branches for substantial work. Do not force-push or overwrite existing work without explicit approval. Use focused commits. Keep secrets and customer documents out of Git.
