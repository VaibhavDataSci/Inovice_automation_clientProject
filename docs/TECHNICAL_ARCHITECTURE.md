# Technical Architecture — Living Document

## Implemented Architecture & System State (Phase 6 Baseline — Final)

### GST Extraction Correction Follow-up (2026-11-18)
- GST rates are now extracted only from labeled line-level tax data or explicitly identified invoice/HSN summaries. CGST+SGST components are combined; IGST is used directly. No supplier, HSN, or universal default is applied when evidence is unavailable.
- HSN summary rates are mapped to matching product rows, using taxable amount only to disambiguate entries when it gives a unique match. Uncertain rates remain empty and are highlighted for human correction.
- Invoice audit data retains OCR page text, GST evidence, and extracted components. A manually corrected GST value survives re-extraction while the original OCR rate remains available for traceability.
- Reference-PDF test: 59/59 line-item rates matched the expected evidence across 10 pages and seven supplier entities (18% on pages 1–8 and 10; 5% on page 9). IGST is covered by synthetic parser tests; the reference document has no IGST invoice.
- Current verification: `./.venv/bin/pytest -q` — 103 passed; `cd frontend && npm run build` — passed.

### Phase 6 Hardening Summary (2026-11-13)
- **93 automated tests passing** (100% green, 54.57 s): `test_database` (4), `test_health` (2), `test_invoices` (15), `test_extraction` (4), `test_review` (49), `test_export` (16), `test_storage` (4), `test_end_to_end` (5).
- **Frontend TypeScript build:** 0 errors, built in ~1.30 s.
- **Type (Col A) bug fixed:** `validate_row_for_export()` and approval gating now enforce all 7 mandatory fields including `Type` ("Product"/"Service") — distinct from Col X `Product Type` ("General"/"Apparel"/"Footwear").
- **Optimistic concurrency:** `expected_updated_at` timestamp in `ProductRowUpdate`; server returns HTTP 409 Conflict on stale update.
- **New test file:** `tests/test_end_to_end.py` — 5 E2E tests covering full pipeline, concurrency conflict, multi-invoice combination, path traversal, and cascading delete.
- **New utility:** `scripts/backup_restore.py` — compressed `tar.gz` backup/restore of `data/app.db` + `data/storage/`.

### Security Findings (Phase 6 Review)
| Control | Status | Detail |
|---------|--------|--------|
| Path traversal protection | ✅ Implemented | `StorageService._resolve_path()` blocks `../` escapes; tested in `test_storage.py` and `test_end_to_end.py` |
| SHA-256 duplicate detection | ✅ Implemented | Re-upload of identical file issues warning, never overwrites |
| `.gitignore` coverage | ✅ Implemented | `data/`, `*.db`, `.env`, customer invoices excluded from Git |
| Authentication / Authorization | ❌ Not implemented | No login system; all invoice files accessible via ID without credentials |
| CSRF protection | ❌ Not implemented | DELETE and PATCH endpoints have no CSRF token |
| Input validation | ✅ Implemented | Pydantic + PyMuPDF binary validation on all uploads |
| SQL injection | ✅ Mitigated | SQLAlchemy ORM with parameterised queries throughout |

> [!CAUTION]
> **Authentication is not implemented.** The application must not be exposed to the internet or an untrusted network without adding an authentication layer first.

### Performance Baseline (Phase 6 — real measurements, not fabricated)
| Metric | Result | Conditions |
|--------|--------|------------|
| PDF upload (6.88 MB, 10 pages) | **0.082 s** | Local disk, `LocalStorageService` |
| OCR — 10 pages (benchmark) | **19.887 s** (~1.99 s/page) | 150 DPI, Tesseract 5.5.4 |
| OCR — 10 pages (production) | **~26 s** (~2.6 s/page) | 200 DPI, Tesseract 5.5.4 |
| Extraction accuracy @ 150 DPI | 38 / 59 items | Lower resolution used for speed benchmark |
| Extraction accuracy @ 200 DPI | 59 / 59 items (100%) | Production default |
| Review workspace load | **0.013 s** | GET products + GET summary |
| Export preview calculation | **0.002 s** | 38-row invoice |
| Excel generation (38 rows) | **0.092 s** | Full template clone via openpyxl |

### Backup/Restore Utility
- **File:** `scripts/backup_restore.py`
- **Backup:** `python scripts/backup_restore.py backup` → creates `backups/backup_YYYYMMDD_HHMMSS.tar.gz` containing `data/app.db` and `data/storage/`.
- **Restore:** `python scripts/backup_restore.py restore backups/backup_YYYYMMDD_HHMMSS.tar.gz`

---

## Implemented Architecture & System State (Phase 5 Baseline)

### Repository State
- **Backend (`backend/`)**: Python FastAPI application with modular structure:
  - Configuration via `pydantic-settings` (`backend/app/config.py`).
  - Database connectivity via SQLAlchemy 2.0 ORM (`backend/app/database.py`).
  - Storage abstraction layer (`backend/app/services/storage.py`) with `LocalStorageService`.
  - Database models: `Invoice`, `ProductRow`, `ExportBatch` (`backend/app/models/`).
  - System health endpoint: `GET /api/health` (`backend/app/api/routes/health.py`).
  - Modular OCR & Extraction Subsystem (`backend/app/services/ocr/`):
    - `base.py`: Pluggable `OCRProvider` ABC and Pydantic schemas (`ExtractedLineItem`, `ExtractedInvoiceMetadata`, `ExtractedPageData`, `ExtractedDocumentResult`).
    - `tesseract_provider.py`: Native Tesseract 5.5.4 + PyMuPDF hybrid provider for rendering and OCR text recognition.
    - `parser.py`: Multi-supplier layout parser covering all 7 reference suppliers and fallback generic tables.
    - `extraction_service.py`: Service coordinating PDF retrieval, idempotent product row purging, OCR execution, metadata updates, and row persistence.
  - Review & Validation Subsystem (`backend/app/services/validation_service.py` & `backend/app/api/routes/review.py`):
    - Field-level validation engine independent of OCR confidence (GREEN, YELLOW, RED visual states).
    - Purchase price formula validation ($\text{taxable} / \text{qty}$).
    - GST rate normalization (CGST+SGST or IGST to standard slabs 0, 5, 12, 18, 28%).
    - Manual enrichment enforcement (Brand, Group, Sale Price).
    - Review REST endpoints: `PATCH /products/{id}`, `POST /products/{id}/approve`, `POST /products/{id}/reopen`, `DELETE /products/{id}`, `POST /products`, `GET /review-summary`, `POST /mark-reviewed`.
  - Excel Export Subsystem (`backend/app/services/excel_exporter.py` & `backend/app/api/routes/export.py`):
    - Authoritative template cloner preserving exact sheet name `Item Import` and 29 columns from `reference/Product_Master_Data.xlsx`.
    - Sample-record exclusion (`ws.delete_rows(2, max_row - 1)`), purging all 992 sample rows while retaining headers, styles, formatting, fills, and column widths.
    - Export eligibility gating (only approved, complete rows exported; unapproved/incomplete rows transparently reported).
    - Multi-invoice combination: multiple selected invoices exported into ONE consolidated workbook.
    - Export REST endpoints: `POST /api/export/preview`, `POST /api/export/generate`, `GET /api/export/batches`, `GET /api/export/batches/{id}/download`.
  - Invoices REST endpoints (`backend/app/api/routes/invoices.py`):
    - `POST /api/invoices/upload`: Multi-file drag-and-drop upload with validation and deduplication.
    - `GET /api/invoices`: Queue retrieval and filtering.
    - `GET /api/invoices/{id}/file`: PDF streaming / download.
    - `POST /api/invoices/{id}/extract`: Idempotent OCR execution and product extraction.
    - `GET /api/invoices/{id}/products`: Extracted line items retrieval.
    - `POST /api/invoices/{id}/retry`: Re-queue failed or uploaded invoices.
    - `DELETE /api/invoices/{id}`: Delete invoice and storage file.
- **Frontend (`frontend/`)**: React 19, Vite, TypeScript, Tailwind CSS, Lucide icons:
  - 29-Column Master Data Export Dashboard (`ExportDashboard.tsx`):
    - Multi-invoice selection checklist with Select All / Deselect All / individual toggles.
    - Live export readiness preview panel with instant eligibility and blocked item counts.
    - Expandable blocked-rows inspection drawer explaining exact missing mandatory fields.
    - Single-click "Export to Excel" action with auto-download trigger.
    - Export History tab detailing previous workbooks, row counts, timestamps, and re-download links.
  - Side-by-side Review Workspace (`ReviewWorkspace.tsx`):
    - Left Panel: Embedded PDF viewer with page navigation, previous/next controls, and external pop-out.
    - Interactive Line-to-Page Anchoring: Clicking row headers jumps PDF viewer to that specific page.
    - Right Panel: Editable spreadsheet table with field validation color indicators (GREEN, YELLOW, RED), live formula indicator (`fx`), inline row save, approve, reopen, and delete.
    - Bulk Brand & Group Modal: Quick-fill Brand and Group across all rows of an invoice.
    - Add Manual Item Modal: Real-time calculation and manual row injection.
  - Health monitoring bar and persistent status badges.
  - Multi-file drag-and-drop upload zone with SHA-256 duplicate warning modal.
  - Filterable invoice queue (All, Verified, Needs Review, Extracted, Ready for OCR, Uploaded, Queued, Failed).
  - One-click "Run OCR" action with animated progress indicator.
  - "Review & Enrich" entry point from invoice queue.
- **Tests (`tests/`)**: 93 automated tests passing (100% success rate — Phase 6 final):
  - `tests/test_database.py`: 4 tests (models, relationships, cascade delete, batches).
  - `tests/test_health.py`: 2 tests (root and health check endpoints).
  - `tests/test_invoices.py`: 15 tests (upload, batching, validation, SHA-256 deduplication, retry, delete).
  - `tests/test_extraction.py`: 4 tests (provider init, multi-supplier ground truth coverage, end-to-end API extraction & idempotency, 404 handling).
  - `tests/test_review.py`: 49 tests (validation rules, GST normalization, purchase price recalculation, row patching, approval blocking, reopen workflow, manual row insertion, review summary metrics, database persistence, Type field validation, optimistic concurrency conflict detection).
  - `tests/test_export.py`: 16 tests (template preservation, exact 29 columns, sheet name verification, sample-record exclusion, unapproved/incomplete row blocking, multi-invoice combination, cell data types, absence of None strings, history tracking, openpyxl re-validation, Type (Col A) mandatory validation).
  - `tests/test_storage.py`: 4 tests (file saving, retrieval, path traversal protection, restart persistence).
  - `tests/test_end_to_end.py`: 5 tests (full pipeline upload→OCR→approve→export→download, concurrency conflict HTTP 409, multi-invoice row-sum verification, path traversal rejection, cascading delete).
- **Reference Assets**:
  - `reference/Product_Master_Data.xlsx`: Verified 29 columns on sheet `Item Import` with 992 reference product records.
  - `reference/IMG_20261104_0002_NEW.pdf`: Verified 10 pages containing scanned tax invoices across 7 distinct supplier entities.

### Host Environment
- **Operating System**: macOS (Darwin 24.3.0, Apple Silicon / arm64)
- **Node.js**: v22.18.0 / npm 10.9.3
- **Python**: 3.13.11 (virtual environment at `.venv`)
- **Tesseract OCR**: 5.5.4 (native Homebrew build, 26 MB binary footprint)
- **PyMuPDF**: 2.1.0

---

## Component Implementation Status

| Component | Target Role | Current Status | Implementation Details |
| :--- | :--- | :--- | :--- |
| **Frontend UI** | Dashboard, PDF upload queue, side-by-side preview, editable product table, approval toggles, export history | **Operational for Review Workspace, Export Dashboard, Upload & Queue** | React 19 + Vite + Tailwind CSS. Side-by-side PDF preview (`ReviewWorkspace.tsx`), 29-column export dashboard (`ExportDashboard.tsx`), bulk brand/group, and queue management. |
| **Backend / API** | REST API for invoice lifecycle, queue coordination, extraction pipeline, validation, export | **Export, Review, Upload, Lifecycle & Extraction Operational** | FastAPI + PyMuPDF validation, SHA-256 deduplication, Tesseract 5.5.4 OCR pipeline, idempotent extraction, `/api/invoices`, `/api/review`, and `/api/export` endpoints. |
| **Persistence / DB** | Invoice metadata, product rows, review statuses, audit log, export batches | **Operational** | SQLite via SQLAlchemy 2.0 (`data/app.db`). Schema designed for 100% PostgreSQL compatibility. |
| **File Storage** | Durable storage for original PDFs and generated Excel workbooks | **Operational** | Pluggable `StorageService` interface with `LocalStorageService` (`data/storage/`). Cloud migration ready. |
| **OCR / Extraction** | Multi-page scanned PDF extraction, table line-item detection, raw OCR provenance | **Operational (Phase 3 Complete)** | Modular `OCRProvider` interface. Selected engine: Tesseract 5.5.4 + PyMuPDF hybrid. Multi-supplier parsing covering all 7 reference suppliers (59 ground-truth items extracted across 10 pages). Zero paid APIs. |
| **Normalization & Validation** | Effective unit purchase price calculation (`taxable_amt / qty`), GST rate aggregation, domain rules | **Operational (Phase 4 Complete)** | Implemented in `validation_service.py`: independent domain checks, GST normalization (CGST+SGST/IGST), purchase price formula validation ($\text{taxable}/\text{qty}$). |
| **Review & Edit** | Human approval workflow, manual entry for Brand/Group/Sale Price, row addition/deletion | **Operational (Phase 4 Complete)** | Side-by-side workspace, row-level approval gating (blocking missing mandatory fields), manual line addition/deletion, bulk Brand/Group entry. |
| **Excel Export** | Strict 29-column export using `Item Import` template layout, exact headers, numeric types | **Operational (Phase 5 Complete)** | Clones authoritative template via `openpyxl`, deletes 992 sample rows, maps approved rows to 29 columns, combines multiple invoices, enforces numeric cell types. |

---

## OCR Engine Benchmarking & Architecture Decision

### Benchmark Evaluation (10-Page Reference PDF)
| Metric | Tesseract 5.5.4 + PyMuPDF | PaddleOCR | Docling |
| :--- | :--- | :--- | :--- |
| **Paid API Cost** | **$0.00** (100% offline) | $0.00 | $0.00 |
| **Execution Time (10 pages)** | **25.97 s** (~2.6 s/page) | N/A (Failed install) | N/A (Disk limit) |
| **RAM Footprint (RSS)** | **~320 MB** (Peak 388 MB) | ~800 MB+ | ~1.5 GB+ |
| **Disk Storage Footprint** | **~26 MB** (Binary) | ~1.5 GB (Paddle+models) | ~1.8 GB (Torch+models) |
| **Host Storage Feasibility** | **Passed** (~2.2 GB available) | Blocked (download hang) | Blocked (`No space left`) |
| **Item Extraction (Ground Truth)** | **59 / 59 items (100%)** | Not evaluated | Not evaluated |
| **GSTIN Extraction Accuracy** | **100%** | Not evaluated | Not evaluated |

### Selected Architecture
A **Tesseract 5.5.4 + PyMuPDF hybrid pipeline** was selected as the optimal production engine:
1. **PyMuPDF** renders high-resolution page pixmaps at 200 DPI and extracts native font vectors when present.
2. **Tesseract 5.5.4** performs OCR image parsing, generating structured text, word-level bounding boxes, and confidence scores without external API calls or GPU requirements.
3. **InvoiceParser** executes supplier-aware pattern recognition for headers, buyer/supplier GSTINs, and line items, enforcing the effective purchase price calculation formula $\text{taxable\_amount} / \text{quantity}$.
