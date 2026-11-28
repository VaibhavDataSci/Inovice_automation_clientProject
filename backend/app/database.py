import os
from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine, inspect, text, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from backend.app.config import get_settings

settings = get_settings()

# Prepare directory if SQLite database path is used
if settings.database_url.startswith("sqlite"):
    db_path = settings.database_url.replace("sqlite:///", "")
    if db_path != ":memory:":
        parent_dir = Path(db_path).parent
        parent_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        settings.database_url,
        connect_args={"check_same_thread": False},
        echo=False
    )
else:
    # PostgreSQL / other production databases
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        echo=False
    )


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enforce foreign key constraints on SQLite connections."""
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def migrate_store_country_defaults(bind) -> None:
    """Add country provenance and default legacy blank store countries safely."""
    with bind.begin() as connection:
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
                    text("ALTER TABLE stores ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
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
                            WHEN is_manually_edited = 1 THEN 'manual'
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
                            SET is_active = 0, review_status = 'pending', default_document_no = NULL
                            WHERE is_active = 1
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
                            WHERE is_active = 1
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
                            WHERE is_active = 1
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


def get_db() -> Generator[Session, None, None]:
    """Dependency that provides an active database session and ensures it closes cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

