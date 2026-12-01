"""Safe SQLite-to-PostgreSQL data migration & integrity verification tool.

Designed strictly to preserve:
- All business entities (`invoices`, `product_rows`, `stores`, `store_invoice_links`)
- Synthetic mobile allocation registry (`synthetic_mobile_allocations`, active & retired)
- Immutable export history (`export_batches`, `store_export_batches`, `store_export_items`)
- Authentication & session records (`users`, `user_sessions`, `password_reset_tokens`)

Usage:
    # Dry-run inspection (default — writes nothing):
    .venv/bin/python scripts/migrate_sqlite_to_postgres.py \\
        --source sqlite:///./data/app.db \\
        --target postgresql+psycopg://user:pass@host:5432/dbname

    # Execute transactional migration + full integrity verification:
    .venv/bin/python scripts/migrate_sqlite_to_postgres.py \\
        --source sqlite:///./data/app.db \\
        --target postgresql+psycopg://user:pass@host:5432/dbname \\
        --execute
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from typing import Any, Dict, List

from sqlalchemy import create_engine, inspect, MetaData, Table, select, func, text

from backend.app.database import Base, normalize_database_url
import backend.app.models  # noqa: F401

# Ordered strictly by foreign-key dependency parent -> child
MIGRATION_TABLE_ORDER: List[str] = [
    "users",
    "user_sessions",
    "password_reset_tokens",
    "invoices",
    "product_rows",
    "export_batches",
    "stores",
    "store_invoice_links",
    "synthetic_mobile_allocations",
    "store_export_batches",
    "store_export_items",
]


@dataclass
class MigrationReport:
    source_counts: Dict[str, int] = field(default_factory=dict)
    target_counts: Dict[str, int] = field(default_factory=dict)
    integrity_errors: List[str] = field(default_factory=list)
    synthetic_allocations_checked: int = 0
    export_batches_checked: int = 0
    executed: bool = False

    @property
    def ok(self) -> bool:
        if self.integrity_errors:
            return False
        if self.executed and self.source_counts != self.target_counts:
            return False
        return True


def migrate_sqlite_to_postgres(
    source_url: str,
    target_url: str,
    *,
    execute: bool = False,
) -> MigrationReport:
    """Copy records transactionally from a source DB (SQLite) to PostgreSQL and verify parity.

    Target database must already have its schema initialized (e.g. via `alembic upgrade head`).
    Source database is strictly read-only. On any error during `--execute`, the target transaction
    rolls back completely leaving zero partial rows.
    """
    src_norm = normalize_database_url(source_url)
    dst_norm = normalize_database_url(target_url)

    src_engine = create_engine(src_norm)
    dst_engine = create_engine(dst_norm)

    report = MigrationReport(executed=execute)
    try:
        src_inspector = inspect(src_engine)
        dst_inspector = inspect(dst_engine)
        src_tables = set(src_inspector.get_table_names())
        dst_tables = set(dst_inspector.get_table_names())

        missing_dst = [t for t in MIGRATION_TABLE_ORDER if t not in dst_tables]
        if missing_dst:
            raise RuntimeError(
                f"Target database is missing tables {missing_dst}. Run 'alembic upgrade head' first."
            )

        src_meta = MetaData()
        dst_meta = MetaData()

        with src_engine.connect() as src_conn:
            for tbl_name in MIGRATION_TABLE_ORDER:
                if tbl_name not in src_tables:
                    report.source_counts[tbl_name] = 0
                    continue
                src_tbl = Table(tbl_name, src_meta, autoload_with=src_conn)
                cnt = src_conn.execute(select(func.count()).select_from(src_tbl)).scalar_one()
                report.source_counts[tbl_name] = int(cnt)

            if not execute:
                with dst_engine.connect() as dst_conn:
                    for tbl_name in MIGRATION_TABLE_ORDER:
                        dst_tbl = Table(tbl_name, dst_meta, autoload_with=dst_conn)
                        cnt = dst_conn.execute(select(func.count()).select_from(dst_tbl)).scalar_one()
                        report.target_counts[tbl_name] = int(cnt)
                return report

            # Verify target is empty before migrating to prevent duplicate collisions
            with dst_engine.connect() as dst_check:
                non_empty = []
                for tbl_name in MIGRATION_TABLE_ORDER:
                    dst_tbl = Table(tbl_name, dst_meta, autoload_with=dst_check)
                    cnt = dst_check.execute(select(func.count()).select_from(dst_tbl)).scalar_one()
                    if cnt > 0:
                        non_empty.append(f"{tbl_name}({cnt})")
                if non_empty:
                    raise RuntimeError(
                        "Target PostgreSQL database must be empty before migration; "
                        f"found existing rows in: {', '.join(non_empty)}"
                    )

            # Single atomic transaction on target PostgreSQL
            with dst_engine.begin() as dst_conn:
                for tbl_name in MIGRATION_TABLE_ORDER:
                    if tbl_name not in src_tables or report.source_counts[tbl_name] == 0:
                        continue
                    src_tbl = Table(tbl_name, src_meta, autoload_with=src_conn)
                    dst_tbl = Table(tbl_name, dst_meta, autoload_with=dst_conn)
                    dst_col_names = {c.name for c in dst_tbl.columns}

                    rows = src_conn.execute(select(src_tbl)).mappings().all()
                    payload: List[Dict[str, Any]] = []
                    for r in rows:
                        item = {k: r[k] for k in dst_col_names if k in r}
                        payload.append(item)

                    if payload:
                        dst_conn.execute(dst_tbl.insert(), payload)

        # Post-migration verification on committed PostgreSQL data
        with dst_engine.connect() as verify_conn:
            for tbl_name in MIGRATION_TABLE_ORDER:
                dst_tbl = Table(tbl_name, dst_meta, autoload_with=verify_conn)
                cnt = verify_conn.execute(select(func.count()).select_from(dst_tbl)).scalar_one()
                report.target_counts[tbl_name] = int(cnt)
                if report.target_counts[tbl_name] != report.source_counts[tbl_name]:
                    report.integrity_errors.append(
                        f"Count mismatch for '{tbl_name}': source={report.source_counts[tbl_name]} target={report.target_counts[tbl_name]}"
                    )

            # Relationship integrity queries
            fk_checks = [
                (
                    "orphan_product_rows",
                    "SELECT COUNT(*) FROM product_rows WHERE invoice_id NOT IN (SELECT id FROM invoices)",
                ),
                (
                    "orphan_store_links_store",
                    "SELECT COUNT(*) FROM store_invoice_links WHERE store_id NOT IN (SELECT id FROM stores)",
                ),
                (
                    "orphan_store_links_invoice",
                    "SELECT COUNT(*) FROM store_invoice_links WHERE invoice_id NOT IN (SELECT id FROM invoices)",
                ),
                (
                    "orphan_store_export_items_batch",
                    "SELECT COUNT(*) FROM store_export_items WHERE batch_id NOT IN (SELECT id FROM store_export_batches)",
                ),
                (
                    "orphan_store_export_items_store",
                    "SELECT COUNT(*) FROM store_export_items WHERE store_id NOT IN (SELECT id FROM stores)",
                ),
                (
                    "orphan_synthetic_allocs",
                    "SELECT COUNT(*) FROM synthetic_mobile_allocations WHERE store_id IS NOT NULL AND store_id NOT IN (SELECT id FROM stores)",
                ),
                (
                    "orphan_sessions",
                    "SELECT COUNT(*) FROM user_sessions WHERE user_id NOT IN (SELECT id FROM users)",
                ),
            ]
            for name, sql in fk_checks:
                orphans = verify_conn.execute(text(sql)).scalar_one()
                if orphans:
                    report.integrity_errors.append(f"Referential integrity check '{name}' found {orphans} orphan rows")

            # Verify synthetic mobile consistency
            report.synthetic_allocations_checked = int(
                verify_conn.execute(text("SELECT COUNT(*) FROM synthetic_mobile_allocations")).scalar_one()
            )
            missing_registry = verify_conn.execute(
                text(
                    """
                    SELECT COUNT(*) FROM stores
                    WHERE mobile_source = 'synthetic_placeholder'
                      AND mobile_no IS NOT NULL
                      AND mobile_no NOT IN (
                          SELECT mobile_no FROM synthetic_mobile_allocations WHERE status = 'active'
                      )
                    """
                )
            ).scalar_one()
            if missing_registry:
                report.integrity_errors.append(
                    f"{missing_registry} store(s) with synthetic_placeholder missing active allocation registry entry"
                )

            # Verify export batches count
            prod_batches = int(verify_conn.execute(text("SELECT COUNT(*) FROM export_batches")).scalar_one())
            store_batches = int(verify_conn.execute(text("SELECT COUNT(*) FROM store_export_batches")).scalar_one())
            report.export_batches_checked = prod_batches + store_batches

        return report
    finally:
        src_engine.dispose()
        dst_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate SQLite database to PostgreSQL safely.")
    parser.add_argument("--source", required=True, help="Source SQLite URL (e.g. sqlite:///./data/app.db)")
    parser.add_argument("--target", required=True, help="Target PostgreSQL URL")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the transactional copy (without this flag, performs a read-only dry-run count).",
    )
    args = parser.parse_args()

    report = migrate_sqlite_to_postgres(args.source, args.target, execute=args.execute)
    print(f"Executed: {report.executed}")
    print("Source counts:", report.source_counts)
    print("Target counts:", report.target_counts)
    print("Synthetic allocations verified:", report.synthetic_allocations_checked)
    print("Export batches verified:", report.export_batches_checked)
    if report.integrity_errors:
        print("ERRORS:", report.integrity_errors)
        return 1
    print("Status: OK" if report.ok else "Status: MISMATCH")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
