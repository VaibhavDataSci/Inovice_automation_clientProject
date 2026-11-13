# AGENTS.md — Persistent instructions for coding agents

Read this file at the start of every session. This repository is a real business application, not a demo.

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
- Work one approved phase at a time.
- Inspect existing code before changing it.
- Do not rebuild working functionality without a clear reason and approval.
- Do not change business rules, API contracts, database contracts, or Excel template structure silently.
- Never fabricate invoice data, OCR results, GST rates, Brand, Group, Sale Price, stock values, or defaults.
- Do not match against the 992 existing product records.
- Brand, Group, and Sale Price are manual-entry fields.
- Preserve original PDFs, raw OCR output, source invoice association, and user corrections.
- Human approval is mandatory before export.
- Export exactly the supplied 29-column template. Do not add invoice metadata columns.
- Do not commit secrets, real API keys, tokens, passwords, uploaded customer invoices, or production data.
- If a requirement is ambiguous or conflicting, stop and ask a focused question.
- Prefer small, reviewable changes. Avoid unrelated refactors.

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
2. Report exact commands and results.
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
