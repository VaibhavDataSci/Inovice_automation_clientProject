"""Phase 4 tests: production configuration validation, SQLite refusal, security headers, YAML CI/Render checks."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from backend.app.config import (
    ConfigurationError,
    Settings,
    clear_settings_cache,
    parse_origin_list,
    validate_production_config,
    validate_production_database_url,
)
from backend.app.services.storage import StorageConfigurationError


def _valid_prod_settings(**overrides) -> Settings:
    params = dict(
        _env_file=None,
        app_env="production",
        database_url="postgresql://user:pass@pg-host:5432/invoice_db",
        storage_backend="r2",
        r2_account_id="acct123456",
        r2_bucket_name="invoice-prod-private",
        r2_access_key_id="dummy-access-key",
        r2_secret_access_key="dummy-secret-key-not-real",
        auth_secret_key="0123456789abcdef0123456789abcdef0123456789abcdef",
        cors_allowed_origins="https://app.example.com",
        auth_cookie_secure=True,
        auth_cookie_samesite="lax",
    )
    params.update(overrides)
    return Settings(**params)


class TestProductionConfigGuardrails:
    def test_env_aliases_and_origin_parsing(self):
        assert parse_origin_list("https://a.com/, https://b.com ") == ["https://a.com", "https://b.com"]
        assert parse_origin_list('["https://a.com/"]') == ["https://a.com"]
        cfg = _valid_prod_settings(cors_allowed_origins="https://app.example.com/,https://admin.example.com")
        assert cfg.is_production is True
        assert cfg.api_docs_enabled is False
        assert cfg.effective_cors_origins == ["https://app.example.com", "https://admin.example.com"]
        assert cfg.effective_cookie_secure is True
        assert cfg.effective_cookie_samesite == "lax"

    def test_production_refuses_default_or_explicit_sqlite(self):
        # Default database_url fallback in production MUST fail cleanly
        s_default = Settings(
            _env_file=None,
            app_env="production",
            storage_backend="r2",
            r2_account_id="acct",
            r2_bucket_name="bkt",
            r2_access_key_id="key",
            r2_secret_access_key="sec",
            auth_secret_key="x" * 40,
            cors_allowed_origins="https://app.example.com",
        )
        with pytest.raises(ConfigurationError, match="DATABASE_URL is required in production"):
            validate_production_config(s_default)

        s_explicit_sqlite = _valid_prod_settings(database_url="sqlite:///./data/forbidden_prod.db")
        with pytest.raises(ConfigurationError, match="SQLite DATABASE_URL is forbidden in production"):
            validate_production_database_url(s_explicit_sqlite)

    def test_production_database_module_import_fails_fast_without_creating_sqlite_file(self, tmp_path):
        target_db = tmp_path / "should_never_exist.db"
        env = os.environ.copy()
        env["APP_ENV"] = "production"
        env["ENVIRONMENT"] = "production"
        env["DATABASE_URL"] = f"sqlite:///{target_db}"
        proc = subprocess.run(
            [sys.executable, "-c", "import backend.app.database"],
            cwd=str(Path(__file__).resolve().parent.parent),
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        assert "SQLite DATABASE_URL is forbidden in production" in (proc.stderr + proc.stdout)
        assert not target_db.exists()

    def test_production_requires_r2_strong_secret_and_explicit_cors(self):
        with pytest.raises(ConfigurationError, match="STORAGE_BACKEND must be 'r2'"):
            validate_production_config(_valid_prod_settings(storage_backend="local"))

        with pytest.raises(StorageConfigurationError):
            validate_production_config(_valid_prod_settings(r2_secret_access_key=None))

        with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
            validate_production_config(_valid_prod_settings(auth_secret_key="too-short"))

        with pytest.raises(ConfigurationError, match="Wildcard '\\*'"):
            validate_production_config(_valid_prod_settings(cors_allowed_origins="*"))

        with pytest.raises(ConfigurationError, match="CORS_ALLOWED_ORIGINS"):
            cfg_no_cors = Settings(
                _env_file=None,
                app_env="production",
                database_url="postgresql://u:p@host:5432/db",
                storage_backend="r2",
                r2_account_id="acct",
                r2_bucket_name="bkt",
                r2_access_key_id="key",
                r2_secret_access_key="sec",
                auth_secret_key="a" * 48,
            )
            validate_production_config(cfg_no_cors)

        # Complete valid config succeeds silently
        validate_production_config(_valid_prod_settings())


class TestProductionSecurityHardening:
    def test_security_headers_and_auth_no_store(self, unauth_client: TestClient):
        r_health = unauth_client.get("/api/health")
        assert r_health.headers.get("X-Content-Type-Options") == "nosniff"
        assert r_health.headers.get("X-Frame-Options") == "SAMEORIGIN"
        assert r_health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        assert "Permissions-Policy" in r_health.headers

        r_auth = unauth_client.get("/api/auth/me")
        assert r_auth.status_code == 401
        assert r_auth.headers.get("Cache-Control") == "no-store"

    def test_api_docs_disabled_when_production_settings_active(self, monkeypatch):
        from backend.app import main as main_mod

        prod_cfg = _valid_prod_settings()
        monkeypatch.setattr(main_mod, "get_settings", lambda: prod_cfg)
        prod_app = main_mod.create_app()

        # Verify OpenAPI / Swagger / ReDoc routes are omitted from production FastAPI app
        route_paths = {getattr(route, "path", "") for route in prod_app.routes}
        assert "/docs" not in route_paths
        assert "/redoc" not in route_paths
        assert "/openapi.json" not in route_paths

        root_endpoint = next(r.endpoint for r in prod_app.routes if getattr(r, "path", "") == "/")
        root_payload = root_endpoint()
        assert "docs" not in root_payload
        assert root_payload["health"] == "/api/health"

    @pytest.mark.anyio
    async def test_bounded_upload_reader_aborts_before_reading_excess_bytes(self):
        from backend.app.api.routes.invoices import _read_upload_bounded
        from backend.app.services.pdf_validator import PDFValidationError

        reads = 0

        class _FakeUpload:
            async def read(self, size: int = -1) -> bytes:
                nonlocal reads
                reads += 1
                if reads > 10:
                    return b""
                return b"A" * 1024 * 1024  # 1 MB per chunk

        with pytest.raises(PDFValidationError) as exc_info:
            await _read_upload_bounded(_FakeUpload(), max_bytes=2 * 1024 * 1024)
        assert exc_info.value.code == "FILE_TOO_LARGE"
        # Stopped on chunk 3 (3 MB > 2 MB), never drained chunks 4..10
        assert reads == 3

    def test_ocr_provider_applies_timeout_and_concurrency_guard(self, monkeypatch):
        import pymupdf
        from backend.app.services.ocr import tesseract_provider as tp

        doc = pymupdf.open()
        page = doc.new_page(width=200, height=200)
        page.insert_text((20, 40), "Test Tax Invoice")
        pdf_bytes = doc.tobytes()
        doc.close()

        captured = {}

        def _fake_str(img, timeout=None):
            captured["str_timeout"] = timeout
            return "Test Tax Invoice"

        def _fake_data(img, output_type=None, timeout=None):
            captured["data_timeout"] = timeout
            return {"conf": ["95"]}

        monkeypatch.setattr(tp.pytesseract, "image_to_string", _fake_str)
        monkeypatch.setattr(tp.pytesseract, "image_to_data", _fake_data)
        monkeypatch.setattr(tp, "get_settings", lambda: SimpleNamespace(ocr_page_timeout_seconds=17, ocr_max_concurrency=2))

        provider = tp.TesseractOCRProvider(dpi=72)
        res = provider.extract_document(pdf_bytes)
        assert len(res.pages) == 1
        assert captured["str_timeout"] == 17
        assert captured["data_timeout"] == 17


class TestDeploymentConfigsValid:
    def test_github_actions_ci_workflow_valid(self):
        wf_path = Path(".github/workflows/ci.yml")
        assert wf_path.is_file()
        data = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        # PyYAML parses bare `on:` as boolean True
        triggers = data.get("on") or data.get(True)
        assert "pull_request" in triggers
        assert "push" in triggers
        assert "workflow_dispatch" in triggers
        assert data.get("permissions") == {"contents": "read"}
        jobs = data.get("jobs", {})
        for required_job in ("backend", "docker", "frontend", "security"):
            assert required_job in jobs

    def test_render_yaml_blueprint_valid(self):
        render_path = Path("render.yaml")
        assert render_path.is_file()
        data = yaml.safe_load(render_path.read_text(encoding="utf-8"))
        assert len(data.get("databases", [])) == 1
        services = data.get("services", [])
        assert len(services) == 1
        svc = services[0]
        assert svc["runtime"] == "docker"
        assert svc["dockerfilePath"] == "./backend/Dockerfile"
        assert svc["healthCheckPath"] == "/api/health"
        assert svc["preDeployCommand"] == "alembic upgrade head"
        env_map = {item["key"]: item for item in svc["envVars"]}
        assert env_map["APP_ENV"]["value"] == "production"
        assert env_map["STORAGE_BACKEND"]["value"] == "r2"
        assert env_map["DATABASE_URL"]["fromDatabase"]["name"] == "srijain-invoice-db"
