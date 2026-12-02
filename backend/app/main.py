import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.config import get_settings, validate_production_config
from backend.app.database import (
    engine,
    Base,
    IS_SQLITE,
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
    log_level = getattr(logging, (settings.log_level or "INFO").upper(), logging.INFO)
    logging.getLogger().setLevel(log_level)

    logger.info("Starting up %s (v%s) in %s mode...", settings.app_name, settings.app_version, settings.environment)

    # Enforce strict production guardrails (PostgreSQL required, R2 required, strong auth secret, explicit CORS)
    validate_production_config(settings)
    validate_startup_auth_config(settings)

    # 1. Initialize database tables (SQLite auto-creates; PostgreSQL schema is managed via Alembic)
    if IS_SQLITE:
        logger.info("Initializing SQLite database schema via SQLAlchemy...")
        Base.metadata.create_all(bind=engine)
    else:
        logger.info("PostgreSQL detected; skipping auto create_all (schema managed via Alembic).")
    migrate_store_country_defaults(engine)
    migrate_product_pricing_columns(engine)
    cleanup_store_invoice_links(engine)
    backfill_missing_synthetic_mobiles(engine)
    migrate_auth_schema(engine)

    # 2. Ensure storage backend initializes cleanly (validates R2 settings without leaking credentials)
    logger.info("Initializing persistent storage service (%s)...", settings.storage_backend)
    storage = get_storage_service()
    if hasattr(storage, "_ensure_dirs"):
        storage._ensure_dirs()

    logger.info("Startup complete. System ready.")
    try:
        yield
    finally:
        logger.info("Shutting down %s; disposing database pool...", settings.app_name)
        engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    docs_enabled = settings.api_docs_enabled

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Backend API for Supplier Tax Invoice to 29-Column Excel Automation",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/auth"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.error(
            "Unhandled error processing %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error."},
        )

    # Configure CORS with explicit methods and headers
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.effective_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Accept", "Origin"],
        expose_headers=["Content-Disposition", "Content-Length"],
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
        payload = {
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "health": "/api/health",
        }
        if docs_enabled:
            payload["docs"] = "/docs"
        return payload

    # Mount frontend static distribution if built
    dist_dir = Path("frontend/dist")
    if dist_dir.is_dir():
        app.mount("/app", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()

