from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    app_name: str = "Supplier Invoice to Excel Automation"
    app_version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    # Server configuration
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # Database configuration
    # Compatible with SQLite (local) and PostgreSQL (future cloud deployment)
    database_url: str = "sqlite:///./data/app.db"

    # Storage configuration
    # Supports 'local' (filesystem) and can be extended to 's3' or other cloud providers
    storage_backend: str = "local"
    local_storage_dir: str = "./data/storage"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB default limit

    # Synthetic mobile placeholder configuration (disabled until client configures approved range)
    synthetic_mobile_prefixes: str = "1,2,3,4,5"
    synthetic_mobile_start: Optional[str] = None
    synthetic_mobile_end: Optional[str] = None

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached settings instance so environment and .env changes take effect."""
    get_settings.cache_clear()


