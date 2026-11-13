# Supplier Invoice to Excel Automation

A web application that extracts product details from scanned supplier tax invoices (Indian GST format), normalizes varied vendor layouts through a human-in-the-loop review workspace, and exports approved product rows into an authoritative 29-column Excel master workbook (`Item Import` sheet).

> [!IMPORTANT]
> **No authentication is implemented.** Run only on a trusted local network. Authentication must be added before any internet-facing or production deployment.

---

## Architecture Overview

| Layer | Technology |
|-------|-----------|
| **Frontend** | React 19, Vite, TypeScript, Tailwind CSS, Lucide Icons |
| **Backend** | Python FastAPI, Pydantic, SQLAlchemy 2.0 |
| **Database** | SQLite (local demo) — 100% PostgreSQL-compatible |
| **File Storage** | Pluggable `StorageService` abstraction → `LocalStorageService` |
| **PDF Engine** | PyMuPDF (backend) + PDF.js (frontend preview) |
| **OCR** | Tesseract 5.x + PyMuPDF (100% offline, zero paid APIs) |
| **Excel Export** | openpyxl, cloning `reference/Product_Master_Data.xlsx` |

---

## Project Structure

```text
.
├── backend/
│   └── app/
│       ├── api/routes/         # health, invoices, review, export
│       ├── models/             # Invoice, ProductRow, ExportBatch
│       ├── schemas/            # Pydantic schemas
│       ├── services/
│       │   ├── ocr/            # OCRProvider interface, tesseract_provider, parser
│       │   ├── extraction_service.py
│       │   ├── validation_service.py
│       │   ├── excel_exporter.py
│       │   └── storage.py      # Pluggable StorageService abstraction
│       ├── config.py
│       ├── database.py
│       └── main.py
├── frontend/
│   └── src/
│       ├── components/
│       │   ├── ReviewWorkspace.tsx   # Side-by-side PDF + editable review table
│       │   ├── ExportDashboard.tsx   # Multi-invoice export with preview
│       │   ├── InvoiceList.tsx       # Upload queue + OCR trigger
│       │   └── ...
│       ├── types.ts
│       └── App.tsx
├── tests/                      # 93 automated tests (pytest)
├── scripts/
│   └── backup_restore.py       # Backup & restore utility
├── docs/                       # Architecture, mapping, planning, decisions, progress
├── reference/
│   ├── Product_Master_Data.xlsx    # Authoritative 29-column Excel template
│   └── IMG_20261104_0002_NEW.pdf   # 10-page reference invoice (7 suppliers)
├── data/                       # Runtime data — excluded from Git
│   ├── app.db
│   └── storage/
│       ├── pdfs/
│       ├── exports/
│       └── temp/
├── .env.example
├── .gitignore
└── pytest.ini
```

---

## Local Deployment

### Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Python | 3.11 + | [python.org](https://python.org) |
| Node.js | 18 + | [nodejs.org](https://nodejs.org) |
| Tesseract OCR | 5.x | `brew install tesseract` (macOS) |

### 1. Clone & configure

```bash
git clone <repo-url>
cd Inovice_automation_clientProject
cp .env.example .env
# Edit .env if needed (defaults work for local use)
```

### 2. Backend setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
```

### 3. Start the backend

```bash
# Development (auto-reload on code changes)
.venv/bin/uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000

# Production-equivalent (no reload)
.venv/bin/uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

The API is available at `http://localhost:8000`. Interactive docs: `http://localhost:8000/docs`.

### 4. Frontend setup

```bash
cd frontend
npm install
```

### 5. Start the frontend

```bash
# Development (Vite HMR, proxies /api → localhost:8000)
npm run dev
# → Open http://localhost:5173

# Production build (served by FastAPI's static files)
npm run build
# → Frontend served at http://localhost:8000
```

> [!TIP]
> For the client demo, run `npm run build` once, then only start the backend. The built frontend is served from `http://localhost:8000` by FastAPI.

---

## Workflow

```
Upload PDF(s)  →  SHA-256 Duplicate Check  →  Persistent Storage
       ↓
   Run OCR (Tesseract 5.x, 200 DPI)
       ↓
  Review Workspace  →  Side-by-side PDF + Editable Table
       ↓
  Enter Brand / Group / Sale Price  →  Validate  →  Approve Rows
       ↓
  Export Dashboard  →  Select Invoice(s)  →  Preview Eligibility
       ↓
  Generate Excel  →  Download 29-column .xlsx (Item Import sheet)
```

---

## Mandatory Fields (all 7 must be present before export)

| Column | Field | Source |
|--------|-------|--------|
| A | Type (Product / Service) | Manual or OCR default |
| B | Group | **Manual entry required** |
| C | Brand | **Manual entry required** |
| E | Product Name | OCR extraction |
| J | Purchase Price | OCR extraction (taxable_amt / qty) |
| K | Sale Price | **Manual entry required** |
| O | GST Rate (%) | OCR extraction (0, 5, 12, 18, 28%) |

> [!WARNING]
> Col A `Type` ("Product"/"Service") and Col X `Product Type` ("General"/"Apparel"/"Footwear") are **distinct fields**. Do not confuse them. Both are enforced by validation.

---

## Running Tests

```bash
# Full suite
.venv/bin/pytest -v

# Single file
.venv/bin/pytest tests/test_end_to_end.py -v

# With coverage (if pytest-cov installed)
.venv/bin/pytest --cov=backend
```

**Current result:** `93 passed, 10 warnings in 54.57 s`

---

## Backup & Restore

```bash
# Create a timestamped backup
python scripts/backup_restore.py backup
# → backups/backup_20261113_143000.tar.gz  (contains data/app.db + data/storage/)

# Restore from a backup
python scripts/backup_restore.py restore backups/backup_20261113_143000.tar.gz
```

---

## Phase Completion Status

| Phase | Description | Status | Tests |
|-------|-------------|--------|-------|
| 0 | Repository audit | ✅ Complete | — |
| 1 | Foundation (React + FastAPI + SQLite + Storage) | ✅ Complete | 21 |
| 2 | Invoice upload, validation, SHA-256 dedup | ✅ Complete | 36 |
| 3 | OCR benchmarking + Tesseract extraction pipeline | ✅ Complete | 40 |
| 4 | Line item review, normalization, manual enrichment | ✅ Complete | 85 |
| 5 | Exact 29-column Excel export engine | ✅ Complete | 84 (cumulative) |
| **6** | **End-to-end hardening, security, performance** | **✅ Complete** | **93** |

---

## Known Limitations

| Limitation | Impact | Mitigation Path |
|------------|--------|----------------|
| No authentication/authorization | Anyone on the network can access all data | Add JWT or session auth before production |
| SQLite — no row-level locking | > 3 concurrent writers may conflict | Switch to PostgreSQL (connection string change only) |
| Shree Vari Enterprises (Page 4): 4 of 6 items missing taxable amount in source scan | Those 4 rows flagged RED; require manual entry | Expected behavior — source document quality issue |
| No CSRF protection on DELETE/PATCH | Potential CSRF attack if exposed to web | Add CSRF tokens before internet-facing deployment |
| No LibreOffice/Excel UI test of .xlsx | Visual rendering unverified | Manual spot-check recommended before client handoff |

---

## Reference Assets (do not modify)

| File | Purpose |
|------|---------|
| `reference/Product_Master_Data.xlsx` | Authoritative 29-column Excel template — never modify |
| `reference/IMG_20261104_0002_NEW.pdf` | 10-page reference invoice PDF (7 suppliers, 59 line items) |

---

## Environment Variables (`.env`)

```bash
# Copy from .env.example and adjust if needed
DATABASE_URL=sqlite:///./data/app.db
STORAGE_ROOT=data/storage
MAX_UPLOAD_SIZE_MB=50
OCR_DPI=200
```

---

## Security Notes

- `data/` directory is excluded from Git (`.gitignore`).
- Original PDFs, `app.db`, and exported `.xlsx` files are never committed.
- Do not commit real API keys, passwords, or customer invoice data.
- Path traversal is blocked at the `StorageService` layer.
- All file type validation uses binary magic bytes (`%PDF-`), not filename extension.
