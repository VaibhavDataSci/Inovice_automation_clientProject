"""Safe, restartable PostgreSQL/SQLite + R2/Local -> Zoho Catalyst migration utility.

Defaults strictly to read-only dry-run mode. Mutating Catalyst Data Store or Stratus
requires explicit `--execute --approve-migration` flags.

Preserves UUID IDs, relationships (resolving Catalyst parent ROWIDs), synthetic mobile
registry (active & retired), and historical export batches/files, with checkpoint-based
restartability after failure.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.app.services.catalyst_datastore import (
    CatalystDataStoreSession,
    _build_table_registry,
    _escape_zcql_literal,
)
from backend.app.services.storage import (
    CatalystStratusStorageService,
    LocalStorageService,
    S3StorageService,
    StorageService,
)

logger = logging.getLogger("catalyst_migration")

MIGRATION_TABLE_ORDER = (
    "Users",
    "Invoices",
    "Stores",
    "ExportBatches",
    "StoreExportBatches",
    "SyntheticMobileAllocations",
    "ProductRows",
    "StoreInvoiceLinks",
    "StoreExportItems",
    "UserSessions",
    "PasswordResetTokens",
    "OcrJobs",
)


def _open_source_sql_session(source_db_url: str) -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    url = source_db_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    engine = create_engine(url, echo=False)
    SessionCls = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionCls(), engine


def _load_checkpoint(path: Optional[Path]) -> Dict[str, Any]:
    if path and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"tables": {}, "objects": []}


def _save_checkpoint(path: Optional[Path], state: Dict[str, Any]) -> None:
    if not path:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def _build_source_storage(args: argparse.Namespace) -> StorageService:
    if args.source_storage == "local":
        return LocalStorageService(base_dir=args.source_local_dir)
    if args.source_storage == "r2":
        return S3StorageService(
            bucket_name=args.r2_bucket or os.environ.get("R2_BUCKET_NAME", ""),
            endpoint_url=args.r2_endpoint or os.environ.get("R2_ENDPOINT_URL", ""),
            access_key_id=os.environ.get("R2_ACCESS_KEY_ID"),
            secret_access_key=os.environ.get("R2_SECRET_ACCESS_KEY"),
            region=os.environ.get("R2_REGION", "auto"),
        )
    raise ValueError(f"Unsupported --source-storage: {args.source_storage}")


def run_migration(
    *,
    source_db: Any,
    source_storage: StorageService,
    target_session: CatalystDataStoreSession,
    target_storage: CatalystStratusStorageService,
    execute: bool = False,
    approve_migration: bool = False,
    checkpoint_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run dry-run verification or approved migration into Catalyst Data Store & Stratus."""
    if execute and not approve_migration:
        raise PermissionError(
            "Refusing to mutate Catalyst without explicit approval (--approve-migration)."
        )

    registry = _build_table_registry()
    spec_by_table = {spec.table_name: spec for spec in registry.values()}
    checkpoint = _load_checkpoint(checkpoint_path)
    migrated_objects: Set[str] = set(checkpoint.get("objects", []))

    report: Dict[str, Any] = {
        "mode": "execute" if execute else "dry_run",
        "tables": {},
        "objects": {
            "total_referenced": 0,
            "verified_or_uploaded": 0,
            "skipped_checkpoint": 0,
            "missing_in_source": [],
            "failed_uploads": [],
        },
        "missing_parents": [],
        "duplicates_skipped": {},
    }

    # 1. Inspect / migrate object files (Invoices PDFs, Product Exports, Store Exports)
    from backend.app.models.approval import ExportBatch
    from backend.app.models.invoice import Invoice
    from backend.app.models.store_export import StoreExportBatch

    object_keys: List[str] = []
    for inv in source_db.query(Invoice).all():
        if inv.file_path:
            object_keys.append(inv.file_path)
    for b in source_db.query(ExportBatch).all():
        if b.file_path:
            object_keys.append(b.file_path)
    for sb in source_db.query(StoreExportBatch).all():
        if sb.file_path:
            object_keys.append(sb.file_path)

    unique_keys = sorted(set(object_keys))
    report["objects"]["total_referenced"] = len(unique_keys)

    for key in unique_keys:
        if key in migrated_objects:
            report["objects"]["skipped_checkpoint"] += 1
            continue
        if not source_storage.file_exists(key):
            report["objects"]["missing_in_source"].append(key)
            continue

        if execute:
            try:
                content = source_storage.get_file(key)
                ctype = "application/pdf" if key.lower().endswith(".pdf") else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                parts = key.split("/")
                filename = parts[-1]
                subfolder = "/".join(parts[:-1]) if len(parts) > 1 else "migrated"
                stored_key = target_storage.save_file(
                    content=content,
                    filename=filename,
                    subfolder=subfolder,
                    content_type=ctype,
                )
                if not target_storage.file_exists(stored_key):
                    raise RuntimeError("Post-upload verification failed")
                migrated_objects.add(key)
                checkpoint["objects"] = sorted(migrated_objects)
                _save_checkpoint(checkpoint_path, checkpoint)
                report["objects"]["verified_or_uploaded"] += 1
            except Exception as exc:
                report["objects"]["failed_uploads"].append({"key": key, "error": type(exc).__name__})
        else:
            report["objects"]["verified_or_uploaded"] += 1

    # 2. Inspect / migrate table rows in FK dependency order
    for table_name in MIGRATION_TABLE_ORDER:
        spec = spec_by_table.get(table_name)
        if spec is None:
            continue

        source_rows = source_db.query(spec.model_cls).all()
        target_rows = target_session.query(spec.model_cls).all()
        existing_pks = {str(getattr(r, spec.pk_attr)) for r in target_rows if getattr(r, spec.pk_attr, None) is not None}
        done_pks = set(checkpoint.get("tables", {}).get(table_name, []))

        inserted_count = 0
        dup_count = 0
        skipped_ckpt = 0
        missing_fk_count = 0

        for src in source_rows:
            pk_val = str(getattr(src, spec.pk_attr))
            if pk_val in done_pks:
                skipped_ckpt += 1
                continue
            if pk_val in existing_pks:
                dup_count += 1
                continue

            # Verify parent FK presence before writing
            missing_parent = False
            for fk in spec.fk_specs:
                parent_id = getattr(src, fk.local_id_attr, None)
                if parent_id:
                    try:
                        if execute:
                            target_session._resolve_parent_rowid(fk.parent_table, str(parent_id))
                    except Exception:
                        missing_parent = True
                        report["missing_parents"].append(
                            {"table": table_name, "id": pk_val, "parent_table": fk.parent_table, "parent_id": str(parent_id)}
                        )
            if missing_parent:
                missing_fk_count += 1
                continue

            if execute:
                kwargs = {attr: getattr(src, attr, None) for attr in spec.all_attrs}
                if table_name == "Invoices":
                    kwargs["raw_ocr_data"] = getattr(src, "raw_ocr_data", None)
                clone = spec.model_cls(**kwargs)
                target_session.add(clone)
                target_session.commit()
                existing_pks.add(pk_val)
                done_pks.add(pk_val)
                checkpoint.setdefault("tables", {})[table_name] = sorted(done_pks)
                _save_checkpoint(checkpoint_path, checkpoint)
                inserted_count += 1
            else:
                inserted_count += 1

        if dup_count:
            report["duplicates_skipped"][table_name] = dup_count

        report["tables"][table_name] = {
            "source_count": len(source_rows),
            "target_existing_count": len(existing_pks),
            "pending_or_migrated": inserted_count,
            "duplicates_skipped": dup_count,
            "skipped_checkpoint": skipped_ckpt,
            "missing_parent_count": missing_fk_count,
        }

    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Migrate PostgreSQL/SQLite & R2/Local storage to Zoho Catalyst Data Store & Stratus."
    )
    parser.add_argument("--source-db-url", required=True, help="Source SQLAlchemy DB URL (PostgreSQL or SQLite)")
    parser.add_argument("--source-storage", choices=["local", "r2"], default="local")
    parser.add_argument("--source-local-dir", default="./data/storage")
    parser.add_argument("--r2-bucket", default=None)
    parser.add_argument("--r2-endpoint", default=None)
    parser.add_argument("--target-bucket", required=True, help="Target Catalyst Stratus bucket name")
    parser.add_argument("--checkpoint-file", default="./data/catalyst_migration_checkpoint.json")
    parser.add_argument("--execute", action="store_true", help="Perform writes (default is dry-run)")
    parser.add_argument(
        "--approve-migration",
        action="store_true",
        help="Explicit approval flag required alongside --execute",
    )
    args = parser.parse_args(argv)

    from backend.app.services.catalyst_context import initialize_default_catalyst_app

    catalyst_app = initialize_default_catalyst_app()
    target_storage = CatalystStratusStorageService(
        bucket_name=args.target_bucket,
        app_provider=lambda: catalyst_app,
    )
    target_session = CatalystDataStoreSession(catalyst_app, storage_service=target_storage)
    source_db, engine = _open_source_sql_session(args.source_db_url)
    source_storage = _build_source_storage(args)

    try:
        report = run_migration(
            source_db=source_db,
            source_storage=source_storage,
            target_session=target_session,
            target_storage=target_storage,
            execute=args.execute,
            approve_migration=args.approve_migration,
            checkpoint_path=Path(args.checkpoint_file) if args.checkpoint_file else None,
        )
        print(json.dumps(report, indent=2))
        return 0
    finally:
        source_db.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
