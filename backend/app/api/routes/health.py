from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.database import open_db_session
from backend.app.orm_compat import text
from backend.app.schemas.health import HealthResponse, StorageHealthInfo
from backend.app.services.storage import get_storage_service

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="System Health & Infrastructure Check")
def check_health(request: Request):
    settings = get_settings()

    # 1. Check Database Connectivity (SQLite or Catalyst Data Store)
    db_status = "connected"
    db = None
    try:
        db = open_db_session(request=request)
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"error: {type(e).__name__}"
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass

    # 2. Check Storage Subsystem (without leaking credentials or internal paths)
    storage_initialized = False
    storage_location = None
    try:
        storage_service = get_storage_service()
        storage_initialized, storage_location = storage_service.check_health()
    except Exception:
        storage_initialized = False

    overall_status = "healthy" if db_status == "connected" and storage_initialized else "degraded"

    response_data = HealthResponse(
        status=overall_status,
        database=db_status,
        storage=StorageHealthInfo(
            backend=settings.storage_backend,
            initialized=storage_initialized,
            base_dir=storage_location,
        ),
        version=settings.app_version,
    )

    status_code = status.HTTP_200_OK if overall_status == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=status_code, content=response_data.model_dump(mode="json"))
