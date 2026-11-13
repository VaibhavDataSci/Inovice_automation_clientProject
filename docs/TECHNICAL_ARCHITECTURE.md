# Technical Architecture — Living Document

This is a target logical architecture, not proof that a provider or component is currently implemented. The agent must inspect the existing repository and document the actual stack before proposing changes.

## Required logical components
1. Frontend: dashboard, PDF upload/queue, processing status, side-by-side PDF preview and extracted data, editable product table, approval, export history.
2. Backend/API: upload coordination, invoice/product persistence, OCR orchestration, validation, approval, export, audit trail.
3. Persistent file storage: durable original PDF storage and secure retrieval. Do not rely only on browser memory or temporary local state.
4. Database: invoice metadata, processing status, product rows, extraction values, review states, corrections, approvals, export history, and source-invoice relationships.
5. OCR/document extraction: scanned PDFs, multipage documents, variable layouts, table rows, source-page provenance, explicit failures.
6. AI normalization: normalize supplier labels/layouts using documented rules only; never guess unknown values.
7. Excel generation: use original template, export approved rows to exactly 29 columns, validate structure and cell types.

## Reliability
- Processing must not depend on the browser tab remaining open.
- Use durable processing status and background jobs where supported.
- Retries must genuinely retry and avoid duplicate rows.
- Failures must be observable and recoverable.
- Do not claim a service is configured until a real connectivity test passes.

## Before changing providers or architecture
Inspect current code and environment. Document current provider, configuration, what works, what is missing, migration implications, costs/security, and proposed change. Do not introduce paid services or account setup without explaining trade-offs and obtaining approval.
