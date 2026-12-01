import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.config import get_settings
from backend.app.database import (
    engine,
    Base,
    migrate_store_country_defaults,
    migrate_product_pricing_columns,
    cleanup_store_invoice_links,
    backfill_missing_synthetic_mobiles,
    migrate_auth_schema,
)
import backend.app.models  # Ensure all SQLAlchemy models are registered
from backend.app.services.storage import get_storage_service
from backend.app.services.auth_service import validate_startup_auth_config
from backend.app.api.dependencies.auth import require_authenticated_user
from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.invoices import router as invoices_router
from backend.app.api.routes.review import router as review_router
from backend.app.api.routes.export import router as export_router
from backend.app.api.routes.stores import router as stores_router
from backend.app.api.routes.store_export import router as store_export_router

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("invoice_automation")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager that handles startup initialization and shutdown tasks."""
    settings = get_settings()
    logger.info("Starting up %s (v%s) in %s mode...", settings.app_name, settings.app_version, settings.environment)

    validate_startup_auth_config(settings)

    # 1. Initialize database tables
    logger.info("Initializing database schema via SQLAlchemy...")
    Base.metadata.create_all(bind=engine)
    migrate_store_country_defaults(engine)
    migrate_product_pricing_columns(engine)
    cleanup_store_invoice_links(engine)
    backfill_missing_synthetic_mobiles(engine)
    migrate_auth_schema(engine)

    # 2. Ensure durable storage directories exist
    logger.info("Initializing persistent storage service (%s)...", settings.storage_backend)
    storage = get_storage_service()
    if hasattr(storage, "_ensure_dirs"):
        storage._ensure_dirs()

    logger.info("Startup complete. System ready.")
    yield
    logger.info("Shutting down %s...", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Backend API for Supplier Tax Invoice to 29-Column Excel Automation",
        lifespan=lifespan,
    )

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Public routes (health + authentication endpoints)
    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")

    # Protected routes — require authenticated session & CSRF protection
    auth_deps = [Depends(require_authenticated_user)]
    app.include_router(invoices_router, prefix="/api", dependencies=auth_deps)
    app.include_router(review_router, prefix="/api", dependencies=auth_deps)
    app.include_router(export_router, prefix="/api", dependencies=auth_deps)
    app.include_router(stores_router, prefix="/api", dependencies=auth_deps)
    app.include_router(store_export_router, prefix="/api", dependencies=auth_deps)

    @app.get("/", tags=["Root"])
    def root():
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "docs": "/docs",
            "health": "/api/health",
        }

    # Mount frontend static distribution if built
    dist_dir = Path("frontend/dist")
    if dist_dir.is_dir():
        app.mount("/app", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()

