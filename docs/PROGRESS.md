# Project Progress

The coding agent must update this file at the end of every work session. Do not claim completion without test evidence.

## Current status
- **Active Module**: Zoho Catalyst Native Migration (`feat/zoho-catalyst-native-migration` — Phase G OCR Performance, Job Reliability & GST Extraction Complete & Live-Verified in Catalyst **Development**; `main` & Production untouched)
- **Current Phase**: Phase G — Reliable Non-Blocking OCR Execution, Single-Pass Optimization, Bulk Data Store & Document-Wide GST Extraction Complete
- **Baseline Status**:
  - **Deployed Catalyst Development Services (`SrijainInvoice`, Org `60098783677`, Project `108399000000013050`, IN DC `Development`)**:
    - **AppSail (`srijain-api`, ID `108399000000030061`)**: `https://srijain-api-50048436069.development.catalystappsail.in` (`linux/amd64` Docker, `1024 MB`, port `9000`). Connected live to CloudScale Data Store (`12` tables) and private Stratus bucket `srijaininvoices`. Configured with non-`CATALYST_` runtime env aliases, Gateway CORS (`GATEWAY_CORS_MANAGED=true`), rotated secrets stored exclusively in AppSail configuration, bounded async OCR worker handoff (`20s` wait window -> `202 Accepted` on long jobs), worker-thread Catalyst SDK re-initialization (`zcatalyst_sdk` `ZCThreadUtil`), single-pass grayscale OCR, and bulk `insert_rows()` Data Store persistence.
    - **Slate (`srijain-web`, App `40337000000006001`)**: `https://srijain-web-jfwymcdz.onslate.in` (React + Vite production bundle statically linked to the AppSail URL, SPA `_redirects`, registered CORS domain `108399000000018719`).
    - **Async OCR Job Pool (`ocr_appsail_pool`, ID `108399000000017001`, capacity `2`)**: Dispatches AppSail HTTP jobs to `/api/internal/jobs/ocr-extract` with Tesseract 5.5.0 + PyMuPDF single-pass OCR and exposes `/api/internal/jobs/recover-stale` + automatic status-poll/re-enqueue recovery for expired `RUNNING` worker leases.
    - **Initial `ADMIN` Bootstrapped**: `admin@srijainplywoods.in` (managed in Data Store `Users`; `0600` `.env.admin-once` preserved locally).
  - **Phase G Verified Improvements & Measurements**:
    - **Non-blocking async OCR worker & lease recovery**: `POST /api/internal/jobs/ocr-extract` claims an atomic `OcrJob` `RUNNING` lease and runs extraction on a bounded `ThreadPoolExecutor(max_workers=2)` worker (re-initializing `zcatalyst_sdk` thread-local request credentials inside the worker), returning HTTP `200` within `ocr_callback_wait_seconds=20.0` or HTTP `202` before Catalyst's ~34s HTTP `408` gateway cutoff, while firing per-page heartbeats and allowing concurrent duplicate callbacks to deduplicate immediately.
    - **OCR Performance & 10-Stage Telemetry**: Replaced double `image_to_string` + `image_to_data` + PNG re-encoding with single-pass grayscale `pymupdf.csGRAY` -> `Image.frombytes` -> `image_to_data`, histogram/extrema-gated adaptive contrast/upscaling for dim/low-res scans only, chunked Data Store `insert_rows()`, and targeted relationship hydration. Local single-page runtime dropped `949.5 ms -> 289.9 ms` (`3.28x`) and 10-page runtime dropped `8,535.2 ms -> 3,168.1 ms` (`2.69x`). Live Catalyst Development 1-page ran in `1.45s` (`2.41s` E2E wall vs `3.4s` baseline) and 10-page synthetic invoice ran in `11.34s` inner / `14.32s` E2E wall (vs `62.85s` baseline, zero HTTP `408` timeouts).
    - **Document-Wide GST & Anti-Leakage**: Added invoice-segment multi-page tax aggregation, multi-line `CGST`/`SGST`/`IGST` block pairing, `Disc%` + `GST%` / `CGST%` + `SGST%` column-order awareness, strict mathematical corroboration (`mathematically_corroborated`, preserving original taxable/tax amounts without guessing or auto-approving), and strict protection against cross-HSN GST rate leakage on multi-rate invoices.
    - **Live & Local Verification**: `.venv/bin/pytest -q -k "not postgresql"` (`325 passed, 6 deselected`), `npm --prefix frontend run build` passed, live Catalyst Development synthetic 1-page corroborated Tally + 10-page multi-supplier + 29-col export E2E passed (all temporary test records cleaned afterwards).
- **Last updated**: 2026-12-02

---

## Confirmed Requirements

### Unified Platform & Shared Ingestion
- Client: **Sri Jain Plywoods & Glasses** (GSTIN `33AAEFJ6707B1ZU`).
- Scanned supplier tax-invoice PDFs; batch and multipage support.
- Offline Tesseract 5.5.4 + PyMuPDF hybrid OCR engine shared between Product and Store pipelines.
- Persistent file storage with SHA-256 duplicate warning.

### Track 1: Product Details Extraction (Operational)
- Product line items extracted with HSN, quantity, unit, taxable amount, explicit net amount (when provided), and evidence-based GST rates (never defaulting to 18%).
- GST-inclusive Purchase Price formula: $(\text{Taxable} \times (1 + \frac{\text{GST}}{100})) / \text{Qty}$ or $\text{Net Amt} / \text{Qty}$ (when already GST-inclusive), rounded to 2 decimal places (`ROUND_HALF_UP`).
- Automatic Sale Price formula: $\text{Purchase Price} \times 1.20$ (20% markup), editable with manual override preservation (`auto_calculated` vs `manual`).
- Brand and Group manually entered by operator.
- No matching against the 992 existing product records.
- Human approval required before export.
- Exact 29-column supplied Excel template (`Product_Master_Data.xlsx`, sheet `Item Import`).

### Track 2: Store Details Extraction (New Module)
- Extract details of the **supplier issuing the invoice**, NOT Sri Jain Plywoods & Glasses (buyer).
- Extract available supplier details: Full Name, Address, City, State, Country, PIN, Email ID, Phone No, Mobile No, PAN, GSTIN, Document Type, Document No.
- **Explicit PAN Provenance**: Extract directly when printed (`extracted`); optionally derive from validated GSTIN (`derived_from_gstin`). Maintain provenance so extracted and derived values are distinguishable.
- **Country Defaulting**: Missing Country defaults to `India` with `country_source = "defaulted"`; extracted and manually entered values retain distinct provenance.
- **Multiple Invoice Document References**: Link all invoices to the store; do not auto-overwrite Document No; allow operator to select source invoice for export.
- **Duplicate Supplier Identification**: GSTIN is primary; PAN is secondary; name/address similarity flags *suspected duplicate* for human review (never auto-merge). Conflicting GSTINs always require human review.
- **Zero Fabrication**: Leave unavailable information blank. Never invent phone numbers, dates of birth, or credit limits.
- Store approval fields: Full Name, Address, State, Country. Mobile No is optional; if present, it must contain exactly 10 numeric digits.
- Existing stores with blank Country are defaulted safely on startup; populated Country values are preserved.
- An approved Store can be reopened to add Mobile No; subsequent exports create new immutable historical files without duplicate supplier records.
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

### Track 2: Store Details Extraction (Completed)
- [x] Phase 0 — Repository audit & architecture understanding
- [x] Phase 1 — Requirements and documentation finalisation
- [x] Phase 2 — Store extraction OCR prototype
- [x] Phase 3 — Integration into the existing application
- [x] Phase 4 — Store review and validation workflow
- [x] Phase 5 — Store Excel export
- [x] Phase 6 — End-to-end testing and regression verification

---

## Session log

### Auth Cross-Session Persistence Fix on Catalyst Data Store (2026-12-02)
- **Root Cause**: `require_authenticated_session()` loaded `(User, UserSession)` in its own short-lived `CatalystDataStoreSession` and closed it; `POST /api/auth/change-password` and `POST /api/auth/logout` opened a separate `Depends(get_db)` session whose `_identity`/`_snapshots` did not contain the detached `User`/`UserSession` objects, so `db.commit()` skipped writing `password_hash`, `must_change_password`, `password_changed_at`, and `is_revoked` while returning `200 OK`.
- **Fix (`backend/app/services/auth_service.py`, `tests/test_catalyst_persistence.py`)**: Re-loaded `User` inside `change_password()` and `UserSession` inside `revoke_session()` onto the active `db` session before mutating and committing, and added a multi-session `CatalystDataStoreSession` regression test.
- **Verification**:
  - `.venv/bin/pytest -q -k "not postgresql"` → `315 passed, 6 deselected` (19 warnings, `66.04s`).
  - Redeployed `srijain-api` to Catalyst Development; verified live via temporary test user (`e2e-pw-check@srijainplywoods.in`): temp login (`200`, `must_change_password=true`) → `POST /api/auth/change-password` (`200`, `must_change_password=false`, verified persisted in Data Store) → `POST /api/auth/logout` (`200`, `/api/auth/me` returned `401`) → old password rejected (`401`) → new password login succeeded (`200`, `must_change_password=false`); deleted temporary test user cleanly.

---

### Zoho Catalyst Migration Phase F — Live Development Deployment & End-to-End Verification (2026-12-02)

#### Changes Delivered
- **AppSail & Job Scheduling Runtime Fixes (`backend/app/config.py`, `backend/app/services/ocr_job_service.py`, `tests/test_catalyst_async_ocr.py`)**:
  - Added plain/`ZOHO_*` env var aliases (`STRATUS_BUCKET_NAME`, `OCR_JOBPOOL_ID`, `OCR_APPSAIL_TARGET_ID`, `INTERNAL_JOB_SECRET`, `OCR_ASYNC_ENABLED`, `GATEWAY_CORS_MANAGED`, `ZOHO_ORG_ID`, `ZOHO_ENVIRONMENT`) alongside existing `CATALYST_*` keys so AppSail custom env vars avoid restricted `CATALYST_*` collisions.
  - Fixed `submit_catalyst_appsail_ocr_job()` to access `catalyst_app.job_scheduling().job` as a `@property` (with callable fallback for doubles) and target leading-slash `"/api/internal/jobs/ocr-extract"` (omitting `/` returned Catalyst HTTP `530`).
- **Frontend Vite Production Env Inlining (`frontend/src/utils/api.ts`)**:
  - Updated `getRuntimeViteEnv()` to statically read `import.meta.env.VITE_API_BASE_URL` and `import.meta.env.PROD` inside `try/catch` so Vite statically embeds the production AppSail origin while preserving Node.js test execution.
- **Catalyst Development Provisioning & Live Verification (`SrijainInvoice`)**:
  - Deployed `srijain-api` (`1024 MB`, `linux/amd64`, port `9000`) and `srijain-web` (`react-vite`), registered `srijain-web-jfwymcdz.onslate.in` in Catalyst CORS Domains (`108399000000018719`), configured 18 runtime env vars directly in AppSail with silently rotated secrets, and bootstrapped `admin@srijainplywoods.in` (`must_change_password=true`, gitignored `0600` `.env.admin-once`).

#### Verification & Test Results
- **Live End-to-End Against Real Catalyst Development Services (synthetic 300 DPI invoice PDF)**:
  - Slate SPA (`GET /`, `GET /review`), `OPTIONS` CORS preflight, `/api/health` (`connected`, `catalyst_stratus`), Admin login + `UserSessions` Data Store persistence + CSRF `403`, Stratus upload/byte-exact download (`26,110,545` bytes), async Catalyst Job Scheduling (`202` -> `SUCCESS`, job `108399000000031019`) + Tesseract OCR extraction (`Marine Plywood 18mm 8x4` + supplier `BHARAT SYNTHETIC TIMBERS LLP`), Product review/approval + 29-col `Item Import` `.xlsx` export, Store approval + 18-col `Client Import` `.xlsx` export, cascade invoice deletion preserving historical exports, and admin password rotation all passed.
- **Local Automated Suites**:
  - `.venv/bin/pytest -q -k "not postgresql"` → `314 passed, 6 deselected` (19 warnings) in `64.86s` (note: 6 PostgreSQL-only tests deselected; unit tests in `test_catalyst_persistence.py` and `test_catalyst_async_ocr.py` use `_FakeCatalystApp` doubles).
  - `npm --prefix frontend run typecheck && npm --prefix frontend run lint && npm --prefix frontend test && npm --prefix frontend run build` → `7/7` tests passed; Vite build `1.45s`.

---

### Render + Vercel Integration Phase 5 — Production Frontend & Cross-Origin Auth (2026-12-02)

#### Changes Delivered
- **Frontend API Base URL & Authenticated Blob Media (`frontend/src/utils/api.ts`, `frontend/src/vite-env.d.ts`, `frontend/.env.example`, `frontend/src/App.tsx`, `ReviewWorkspace.tsx`, `ExpandedProductEditor.tsx`, `InvoiceList.tsx`, `StoreWorkspace.tsx`, `ExportDashboard.tsx`, `StoreExportDashboard.tsx`)**:
  - Added `resolveApiUrl()` and `normalizeApiBaseUrl()` supporting `VITE_API_BASE_URL` in production while retaining local `/api` Vite proxy and avoiding `/api/api` double prefixes.
  - Added `fetchAuthenticatedBlobUrl()`, `downloadAuthenticatedFile()`, and `openAuthenticatedPdfInNewTab()` using `credentials: 'include'`, `401` session-expiry handling, and `URL.revokeObjectURL()` cleanup across all PDF iframes, pop-out tabs, PDF downloads, and Product/Store Excel downloads.
- **Cross-Origin Cookie Domain, CORS & Validation (`backend/app/config.py`, `backend/app/api/routes/auth.py`, `backend/app/main.py`)**:
  - Wired `settings.effective_cookie_domain` (`AUTH_COOKIE_DOMAIN`) into `_set_auth_cookies()`, `_clear_auth_cookies()`, and `get_me()`.
  - Added `validate_production_config()` checks for invalid cookie domains, public suffixes (`.vercel.app`, `.onrender.com`), parent-domain mismatches against `CORS_ALLOWED_ORIGINS`, invalid `SameSite`, and `SameSite=none` without `Secure=true`.
  - Configured CORS `expose_headers=["Content-Disposition", "Content-Length"]`.
- **Vercel Config & Log Hygiene (`frontend/vercel.json`, `store_repository.py`, `store_excel_exporter.py`, `auth_service.py`, `extraction_service.py`)**:
  - Added `frontend/vercel.json` SPA rewrites (`/(.*) -> /index.html`) and security headers.
  - Sanitized user emails, supplier names, GSTINs, invoice numbers, and verbose tracebacks from operational log lines.
- **Tests (`tests/test_phase5_cross_origin.py`, `frontend/tests/api.test.ts`, `frontend/package.json`, `.github/workflows/ci.yml`)**:
  - Added 4 backend integration tests and 7 frontend unit tests (`npm test`).

#### Verification & Test Results
- **Frontend Suite (`cd frontend`)**: `npm run typecheck`, `npm run lint`, `npm test` (`7/7` passed), `npm run build` (`1.38s`), and `npm audit --omit=dev --audit-level=high` (`found 0 vulnerabilities`).
- **Docker Backend Image**: Rebuilt cleanly via `docker compose build backend`.
- **Full Backend + Live PostgreSQL 16 Suite (`TEST_POSTGRES_URL=... .venv/bin/pytest -q`)**: **313 passed, 0 failed, 0 skipped** in `65.09s`.
- **Local Data Preservation**: `data/app.db` verified completely untouched (`{'invoices': 1, 'product_rows': 59, 'stores': 21, 'export_batches': 5, 'store_export_batches': 7}`).

---

### Render Readiness Phase 4 — Production Deployment Architecture, Render + CI/CD (2026-12-01)

#### Changes Delivered
- **Production Config & SQLite Refusal Guardrails (`backend/app/config.py`, `backend/app/database.py`, `backend/app/main.py`, `.env.example`, `alembic/env.py`)**:
  - Added Phase 4 env aliases (`APP_ENV`, `CORS_ALLOWED_ORIGINS`, `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_DOMAIN`, `ENABLE_API_DOCS`, `OCR_PAGE_TIMEOUT_SECONDS`, `OCR_MAX_CONCURRENCY`).
  - Added `validate_production_database_url()` and `validate_production_config()` refusing missing/default or explicit SQLite URLs, `STORAGE_BACKEND=local`, weak/missing `AUTH_SECRET_KEY`, and wildcard/missing CORS in production (`APP_ENV=production`) before any engine creation or `data/app.db` access.
  - Prioritized programmatic `config.get_main_option("sqlalchemy.url")` over `ALEMBIC_DATABASE_URL` in `alembic/env.py` so isolated migration tests cannot be hijacked by shell env vars.
- **Security & Reliability Hardening (`backend/app/main.py`, `backend/app/api/routes/invoices.py`, `backend/app/services/ocr/tesseract_provider.py`, `backend/Dockerfile`)**:
  - Disabled `/docs`, `/redoc`, and `/openapi.json` automatically in production; restricted CORS methods and headers explicitly.
  - Added security headers middleware (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, production `Strict-Transport-Security`, `/api/auth*` `Cache-Control: no-store`) and safe global 500 JSON exception handler.
  - Added `_read_upload_bounded()` chunked size check preventing OOM on oversized uploads, Tesseract per-page timeout + concurrency semaphore, `engine.dispose()` on shutdown, and `--workers 1 --proxy-headers --forwarded-allow-ips='*' --timeout-graceful-shutdown 30` in `backend/Dockerfile`.
- **Render Blueprint & GitHub Actions CI/CD (`render.yaml`, `.github/workflows/ci.yml`, `.dockerignore`, `frontend/package.json`)**:
  - Created `render.yaml` (`srijain-invoice-db` + Docker `srijain-invoice-api` with `preDeployCommand: alembic upgrade head`, `/api/health`, `autoDeployTrigger: checksPass`).
  - Created `.github/workflows/ci.yml` (`permissions: contents: read`) with `backend`, `docker`, `frontend`, and `security` jobs.
- **Tests (`tests/test_production_readiness.py`)**:
  - Added 10 tests covering env aliases, SQLite refusal in production, missing R2/auth/CORS checks, security headers, disabled prod docs, bounded upload chunking, OCR timeouts, and CI/Render YAML validation.

#### Verification & Test Results
- **Docker Container Checks (`docker compose build backend`)**: Verified `uid=10001(appuser)`, `tesseract 5.5.0` (`eng`), zero `.env*`/`*.db`/`*.pdf`/`.github`/`tests` inside `/app`, `/api/health` (`200` + `X-Content-Type-Options: nosniff`), and `APP_ENV=production` cleanly failing fast without Postgres `DATABASE_URL`.
- **PostgreSQL 16 Alembic Lifecycle**: Verified `alembic upgrade head` -> `current` (`0001 (head)`) -> `downgrade base` -> `upgrade head` -> `check` (`No new upgrade operations detected`) on Compose `postgres:16-alpine`.
- **Complete Automated Suite (`TEST_POSTGRES_URL=... .venv/bin/pytest -q`)**: **309 passed, 0 failed, 0 skipped** in `164.97s` (both SQLite and live PostgreSQL 16 tests).
- **Frontend Verification (`cd frontend`)**: `npm run typecheck`, `npm run lint`, `npm run build` (`1.44s`), and `npm audit --omit=dev --audit-level=high` (`found 0 vulnerabilities`).
- **Local Data Preservation**: `data/app.db` verified completely untouched (`{'invoices': 1, 'product_rows': 59, 'stores': 21, 'export_batches': 5, 'store_export_batches': 7}`).
- **Recommended Next Step**: User reviews SQLite removal classification & Phase 4 report, configures Render/R2/CI secrets, and approves starting **Phase 5** (Vercel Frontend Cross-Origin Auth, Cookie Domain/SameSite, & Authenticated Blob Downloads).

---

### Render Readiness Phase 3 — Cloudflare R2 File Storage Integration (2026-12-01)

#### Changes Delivered
- **Dependencies & Configuration (`backend/requirements.txt`, `backend/app/config.py`, `.env.example`, `backend/app/schemas/health.py`)**:
  - Added `boto3>=1.35.0` (`boto3==1.44.17` installed in `.venv` and container image).
  - Added R2 environment variables (`STORAGE_BACKEND=local|r2`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_ENDPOINT_URL`, `R2_REGION=auto`) with zero hardcoded secrets or public bucket URLs.
  - Updated `StorageHealthInfo.base_dir` to `Optional[str] = None` so `/api/health` does not disclose local filesystem paths.
- **Pluggable Storage Service (`backend/app/services/storage.py`)**:
  - Preserved `LocalStorageService` (`pdfs/`, `exports/`, `store_exports/`) for local dev/testing and implemented private `S3StorageService` targeting Cloudflare R2 (`s3v4`, path-style addressing, derived `https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com` endpoint, cached thread-safe boto3 client, `put_object`, `get_object`, chunked `open_stream`, `head_object`, `delete_object`, `head_bucket` readiness check).
  - Added `StorageConfigurationError`, `StorageOperationError`, `sanitize_filename_stem()`, `normalize_object_key()`, and structured private R2 key layout (`invoices/{invoice_id}/{uuid12}_{stem}.pdf`, `exports/products/{batch_id}.xlsx`, `exports/stores/{batch_id}.xlsx`).
- **Route, Exporter & OCR Streaming Integration (`invoices.py`, `export.py`, `store_export.py`, `excel_exporter.py`, `store_excel_exporter.py`, `health.py`)**:
  - Converted PDF viewing/download (`GET /api/invoices/{id}/file`) and product/store Excel export downloads (`GET /api/export/batches/{id}/download`, `GET /api/export/stores/batches/{id}/download`) to authenticated `StreamingResponse(storage.open_stream(...))` proxies.
  - Updated invoice upload (`save_invoice_pdf`), OCR retry (`extract_invoice_pages(pdf_bytes=...)`), and Excel batch generation (`save_product_export` / `save_store_export`) with automatic orphan object cleanup if `db.commit()` fails.
- **Tests (`tests/test_r2_storage.py`)**:
  - Added tests covering storage factory selection, missing-config safety, R2/Local CRUD & streaming, key traversal rejection, end-to-end R2 invoice upload/preview/OCR/product export/store export/deletion/401 auth, orphan cleanup on DB rollback, missing-object 404, and live PostgreSQL 16 + R2 integration.

#### Verification & Test Results
- **Storage & Health Targeted Suite**: `.venv/bin/pytest tests/test_storage.py tests/test_r2_storage.py tests/test_health.py -v` → **14 passed, 1 skipped (PG), 0 failed**.
- **Docker Container & R2 Parity**: Built backend image (`boto3 1.44.17`, non-root `appuser`, zero `.env`/`*.db`/`*.pdf`), verified `STORAGE_BACKEND=local` `/api/health` (`200 healthy`), missing `R2_*` safe `StorageConfigurationError`, and `STORAGE_BACKEND=r2` graceful `/api/health` readiness reporting without leaking credentials.
- **Compose PostgreSQL 16 + R2 Suite (`tests/test_postgresql_alembic.py` + `tests/test_r2_storage.py` with `TEST_POSTGRES_URL`)**: **14 passed, 0 failed** in `2.09s`.
- **Full SQLite Test Suite (`.venv/bin/pytest -q`)**: **295 passed, 4 skipped (live-Postgres tests require `TEST_POSTGRES_URL`), 0 failed** in `162.20s`; `data/app.db` verified completely untouched (`{'invoices': 1, 'product_rows': 59, 'stores': 21, 'export_batches': 5, 'store_export_batches': 7}`).
- **Recommended Next Step**: User configures private Cloudflare R2 bucket & least-privilege API token, then approves **Phase 4 / Phase 5** (Render Web Service + Vercel Frontend Cross-Origin Auth & Cookie/Blob Setup).

---

### Render Readiness Phase 2 — Docker Containerization (2026-12-01)

#### Changes Delivered
- **Docker Packaging (`backend/Dockerfile`, `.dockerignore`, `backend/requirements.txt`)**:
  - Added missing OCR runtime packages (`pytesseract>=0.3.13`, `pillow>=10.0.0`) to `backend/requirements.txt`.
  - Built reproducible `python:3.13-slim` image running as non-root `appuser` (`uid=10001`), installing `tesseract-ocr` (`5.5.0`), `tesseract-ocr-eng`, and `libglib2.0-0`, setting `OMP_THREAD_LIMIT=2`, copying only `backend/`, `alembic.ini`, `alembic/`, and Excel templates (`Product_Master_Data.xlsx`, `cust.xlsx`), and binding dynamically via `exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}` with an HTTP `/api/health` `HEALTHCHECK`.
  - `.dockerignore` excludes `.venv/`, `frontend/`, `node_modules/`, `.git/`, `.env*`, `data/`, `backups/`, `*.db`, `tests/`, and `reference/*.pdf` (context size `933.72 kB`; zero secrets, sample PDFs, or local DBs inside image).
- **Local Docker Compose Integration (`docker-compose.yml`)**:
  - Added `db` (`postgres:16-alpine` with `pg_isready` healthcheck and `postgres_data` volume) and `backend` (`depends_on: db` healthy, `backend_storage` volume, isolated from host `data/app.db` and `.env`).
- **PostgreSQL + Alembic Startup Safeguard (`backend/app/main.py`, `backend/app/database.py`, `backend/app/cli/create_admin.py`)**:
  - Gated automatic `Base.metadata.create_all()` strictly to `IS_SQLITE` so PostgreSQL schema creation stays managed by Alembic without `DuplicateTable` collisions if FastAPI starts before `alembic upgrade head`.

#### Verification & Test Results
- **Image Inspection & Cleanliness**: Verified `uid=10001(appuser)`, `tesseract 5.5.0` (`eng`/`osd`), all Python imports, zero `.env`/`data/`/`reference/*.pdf` leakage, and successful in-container `TesseractOCRProvider` PDF OCR execution (`PAGES: 1`, `TEXT_LEN: 93`).
- **Render `PORT` & Healthcheck**: Booted Compose with `PORT=10000 BACKEND_PORT=8010`; verified `127.0.0.1:8010->10000/tcp`, Docker `HEALTHCHECK=healthy`, `GET /api/health` (`200`), unauthenticated `/api/invoices` (`401`), `alembic upgrade head` → `0001 (head)`, and `alembic check` (`No new upgrade operations detected`).
- **Compose PostgreSQL 16 Suite (`tests/test_postgresql_alembic.py` with `TEST_POSTGRES_URL`)**: **5 passed, 0 failed** in `1.33s`.
- **Full SQLite Test Suite (`.venv/bin/pytest -q`)**: **287 passed, 3 skipped, 0 failed** in `184.09s`; local SQLite `/api/health` (`200`) and `data/app.db` verified completely untouched (`{'invoices': 1, 'product_rows': 59, 'stores': 21, 'export_batches': 5, 'store_export_batches': 7}`).

---

### Render Readiness Phase 1 — PostgreSQL Migration Readiness & Alembic (2026-12-01)

#### Changes Delivered
- **PostgreSQL Driver, URL Normalization & SQL Compatibility (`backend/requirements.txt`, `backend/app/database.py`, `backend/app/models/*.py`)**:
  - Added `psycopg[binary]>=3.2.0` and `alembic>=1.14.0`.
  - Added `normalize_database_url()` rewriting `postgres://` and `postgresql://` to `postgresql+psycopg://` while retaining SQLite for local development/tests, and configured PostgreSQL pooling (`pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`, `pool_recycle=1800`).
  - Replaced all SQLite-only integer-boolean SQL (`= 1`, `= 0`, `DEFAULT 0/1`) in `database.py` with dialect-safe `TRUE` / `FALSE` and updated `Store.is_active` to `server_default=true()`.
  - Upgraded all timestamp columns across `invoice.py`, `product_row.py`, `approval.py`, `store.py`, and `store_export.py` to `DateTime(timezone=True)`.
- **Alembic Setup (`alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial_schema.py`)**:
  - Created initial revision `0001_initial_schema.py` covering all 11 tables, indexes, foreign keys, cascades, and unique constraints; verified `alembic upgrade head`, `alembic check` (zero drift), `alembic downgrade base`, and re-upgrade on both PostgreSQL 18 and SQLite (`render_as_batch=True`).
- **Safe SQLite-to-PostgreSQL Migration Tool (`scripts/migrate_sqlite_to_postgres.py`)**:
  - Implements FK-ordered transactional copy (`--execute`) and read-only dry-run checks verifying table row counts, foreign keys, synthetic mobile registry (`active` & `retired`), and export batch history without touching `data/app.db`.

#### Test Results
- **Live Disposable PostgreSQL 18 Suite (`tests/test_postgresql_alembic.py` with `TEST_POSTGRES_URL`)**: **5 passed, 0 failed** in `0.95s` (Alembic upgrade/downgrade/upgrade, startup helpers, users/sessions, invoices/products/stores/cascades, synthetic mobile allocation/retirement/non-reuse, SQLite→Postgres migration integrity, and end-to-end FastAPI API CRUD/export).
- **Full SQLite Test Suite (`.venv/bin/pytest -q`)**: **287 passed, 3 skipped (Postgres-only tests when `TEST_POSTGRES_URL` is unset), 0 failed** in `162.39s`.

---

### Secure Client Authentication Implementation (2026-12-01)

#### Features & Security Controls Delivered
- **Models & Migration (`backend/app/models/auth.py`, `backend/app/database.py::migrate_auth_schema`)**:
  - Added `users` (`ADMIN | CLIENT`, Argon2id hashes, lockout counters), `user_sessions` (HMAC-SHA256 hashed tokens, bound `csrf_token`, expiry & revocation), and `password_reset_tokens` (single-use, short-lived hashed tokens).
  - Idempotent migration creates auth tables cleanly without altering existing `invoices`, `product_rows`, `stores`, or export history.
- **Auth Service, Dependencies & Routes (`backend/app/services/auth_service.py`, `backend/app/api/dependencies/auth.py`, `backend/app/api/routes/auth.py`, `backend/app/main.py`)**:
  - HTTP-only `invoice_session` cookie (`SameSite=Lax`, auto `Secure=True` in production) and double-submit `invoice_csrf` + `X-CSRF-Token` validation on all unsafe methods.
  - Dual sliding-window IP/email rate limiting + persistent DB per-account lockout (`HTTP 429` + `Retry-After`) and timing-equalized failed login responses (`HTTP 401`).
  - Protected all `invoices`, `review`, `export`, `stores`, `store_export`, PDF streaming/download, and Excel export download endpoints; kept only `/`, `/api/health`, `/api/auth/login`, and `/api/auth/password-reset/confirm` public.
  - Admin endpoints (`GET/POST /api/auth/admin/users`, `deactivate`, `activate`, `reset-password`, `reset-token`) restricted strictly to `ADMIN` (`HTTP 403` for `CLIENT`).
  - Immediate session revocation on logout, account deactivation, password change, and password reset.
- **Initial Admin CLI & Config (`backend/app/cli/create_admin.py`, `backend/app/config.py`, `.env.example`)**:
  - Added `python -m backend.app.cli.create_admin` reading credentials from interactive `getpass` or `INITIAL_ADMIN_*` env vars, refusing creation of multiple initial admins, with no default credentials in source code.
  - Enforces strong `AUTH_SECRET_KEY` (>= 32 chars) when `ENVIRONMENT=production`; single-origin Docker Compose + Caddy compatible.
- **Frontend Auth UI (`frontend/src/utils/api.ts`, `frontend/src/components/LoginPage.tsx`, `frontend/src/components/AccountAndUsersModals.tsx`, `frontend/src/App.tsx`, and all component API calls)**:
  - Clean Login page (email, password show/hide toggle, error & session-expired notices, reset-token confirmation tab), session restoration on refresh (`GET /api/auth/me`), logout button, Change Password modal, and Admin Users management modal.
  - Zero tokens or passwords stored in `localStorage` or `sessionStorage`.

#### Test Results
- **Backend Test Suite (`.venv/bin/pytest -q`)**: **285 passed, 0 failed** (19 warnings) in 163.77s across all 14 test modules (all existing suites executed with real authentication & CSRF enabled, plus 14 new security/auth tests in `tests/test_auth.py`).
- **Frontend Production Build (`npm --prefix frontend run build`)**: `tsc -b && vite build` passed cleanly with 0 errors in 1.43s.

---

### Change Request — GST-Inclusive Purchase Price & Automatic 20% Sale Price Calculation (2026-12-01)

#### Features & Safeguards Delivered
- **Centralized Pricing Engine (`backend/app/services/pricing_service.py`)**:
  - Uses `Decimal` (`ROUND_HALF_UP` to 2 decimal places) to compute GST-inclusive Purchase Price and 20% Sale Price markup (`Purchase Price × 1.20`) per product line independently.
  - Handles `taxable_excl_gst` (`(Taxable × (1 + GST/100)) ÷ Qty`) and `net_incl_gst` (`Net Amt ÷ Qty` without double-taxing, e.g., Shree Vari Enterprises), plus net-vs-taxable reconciliation.
  - Missing or ambiguous tax rate/basis never assumes 18% GST and sets `purchase_price = None`, `sale_price = None`, `pricing_confidence = "uncertain"`.
- **OCR Parser & Persistence (`parser.py`, `product_row.py`, `database.py`, `extraction_service.py`, `review.py`, `validation_service.py`)**:
  - Fixed `_parse_shree_vari` to extract true `taxable_amount`, `net_amount` (`Net Amt`), and line-level CGST/SGST (`9% + 9% = 18%`).
  - Enhanced `_parse_generic_table` and `_detect_page_tax_context` for generic GST-inclusive columns and multi-rate invoices.
  - Added idempotent SQLite startup migration `migrate_product_pricing_columns` (`raw_net_amount`, `tax_treatment`, `gst_included_in_amount`, `purchase_price_source`, `sale_price_source`, `pricing_confidence`, `pricing_breakdown`).
  - Preserves manual price overrides (`manual`) across input edits and OCR re-extraction retries, with optional explicit `recalculate_prices` reset.
- **Product Review UI (`ReviewWorkspace.tsx`, `ExpandedProductEditor.tsx`, `types.ts`)**:
  - Auto-populates both Purchase Price and Sale Price (`+20%`), displays calculation breakdown card, detected GST rate & tax basis badge, `Auto` vs `Manual` provenance badges, and flags uncertain rows for human verification.

#### Test Results
- **Automated Tests**: 271 passed (100% green) across 13 test modules (including 23 dedicated tests in `tests/test_gst_pricing.py` covering Krishna Woodlam, Krishna Enterprises, Shree Vari Enterprises, Shreenathji Apex, all 59 extracted rows & 29-col Excel export, and idempotent legacy DB pricing backfill).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.67s.

### Bug Fix — Legacy DB Pricing Backfill & UI Auto-Calculation State (2026-12-01)

#### Root Causes Fixed
1. **Unmigrated Legacy `product_rows` Records (`backend/app/database.py`, `backend/app/models/product_row.py`)**:
   - `migrate_product_pricing_columns()` previously only executed `ALTER TABLE ADD COLUMN` with defaults (`pricing_confidence = 'uncertain'`, `pricing_breakdown = NULL`), leaving existing DB rows (e.g., Krishna Woodlam `802 GL PBDL` at `Purchase Price = 350.0`, `Sale Price = NULL`) untouched.
   - Added idempotent `backfill_legacy_product_pricing(bind)` invoked by `migrate_product_pricing_columns(bind)` to recalculate non-approved rows where `pricing_breakdown is None` (handling both SQL `NULL` and JSON `'null'` via `JSON(none_as_null=True)`), preserving manual price overrides and re-running validation warnings.
   - Re-extracted live database invoice `4c333ca99df240a0870069a2f526bb06` (`reference/IMG_20261104_0002_NEW.pdf`); verified all 59 rows populated with `0` missing `purchase_price`, `0` missing `sale_price`, and `0` uncertain rows.
2. **Frontend Auto-Preview vs Manual Override State (`frontend/src/utils/pricing.ts`, `frontend/src/components/ReviewWorkspace.tsx`, `frontend/src/components/ExpandedProductEditor.tsx`)**:
   - Extracted shared `computeWorkingPricing(row, edits)` helper. `ReviewWorkspace.tsx` no longer writes auto-calculated `purchase_price`/`sale_price` into `editStates` when input fields (`raw_quantity`, `raw_taxable_amount`, `raw_net_amount`, `gst_rate`, `tax_treatment`) change, preventing `PATCH` requests from falsely marking auto-calculated prices as `"manual"`.
   - `ExpandedProductEditor.tsx` and `ReviewWorkspace.tsx` now read live `workingPricing` state for tax basis badges, uncertain warnings, Reset to Auto previews, `Net Amount` vs `Taxable Amount` input selection, and live Calculation Breakdown cards.
3. **Manual Purchase Price Confidence (`backend/app/api/routes/review.py`)**:
   - Manual `purchase_price` updates now set `pricing_confidence = "confident"` (when `gst_rate` is present) and refresh `pricing_breakdown`, and `raw_net_amount`, `tax_treatment`, and `sale_price` trigger reopening on previously approved rows.

---

### Change Request — Unique Synthetic Mobile Number Generation (2026-11-28)

#### Features & Safeguards Delivered
- **Configuration (`backend/app/config.py`)**:
  - Added `SYNTHETIC_MOBILE_PREFIXES` (`1,2,3,4,5`), `SYNTHETIC_MOBILE_START`, and `SYNTHETIC_MOBILE_END` (disabled by default until client configures approved range).
  - Enforced strict validation: 10 digits, allowed first digits `1–5` only (never `6–9` or `0`), valid start/end ordering, and no overlap with disallowed prefixes.
- **Allocator & Provenance (`backend/app/services/synthetic_mobile.py`, `backend/app/models/store.py`)**:
  - Added `stores.mobile_source` (`ocr_extracted`, `manual`, `synthetic_placeholder`, `none`) and `synthetic_mobile_allocations` table (`mobile_no` PK, `status` = `active | retired`).
  - Concurrency-safe sequential allocation (`threading.Lock` + DB PK + nested savepoints) checking against all real and synthetic numbers.
  - Replaced synthetic identifiers (manual or OCR) are permanently retired and never reused.
- **Store Export & UI (`backend/app/services/store_excel_exporter.py`, `frontend/src/components/StoreWorkspace.tsx`)**:
  - Missing configuration blocks export of suppliers lacking Mobile No with HTTP 422 while allowing exports of suppliers that already have valid 10-digit numbers.
  - Allocated synthetic numbers persist on `Store` and export as `@` text in `cust.xlsx`.
  - UI clearly distinguishes `Synthetic Placeholder` from `Extracted from supplier invoice` and `Manually entered`.

#### Test Results
- **Automated Tests**: 244 passed (100% green) across 12 test modules (including 16 new tests in `tests/test_synthetic_mobile.py`).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.33s.

---

### Critical Bug Fix — Cascade Invoice Deletion Across Product & Store Details (2026-11-26)

#### Issues Resolved
1. **Stale Store Records & Missing Cascade**:
   - Added `is_active` lifecycle flag to `Store` (`backend/app/models/store.py`) and startup migration/cleanup (`cleanup_store_invoice_links` in `backend/app/database.py`).
   - Implemented `StoreRepository.handle_invoice_deletion(invoice_id)` executed transactionally inside `DELETE /api/invoices/{invoice_id}` before storage file purge.
   - Multi-invoice suppliers retain their `Store` and remaining associations; if the deleted invoice was primary, the earliest remaining association (`linked_at` ascending) is promoted to primary and updates `default_document_no`/`default_document_type`.
   - When 0 active associations remain, unexported stores are hard-deleted and previously exported stores are archived (`is_active = False`) so historical `StoreExportBatch`/`StoreExportItem` records and `.xlsx` files remain intact while disappearing from all active Store lists, counts, previews, and deduplication lookups.
2. **Frontend Stale Selections & Counts**:
   - Added `dataVersion` propagation in `App.tsx` to `ExportDashboard`, `StoreWorkspace`, and `StoreExportDashboard`.
   - `ExportDashboard.tsx` now prunes deleted/ineligible invoice IDs from `selectedInvoiceIds` and refreshes export previews automatically.
   - `StoreWorkspace.tsx` and `StoreExportDashboard.tsx` refresh active stores, status counts, selected store panels, and export previews immediately after deletion.

#### Test Results
- **Automated Tests**: 228 passed (100% green) across 11 test modules (including 5 new tests in `tests/test_cascade_deletion.py`).
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors in 1.39s.
- **Dev Database**: 0 active orphan stores remaining.

---

### Bug Fix — Store Details PDF Preview and Duplicate Invoice References (2026-11-26)

#### Issues Resolved
1. **Issue 1 — View PDF returns Not Found**:
   - Resolved URL mismatch by adding `@router.get("/{invoice_id}/pdf")` as an explicit decorator alias for `get_invoice_file()` in `invoices.py`, and updated frontend to `/api/invoices/${lnk.invoice_id}/file`.
   - Enabled SQLite foreign key enforcement (`PRAGMA foreign_keys = ON;`) on engine connection.
   - Added startup migration utility `cleanup_store_invoice_links()` in `database.py` and invoked in `main.py` lifespan to remove orphan links.
   - Explicitly delete linked `StoreInvoiceLink` records prior to deleting an invoice in `delete_invoice()`.
   - Guarded Store API `_build_response()` to exclude orphan links and populate original `filename` and `file_hash`.
2. **Issue 2 — Duplicate Associated Invoice Options**:
   - Prevented duplicate links in `StoreRepository.upsert_from_extraction()` when uploading identical file hashes.
   - Implemented document-reference grouping (`useMemo`) in `StoreWorkspace.tsx` so identical document numbers/dates render as a single selectable radio option.
   - If multiple source files exist for that document reference, rendered a `(X source files)` badge alongside individual `View PDF` buttons for each source file, maintaining complete auditability without duplicate clutter.

#### Test Results
- **Automated Tests**: 223 passed (100% green) across all 10 test modules.
- **Frontend Build**: `tsc -b && vite build` passed cleanly with 0 errors.
- **Dev Database**: 0 orphan links remaining.

---

### UI Enhancement — Expanded Product Details Editing Workspace (2026-11-26)

#### Features & Improvements Delivered
- **"Expand Editor" Toolbar & Row Action**:
  - Added a clearly visible "Expand Editor" button in the right-side product panel toolbar in `ReviewWorkspace.tsx`.
  - Added individual row-level expand icon buttons in the compact review table, enabling instant jump to any specific product in the expanded editor.
- **Large Expanded Workspace Component (`ExpandedProductEditor.tsx`)**:
  - Built a near-full-screen modal workspace giving maximum horizontal and vertical space for comfortable review and editing.
  - Organized product fields into 4 structured, spacious cards:
    1. *Product Information*: Type (Product/Service selector), HSN/SAC code, and full-width multi-line Product Description textarea (rows=3) without truncation.
    2. *Quantity & Packaging*: Invoiced Quantity (monospaced, right-aligned) and Unit of Measurement.
    3. *Pricing & Taxation*: Taxable Line Amount, Purchase Price (with auto-recalculation formula badge Taxable ÷ Qty), GST Rate (with standard rate validation), and Sale Price (prominently styled for mandatory entry).
    4. *Classification (Mandatory Manual Entry)*: Brand and Group fields highlighted in an accent container for ERP Item Import compliance.
  - Generous input heights (`h-11`), readable typography, field-level validation indicators, and "Modified" dirty badges.
- **Product Navigation & Unsaved Changes Protection**:
  - Added "Previous Product" and "Next Product" navigation buttons.
  - Prominent "Product X of Y" counter (e.g. `Product 12 of 59`).
  - Quick jump dropdown selector listing all products with status indicators (`✓` Approved / `!` Incomplete).
  - Unsaved changes confirmation dialog: warns before navigating to another product or closing, offering "Save & Continue", "Discard & Continue", or "Stay on Item".
- **Integrated Invoice Reference**:
  - Embedded invoice PDF viewer alongside the expanded form with page navigation and automatic page synchronization based on the active product's `page_number`.
  - "Hide Invoice / Show Invoice" toggle button allowing operators to switch between a 60/40 split view and a 100% full-width form.
  - "Pop Out PDF" button to open the full invoice PDF in a new browser tab.
- **Save & Direct Approval Actions**:
  - Dedicated "Save Changes" action with loading indicator and keyboard shortcut (`Ctrl+S` / `Cmd+S`).
  - Integrated "Approve Product" / "Reopen Product" button directly in the modal footer.
  - Discard Edits / Cancel action to revert local changes for the current item.
- **Preserved Existing Workflows**:
  - Compact table, bulk Brand/Group modal, status counters, Mark Reviewed, and 29-column Excel export remain 100% operational.
- **Verification & Testing**:
  - Frontend production build: `npm run build` passes cleanly with 0 errors in 1.37s.
  - Full backend test suite: 218/218 tests passing (100% green).

#### Features & Improvements Delivered
- **Critical Excel Number Formatting & Leading-Zero Guarantee**:
  - Implemented explicit text number format `@` for text/identifier/phone/PIN columns in `StoreExcelExporter`.
  - Validated that values with leading zeros (PIN `012345`, Phone `0442345678`, Mobile `9876543210` 10 digits, Document No `002`) remain string cells (`type='s'`) with text format `@` without truncation or auto-cast to integer.
  - Confirmed optional/blank cells remain empty without string `"None"`.
  - Confirmed numeric fields (`Opening Balance`, `Credit Limit`) remain numeric floats.
- **Dual-Track End-to-End Lifecycle Verification (`tests/test_phase6_verification.py`)**:
  - Upload invoice PDF -> shared ingestion & OCR -> dual independent review & manual enrichment -> dual approval gating -> independent 29-col (`Product_Master_Data.xlsx`) and 18-col (`cust.xlsx`) Excel exports -> download & openpyxl structure inspection.
  - Verified complete separation of concerns: Product export has zero store metadata columns; Store export has zero product line items.
- **Multi-Invoice & Supplier Deduplication Verification**:
  - Verified multiple invoices from same supplier link to 1 Store record without duplication.
  - Verified distinct suppliers in the same batch resolve to separate Store records.
  - Verified slight supplier name variations with matching GSTIN deduplicate into a single store.
  - Verified PAN-matching fallback when GSTIN is missing.
  - Verified conflicting GSTINs flag `conflicting_gstin` for operator review.
  - Verified manual duplicate resolution actions (`keep_separate` and `merge_into`).
- **Failure, Error Isolation & Recovery Scenarios**:
  - Verified graceful rejection of non-PDF, 0-byte, and corrupted uploads.
  - Verified store extraction failure does not crash or corrupt product extraction (error isolation).
  - Verified export gating blocks unapproved or incomplete stores with HTTP 422.
  - Verified missing export batch downloads return HTTP 404.
- **Client Handover Documentation (`docs/CLIENT_HANDOVER.md`)**:
  - Authored comprehensive client operational guide detailing application startup, invoice upload, dual-track review, approval rules, export generation, error resolution table, and known limitations.
- **Testing & Verification Summary**:
  - 18 new comprehensive Phase 6 verification tests in `tests/test_phase6_verification.py`.
  - Full test suite: **207 passed, 0 failed (100% green)** in 70.32s across 10 test modules.
  - Zero regressions on Track 1 (103/103 product tests passing).
  - Frontend production build: `npm run build` completed in 1.53s with **0 TypeScript errors**.

### Phase 5: Store Excel Export Using cust.xlsx (2026-11-25)

#### Features & Improvements Delivered
- **Excel Template Preservation (`reference/cust.xlsx`)**:
  - Inspected template using openpyxl: verified worksheet name `Client Import` and exact 18-column structure (Columns A through R) with multi-line headers and parenthesized constraints.
  - Verified no sample records exist in template (`max_row == 1`); preserved original styles, widths, and cell formatting.
  - Enforced strict cloning architecture: `StoreExcelExporter` clones `reference/cust.xlsx` into `data/storage/store_exports/Export_ClientImport_<timestamp>_<id[:8]>.xlsx` via `StorageService`.
- **Database Models & Schemas**:
  - `StoreExportBatch` (`backend/app/models/store_export.py`): tracks `id`, `filename`, `file_path`, `store_count`, `store_ids` (JSON), `invoice_references` (JSON), `exported_by`, `created_at`.
  - `StoreExportItem` (`backend/app/models/store_export.py`): tracks `id`, `batch_id`, `store_id`, `selected_invoice_id`, `document_no_used`, `document_type_used`.
  - Pydantic schemas (`backend/app/schemas/store_export.py`): `StoreExportPreviewItem`, `StoreExportPreviewResponse`, `StoreExportGenerateRequest`, `StoreExportBatchResponse`, `StoreExportHistoryResponse`.
- **Backend Service (`backend/app/services/store_excel_exporter.py`)**:
  - `validate_store_for_export(store, selected_invoice_id)`: Enforces `approved` review status, 0 `conflicting_gstin`, 4 mandatory fields (`full_name`, `address`, `state`, `country`), validates an optional 10-digit mobile number, and requires a valid linked invoice reference.
  - `map_store_to_18_columns(store, link)`: Exact field-to-column mapping adhering to `docs/EXCEL_MAPPING.md`.
  - `get_preview(db, store_ids, invoice_selections)`: Previews eligible vs blocked counts, blocking reasons, and mapped values.
  - `export_stores(db, store_ids, invoice_selections, storage, exported_by)`: Clones template, validates worksheet `Client Import` and 18 headers, writes approved store rows, records batch and items, saves via storage service.
  - Deduplication: One row per unique approved supplier entity in an export workbook.
- **REST API Endpoints (`backend/app/api/routes/store_export.py`)**:
  - `POST /api/export/stores/preview`: Validates selection and returns item-level eligibility breakdown.
  - `POST /api/export/stores/generate`: Generates export file, writes audit trail, returns HTTP 200 or HTTP 422 if 0 eligible stores.
  - `GET /api/export/stores/batches`: Lists historical batches with store counts, dates, and download links.
  - `GET /api/export/stores/batches/{batch_id}/download`: Serves exported `.xlsx` file with `Content-Disposition: attachment`.
- **Frontend Export UI (`frontend/src/components/StoreExportDashboard.tsx` & `StoreWorkspace.tsx`)**:
  - Sub-tab switcher in Store Details: "Review & Verification" and "Excel Export (cust.xlsx)".
  - Selection checklist with "Select All Eligible", search/filter, and eligibility status badges (`Eligible`, `Unapproved`, `Missing Fields`).
  - Statistics overview cards: Total Suppliers, Eligible for Export, Blocked (Unapproved / Incomplete), Total Export Batches.
  - Interactive Preview Table with source invoice selector dropdown per supplier and "View Mapped Values" slide-over drawer showing exact 18 Excel columns.
  - "Generate Client Import (.xlsx)" primary action with instant download trigger and toast notification.
  - Historical Export Batches panel with batch ID, timestamp, store count, and one-click "Download Excel" button.
- **Testing & Verification**:
  - Created automated tests in `tests/test_store_export.py` covering template preservation, 18-column mapping, optional mobile export, export eligibility gating, invoice reference override, multi-store export, API endpoints, database traceability, and product export regression guard.
  - Full test suite: **189 passed, 0 failed** in 71.31s (100% green; zero regressions on Product Details).
  - Frontend production build: `npm run build` completed in 1.41s with **0 errors**.

### Phase 4: Store Review & Validation UI Enhancement (2026-11-25)

#### Features & Improvements Delivered
- **Enhanced Store Review Workspace (`frontend/src/components/StoreWorkspace.tsx`)**:
  - *Field-Level Review & Confidence Badges*: Displays OCR extraction confidence levels (`High`, `Medium`, `Low`, `Missing`) next to extracted fields.
  - *PAN Provenance Display*: Clear badge distinguishing directly extracted PAN (`Extracted on Invoice`) from derived values (`Derived from GSTIN chars 3–12`).
  - *Mandatory Field Validation*: Enforces Full Name, Address, State, and Country. Mobile No is not a mandatory field.
  - *Mobile No Validation*: When entered, requires exactly 10 numeric digits; a missing mobile does not block approval.
  - *Country Defaulting*: Missing Country defaults to India with `defaulted` provenance; extracted/manual values are preserved distinctly.
  - *Supplier Identity Verification & Disambiguation*: Prominent warning banner on `conflicting_gstin` and `suspected_duplicate` records with actions to either `Confirm as Distinct Supplier` (`keep_separate`) or `Merge Into Target` (`merge_into`) with dropdown selector.
  - *Invoice Association Review & Primary Document Selection*: Displays every associated invoice with invoice number, date, document type, and direct "View PDF" link. Radio button allows operator to set which invoice acts as the default Document Reference for export (`POST /api/stores/{id}/set-primary-invoice/{link_id}`).
  - *Raw OCR Header Snippet*: Expandable/collapsible drawer allowing operators to cross-check extracted data against the raw OCR text.
  - *Approval Gating & Reopen Lifecycle*: Gated "Approve Store Profile" button with blocking summary list; "Reopen Store for Editing" for approved profiles; dirty state indicator with save/discard controls.
- **Backend & API Enhancements**:
  - `POST /api/stores/{store_id}/set-primary-invoice/{link_id}` endpoint implemented in `backend/app/api/routes/stores.py` and `StoreRepository`.
  - Exposed `field_confidences` and `raw_header_text` in `StoreResponse` schema (`backend/app/schemas/store.py`).
  - Added TypeScript definitions for `field_confidences` and `raw_header_text` in `frontend/src/types.ts`.
- **Testing & Verification**:
  - Added 6 new automated tests in `tests/test_stores.py::TestPhase4ReviewAndValidation` (total 50 tests in file).
  - Full test suite: **163 passed, 0 failed** in 67.71s (100% green; zero regressions on Track 1).
  - Frontend production build: `npm run build` completed in 1.28s with **0 errors**.

---

### Phase 3: Store Details Database, API, and Frontend Integration (2026-11-25)

#### Architecture & Code Artifacts Created / Modified
- **Phase 3A — Database & Repository**:
  - `backend/app/models/store.py`: `Store` (all 18 `cust.xlsx` fields + metadata) and `StoreInvoiceLink` (many-to-one junction with `UniqueConstraint("store_id", "invoice_id")`).
  - `backend/app/models/__init__.py`: Exported `Store` and `StoreInvoiceLink`.
  - `backend/app/schemas/store.py`: Pydantic schemas (`StoreResponse`, `StoreListResponse`, `StoreUpdate`, `StoreInvoiceLinkResponse`, `ResolveDuplicateRequest`).
  - `backend/app/services/store_repository.py`: `StoreRepository` implementing GSTIN-primary/PAN-secondary dedup, name-similarity duplicate detection, invoice link management, field-level validation status computation, approval checks, and duplicate resolution (`keep_separate`, `merge_into`).
- **Phase 3B — Extraction Pipeline Integration**:
  - `backend/app/services/ocr/tesseract_provider.py`: Runs Track 2 store extraction alongside Track 1 product extraction using shared OCR text. Store extraction is error-isolated.
  - `backend/app/services/extraction_service.py`: Persists extracted store entities via `StoreRepository.upsert_from_extraction()`. Preserves product rows on store extraction failure.
- **Phase 3C — REST API**:
  - `backend/app/api/routes/stores.py`: Implemented 7 endpoints: `GET /api/stores`, `GET /api/stores/{id}`, `PATCH /api/stores/{id}`, `POST /api/stores/{id}/approve`, `POST /api/stores/{id}/reopen`, `POST /api/stores/{id}/resolve-duplicate`, `DELETE /api/stores/{id}`.
  - `backend/app/main.py`: Registered `stores_router` under `/api`.
- **Phase 3D — Frontend Integration**:
  - `frontend/src/types.ts`: Added `Store`, `StoreInvoiceLink`, `StoreListResponse`, `StoreUpdate` interfaces.
  - `frontend/src/components/StoreWorkspace.tsx`: Complete Store Review & Approval workspace with store list, detailed editor, status filter tabs, mandatory-field badges, duplicate resolution UI, and linked-invoice view.
  - `frontend/src/App.tsx`: Tabbed navigation switching between "Product Details" (`ExportDashboard`) and "Store Details" (`StoreWorkspace`).

#### Verification & Test Results
- `tests/test_stores.py`: **44/44 passed** (covering schema, upsert, dedup, validation, API endpoints, buyer exclusion, failure isolation).
- Full regression suite: `.venv/bin/pytest -q` → **157 passed, 0 failed** in 69.22s.
- Frontend build: `cd frontend && npm run build` → **0 errors, build completed in 1.35s**.
- Zero regressions on Track 1 (Product Details Extraction).

---

### Phase 2: Store Extraction OCR Prototype (2026-11-25)

#### Prototype Files Created / Modified
- `backend/app/services/ocr/base.py` — Added `ExtractedStoreData` dataclass with field-level confidence map, PAN provenance (`pan_source`), and `raw_header_text`.
- `backend/app/services/ocr/store_extractor.py` — Full prototype implementing:
  - `validate_gstin(gstin)`: 15-char format, state code 01–38, PAN component checks.
  - `derive_pan_from_gstin(gstin)`: Returns `GSTIN[2:12]` only for validated GSTINs.
  - `is_buyer_text(text)`: Flags any text matching the buyer's GSTIN, PAN, or name.
  - `StoreExtractor.extract_store_from_page()`: Segments supplier header from buyer block; extracts all 13 supplier fields.
  - `StoreDeduplicator.deduplicate()`: Groups pages by GSTIN (primary), PAN (secondary), name similarity; flags conflicting GSTINs; preserves all invoice links.
- `tests/test_store_extraction.py` — Store extraction tests covering GSTIN validation, PAN provenance, buyer exclusion, supplier identification, country defaulting provenance, mobile source separation, and deduplication.

#### Benchmark Results — All 10 Pages of `reference/IMG_20261104_0002_NEW.pdf`

| Page | Supplier Name | GSTIN | PAN (Provenance) | Invoice No | Date | Mobile | Phone | Country |
|-----:|:---|:---|:---|:---|:---|:---|:---|:---|
| 1 | KRISHNA WOODLAM | 33GLBPK2092G1ZA | GLBPK2092G (derived) | 002 | — | 9856776543 | — | — |
| 2 | KRISHNA WOODLAM | 33GLBPK2092G1ZA | GLBPK2092G (derived) | 002 | 1-Apr-26 | 9856776543 | — | — |
| 3 | KRISHNA ENTERPRISES | 33ALLPD1123F1ZT | ALLPD1123F (derived) | 3/26-27 | 01-04-2026 | 9551496663 | — | — |
| 4 | SHREE VARI ENTERPRISES | 33AABFS8390L1ZS | AABFS8390L (**extracted**) | 31 | 03/04/2026 | 9789137137 | — | — |
| 5 | RAJ ENGINEERS & SUPPLIERS | 33AAOPY5921E1ZG | AAOPY5921E (derived) | 22381 | 2-Apr-26 | — | 04425258137 | — |
| 6 | GANESH ENTERPRISES | 33CAUPS4374R1Z1 | CAUPS4374R (derived) | CAG-26/27-16 | 1-Apr-26 | 9381884107 | 04425343039 | — |
| 7 | WOOD INDIA TRADING COMPANY | 33AADFW4373K1ZX | AADFW4373K (derived) | WITCO/008/26-27 | 3-Apr-26 | — | — | India |
| 8 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 43/26-27 | 3-Apr-26 | — | — | — |
| 9 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 40/26-27 | 3-Apr-26 | — | — | — |
| 10 | SHREENATHJI APEX PVT LTD | 33AAYCS0664B2ZA | AAYCS0664B (derived) | 45/26-27 | 3-Apr-26 | — | — | — |

#### Deduplication Report
- 10 pages → **7 unique stores** (100% correct)
- Krishna Woodlam (P1 + P2) consolidated to 1 store with invoice `002`.
- Shreenathji Apex (P8 + P9 + P10) consolidated to 1 store with 3 invoices: `43/26-27`, `40/26-27`, `45/26-27`.
- Sri Jain Plywoods & Glasses buyer block excluded on 10/10 pages (zero leakage).

#### PAN Provenance Report
- Page 4 (Shree Vari Enterprises): `PAN: AABFS8390L` — `pan_source = "extracted"` (explicitly printed on invoice).
- Pages 1–3, 5–10: PAN derived from GSTIN chars 3–12 — `pan_source = "derived_from_gstin"`.

#### Country Provenance
- Page 7 (Wood India Trading Company): `country = "India"` with source `extracted`.
- Pages 1–6, 8–10: `country = "India"` with source `defaulted`; the default is not recorded as OCR evidence.

#### Missing Mandatory Fields (operator must complete before approval)
- Mobile No remains blank for suppliers where no supplier-side mobile was found; it is optional.

#### Known Limitations
- P1 invoice date: Not reliably extracted (OCR noise in grid header). Date obtained from P2 for the same invoice.
- Address extraction on P7 (WITCO) includes reference column text due to complex two-column table layout.

#### Test Results
- `tests/test_store_extraction.py`: **10/10 passed**
- Full test suite: `.venv/bin/pytest -q` → **113 passed, 0 failed** (67.72s)
- Zero regressions on Track 1 (Product Details Extraction).

---


- **10 Core Specifications Finalized**:
  1. *Database Models*: `Store`, `StoreInvoiceLink`, `StoreExportBatch`, `StoreExportItem` with foreign keys, indexes, and concurrency timestamps.
  2. *Pydantic Schemas*: `ExtractedStoreData`, `StoreResponse`, `StoreUpdate`, `StoreReviewSummary`, `StoreExportPreviewResponse`, `StoreExportGenerateRequest`.
  3. *REST API Contracts*: Fully specified endpoints for store retrieval, review, manual edits, approval, duplicate resolution, and Excel export.
  4. *Store Extraction DTO*: `ExtractedStoreData` designed with explicit provenance tracking (`pan_source`: `extracted` vs `derived_from_gstin`).
  5. *Store & Invoice Association*: Junction entity `StoreInvoiceLink` preserving all linked invoices without overwriting `document_no`.
  6. *Duplicate Resolution Logic*: GSTIN primary, PAN secondary. Name/address similarity flags `suspected_duplicate` for human review (zero auto-merge). Conflicting GSTINs require human confirmation.
  7. *Independent Statuses*: Decoupled lifecycles (`pending`, `needs_review`, `approved`) between Product and Store tracks.
  8. *Approval Lifecycle*: Full Name, Address, State, and Country are required; Mobile No is optional but validated when supplied.
  9. *Exact Excel Mapping*: Authoritative 18-column mapping table for `cust.xlsx` (`Client Import`) with exact cell types.
  10. *Store Export Architecture*: `StoreExcelExporter` template cloner, operator invoice selection, and export batch history.
- **Clarification Compliance**:
  - PAN: Directly extracted when printed; derived from `GSTIN[2:12]` tagged with `pan_source = "derived_from_gstin"`.
  - Country: Default to India when not printed, with provenance `defaulted`.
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
