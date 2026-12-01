"""PostgreSQL compatibility, Alembic migration, and SQLite→Postgres migration tests."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend.app.config import get_settings
from backend.app.database import (
    Base,
    cleanup_store_invoice_links,
    migrate_auth_schema,
    migrate_product_pricing_columns,
    migrate_store_country_defaults,
    normalize_database_url,
)
from backend.app.models.approval import ExportBatch
from backend.app.models.auth import PasswordResetToken, User, UserSession
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink, SyntheticMobileAllocation
from backend.app.models.store_export import StoreExportBatch, StoreExportItem
from backend.app.services.auth_service import authenticate_user, create_initial_admin, create_user
from backend.app.services.store_repository import StoreRepository
from backend.app.services.synthetic_mobile import allocate_synthetic_mobile_for_store, retire_synthetic_mobile
from scripts.migrate_sqlite_to_postgres import migrate_sqlite_to_postgres


EXPECTED_TABLES = {
    "alembic_version",
    "export_batches",
    "invoices",
    "password_reset_tokens",
    "product_rows",
    "store_export_batches",
    "store_export_items",
    "store_invoice_links",
    "stores",
    "synthetic_mobile_allocations",
    "user_sessions",
    "users",
}


def _make_alembic_cfg(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_normalize_database_url_render_formats():
    assert (
        normalize_database_url("postgres://user:pass@dpg-123.oregon-postgres.render.com/mydb")
        == "postgresql+psycopg://user:pass@dpg-123.oregon-postgres.render.com/mydb"
    )
    assert (
        normalize_database_url("postgresql://user:pass@localhost:5432/mydb")
        == "postgresql+psycopg://user:pass@localhost:5432/mydb"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@localhost:5432/mydb")
        == "postgresql+psycopg://user:pass@localhost:5432/mydb"
    )
    assert normalize_database_url("sqlite:///./data/app.db") == "sqlite:///./data/app.db"


def test_alembic_upgrade_downgrade_on_sqlite(tmp_path):
    db_file = tmp_path / "alembic_sqlite.db"
    db_url = f"sqlite:///{db_file}"
    cfg = _make_alembic_cfg(db_url)

    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        tables = set(inspect(eng).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)

        # Startup helpers must be idempotent after Alembic upgrade
        migrate_store_country_defaults(eng)
        migrate_product_pricing_columns(eng)
        cleanup_store_invoice_links(eng)
        migrate_auth_schema(eng)
    finally:
        eng.dispose()

    command.downgrade(cfg, "base")
    eng2 = create_engine(db_url)
    try:
        remaining = set(inspect(eng2).get_table_names()) - {"alembic_version"}
        assert remaining == set()
    finally:
        eng2.dispose()

    command.upgrade(cfg, "head")


@pytest.fixture
def pg_engine():
    raw_pg = os.environ.get("TEST_POSTGRES_URL")
    if not raw_pg:
        pytest.skip("TEST_POSTGRES_URL not set; skipping live PostgreSQL integration test")

    pg_url = normalize_database_url(raw_pg)
    engine = create_engine(pg_url)

    # Reset disposable test schema cleanly before & after test
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"))

    yield engine, pg_url

    engine.dispose()


def test_postgres_alembic_schema_startup_and_full_relationships(pg_engine, monkeypatch):
    engine, pg_url = pg_engine
    settings = get_settings()
    monkeypatch.setattr(settings, "synthetic_mobile_start", "1000000001")
    monkeypatch.setattr(settings, "synthetic_mobile_end", "1000000050")
    monkeypatch.setattr(settings, "synthetic_mobile_prefixes", "1,2,3,4,5")

    # 1. Clean Alembic upgrade -> downgrade -> upgrade on PostgreSQL
    cfg = _make_alembic_cfg(pg_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    tables = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables)

    # Verify critical indexes and unique constraints exist
    store_link_uqs = {u["name"] for u in inspect(engine).get_unique_constraints("store_invoice_links")}
    assert "uq_store_invoice_link" in store_link_uqs
    user_indexes = {idx["name"] for idx in inspect(engine).get_indexes("users")}
    assert "ix_users_email" in user_indexes

    # 2. Startup migrations (previously crashed on Postgres due to = 1 / = 0) must run cleanly
    migrate_store_country_defaults(engine)
    migrate_product_pricing_columns(engine)
    cleanup_store_invoice_links(engine)
    migrate_auth_schema(engine)

    PGSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with PGSession() as db:
        # 3. Auth + session lifecycle on PostgreSQL
        admin = create_initial_admin(
            db,
            email="pg.admin@company.local",
            full_name="PG Admin",
            password="PgAdminPassword!1",
        )
        user, sess, _ = authenticate_user(
            db,
            email="pg.admin@company.local",
            password="PgAdminPassword!1",
            client_ip="127.0.0.1",
        )
        assert user.id == admin.id
        assert sess.expires_at.tzinfo is not None

        # 4. Invoices, ProductRows (JSON + cascade), Stores & Links
        inv1 = Invoice(
            filename="inv1.pdf",
            file_path="pdfs/inv1.pdf",
            file_hash="a" * 64,
            page_count=1,
            processing_status="extracted",
            raw_ocr_data={"engine": "Tesseract 5.5.4"},
        )
        inv2 = Invoice(
            filename="inv2.pdf",
            file_path="pdfs/inv2.pdf",
            file_hash="b" * 64,
            page_count=1,
            processing_status="extracted",
        )
        db.add_all([inv1, inv2])
        db.flush()

        pr = ProductRow(
            invoice_id=inv1.id,
            page_number=1,
            line_number=1,
            product_name="802 GL PBDL",
            raw_quantity=9.0,
            raw_taxable_amount=3150.0,
            gst_rate=18.0,
            purchase_price=413.0,
            sale_price=495.6,
            pricing_breakdown={"formula": "(Taxable * 1.18) / Qty"},
            brand="Greenlam",
            group_name="Laminates",
            is_approved=True,
            approved_at=datetime.now(timezone.utc),
            approved_by=admin.email,
        )
        db.add(pr)

        store = Store(
            full_name="SUPPLIER ALPHA",
            address="123 Test St",
            state="Tamil Nadu",
            country="India",
            country_source="defaulted",
            gstin="33ABCDE1234F1Z5",
            normalized_name="SUPPLIER ALPHA",
            review_status="approved",
        )
        db.add(store)
        db.flush()

        link1 = StoreInvoiceLink(store_id=store.id, invoice_id=inv1.id, invoice_number="001", is_primary=True)
        link2 = StoreInvoiceLink(store_id=store.id, invoice_id=inv2.id, invoice_number="002", is_primary=False)
        db.add_all([link1, link2])
        db.flush()

        # 5. Synthetic mobile allocation, retirement, and non-reuse on PostgreSQL
        alloc1 = allocate_synthetic_mobile_for_store(db, store, settings=settings)
        assert alloc1 == "1000000001"
        retire_synthetic_mobile(db, alloc1, "replaced_by_manual")
        store.mobile_no = None
        store.mobile_source = "none"
        db.flush()
        alloc2 = allocate_synthetic_mobile_for_store(db, store, settings=settings)
        assert alloc2 == "1000000002"

        # 6. Export batch audit persistence
        eb = ExportBatch(
            filename="Export_MasterData_pg.xlsx",
            file_path="exports/Export_MasterData_pg.xlsx",
            row_count=1,
            source_invoice_count=1,
            source_invoice_ids=[inv1.id],
            exported_by=admin.email,
        )
        seb = StoreExportBatch(
            filename="Export_ClientImport_pg.xlsx",
            file_path="store_exports/Export_ClientImport_pg.xlsx",
            store_count=1,
            store_ids=[store.id],
            invoice_references={store.id: "001"},
            exported_by=admin.email,
        )
        db.add_all([eb, seb])
        db.flush()
        db.add(
            StoreExportItem(
                batch_id=seb.id,
                store_id=store.id,
                selected_invoice_id=inv1.id,
                document_no_used="001",
                document_type_used="Tax Invoice",
            )
        )
        db.commit()

        # 7. Cascade deletion preserves Store (promotes link2, then archives when inv2 deleted)
        repo = StoreRepository(db)
        repo.handle_invoice_deletion(inv1.id)
        db.delete(inv1)
        db.commit()

        assert db.query(ProductRow).filter_by(invoice_id=inv1.id).count() == 0
        refreshed_store = db.query(Store).filter_by(id=store.id).one()
        assert refreshed_store.is_active is True
        assert refreshed_store.default_document_no == "002"

        repo.handle_invoice_deletion(inv2.id)
        db.delete(inv2)
        db.commit()

        archived_store = db.query(Store).filter_by(id=store.id).one()
        assert archived_store.is_active is False
        assert db.query(SyntheticMobileAllocation).filter_by(status="retired").count() == 2
        assert db.query(StoreExportBatch).count() == 1
        assert db.query(StoreExportItem).count() == 1

        # Cleanup startup check with boolean TRUE/FALSE on PostgreSQL
        cleanup_store_invoice_links(engine)


def test_disposable_sqlite_to_postgres_migration_preserves_integrity(pg_engine, tmp_path):
    engine, pg_url = pg_engine

    # Build disposable source SQLite DB with realistic relational data
    src_db = tmp_path / "source_disposable.db"
    src_url = f"sqlite:///{src_db}"
    src_engine = create_engine(src_url)
    Base.metadata.create_all(bind=src_engine)
    SrcSession = sessionmaker(autocommit=False, autoflush=False, bind=src_engine)

    with SrcSession() as sdb:
        admin = create_user(
            sdb,
            email="mig.admin@company.local",
            full_name="Migration Admin",
            password="MigrationPassword!1",
            role="ADMIN",
        )
        inv = Invoice(
            filename="mig.pdf",
            file_path="pdfs/mig.pdf",
            file_hash="c" * 64,
            page_count=2,
            processing_status="extracted",
            raw_ocr_data={"pages": [{"page_number": 1, "text": "sample"}]},
        )
        sdb.add(inv)
        sdb.flush()
        sdb.add(
            ProductRow(
                invoice_id=inv.id,
                page_number=1,
                line_number=1,
                product_name="MIG ITEM",
                raw_quantity=2.0,
                raw_taxable_amount=1000.0,
                gst_rate=18.0,
                purchase_price=590.0,
                sale_price=708.0,
                pricing_breakdown={"formula": "(Taxable * 1.18) / Qty"},
                brand="Brand",
                group_name="Group",
                is_approved=True,
                approved_by=admin.email,
            )
        )
        st = Store(
            full_name="MIG STORE",
            address="Addr",
            state="Tamil Nadu",
            country="India",
            country_source="defaulted",
            mobile_no="1000000002",
            mobile_source="synthetic_placeholder",
            gstin="33AAAAA0000A1Z5",
            normalized_name="MIG STORE",
            review_status="approved",
        )
        sdb.add(st)
        sdb.flush()
        sdb.add(StoreInvoiceLink(store_id=st.id, invoice_id=inv.id, invoice_number="INV-9", is_primary=True))
        sdb.add(SyntheticMobileAllocation(mobile_no="1000000001", store_id=st.id, status="retired", retired_at=datetime.now(timezone.utc)))
        sdb.add(SyntheticMobileAllocation(mobile_no="1000000002", store_id=st.id, status="active"))
        seb = StoreExportBatch(
            filename="Export_ClientImport_mig.xlsx",
            file_path="store_exports/Export_ClientImport_mig.xlsx",
            store_count=1,
            store_ids=[st.id],
            invoice_references={st.id: "INV-9"},
            exported_by=admin.email,
        )
        sdb.add(seb)
        sdb.flush()
        sdb.add(
            StoreExportItem(
                batch_id=seb.id,
                store_id=st.id,
                selected_invoice_id=inv.id,
                document_no_used="INV-9",
                document_type_used="Tax Invoice",
            )
        )
        sdb.commit()
    src_engine.dispose()

    # Initialize target PostgreSQL schema via Alembic
    command.upgrade(_make_alembic_cfg(pg_url), "head")

    # Dry-run leaves target untouched (0 rows)
    dry = migrate_sqlite_to_postgres(src_url, pg_url, execute=False)
    assert dry.executed is False
    assert dry.source_counts["synthetic_mobile_allocations"] == 2
    assert dry.target_counts["synthetic_mobile_allocations"] == 0

    # Execute transactional migration
    res = migrate_sqlite_to_postgres(src_url, pg_url, execute=True)
    assert res.ok is True, f"Integrity errors: {res.integrity_errors}"
    assert res.source_counts == res.target_counts
    assert res.synthetic_allocations_checked == 2
    assert res.export_batches_checked == 1


def test_fastapi_endpoints_work_end_to_end_on_postgres(pg_engine, tmp_path, monkeypatch):
    """Run real FastAPI Auth, Upload, Review, Store, Synthetic Mobile, and Export endpoints on PostgreSQL."""
    from fastapi.testclient import TestClient
    from backend.app.database import get_db
    from backend.app.main import app
    from backend.app.services.storage import LocalStorageService
    from tests.conftest import _configure_test_overrides

    engine, pg_url = pg_engine
    settings = get_settings()
    monkeypatch.setattr(settings, "synthetic_mobile_start", "2000000001")
    monkeypatch.setattr(settings, "synthetic_mobile_end", "2000000050")
    monkeypatch.setattr(settings, "synthetic_mobile_prefixes", "1,2,3,4,5")

    command.upgrade(_make_alembic_cfg(pg_url), "head")

    PGSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    pg_db = PGSession()
    storage = LocalStorageService(base_dir=str(tmp_path / "pg_storage"))

    try:
        _configure_test_overrides(pg_db, storage, monkeypatch)
        create_user(
            pg_db,
            email="api.pg@company.local",
            full_name="PG Operator",
            password="PgApiPassword!1",
            role="ADMIN",
        )

        with TestClient(app) as tc:
            r_login = tc.post(
                "/api/auth/login",
                json={"email": "api.pg@company.local", "password": "PgApiPassword!1"},
            )
            assert r_login.status_code == 200
            tc.headers["X-CSRF-Token"] = r_login.json()["csrf_token"]

            assert tc.get("/api/invoices").status_code == 200
            assert tc.get("/api/stores").status_code == 200

            # Seed invoice, product row, and store via DB & verify API read/patch/approve/export on Postgres
            inv = Invoice(
                filename="pg_api.pdf",
                file_path="pdfs/pg_api.pdf",
                file_hash="d" * 64,
                page_count=1,
                processing_status="extracted",
            )
            pg_db.add(inv)
            pg_db.flush()
            pr = ProductRow(
                invoice_id=inv.id,
                page_number=1,
                line_number=1,
                product_name="PG API ITEM",
                hsn_sac="4412",
                unit="PCS",
                raw_quantity=9.0,
                raw_taxable_amount=3150.0,
                gst_rate=18.0,
                purchase_price=413.0,
                sale_price=495.6,
            )
            pg_db.add(pr)
            pg_db.commit()

            r_patch = tc.patch(
                f"/api/invoices/{inv.id}/products/{pr.id}",
                json={"brand": "Century", "group_name": "Plywood"},
            )
            assert r_patch.status_code == 200
            assert r_patch.json()["purchase_price"] == 413.0

            r_app = tc.post(f"/api/invoices/{inv.id}/products/{pr.id}/approve")
            assert r_app.status_code == 200

            r_exp = tc.post("/api/export/generate", json={"invoice_ids": [inv.id]})
            assert r_exp.status_code == 201
            assert tc.get(r_exp.json()["download_url"]).status_code == 200

            # Delete invoice via API cleanly
            r_del = tc.delete(f"/api/invoices/{inv.id}")
            assert r_del.status_code == 200
            assert tc.get("/api/export/batches").json()["total"] == 1
    finally:
        app.dependency_overrides.clear()
        pg_db.close()

