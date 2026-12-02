"""Database & persistence factory supporting local SQLite (dev/tests) and Zoho Catalyst Data Store."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Generator, Optional

from fastapi import Request

from backend.app.config import get_settings, validate_production_database_url
from backend.app.orm_compat import Session, USE_SQLALCHEMY, declarative_base, text

settings = get_settings()


def normalize_database_url(raw_url: str) -> str:
    """Normalize local database URLs."""
    return (raw_url or "").strip()


validate_production_database_url(settings)
DB_BACKEND = settings.effective_db_backend
DATABASE_URL = normalize_database_url(settings.database_url)
IS_SQLITE = DB_BACKEND == "sqlite" and USE_SQLALCHEMY

engine: Optional[Any] = None
SessionLocal: Optional[Any] = None

if IS_SQLITE:
    from sqlalchemy import create_engine, event, inspect
    from sqlalchemy.orm import sessionmaker

    db_path = DATABASE_URL.replace("sqlite:///", "")
    if db_path and db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        echo=False,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        """Enforce foreign key constraints on SQLite connections."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def open_db_session(request: Optional[Any] = None, catalyst_app: Optional[Any] = None) -> Any:
    """Open a persistence session for either Catalyst Data Store or local SQLite."""
    cfg = get_settings()
    if cfg.effective_db_backend == "catalyst_datastore":
        from backend.app.services.catalyst_context import get_active_catalyst_app
        from backend.app.services.catalyst_datastore import CatalystDataStoreSession

        app_instance = catalyst_app if catalyst_app is not None else get_active_catalyst_app(request)
        return CatalystDataStoreSession(app_instance)

    if SessionLocal is None:
        raise RuntimeError("Local SQLite SessionLocal is unavailable in Catalyst-only mode.")
    return SessionLocal()


def migrate_store_country_defaults(bind: Any) -> None:
    """Add country provenance and default legacy blank store countries safely (SQLite only)."""
    if bind is None or not IS_SQLITE:
        return
    from sqlalchemy import inspect

    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "stores" not in tables:
            return
        columns = {column["name"] for column in inspect(connection).get_columns("stores")}
        if "country_source" not in columns:
            connection.execute(text("ALTER TABLE stores ADD COLUMN country_source VARCHAR(20)"))

        connection.execute(
            text(
                """
                UPDATE stores
                SET country = 'India', country_source = 'defaulted'
                WHERE country IS NULL OR TRIM(country) = ''
                """
            )
        )


def migrate_product_pricing_columns(bind: Any) -> None:
    """Add GST-inclusive pricing & provenance columns to product_rows idempotently (SQLite only)."""
    if bind is None or not IS_SQLITE:
        return
    from sqlalchemy import inspect

    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "product_rows" not in tables:
            return
        columns = {column["name"] for column in inspect(connection).get_columns("product_rows")}
        alters = [
            ("raw_net_amount", "ALTER TABLE product_rows ADD COLUMN raw_net_amount FLOAT"),
            ("tax_treatment", "ALTER TABLE product_rows ADD COLUMN tax_treatment VARCHAR(40)"),
            ("gst_included_in_amount", "ALTER TABLE product_rows ADD COLUMN gst_included_in_amount BOOLEAN NOT NULL DEFAULT FALSE"),
            ("purchase_price_source", "ALTER TABLE product_rows ADD COLUMN purchase_price_source VARCHAR(30) NOT NULL DEFAULT 'auto_calculated'"),
            ("sale_price_source", "ALTER TABLE product_rows ADD COLUMN sale_price_source VARCHAR(30) NOT NULL DEFAULT 'auto_calculated'"),
            ("pricing_confidence", "ALTER TABLE product_rows ADD COLUMN pricing_confidence VARCHAR(20) NOT NULL DEFAULT 'uncertain'"),
            ("pricing_breakdown", "ALTER TABLE product_rows ADD COLUMN pricing_breakdown JSON"),
        ]
        for col_name, ddl in alters:
            if col_name not in columns:
                connection.execute(text(ddl))

    backfill_legacy_product_pricing(bind)


def backfill_legacy_product_pricing(bind: Any) -> int:
    """Idempotently populate GST-inclusive Purchase Price & +20% Sale Price for unmigrated rows."""
    if bind is None or not IS_SQLITE:
        return 0
    from sqlalchemy.orm import Session as SASession
    from backend.app.models.product_row import ProductRow
    from backend.app.services.pricing_service import calculate_sale_price, compute_line_pricing
    from backend.app.services.validation_service import validate_product_row

    session = SASession(bind=bind)
    try:
        rows = session.query(ProductRow).filter(ProductRow.is_approved.is_(False)).all()
        rows = [row for row in rows if row.pricing_breakdown is None]
        if not rows:
            return 0

        updated = 0
        for row in rows:
            pricing = compute_line_pricing(
                quantity=row.raw_quantity,
                taxable_amount=row.raw_taxable_amount,
                net_amount=row.raw_net_amount,
                gst_rate=row.gst_rate,
                tax_treatment=row.tax_treatment,
                gst_included_in_amount=bool(row.gst_included_in_amount),
                gst_confidence="confident" if row.gst_rate is not None else "missing",
            )
            row.tax_treatment = pricing.tax_treatment
            row.gst_included_in_amount = pricing.gst_included_in_amount
            row.pricing_confidence = pricing.pricing_confidence
            row.pricing_breakdown = pricing.breakdown

            if row.purchase_price_source != "manual":
                row.purchase_price = pricing.purchase_price
                row.purchase_price_source = pricing.purchase_price_source

            if row.sale_price is None or (not row.is_manually_edited and row.sale_price_source != "manual"):
                if row.purchase_price is not None and row.purchase_price >= 0:
                    row.sale_price = calculate_sale_price(row.purchase_price)
                    row.sale_price_source = "auto_calculated" if row.sale_price is not None else "missing"
                else:
                    row.sale_price = pricing.sale_price
                    row.sale_price_source = pricing.sale_price_source
            elif row.is_manually_edited and row.sale_price is not None:
                row.sale_price_source = "manual"

            _, warnings = validate_product_row(
                product_name=row.product_name,
                hsn_sac=row.hsn_sac,
                raw_quantity=row.raw_quantity,
                unit=row.unit,
                purchase_price=row.purchase_price,
                gst_rate=row.gst_rate,
                raw_taxable_amount=row.raw_taxable_amount,
                raw_net_amount=row.raw_net_amount,
                tax_treatment=row.tax_treatment,
                gst_included_in_amount=bool(row.gst_included_in_amount),
                purchase_price_source=row.purchase_price_source,
                brand=row.brand,
                group_name=row.group_name,
                sale_price=row.sale_price,
                row_type=row.type,
            )
            row.validation_warnings = warnings
            updated += 1

        session.commit()
        return updated
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def cleanup_store_invoice_links(bind: Any) -> None:
    """Remove orphan store_invoice_links and clean up/archive stores with 0 active links (SQLite only)."""
    if bind is None or not IS_SQLITE:
        return
    from sqlalchemy import inspect

    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "stores" in tables:
            columns = {column["name"] for column in inspect(connection).get_columns("stores")}
            if "is_active" not in columns:
                connection.execute(text("ALTER TABLE stores ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE"))
            if "mobile_source" not in columns:
                connection.execute(
                    text("ALTER TABLE stores ADD COLUMN mobile_source VARCHAR(30) NOT NULL DEFAULT 'none'")
                )
                connection.execute(
                    text(
                        """
                        UPDATE stores
                        SET mobile_source = CASE
                            WHEN is_manually_edited = TRUE THEN 'manual'
                            ELSE 'ocr_extracted'
                        END
                        WHERE mobile_no IS NOT NULL AND TRIM(mobile_no) != ''
                        """
                    )
                )

        if "store_invoice_links" in tables:
            connection.execute(
                text(
                    """
                    DELETE FROM store_invoice_links
                    WHERE invoice_id NOT IN (SELECT id FROM invoices)
                       OR store_id NOT IN (SELECT id FROM stores)
                    """
                )
            )
            if "stores" in tables:
                if "store_export_items" in tables:
                    connection.execute(
                        text(
                            """
                            UPDATE stores
                            SET is_active = FALSE, review_status = 'pending', default_document_no = NULL
                            WHERE is_active = TRUE
                              AND id NOT IN (SELECT DISTINCT store_id FROM store_invoice_links)
                              AND id IN (SELECT DISTINCT store_id FROM store_export_items)
                            """
                        )
                    )
                    connection.execute(
                        text(
                            """
                            DELETE FROM stores
                            WHERE is_active = TRUE
                              AND id NOT IN (SELECT DISTINCT store_id FROM store_invoice_links)
                              AND id NOT IN (SELECT DISTINCT store_id FROM store_export_items)
                            """
                        )
                    )
                else:
                    connection.execute(
                        text(
                            """
                            DELETE FROM stores
                            WHERE is_active = TRUE
                              AND id NOT IN (SELECT DISTINCT store_id FROM store_invoice_links)
                            """
                        )
                    )


def backfill_missing_synthetic_mobiles(bind: Any) -> int:
    """If synthetic mobile range is configured, allocate placeholders for active stores missing mobile numbers."""
    if bind is None or not IS_SQLITE:
        return 0
    from sqlalchemy.orm import Session as SASession
    from backend.app.models.store import Store
    from backend.app.services.synthetic_mobile import (
        allocate_synthetic_mobile_for_store,
        validate_synthetic_mobile_config,
    )

    try:
        cfg = validate_synthetic_mobile_config()
    except Exception:
        return 0

    if cfg is None:
        return 0

    session = SASession(bind=bind)
    try:
        stores = (
            session.query(Store)
            .filter(
                Store.is_active.is_(True),
                (Store.mobile_no.is_(None) | (Store.mobile_no == "")),
            )
            .order_by(Store.created_at.asc())
            .all()
        )
        if not stores:
            return 0

        count = 0
        for s in stores:
            allocate_synthetic_mobile_for_store(session, s)
            count += 1
        session.commit()
        return count
    except Exception:
        session.rollback()
        return 0
    finally:
        session.close()


def migrate_auth_schema(bind: Any) -> None:
    """Create or migrate authentication tables idempotently (SQLite only)."""
    if bind is None or not IS_SQLITE:
        return
    import backend.app.models.auth  # noqa: F401
    from sqlalchemy import inspect

    Base.metadata.create_all(
        bind=bind,
        tables=[
            Base.metadata.tables["users"],
            Base.metadata.tables["user_sessions"],
            Base.metadata.tables["password_reset_tokens"],
        ],
    )

    with bind.begin() as connection:
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        if "users" in tables:
            user_cols = {col["name"] for col in inspector.get_columns("users")}
            alters = [
                ("must_change_password", "ALTER TABLE users ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT FALSE"),
                ("failed_login_attempts", "ALTER TABLE users ADD COLUMN failed_login_attempts INTEGER NOT NULL DEFAULT 0"),
                ("locked_until", "ALTER TABLE users ADD COLUMN locked_until TIMESTAMP WITH TIME ZONE"),
                ("last_login_at", "ALTER TABLE users ADD COLUMN last_login_at TIMESTAMP WITH TIME ZONE"),
                ("password_changed_at", "ALTER TABLE users ADD COLUMN password_changed_at TIMESTAMP WITH TIME ZONE"),
            ]
            for col_name, ddl in alters:
                if col_name not in user_cols:
                    connection.execute(text(ddl))


def get_db(request: Request = None) -> Generator[Session, None, None]:
    """Dependency providing an active database session for Catalyst Data Store or SQLite."""
    db = open_db_session(request=request)
    try:
        yield db
    finally:
        db.close()
