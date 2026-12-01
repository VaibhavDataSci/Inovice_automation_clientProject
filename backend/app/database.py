import os
from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine, inspect, text, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from backend.app.config import get_settings, validate_production_database_url

settings = get_settings()


def normalize_database_url(raw_url: str) -> str:
    """Normalize Render/Heroku-style postgres URLs to SQLAlchemy's psycopg v3 driver."""
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


validate_production_database_url(settings)
DATABASE_URL = normalize_database_url(settings.database_url)
IS_SQLITE = DATABASE_URL.startswith("sqlite")

# Prepare directory if SQLite database path is used
if IS_SQLITE:
    db_path = DATABASE_URL.replace("sqlite:///", "")
    if db_path != ":memory:":
        parent_dir = Path(db_path).parent
        parent_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        echo=False,
    )
else:
    # PostgreSQL (Render / local PostgreSQL)
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
        echo=False,
    )


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enforce foreign key constraints on SQLite connections."""
    if IS_SQLITE:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def migrate_store_country_defaults(bind) -> None:
    """Add country provenance and default legacy blank store countries safely."""
    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "stores" not in tables:
            return
        columns = {
            column["name"] for column in inspect(connection).get_columns("stores")
        }
        if "country_source" not in columns:
            connection.execute(
                text("ALTER TABLE stores ADD COLUMN country_source VARCHAR(20)")
            )

        connection.execute(
            text(
                """
                UPDATE stores
                SET country = 'India', country_source = 'defaulted'
                WHERE country IS NULL OR TRIM(country) = ''
                """
            )
        )


def migrate_product_pricing_columns(bind) -> None:
    """Add GST-inclusive pricing & provenance columns to product_rows idempotently."""
    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "product_rows" not in tables:
            return
        columns = {
            column["name"] for column in inspect(connection).get_columns("product_rows")
        }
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


def backfill_legacy_product_pricing(bind) -> int:
    """Idempotently populate GST-inclusive Purchase Price & +20% Sale Price for unmigrated rows.

    Processes only non-approved product rows whose pricing_breakdown is NULL (legacy rows created
    before GST-inclusive pricing & provenance columns existed). Preserves explicit manual overrides.
    """
    from backend.app.models.product_row import ProductRow
    from backend.app.services.pricing_service import calculate_sale_price, compute_line_pricing
    from backend.app.services.validation_service import validate_product_row

    session = Session(bind=bind)
    try:
        rows = (
            session.query(ProductRow)
            .filter(ProductRow.is_approved.is_(False))
            .all()
        )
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

            # Populate Sale Price if missing or auto-calculated; preserve operator-entered sale_price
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


def cleanup_store_invoice_links(bind) -> None:
    """Remove orphan store_invoice_links and clean up/archive stores with 0 active links."""
    with bind.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "stores" in tables:
            columns = {
                column["name"] for column in inspect(connection).get_columns("stores")
            }
            if "is_active" not in columns:
                connection.execute(
                    text("ALTER TABLE stores ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE")
                )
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
                    # Archive active stores with 0 remaining links that have export history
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
                    # Hard-delete active stores with 0 remaining links and no export history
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


def backfill_missing_synthetic_mobiles(bind) -> int:
    """If synthetic mobile range is configured, allocate placeholders for active stores missing mobile numbers.

    Returns the count of stores backfilled.
    """
    from backend.app.services.synthetic_mobile import (
        validate_synthetic_mobile_config,
        allocate_synthetic_mobile_for_store,
    )
    from backend.app.models.store import Store

    try:
        cfg = validate_synthetic_mobile_config()
    except Exception:
        return 0

    if cfg is None:
        return 0

    session = Session(bind=bind)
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
        import logging
        logging.getLogger("invoice_automation").info(
            "Backfilled synthetic mobile numbers for %d active store(s)", count
        )
        return count
    except Exception as e:
        session.rollback()
        import logging
        logging.getLogger("invoice_automation").warning(
            "Could not backfill synthetic mobile numbers on startup: %s", e
        )
        return 0
    finally:
        session.close()


def migrate_auth_schema(bind) -> None:
    """Create or migrate authentication tables and columns idempotently without touching business data."""
    import backend.app.models.auth  # noqa: F401 - register auth tables on Base.metadata

    dialect_name = getattr(getattr(bind, "dialect", None), "name", "sqlite")
    if dialect_name == "sqlite":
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


def get_db() -> Generator[Session, None, None]:
    """Dependency that provides an active database session and ensures it closes cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

