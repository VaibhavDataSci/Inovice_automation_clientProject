import json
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
    app_version: str = "0.1.0"
    environment: str = "development"
    app_env: Optional[str] = None
    log_level: str = "INFO"
    enable_api_docs: Optional[bool] = None

    # Server configuration
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    cors_allowed_origins: Optional[str] = None

    # Database configuration
    # SQLite is strictly for local dev/tests; production enforces PostgreSQL.
    database_url: str = Field(
        default="sqlite:///./data/app.db",
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )

    # Storage configuration
    # Supports 'local' (filesystem) and 'r2' (Cloudflare R2 S3-compatible object storage)
    storage_backend: str = "local"
    local_storage_dir: str = "./data/storage"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB default limit

    # OCR reliability controls
    ocr_page_timeout_seconds: int = 30
    ocr_max_concurrency: int = 2

    # Cloudflare R2 / S3-compatible object storage configuration (used when STORAGE_BACKEND=r2)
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
        # Track whether DATABASE_URL was explicitly supplied beyond default
        if self.app_env and self.app_env.strip():
            self.environment = self.app_env.strip()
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
        extra="ignore"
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
    """Enforce PostgreSQL in production; forbid missing DATABASE_URL or SQLite fallback."""
    if not settings.is_production:
        return

    raw_url = (settings.database_url or "").strip()
    explicitly_set = "database_url" in settings.model_fields_set or not raw_url.startswith("sqlite")
    if not explicitly_set or not raw_url:
        raise ConfigurationError(
            "DATABASE_URL is required in production (SQLite fallback is disabled)."
        )

    lower = raw_url.lower()
    if lower.startswith("sqlite"):
        raise ConfigurationError(
            "SQLite DATABASE_URL is forbidden in production. Configure a PostgreSQL DATABASE_URL."
        )
    if not (
        lower.startswith("postgres://")
        or lower.startswith("postgresql://")
        or lower.startswith("postgresql+psycopg://")
    ):
        raise ConfigurationError(
            "Unsupported production DATABASE_URL scheme. Expected PostgreSQL (postgresql:// or postgresql+psycopg://)."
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
    if backend not in {"r2", "s3"}:
        raise ConfigurationError(
            "STORAGE_BACKEND must be 'r2' in production (local ephemeral disk storage is disabled)."
        )
    from backend.app.services.storage import S3StorageService
    S3StorageService.from_settings(cfg)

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
        if bare_domain in {"localhost", "vercel.app", "onrender.com"} or "." not in bare_domain:
            raise ConfigurationError(
                "AUTH_COOKIE_DOMAIN cannot target localhost or a public suffix such as vercel.app or onrender.com."
            )
        from urllib.parse import urlparse

        origin_hosts = {urlparse(origin).hostname or "" for origin in origins}
        if not any(h == bare_domain or h.endswith(f".{bare_domain}") for h in origin_hosts):
            raise ConfigurationError(
                "AUTH_COOKIE_DOMAIN must share a parent domain with CORS_ALLOWED_ORIGINS (leave empty for separate *.vercel.app / *.onrender.com origins with AUTH_COOKIE_SAMESITE=none)."
            )

    raw_samesite = (cfg.auth_cookie_samesite or cfg.session_cookie_samesite or "lax").strip().lower()
    if raw_samesite not in {"lax", "strict", "none"}:
        raise ConfigurationError(
            "AUTH_COOKIE_SAMESITE must be one of: lax, strict, none."
        )


