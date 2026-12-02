import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.config import get_settings, validate_production_config
from backend.app.database import (
    Base,
    IS_SQLITE,
    backfill_missing_synthetic_mobiles,
    cleanup_store_invoice_links,
    engine,
    migrate_auth_schema,
    migrate_product_pricing_columns,
    migrate_store_country_defaults,
)
import backend.app.models  # Ensure all models are registered
from backend.app.services.auth_service import validate_startup_auth_config
from backend.app.services.catalyst_context import (
    bind_catalyst_app,
    has_catalyst_request_headers,
    initialize_catalyst_app_from_request,
    reset_catalyst_app,
)
from backend.app.services.storage import get_storage_service
from backend.app.api.dependencies.auth import require_authenticated_user
from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.invoices import router as invoices_router
from backend.app.api.routes.review import router as review_router
from backend.app.api.routes.export import router as export_router
from backend.app.api.routes.internal_jobs import router as internal_jobs_router
from backend.app.api.routes.stores import router as stores_router
from backend.app.api.routes.store_export import router as store_export_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("invoice_automation")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager handling startup initialization and clean shutdown."""
    settings = get_settings()
    log_level = getattr(logging, (settings.log_level or "INFO").upper(), logging.INFO)
    logging.getLogger().setLevel(log_level)

    logger.info(
        "Starting up %s (v%s) in %s mode (platform=%s, db=%s, storage=%s)...",
        settings.app_name,
        settings.app_version,
        settings.environment,
        settings.app_platform,
        settings.effective_db_backend,
        settings.storage_backend,
    )

    validate_production_config(settings)
    validate_startup_auth_config(settings)

    if IS_SQLITE and engine is not None:
        logger.info("Initializing local SQLite database schema...")
        Base.metadata.create_all(bind=engine)
        migrate_store_country_defaults(engine)
        migrate_product_pricing_columns(engine)
        cleanup_store_invoice_links(engine)
        backfill_missing_synthetic_mobiles(engine)
        migrate_auth_schema(engine)
    else:
        logger.info("Catalyst Data Store active; skipping SQLite schema bootstrap.")

    logger.info("Initializing storage backend (%s)...", settings.storage_backend)
    storage = get_storage_service()
    if hasattr(storage, "_ensure_dirs"):
        storage._ensure_dirs()

    logger.info("Startup complete. System ready.")
    try:
        yield
    finally:
        logger.info("Shutting down %s...", settings.app_name)
        if engine is not None:
            engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    docs_enabled = settings.api_docs_enabled

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Backend API for Supplier Tax Invoice to Excel Automation on Zoho Catalyst",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def catalyst_request_context_middleware(request: Request, call_next):
        token = None
        if has_catalyst_request_headers(request):
            try:
                catalyst_app = initialize_catalyst_app_from_request(request, scope="admin")
                token = bind_catalyst_app(catalyst_app)
            except Exception as exc:
                logger.warning("Failed to bind Catalyst request headers: %s", type(exc).__name__)
        try:
            return await call_next(request)
        finally:
            if token is not None:
                reset_catalyst_app(token)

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

    # Configure CORS unless Catalyst Authorized Domains handles CORS headers at the gateway
    if not settings.catalyst_gateway_cors:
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
    # Internal Catalyst Job Scheduling worker endpoints (protected by X-Catalyst-Job-Secret)
    app.include_router(internal_jobs_router, prefix="/api")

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
            "platform": settings.app_platform,
            "health": "/api/health",
        }
        if docs_enabled:
            payload["docs"] = "/docs"
        return payload

    # Optional static fallback mount if frontend/dist is bundled
    dist_dir = Path("frontend/dist")
    if dist_dir.is_dir():
        app.mount("/app", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
