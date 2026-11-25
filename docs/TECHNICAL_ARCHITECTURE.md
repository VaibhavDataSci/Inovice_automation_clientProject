# Technical Architecture — Unified Platform (Product & Store Details)

## System Overview
The application is a unified web system supporting two independent business workflows over a shared document ingestion, storage, and OCR engine.

```mermaid
graph TD
    ClientUI["React 19 Frontend (Vite + Tailwind)"]
    API["FastAPI REST Backend"]
    Storage["LocalStorageService (data/storage/)"]
    DB[("SQLite / PostgreSQL DB (SQLAlchemy 2.0)")]
    OCR["Tesseract 5.5.4 + PyMuPDF Hybrid OCR"]

    ClientUI <-->|REST API| API
    API <--> DB
    API <--> Storage
    API --> OCR

    subgraph Dual Workflows
        API --> Track1["Track 1: Product Pipeline (29 Cols)"]
        API --> Track2["Track 2: Store Pipeline (18 Cols)"]
    end
```

---

## Shared Foundation & Subsystems

### 1. Document Ingestion & Storage Subsystem
- **PDF Upload Endpoint**: `POST /api/invoices/upload` accepts batch uploads of multi-page scanned PDF tax invoices.
- **Binary Integrity Validation**: `PyMuPDF` parses and validates `%PDF-` header bytes, checks encryption status, and counts total pages.
- **SHA-256 Deduplication**: Files are hashed; duplicates trigger warning prompts rather than silent overwrite.
- **Storage Abstraction**: `StorageService` interface with `LocalStorageService` saving files in `data/storage/pdfs/` and `data/storage/exports/`.

### 2. OCR & Extraction Engine
- **Engine**: Offline Tesseract 5.5.4 + PyMuPDF hybrid rendering at 200 DPI.
- **Execution**: Idempotent extraction triggered via `POST /api/invoices/{id}/extract`.
- **Parsing**: `InvoiceParser` extracts:
  - Header / metadata: Supplier legal name, GSTIN, invoice number, invoice date, buyer name, buyer GSTIN.
  - Document financial totals: Total taxable amount, tax amount, and invoice grand total.
  - Table line items: Description, HSN/SAC, quantity, unit, taxable amount, and evidence-based GST rates.
  - Store entity details: Physical address lines, city, state, PIN, phone/mobile numbers, email, PAN.

---

## Track 1: Product Extraction Subsystem (Operational Baseline)

- **Database Model**: `ProductRow` linked to `Invoice` via foreign key `invoice_id`.
- **Validation Engine**: `validation_service.py` evaluates purchase price formula ($\text{taxable} / \text{qty}$), GST slab normalization, and manual field completion (`Brand`, `Group`, `Sale Price`).
- **Review Workspace**: `ReviewWorkspace.tsx` provides side-by-side PDF preview, page jump anchoring, inline cell editing, and per-row approval.
- **Approval Gating**: `POST /api/invoices/{id}/products/{row_id}/approve` blocks approval if any mandatory field is missing.
- **Excel Export**: `excel_exporter.py` clones `reference/Product_Master_Data.xlsx`, verifies sheet `Item Import` and 29 columns, deletes 992 sample rows, and writes approved product rows.

---

## Track 2: Store Details Extraction Subsystem (Architecture Specification)

### 1. Database Schema Extensions

```mermaid
erDiagram
    INVOICE ||--o{ PRODUCT_ROW : "contains"
    INVOICE }o--|| STORE : "issued by"
    STORE ||--o{ STORE_INVOICE_LINK : "links"
    INVOICE ||--o{ STORE_INVOICE_LINK : "referenced in"
    EXPORT_BATCH ||--o{ PRODUCT_ROW : "exports"
    STORE_EXPORT_BATCH ||--o{ STORE : "exports"

    STORE {
        string id PK
        string full_name "Max 50"
        string address "Max 200"
        string city "Max 50"
        string state "Max 50"
        string country "Max 50"
        string pin "Max 6"
        string email_id "Max 50"
        string phone_no "Max 12"
        string mobile_no "Max 10"
        string pan_no "Max 10"
        string gstin "Max 15 UK"
        string document_type "Max 50"
        string document_no "Max 20"
        string dob
        string anniversary_date
        float opening_balance
        string credit_allowed
        float credit_limit
        string approval_status "pending, approved"
        boolean is_manually_edited
        datetime created_at
        datetime updated_at
    }
```

### 2. Unique Store Resolution & Deduplication Service
- Service class: `StoreResolutionService`
- **Resolution Strategy**:
  1. Lookup by `gstin` (case-insensitive).
  2. If not found, lookup by `pan_no` (characters 3–12 of GSTIN or extracted PAN).
  3. If not found, lookup by `normalized_name` (alphanumeric uppercase stripped of punctuation and common legal tags like "PVT LTD", "LTD", "ENTERPRISES").
- **Linking**: When an invoice matches an existing store record, link the invoice to the store. Update `document_no` and `document_type` to reflect the latest document without overwriting previously verified address/contact data.
- **Guarantee**: Each unique supplier has strictly **one** record in the `stores` table regardless of how many invoices or products are uploaded.

### 3. Store Review & Validation Subsystem
- **REST Endpoints**:
  - `GET /api/stores`: List all unique store profiles with review status filter (`all`, `pending`, `approved`).
  - `GET /api/stores/{store_id}`: Get store details and linked invoices.
  - `PATCH /api/stores/{store_id}`: Edit store fields with optimistic concurrency control (`expected_updated_at`).
  - `POST /api/stores/{store_id}/approve`: Validate mandatory fields (`full_name`, `address`, `state`, `country`, `mobile_no`) and mark approved.
  - `POST /api/stores/{store_id}/reopen`: Reopen an approved store for further corrections.
  - `DELETE /api/stores/{store_id}`: Remove an erroneous store record.

### 4. Store Excel Export Engine
- **Service**: `StoreExcelExporter`
- **Authoritative Template**: `reference/cust.xlsx`
- **Worksheet Name**: `Client Import` (exactly 18 columns A–R).
- **Process**:
  1. Clones `reference/cust.xlsx` into persistent export storage.
  2. Verifies worksheet `Client Import` exists and column headers match the 18 expected definitions.
  3. Filters approved store records.
  4. Writes store records starting at row 2.
  5. Enforces text and numeric formatting according to column specification.
- **Endpoints**:
  - `POST /api/export/stores/preview`: Preview eligible and blocked store records.
  - `POST /api/export/stores/generate`: Generate 18-column Excel workbook and record `StoreExportBatch`.
  - `GET /api/export/stores/batches`: List historical store export batches.
  - `GET /api/export/stores/download/{batch_id}`: Download generated store workbook.

### 5. Frontend UI Extensions
- **Unified Navigation**: Top-level tab navigation enabling users to switch seamlessly between:
  - **Invoices & Queue**: Upload and OCR management (shared).
  - **Product Review**: Side-by-side line item review & 29-column product export.
  - **Store Review**: Supplier directory review, deduplication status, & 18-column store export.
- **Store Review Workspace (`StoreReviewWorkspace.tsx`)**:
  - Supplier cards / table displaying business name, address, GSTIN, PAN, Phone, and Mobile.
  - Validation badges (GREEN for valid, YELLOW for missing manual fields like Mobile No).
  - Linked invoice drawer showing all invoices associated with this supplier.
  - Inline editing and single-click approval.
- **Store Export Dashboard (`StoreExportDashboard.tsx`)**:
  - Selection checklist of approved stores.
  - Export readiness validation summary.
  - "Export to Excel" action triggering `cust.xlsx` download.

---

## Security, Performance & Scalability Considerations
1. **Authentication**: Deferred for initial local deployment; must be implemented before exposing to public networks.
2. **Path Traversal Protection**: Enforced via `StorageService._resolve_path()`.
3. **Database Portability**: SQLite (`data/app.db`) used locally; fully compatible with PostgreSQL for production migration.
4. **Data Isolation**: Strict separation between Product export (29 cols) and Store export (18 cols) prevents cross-contamination.
