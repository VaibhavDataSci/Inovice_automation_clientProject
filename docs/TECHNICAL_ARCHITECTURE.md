# Technical Architecture — Unified Platform (Product & Store Details)

## 1. System Overview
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

## 2. Shared Ingestion, Storage & OCR Subsystem

### 2.1 Document Ingestion & Storage
- **PDF Upload Endpoint**: `POST /api/invoices/upload` accepts batch uploads of multi-page scanned PDF tax invoices.
- **Binary Integrity Validation**: `PyMuPDF` parses and validates `%PDF-` header bytes, checks encryption status, and counts total pages.
- **SHA-256 Deduplication**: Files are hashed; duplicates trigger warning prompts rather than silent overwrite.
- **Storage Abstraction**: `StorageService` interface with `LocalStorageService` saving files in `data/storage/pdfs/` and `data/storage/exports/`.

### 2.2 OCR Engine & Extraction Subsystem
- **Engine**: Offline native Tesseract 5.5.4 + PyMuPDF hybrid rendering at 200 DPI.
- **Execution**: Idempotent extraction triggered via `POST /api/invoices/{id}/extract`.
- **Dual Pipeline Extraction**:
  - `InvoiceParser.parse_document()` extracts both:
    1. Table line items (`ExtractedLineItem` list) for Track 1.
    2. Store entity details (`ExtractedStoreData`) for Track 2.

---

## 3. Track 1: Product Details Subsystem (Operational Baseline)

- **Database Model**: `ProductRow` linked to `Invoice` via foreign key `invoice_id`. Tracks `raw_taxable_amount`, `raw_net_amount`, `tax_treatment` (`taxable_excl_gst` | `net_incl_gst` | `ambiguous`), `gst_included_in_amount`, `purchase_price_source`, `sale_price_source`, `pricing_confidence`, and `pricing_breakdown` (JSON).
- **Pricing Engine**: `pricing_service.py` computes GST-inclusive `Purchase Price` (2 decimals, `ROUND_HALF_UP`) using $(\text{taxable} \times (1 + \text{gst}/100)) / \text{qty}$ or $\text{net\_amount} / \text{qty}$ without double-taxing, and auto-populates `Sale Price = Purchase Price × 1.20`. Missing/ambiguous tax evidence never assumes 18% GST and flags the row (`needs_review`).
- **Validation Engine**: `validation_service.py` cross-checks GST-inclusive Purchase Price, GST slab normalization, and manual field completion (`Brand`, `Group`, `Sale Price`).
- **Review Workspace**: `ReviewWorkspace.tsx` and `ExpandedProductEditor.tsx` provide side-by-side PDF preview, page jump anchoring, inline/expanded cell editing, live GST-inclusive pricing breakdown cards, `Auto` vs `Manual` provenance badges, and per-row approval. Manual price overrides are never overwritten silently.
- **Approval Gating**: `POST /api/invoices/{id}/products/{row_id}/approve` blocks approval if any mandatory field is missing.
- **Excel Export Engine**: `excel_exporter.py` clones `reference/Product_Master_Data.xlsx`, verifies sheet `Item Import` and 29 columns, deletes 992 sample rows, and writes approved product rows.

---

## 4. Track 2: Store Details Subsystem (Phase 3 Implemented)

> **Implementation Note (Phase 3)**: Fully integrated in the application backend, REST API, and frontend. Models in `backend/app/models/store.py`, repository in `backend/app/services/store_repository.py`, routes in `backend/app/api/routes/stores.py`, extraction in `backend/app/services/extraction_service.py` & `tesseract_provider.py`, and frontend in `frontend/src/components/StoreWorkspace.tsx`. Tested with 44 dedicated tests (`tests/test_stores.py`).

### 4.1 Database Models & Entity Relationships

```mermaid
erDiagram
    INVOICE ||--o{ PRODUCT_ROW : "contains"
    INVOICE }o--o| STORE : "associated with"
    STORE ||--o{ STORE_INVOICE_LINK : "links multiple"
    INVOICE ||--o{ STORE_INVOICE_LINK : "referenced in"
    EXPORT_BATCH ||--o{ PRODUCT_ROW : "exports"
    STORE_EXPORT_BATCH ||--o{ STORE_EXPORT_ITEM : "contains"
    STORE ||--o{ STORE_EXPORT_ITEM : "exported in"

    STORE {
        string id PK "UUID"
        string full_name "Max 50 - Mandatory"
        string address "Max 200 - Mandatory"
        string city "Max 50 - Optional"
        string state "Max 50 - Mandatory"
        string country "Max 50 - Mandatory; extracted or defaulted to India"
        string pin "Max 6 - Optional"
        string email_id "Max 50 - Optional"
        string phone_no "Max 12 - Optional"
        string mobile_no "Max 10 - Optional; exactly 10 digits when present"
        string pan_no "Max 10 - Optional"
        string pan_source "extracted | derived_from_gstin | manual | none"
        string country_source "extracted | defaulted | manual"
        string gstin "Max 15 - Unique/Index"
        string normalized_name "Indexed"
        string default_document_type "Max 50"
        string default_document_no "Max 20"
        string dob "Optional"
        string anniversary_date "Optional"
        float opening_balance "Optional"
        string credit_allowed "Y/N - Optional"
        float credit_limit "Optional"
        string review_status "pending | needs_review | approved"
        string duplicate_status "unique | suspected_duplicate | conflicting_gstin"
        string duplicate_note "Details on suspected match"
        boolean is_manually_edited "Default False"
        datetime expected_updated_at "Concurrency"
        datetime created_at
        datetime updated_at
    }

    STORE_INVOICE_LINK {
        string id PK "UUID"
        string store_id FK "References stores.id"
        string invoice_id FK "References invoices.id"
        string invoice_number "Max 50"
        string invoice_date "Max 50"
        string document_type "Max 50"
        boolean is_primary "Default False"
        datetime linked_at
    }

    STORE_EXPORT_BATCH {
        string id PK "UUID"
        string batch_name "Max 255"
        string file_path "Max 500"
        int total_stores_exported
        string created_by "Max 100"
        datetime created_at
    }

    STORE_EXPORT_ITEM {
        string id PK "UUID"
        string batch_id FK "References store_export_batches.id"
        string store_id FK "References stores.id"
        string selected_invoice_id "Source invoice for Doc No"
        string document_no_used "Max 50"
        string document_type_used "Max 50"
    }
```

#### Key Relational Invariants:
1. **Many Invoices to One Store**: Multiple invoices issued by the same legal entity point to the same `Store` record via `STORE_INVOICE_LINK`.
2. **Document Reference Preservation**: Linking a second or third invoice to a store **does not overwrite** the store's primary document references. All invoice references are recorded in `STORE_INVOICE_LINK`.
3. **Foreign Key Integrity**: Deleting an invoice removes the link in `STORE_INVOICE_LINK`. The `Store` entity remains intact unless explicitly deleted by an operator.

---

### 4.2 Pydantic Schemas

#### 1. Store Extraction Transfer Object
```python
class ExtractedStoreData(BaseModel):
    """Structured store data extracted by OCR."""
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    country_source: str = "none"  # "extracted" | "defaulted" | "none"
    pin: Optional[str] = None
    email_id: Optional[str] = None
    phone_no: Optional[str] = None
    mobile_no: Optional[str] = None  # Non-fabrication: None if not on invoice
    pan_no: Optional[str] = None
    pan_source: str = "none"  # "extracted" | "derived_from_gstin" | "none"
    gstin: Optional[str] = None
    document_type: Optional[str] = "Tax Invoice"
    document_no: Optional[str] = None
    field_confidences: Dict[str, str] = Field(default_factory=dict)
    raw_header_text: str = ""
```

#### 2. Store API Request / Response Schemas
```python
class StoreInvoiceLinkResponse(BaseModel):
    id: str
    invoice_id: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    document_type: Optional[str] = None
    is_primary: bool = False
    linked_at: datetime

class StoreResponse(BaseModel):
    id: str
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    country_source: Optional[str] = None
    pin: Optional[str] = None
    email_id: Optional[str] = None
    phone_no: Optional[str] = None
    mobile_no: Optional[str] = None
    pan_no: Optional[str] = None
    pan_source: str = "none"
    gstin: Optional[str] = None
    default_document_type: Optional[str] = None
    default_document_no: Optional[str] = None
    dob: Optional[str] = None
    anniversary_date: Optional[str] = None
    opening_balance: Optional[float] = None
    credit_allowed: Optional[str] = None
    credit_limit: Optional[float] = None
    review_status: str  # "pending", "needs_review", "approved"
    duplicate_status: str  # "unique", "suspected_duplicate", "conflicting_gstin"
    duplicate_note: Optional[str] = None
    is_manually_edited: bool = False
    validation_statuses: Dict[str, str] = Field(default_factory=dict)
    blocking_fields: List[str] = Field(default_factory=list)
    linked_invoices: List[StoreInvoiceLinkResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

class StoreUpdate(BaseModel):
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    pin: Optional[str] = None
    email_id: Optional[str] = None
    phone_no: Optional[str] = None
    mobile_no: Optional[str] = None
    pan_no: Optional[str] = None
    gstin: Optional[str] = None
    default_document_type: Optional[str] = None
    default_document_no: Optional[str] = None
    dob: Optional[str] = None
    anniversary_date: Optional[str] = None
    opening_balance: Optional[float] = None
    credit_allowed: Optional[str] = None
    credit_limit: Optional[float] = None
    expected_updated_at: Optional[datetime] = None  # Optimistic concurrency

class StoreReviewSummary(BaseModel):
    total_stores: int
    pending_stores: int
    needs_review_stores: int
    approved_stores: int
    missing_mandatory: int

class StoreExportPreviewItem(BaseModel):
    store_id: str
    full_name: str
    gstin: Optional[str]
    is_eligible: bool
    missing_fields: List[str]
    selected_invoice_id: Optional[str]
    selected_document_no: Optional[str]

class StoreExportPreviewResponse(BaseModel):
    total_selected: int
    eligible_count: int
    blocked_count: int
    items: List[StoreExportPreviewItem]

class StoreExportGenerateRequest(BaseModel):
    store_ids: List[str]
    invoice_selections: Dict[str, str] = Field(
        default_factory=dict,
        description="Map of store_id -> invoice_id to select source invoice document number"
    )

class StoreExportBatchResponse(BaseModel):
    id: str
    batch_name: str
    total_stores_exported: int
    download_url: str
    created_at: datetime
```

---

### 4.3 REST API Contracts

| Method | Endpoint | Description | Request Body | Response Model / Codes |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/stores` | List stores with status filters | Query: `status`, `duplicate_status` | `List[StoreResponse]` (200) |
| `GET` | `/api/stores/{id}` | Get single store & linked invoices | None | `StoreResponse` (200, 404) |
| `PATCH` | `/api/stores/{id}` | Update store fields | `StoreUpdate` | `StoreResponse` (200, 404, 409) |
| `POST` | `/api/stores/{id}/approve` | Approve store profile | None | `StoreResponse` (200, 422 blocked) |
| `POST` | `/api/stores/{id}/reopen` | Reopen approved store | None | `StoreResponse` (200, 404) |
| `POST` | `/api/stores/{id}/resolve-duplicate` | Resolve suspected duplicate | `action`: `merge` or `keep_separate` | `StoreResponse` (200, 400) |
| `DELETE` | `/api/stores/{id}` | Delete store record | None | `{"deleted": true}` (200, 404) |
| `GET` | `/api/stores/summary` | Dashboard summary metrics | None | `StoreReviewSummary` (200) |
| `POST` | `/api/export/stores/preview` | Preview export eligibility | `StoreExportGenerateRequest` | `StoreExportPreviewResponse` (200) |
| `POST` | `/api/export/stores/generate` | Generate 18-col `cust.xlsx` | `StoreExportGenerateRequest` | `StoreExportBatchResponse` (200, 422) |
| `GET` | `/api/export/stores/batches` | List historical store exports | None | `List[StoreExportBatchResponse]` (200) |
| `GET` | `/api/export/stores/batches/{id}/download` | Download generated `.xlsx` | None | File download (200, 404) |

---

### 4.4 Store Extraction & Deduplication Logic

```mermaid
flowchart TD
    Start["Invoice Extracted via OCR"] --> ExtractStore["Extract Store Details (Name, Addr, GSTIN, PAN)"]
    ExtractStore --> ExcludeBuyer{"Is GSTIN == 33AAEFJ6707B1ZU\n(Sri Jain Plywoods)?"}
    ExcludeBuyer -- Yes --> DropBuyer["Drop Buyer Info\n(Never Extract as Store)"]
    ExcludeBuyer -- No --> CheckGSTIN{"Does GSTIN Exist?"}

    CheckGSTIN -- Yes --> MatchGSTIN{"Matches Existing Store GSTIN?"}
    MatchGSTIN -- Yes --> LinkExisting["Link Invoice to Existing Store\n(Preserve Document References)"]
    MatchGSTIN -- No --> CheckConflictingName{"Matches Name but Different GSTIN?"}
    CheckConflictingName -- Yes --> FlagConflict["Create Store & Flag:\n'Conflicting GSTINs' (Human Review)"]
    CheckConflictingName -- No --> CreateNew["Create New Store Record\n(Review Status: Pending)"]

    CheckGSTIN -- No --> CheckPAN{"Does Extracted/Derived PAN Exist?"}
    CheckPAN -- Yes --> MatchPAN{"Matches Existing Store PAN?"}
    MatchPAN -- Yes --> LinkExisting
    MatchPAN -- No --> CheckNameSimilarity{"High Name & Address Similarity?"}

    CheckPAN -- No --> CheckNameSimilarity
    CheckNameSimilarity -- Yes --> FlagSuspected["Create Store & Flag:\n'Suspected Duplicate' (Human Review)"]
    CheckNameSimilarity -- No --> CreateNew
```

#### Deduplication & Association Principles:
1. **GSTIN Authoritative Matching**: A matched 15-character GSTIN is definitive evidence of identity. The invoice is linked to the existing store.
2. **PAN Secondary Matching**: Used when GSTIN is missing.
3. **No Automatic Merging on Fuzzy Matches**: Name and address similarity creates a `suspected_duplicate` flag and displays a review notice. The system **never merges uncertain records without operator consent**.
4. **Conflicting GSTINs Flagged**: Same trade name with differing GSTINs creates a `conflicting_gstin` flag for disambiguation.
5. **No Document No Overwrite**: The store profile preserves its primary reference, and the new invoice is added to `linked_invoices`. During export generation, the operator can pick which invoice number to export.

---

### 4.5 Store Review, Validation & Approval Lifecycle

#### State Machine:
- **`pending`**: Initial state upon OCR extraction. Awaiting human verification of address and other available details; Country defaults to India and Mobile No is optional.
- **`needs_review`**: Flagged when duplicate ambiguity or conflicting GSTINs exist.
- **`approved`**: Verified by operator. The 4 mandatory fields (`Full Name`, `Address`, `State`, `Country`) are valid. A provided Mobile No must contain exactly 10 numeric digits. Only approved stores can be exported.

#### Validation Rule Specification:
```python
def validate_store_record(store: Store) -> Dict[str, Any]:
    statuses = {}
    blocking_fields = []

    # 1. Full Name* (Col A: Max 50)
    if store.full_name and len(store.full_name.strip()) > 0:
        statuses["full_name"] = "valid" if len(store.full_name) <= 50 else "invalid_length"
    else:
        statuses["full_name"] = "missing"
        blocking_fields.append("full_name")

    # 2. Address* (Col B: Max 200)
    if store.address and len(store.address.strip()) > 0:
        statuses["address"] = "valid" if len(store.address) <= 200 else "invalid_length"
    else:
        statuses["address"] = "missing"
        blocking_fields.append("address")

    # 3. State* (Col D: Max 50)
    if store.state and len(store.state.strip()) > 0:
        statuses["state"] = "valid"
    else:
        statuses["state"] = "missing"
        blocking_fields.append("state")

    # 4. Country* (Col E: Max 50)
    if store.country and len(store.country.strip()) > 0:
        statuses["country"] = "valid"
    else:
        statuses["country"] = "missing"
        blocking_fields.append("country")

    # Mobile No is optional; validate it only when present.
    if store.mobile_no:
        statuses["mobile_no"] = (
            "valid" if re.fullmatch(r"[0-9]{10}", store.mobile_no) else "invalid"
        )

    return {"statuses": statuses, "blocking_fields": blocking_fields, "is_approvable": len(blocking_fields) == 0}
```

---

### 4.6 Store Excel Export Engine (`cust.xlsx`) — Phase 5 Implemented

- **Authoritative Template**: `reference/cust.xlsx`
- **Worksheet Name**: `Client Import` (single worksheet, exact 18 columns)
- **Exporter Class**: `StoreExcelExporter` (`backend/app/services/store_excel_exporter.py`)
- **Database Models**: `StoreExportBatch` and `StoreExportItem` (`backend/app/models/store_export.py`)
- **Workflow**:
  1. Clones `reference/cust.xlsx` to `data/storage/store_exports/Export_ClientImport_<timestamp>_<id[:8]>.xlsx` via `StorageService`.
  2. Verifies sheet `Client Import` and 18 expected header labels matching template gold master.
  3. Validates store eligibility (`approved`, non-conflicting GSTIN, all 4 mandatory fields present, optional 10-digit mobile, valid invoice link).
  4. Writes approved rows starting at Row 2.
  5. Maps operator-selected document number and document type from `linked_invoices` (or falls back to primary linked invoice).
  6. Sets explicit cell types:
     - Text cells: Full Name, Address, City, State, Country, Email, PAN, GSTIN, Document Type, Document No.
     - Mobile No is an optional text cell, blank when unavailable and formatted as text to preserve leading zeros.
     - Numeric cells: Opening Balance, Credit Limit.
  7. Creates `StoreExportBatch` record and links exported stores in `StoreExportItem` for audit traceability.
- **REST Endpoints**:
  - `POST /api/export/stores/preview`: Previews eligible vs blocked stores with mapped values and blocking reasons.
  - `POST /api/export/stores/generate`: Generates `.xlsx` file, writes audit trail, returns batch metadata.
  - `GET /api/export/stores/batches`: Lists historical batches with store counts, dates, and download links.
  - `GET /api/export/stores/batches/{batch_id}/download`: Streams the generated `.xlsx` file.
- **Guarantee**: Exported workbook matches template structure 100%, does not alter `reference/cust.xlsx`, and opens cleanly in Excel without corruption warnings.


---

## 16. Cascade Invoice Deletion Architecture & `Store.is_active` Lifecycle

- **Transactional Cascade (`DELETE /api/invoices/{invoice_id}`)**:
  - Executes `StoreRepository.handle_invoice_deletion(invoice_id)` and `db.delete(invoice)` inside a single SQLAlchemy transaction before purging the physical PDF from storage. On any DB failure, the transaction rolls back and the PDF remains intact.
- **Active vs. Archived Store (`Store.is_active`)**:
  - `stores.is_active` (`BOOLEAN NOT NULL DEFAULT 1`) distinguishes active suppliers from archived historical suppliers.
  - When a Store's last active `StoreInvoiceLink` is deleted:
    - If no `StoreExportItem` references `store.id`, the `Store` row is hard-deleted.
    - If `StoreExportItem` references `store.id`, `store.is_active` is set to `False` (`review_status = 'pending'`, `default_document_no = None`) so `StoreExportItem.store_id` foreign-key integrity and export history remain 100% intact while the supplier disappears from all active Store APIs, counts, previews, and deduplication lookups.
- **Frontend State Synchronization**:
  - `App.tsx` increments a `dataVersion` counter on every invoice list refresh and passes it to `ExportDashboard`, `StoreWorkspace`, and `StoreExportDashboard`.
  - `ExportDashboard` prunes deleted invoice IDs from `selectedInvoiceIds` and re-fetches `/api/export/preview` automatically.
  - `StoreWorkspace` and `StoreExportDashboard` refresh active store lists, status counters, selected store detail panels, and export previews immediately without requiring a browser reload.


---

## 17. Synthetic Mobile Identifier Allocator (`backend/app/services/synthetic_mobile.py`)

- **Configuration (`backend/app/config.py`)**:
  - `SYNTHETIC_MOBILE_PREFIXES` (default `"1,2,3,4,5"`, strictly validated subset of `1..5`).
  - `SYNTHETIC_MOBILE_START` and `SYNTHETIC_MOBILE_END` (default `None`, disabled until configured; validated as 10-digit strings starting with allowed prefixes and not overlapping disallowed prefixes).
- **Database Schema (`backend/app/models/store.py`)**:
  - `stores.mobile_source`: `'ocr_extracted' | 'manual' | 'synthetic_placeholder' | 'none'`.
  - `synthetic_mobile_allocations`: `mobile_no` (PK), `store_id` (`FK stores.id ON DELETE SET NULL`), `status` (`'active' | 'retired'`), `created_at`, `retired_at`.
- **Concurrency Safety**:
  - Uses `_ALLOCATION_LOCK` (`threading.Lock()`) plus DB primary-key enforcement and nested savepoints (`db.begin_nested()`) to guarantee zero duplicate allocations under concurrent requests.
  - Collision checks scan both `stores.mobile_no` (active & archived) and `synthetic_mobile_allocations.mobile_no` (active & retired).

---

## 18. Client Authentication & Session Security Architecture

- **Database Schema (`backend/app/models/auth.py`, `backend/app/database.py::migrate_auth_schema`)**:
  - `users`: UUID PK, normalized unique `email`, `full_name`, `role` (`ADMIN | CLIENT`), Argon2id `password_hash`, `is_active`, `must_change_password`, `failed_login_attempts`, `locked_until`, `last_login_at`, `password_changed_at`, timestamps.
  - `user_sessions`: UUID PK, `user_id` FK (`ON DELETE CASCADE`), HMAC-SHA256 `token_hash` (keyed with `AUTH_SECRET_KEY`), per-session `csrf_token`, `is_revoked`, `expires_at`, `last_seen_at`, `ip_address`, `user_agent`.
  - `password_reset_tokens`: UUID PK, `user_id` FK (`ON DELETE CASCADE`), HMAC-SHA256 `token_hash`, `created_by_user_id`, `expires_at`, `used_at`.
- **Cookie & CSRF Transport**:
  - Login sets HTTP-only `invoice_session` cookie (`SameSite=Lax`, `Secure=True` in production) and JS-readable double-submit `invoice_csrf` cookie.
  - Zero tokens or passwords stored in `localStorage` or `sessionStorage`.
  - `backend/app/api/dependencies/auth.py::require_authenticated_session` validates session token hash, revocation state, expiry, user active state, and double-submit `X-CSRF-Token` header on all `POST`, `PUT`, `PATCH`, `DELETE` calls.
- **Route Protection (`backend/app/main.py`)**:
  - Public: `GET /`, `GET /api/health`, `POST /api/auth/login`, `POST /api/auth/password-reset/confirm`.
  - Authenticated (`CLIENT` + `ADMIN`): `invoices`, `review`, `export`, `stores`, `store_export`, `GET /api/auth/me`, `POST /api/auth/logout`, `POST /api/auth/change-password`.
  - Admin only (`ADMIN`): `GET /api/auth/admin/users`, `POST /api/auth/admin/users`, `POST /api/auth/admin/users/{id}/deactivate|activate|reset-password|reset-token`.
- **Docker Compose + Caddy Reverse Proxy Compatibility**:
  - Designed for single-origin deployment (`https://app.example.com/` serving built SPA + `https://app.example.com/api/` reverse-proxied to FastAPI); honors `X-Forwarded-For` / `X-Real-IP` for rate-limiting, enforces `AUTH_SECRET_KEY` (>=32 chars) in production, and uses standard UTC-normalized SQLAlchemy models compatible with PostgreSQL.
