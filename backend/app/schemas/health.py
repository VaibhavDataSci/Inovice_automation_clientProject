from datetime import datetime, timezone
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field


class StorageHealthInfo(BaseModel):
    backend: str
    initialized: bool
    base_dir: Optional[str] = None


class HealthResponse(BaseModel):
    status: str = Field(default="healthy", description="Application health status")
    database: str = Field(description="Database connectivity status: 'connected' or 'error'")
    storage: StorageHealthInfo = Field(description="Storage subsystem status")
    version: str = Field(description="Application version")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

