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
    """Remove orphan store_invoice_links whose parent invoice or store has been deleted."""
    with bind.begin() as connection:
        tables = inspect(connection).get_table_names()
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


def get_db() -> Generator[Session, None, None]:
    """Dependency that provides an active database session and ensures it closes cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

