import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, List, Optional
from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


def parse_origin_list(raw: Any) -> List[str]:
    """Parse CORS origin list from JSON array or comma-separated string."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(item).strip().rstrip("/") for item in raw if str(item).strip()]
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        if text.startswith("["):
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
        return [part.strip().rstrip("/") for part in text.split(",") if part.strip()]
    raise ValueError("CORS origins must be a JSON array or comma-separated URL list.")


class Settings(BaseSettings):
    app_name: str = "Supplier Invoice to Excel Automation"
    app_version: str = "0.2.0-catalyst"
    environment: str = "development"
    app_env: Optional[str] = None
    app_platform: str = "local"  # 'local' | 'catalyst'
    log_level: str = "INFO"
    enable_api_docs: Optional[bool] = None

    # Server configuration (Catalyst AppSail injects X_ZOHO_CATALYST_LISTEN_PORT)
    host: str = "0.0.0.0"
    port: int = Field(
        default=8000,
        validation_alias=AliasChoices("X_ZOHO_CATALYST_LISTEN_PORT", "PORT", "port"),
    )
    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:4800",
        "http://127.0.0.1:4800",
    ]
    cors_allowed_origins: Optional[str] = None
    catalyst_gateway_cors: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "GATEWAY_CORS_MANAGED",
            "ZOHO_GATEWAY_CORS",
            "CATALYST_GATEWAY_CORS",
            "catalyst_gateway_cors",
        ),
    )  # Set true when Catalyst Authorized Domains injects CORS headers

    # Database configuration
    # 'sqlite' is strictly for local dev/tests; 'catalyst_datastore' is used on Zoho Catalyst.
    db_backend: str = "sqlite"
    database_url: str = Field(
        default="sqlite:///./data/app.db",
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )

    # Storage configuration
    # Supports 'local' (filesystem for dev/tests) and 'catalyst_stratus' (Zoho Catalyst Stratus)
    storage_backend: str = "local"
    local_storage_dir: str = "./data/storage"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB default limit

    # Catalyst Stratus & Project Configuration
    # Accepts plain / ZOHO_* aliases because Catalyst AppSail restricts user env var keys containing 'CATALYST'.
    catalyst_stratus_bucket: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "STRATUS_BUCKET_NAME",
            "ZOHO_STRATUS_BUCKET",
            "CATALYST_STRATUS_BUCKET",
            "catalyst_stratus_bucket",
        ),
    )
    catalyst_project_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("CATALYST_PROJECT_ID", "ZOHO_PROJECT_ID", "catalyst_project_id"),
    )
    catalyst_org_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("X_ZOHO_CATALYST_ORG_ID", "ZOHO_ORG_ID", "CATALYST_ORG_ID", "catalyst_org_id"),
    )
    catalyst_environment: str = Field(
        default="Development",
        validation_alias=AliasChoices(
            "X_ZOHO_CATALYST_ENVIRONMENT",
            "CATALYST_USER_ENVIRONMENT",
            "ZOHO_ENVIRONMENT",
            "CATALYST_ENVIRONMENT",
            "catalyst_environment",
        ),
    )
    catalyst_ocr_jobpool_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "OCR_JOBPOOL_ID",
            "ZOHO_OCR_JOBPOOL_ID",
            "CATALYST_OCR_JOBPOOL_ID",
            "catalyst_ocr_jobpool_id",
        ),
    )
    catalyst_ocr_appsail_target_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "OCR_APPSAIL_TARGET_ID",
            "ZOHO_OCR_APPSAIL_TARGET_ID",
            "CATALYST_OCR_APPSAIL_TARGET_ID",
            "catalyst_ocr_appsail_target_id",
        ),
    )
    catalyst_ocr_job_secret: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "INTERNAL_JOB_SECRET",
            "ZOHO_INTERNAL_JOB_SECRET",
            "CATALYST_OCR_JOB_SECRET",
            "catalyst_ocr_job_secret",
        ),
    )
    catalyst_ocr_async_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "OCR_ASYNC_ENABLED",
            "ZOHO_OCR_ASYNC_ENABLED",
            "CATALYST_OCR_ASYNC_ENABLED",
            "catalyst_ocr_async_enabled",
        ),
    )

    # OCR reliability & durable async lease controls
    ocr_page_timeout_seconds: int = 30
    ocr_max_concurrency: int = 2
    ocr_callback_wait_seconds: float = 20.0
    ocr_job_stale_seconds: int = 120
    ocr_job_max_attempts: int = 3

    # Legacy optional S3/R2 fields kept only for offline migration utility scripts
    r2_account_id: Optional[str] = None
    r2_access_key_id: Optional[str] = None
    r2_secret_access_key: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_endpoint_url: Optional[str] = None
    r2_region: str = "auto"

    # Synthetic mobile placeholder configuration (disabled until client configures approved range)
    synthetic_mobile_prefixes: str = "1,2,3,4,5"
    synthetic_mobile_start: Optional[str] = None
    synthetic_mobile_end: Optional[str] = None

    # Authentication & Session Security
    auth_enabled: bool = True
    auth_secret_key: Optional[str] = None
    session_cookie_name: str = "invoice_session"
    csrf_cookie_name: str = "invoice_csrf"
    session_ttl_minutes: int = 480  # 8 hours
    session_cookie_secure: Optional[bool] = None
    session_cookie_samesite: str = "lax"
    auth_cookie_secure: Optional[bool] = None
    auth_cookie_samesite: Optional[str] = None
    auth_cookie_domain: Optional[str] = None
    csrf_enabled: bool = True
    login_rate_limit_max_attempts: int = 5
    login_rate_limit_window_seconds: int = 300
    password_reset_token_ttl_minutes: int = 30

    @model_validator(mode="after")
    def _sync_env_aliases(self) -> "Settings":
        if self.app_env and self.app_env.strip():
            self.environment = self.app_env.strip()

        # Auto-detect Catalyst AppSail runtime when platform env vars are injected
        if (
            self.app_platform == "local"
            and (os.getenv("X_ZOHO_CATALYST_RESOURCE_ID") or os.getenv("X_ZOHO_CATALYST_LISTEN_PORT"))
        ):
            self.app_platform = "catalyst"

        if self.cors_allowed_origins is not None and self.cors_allowed_origins.strip():
            self.cors_origins = parse_origin_list(self.cors_allowed_origins)
        if self.auth_cookie_secure is not None and self.session_cookie_secure is None:
            self.session_cookie_secure = self.auth_cookie_secure
        if self.auth_cookie_samesite and self.auth_cookie_samesite.strip():
            self.session_cookie_samesite = self.auth_cookie_samesite.strip()
        return self

    @property
    def is_production(self) -> bool:
        return (self.environment or "").strip().lower() == "production"

    @property
    def is_catalyst_platform(self) -> bool:
        return (self.app_platform or "").strip().lower() == "catalyst"

    @property
    def effective_db_backend(self) -> str:
        raw = (self.db_backend or "").strip().lower()
        if raw:
            return raw
        return "catalyst_datastore" if self.is_catalyst_platform else "sqlite"

    @property
    def api_docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return bool(self.enable_api_docs)
        return not self.is_production

    @property
    def effective_cors_origins(self) -> List[str]:
        if self.cors_allowed_origins is not None and self.cors_allowed_origins.strip():
            return parse_origin_list(self.cors_allowed_origins)
        return list(self.cors_origins)

    @property
    def effective_cookie_secure(self) -> bool:
        """Use Secure cookies automatically in production unless explicitly overridden."""
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.is_production

    @property
    def effective_cookie_samesite(self) -> str:
        raw = self.auth_cookie_samesite or self.session_cookie_samesite or "lax"
        val = raw.strip().lower()
        return val if val in {"lax", "strict", "none"} else "lax"

    @property
    def effective_cookie_domain(self) -> Optional[str]:
        """Return configured cookie domain when explicitly provided, or None for host-only cookies."""
        raw = (self.auth_cookie_domain or "").strip().lower()
        return raw or None

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached settings instance so environment and .env changes take effect."""
    get_settings.cache_clear()


class ConfigurationError(RuntimeError):
    """Raised when required production configuration is missing or unsafe."""


def validate_production_database_url(settings: Settings) -> None:
    """Enforce Catalyst Data Store in production; forbid SQLite fallback in production."""
    if not settings.is_production:
        return

    db_backend = settings.effective_db_backend
    if db_backend == "catalyst_datastore":
        return

    if db_backend == "sqlite":
        raise ConfigurationError(
            "SQLite is forbidden in production. Configure DB_BACKEND=catalyst_datastore."
        )

    raise ConfigurationError(
        f"Unsupported production DB_BACKEND '{db_backend}'. Expected 'catalyst_datastore'."
    )


def validate_production_config(settings: Optional[Settings] = None) -> None:
    """Validate mandatory security, database, storage, and CORS configuration for production."""
    cfg = settings or get_settings()
    if not cfg.is_production:
        return

    validate_production_database_url(cfg)

    from backend.app.services.auth_service import validate_startup_auth_config
    validate_startup_auth_config(cfg)

    backend = (cfg.storage_backend or "").strip().lower()
    if backend != "catalyst_stratus":
        raise ConfigurationError(
            "STORAGE_BACKEND must be 'catalyst_stratus' in production (local ephemeral disk storage is disabled)."
        )
    if not (cfg.catalyst_stratus_bucket or "").strip():
        raise ConfigurationError(
            "CATALYST_STRATUS_BUCKET is required when STORAGE_BACKEND=catalyst_stratus."
        )

    cors_explicit = (
        "cors_origins" in cfg.model_fields_set
        or "cors_allowed_origins" in cfg.model_fields_set
    )
    origins = cfg.effective_cors_origins
    if not cors_explicit or not origins:
        raise ConfigurationError(
            "CORS_ALLOWED_ORIGINS (or CORS_ORIGINS) must be explicitly configured in production."
        )
    if any(origin == "*" for origin in origins):
        raise ConfigurationError(
            "Wildcard '*' in CORS_ALLOWED_ORIGINS is forbidden when credentials are enabled."
        )

    if cfg.effective_cookie_samesite == "none" and not cfg.effective_cookie_secure:
        raise ConfigurationError(
            "AUTH_COOKIE_SECURE must be true when AUTH_COOKIE_SAMESITE=none."
        )

    cookie_domain = cfg.effective_cookie_domain
    if cookie_domain:
        if (
            "://" in cookie_domain
            or "/" in cookie_domain
            or ":" in cookie_domain
            or any(ch.isspace() for ch in cookie_domain)
        ):
            raise ConfigurationError(
                "AUTH_COOKIE_DOMAIN must be a hostname or leading-dot parent domain without scheme, port, or path."
            )
        bare_domain = cookie_domain.lstrip(".")
        public_suffixes = {
            "localhost",
            "vercel.app",
            "onrender.com",
            "onslate.com",
            "onslate.in",
            "onslate.eu",
            "onslate.au",
            "onslate.ca",
            "catalystappsail.com",
            "catalystappsail.in",
            "catalystappsail.eu",
            "catalystappsail.au",
            "catalystappsail.ca",
        }
        if bare_domain in public_suffixes or "." not in bare_domain:
            raise ConfigurationError(
                "AUTH_COOKIE_DOMAIN cannot target localhost or a public suffix such as onslate.in, catalystappsail.in, vercel.app, or onrender.com."
            )
        from urllib.parse import urlparse

        origin_hosts = {urlparse(origin).hostname or "" for origin in origins}
        if not any(h == bare_domain or h.endswith(f".{bare_domain}") for h in origin_hosts):
            raise ConfigurationError(
                "AUTH_COOKIE_DOMAIN must share a parent domain with CORS_ALLOWED_ORIGINS (leave empty for separate *.onslate.in / *.catalystappsail.in origins with AUTH_COOKIE_SAMESITE=none)."
            )

    raw_samesite = (cfg.auth_cookie_samesite or cfg.session_cookie_samesite or "lax").strip().lower()
    if raw_samesite not in {"lax", "strict", "none"}:
        raise ConfigurationError(
            "AUTH_COOKIE_SAMESITE must be one of: lax, strict, none."
        )
