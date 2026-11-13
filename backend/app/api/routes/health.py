from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.services.storage import get_storage_service, LocalStorageService
from backend.app.schemas.health import HealthResponse, StorageHealthInfo

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="System Health & Infrastructure Check")
def check_health(db: Session = Depends(get_db)):
    settings = get_settings()

    # 1. Check Database Connectivity
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"error: {str(e)}"

    # 2. Check Storage Subsystem
    storage_service = get_storage_service()
    storage_initialized = False
    storage_path = ""
    if isinstance(storage_service, LocalStorageService):
        storage_path = str(storage_service.base_dir)
        storage_initialized = storage_service.base_dir.exists() and (storage_service.base_dir / "pdfs").exists()

    overall_status = "healthy" if db_status == "connected" and storage_initialized else "degraded"

    response_data = HealthResponse(
        status=overall_status,
        database=db_status,
        storage=StorageHealthInfo(
            backend=settings.storage_backend,
            initialized=storage_initialized,
            base_dir=storage_path,
        ),
        version=settings.app_version,
    )

    status_code = status.HTTP_200_OK if overall_status == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=status_code, content=response_data.model_dump(mode="json"))

