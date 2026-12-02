"""Phase 5 tests: cross-origin cookies, AUTH_COOKIE_DOMAIN, CORS, CSRF, Blob file streaming, and log hygiene."""
from __future__ import annotations

import io
import logging
from http.cookies import SimpleCookie
import openpyxl
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.config import ConfigurationError, Settings, get_settings, validate_production_config
from backend.app.database import get_db
from backend.app.models.invoice import Invoice
from backend.app.models.product_row import ProductRow
from backend.app.models.store import Store, StoreInvoiceLink
from backend.app.services.auth_service import create_user, set_user_active_status, change_password
from backend.app.services.ocr.base import ExtractedStoreData
from backend.app.services.store_repository import StoreRepository


def _extract_cookie_value(set_cookie_headers: list[str], name: str) -> str:
    jar = SimpleCookie()
    for hdr in set_cookie_headers:
        jar.load(hdr)
    assert name in jar, f"Missing cookie {name} in {set_cookie_headers}"
    return jar[name].value


class TestCrossOriginCookieAndCORSConfig:
    def test_auth_cookie_domain_applied_on_login_me_and_logout(
        self, unauth_client: TestClient, test_db_session, monkeypatch
    ):
        settings = get_settings()
        monkeypatch.setattr(settings, "auth_cookie_domain", ".example.com")
        monkeypatch.setattr(settings, "auth_cookie_samesite", "lax")
        monkeypatch.setattr(settings, "auth_cookie_secure", True)

        create_user(
            test_db_session,
            email="sub@example.com",
            full_name="Subdomain User",
            password="StrongPassword!99",
            role="CLIENT",
        )

        # Simulate browser talking to https://api.example.com
        with TestClient(unauth_client.app, base_url="https://api.example.com") as domain_client:
            r_login = domain_client.post(
                "/api/auth/login",
                json={"email": "sub@example.com", "password": "StrongPassword!99"},
            )
            assert r_login.status_code == 200
            login_cookies = r_login.headers.get_list("set-cookie")
            assert any("domain=.example.com" in c.lower() and "httponly" in c.lower() for c in login_cookies)
            assert any(c.startswith("invoice_csrf=") and "domain=.example.com" in c.lower() for c in login_cookies)

            csrf_token = _extract_cookie_value(login_cookies, "invoice_csrf")
            assert csrf_token == r_login.json()["csrf_token"]

            r_me = domain_client.get("/api/auth/me")
            assert r_me.status_code == 200
            assert any("domain=.example.com" in c.lower() for c in r_me.headers.get_list("set-cookie"))

            r_logout = domain_client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
            assert r_logout.status_code == 200
            assert any("domain=.example.com" in c.lower() for c in r_logout.headers.get_list("set-cookie"))

    def test_incompatible_cookie_domain_and_samesite_rejected_in_production(self):
        base = dict(
            _env_file=None,
            app_env="production",
            database_url="postgresql://u:p@pg:5432/db",
            storage_backend="r2",
            r2_account_id="acct123",
            r2_bucket_name="bkt123",
            r2_access_key_id="key123",
            r2_secret_access_key="sec123",
            auth_secret_key="0123456789abcdef0123456789abcdef0123456789abcdef",
            cors_allowed_origins="https://app.example.com",
        )

        # Public suffix domains rejected
        with pytest.raises(ConfigurationError, match="public suffix"):
            validate_production_config(Settings(**base, auth_cookie_domain=".onrender.com"))

        with pytest.raises(ConfigurationError, match="public suffix"):
            validate_production_config(Settings(**base, auth_cookie_domain=".vercel.app"))

        # Scheme / port in cookie domain rejected
        with pytest.raises(ConfigurationError, match="hostname"):
            validate_production_config(Settings(**base, auth_cookie_domain="https://example.com"))

        # Mismatched parent domain against CORS_ALLOWED_ORIGINS rejected
        with pytest.raises(ConfigurationError, match="share a parent domain"):
            validate_production_config(Settings(**base, auth_cookie_domain=".otherdomain.com"))

        # Invalid SameSite value rejected
        with pytest.raises(ConfigurationError, match="AUTH_COOKIE_SAMESITE"):
            validate_production_config(Settings(**base, auth_cookie_samesite="invalid_mode"))

        # SameSite=none without Secure=true rejected
        with pytest.raises(ConfigurationError, match="AUTH_COOKIE_SECURE"):
            validate_production_config(Settings(**base, auth_cookie_samesite="none", auth_cookie_secure=False))

        # Valid parent domain + CORS subdomain accepted
        validate_production_config(Settings(**base, auth_cookie_domain=".example.com", auth_cookie_samesite="lax"))

        # Valid separate staging domains (empty domain + SameSite=none + Secure=true) accepted
        staging_cfg = dict(base)
        staging_cfg["cors_allowed_origins"] = "https://invoice-ui.vercel.app"
        validate_production_config(Settings(**staging_cfg, auth_cookie_domain="", auth_cookie_samesite="none", auth_cookie_secure=True))

    def test_credentialed_cors_and_cross_origin_pdf_product_store_downloads(
        self, test_db_session, test_storage, monkeypatch
    ):
        from backend.app import main as main_mod
        from backend.app.api.dependencies import auth as auth_dep_mod
        from backend.app.api.routes import auth as auth_route_mod
        from backend.app.api.routes import export as export_route_mod
        from backend.app.api.routes import invoices as inv_route_mod
        from backend.app.api.routes import store_export as store_exp_route_mod
        from backend.app.services import auth_service as auth_svc_mod

        cors_cfg = Settings(
            _env_file=None,
            environment="development",
            cors_allowed_origins="https://app.example.com",
            auth_secret_key="0123456789abcdef0123456789abcdef0123456789abcdef",
            auth_cookie_domain=".example.com",
            auth_cookie_samesite="lax",
            auth_cookie_secure=True,
        )
        for mod in (main_mod, auth_dep_mod, auth_route_mod, auth_svc_mod):
            monkeypatch.setattr(mod, "get_settings", lambda: cors_cfg)
        for mod in (inv_route_mod, export_route_mod, store_exp_route_mod):
            monkeypatch.setattr(mod, "get_storage_service", lambda: test_storage)

        cors_app = main_mod.create_app()
        cors_app.dependency_overrides[get_db] = lambda: test_db_session

        with TestClient(cors_app, base_url="https://api.example.com") as api_client:
            # 1. Credentialed preflight OPTIONS checks allowed origin vs disallowed origin
            preflight_ok = api_client.options(
                "/api/auth/login",
                headers={
                    "Origin": "https://app.example.com",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
                },
            )
            assert preflight_ok.status_code == 200
            assert preflight_ok.headers.get("access-control-allow-origin") == "https://app.example.com"
            assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

            preflight_bad = api_client.options(
                "/api/auth/login",
                headers={
                    "Origin": "https://evil.attacker.com",
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert preflight_bad.headers.get("access-control-allow-origin") is None

            # 2. Authenticate across origins and verify cookies + CSRF
            create_user(
                test_db_session,
                email="cors@example.com",
                full_name="CORS Tester",
                password="CorsPassword!123",
                role="CLIENT",
            )
            r_login = api_client.post(
                "/api/auth/login",
                json={"email": "cors@example.com", "password": "CorsPassword!123"},
                headers={"Origin": "https://app.example.com"},
            )
            assert r_login.status_code == 200
            assert r_login.headers.get("access-control-allow-origin") == "https://app.example.com"
            assert r_login.headers.get("access-control-allow-credentials") == "true"
            csrf = r_login.json()["csrf_token"]

            # 3. Missing CSRF rejected on cross-origin unsafe request
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((40, 40), "Sample Tax Invoice")
            pdf_bytes = doc.tobytes()
            doc.close()

            r_no_csrf = api_client.post(
                "/api/invoices/upload",
                files={"files": ("cross.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
                headers={"Origin": "https://app.example.com"},
            )
            assert r_no_csrf.status_code == 403

            # 4. Upload PDF with CSRF -> stream PDF -> download product & store xlsx exports
            r_up = api_client.post(
                "/api/invoices/upload",
                files={"files": ("cross.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
                headers={"Origin": "https://app.example.com", "X-CSRF-Token": csrf},
            )
            assert r_up.status_code == 200
            inv_id = r_up.json()["items"][0]["invoice"]["id"]

            r_pdf = api_client.get(
                f"/api/invoices/{inv_id}/file",
                headers={"Origin": "https://app.example.com"},
            )
            assert r_pdf.status_code == 200
            assert r_pdf.headers.get("access-control-allow-origin") == "https://app.example.com"
            assert r_pdf.headers.get("access-control-allow-credentials") == "true"
            assert "content-disposition" in (r_pdf.headers.get("access-control-expose-headers") or "").lower()
            assert r_pdf.content.startswith(b"%PDF-")

            # Seed approved ProductRow and approved Store for export download verification
            row = ProductRow(
                invoice_id=inv_id,
                page_number=1,
                line_number=1,
                type="Product",
                product_name="Demo Board",
                hsn_sac="48239019",
                raw_quantity=2.0,
                unit="PCS",
                raw_taxable_amount=1000.0,
                gst_rate=18.0,
                purchase_price=590.0,
                sale_price=708.0,
                brand="Greenlam",
                group_name="Laminates",
                is_approved=True,
                review_status="approved",
            )
            store = Store(
                full_name="Cross Origin Timber Co",
                address="12 Industrial Road",
                city="Chennai",
                state="Tamil Nadu",
                country="India",
                country_source="defaulted",
                gstin="33ABCDE1234F1Z5",
                mobile_no="9876543210",
                mobile_source="manual",
                default_document_no="INV-99",
                default_document_type="Tax Invoice",
                review_status="approved",
                duplicate_status="unique",
                is_active=True,
            )
            test_db_session.add_all([row, store])
            test_db_session.flush()
            test_db_session.add(
                StoreInvoiceLink(
                    store_id=store.id,
                    invoice_id=inv_id,
                    invoice_number="INV-99",
                    document_type="Tax Invoice",
                    is_primary=True,
                )
            )
            test_db_session.commit()

            r_p_exp = api_client.post(
                "/api/export/generate",
                json={"invoice_ids": [inv_id]},
                headers={"Origin": "https://app.example.com", "X-CSRF-Token": csrf},
            )
            assert r_p_exp.status_code == 201
            r_p_dl = api_client.get(
                r_p_exp.json()["download_url"],
                headers={"Origin": "https://app.example.com"},
            )
            assert r_p_dl.status_code == 200
            assert r_p_dl.headers.get("access-control-allow-origin") == "https://app.example.com"
            wb_p = openpyxl.load_workbook(io.BytesIO(r_p_dl.content))
            assert "Item Import" in wb_p.sheetnames

            r_s_exp = api_client.post(
                "/api/export/stores/generate",
                json={"store_ids": [store.id]},
                headers={"Origin": "https://app.example.com", "X-CSRF-Token": csrf},
            )
            assert r_s_exp.status_code == 201
            r_s_dl = api_client.get(
                r_s_exp.json()["download_url"],
                headers={"Origin": "https://app.example.com"},
            )
            assert r_s_dl.status_code == 200
            assert r_s_dl.headers.get("access-control-allow-origin") == "https://app.example.com"
            wb_s = openpyxl.load_workbook(io.BytesIO(r_s_dl.content))
            assert "Client Import" in wb_s.sheetnames

            # 5. Logout revokes session -> subsequent PDF/Excel download blocked with 401
            r_out = api_client.post(
                "/api/auth/logout",
                headers={"Origin": "https://app.example.com", "X-CSRF-Token": csrf},
            )
            assert r_out.status_code == 200
            assert api_client.get(f"/api/invoices/{inv_id}/file").status_code == 401
            assert api_client.get(r_p_exp.json()["download_url"]).status_code == 401
            assert api_client.get(r_s_exp.json()["download_url"]).status_code == 401


class TestLogHygiene:
    def test_sensitive_customer_and_user_pii_not_emitted_in_logs(self, test_db_session, caplog):
        caplog.set_level(logging.INFO)

        u = create_user(
            test_db_session,
            email="secret_operator@clientcorp.com",
            full_name="Secret Operator",
            password="SecurePass!1234",
            role="CLIENT",
        )
        admin = create_user(
            test_db_session,
            email="secret_admin@clientcorp.com",
            full_name="Secret Admin",
            password="SecurePass!5678",
            role="ADMIN",
        )
        change_password(
            test_db_session,
            user=u,
            current_password="SecurePass!1234",
            new_password="NewSecurePass!1234",
        )
        set_user_active_status(
            test_db_session,
            target_user_id=u.id,
            is_active=False,
            acting_user_id=admin.id,
        )

        inv = Invoice(
            id="inv-log-hygiene",
            filename="sample.pdf",
            file_path="pdfs/sample.pdf",
            page_count=1,
            processing_status="uploaded",
        )
        test_db_session.add(inv)
        test_db_session.flush()

        repo = StoreRepository(test_db_session)
        repo.upsert_from_extraction(
            ExtractedStoreData(
                full_name="Confidential Supplier Ltd",
                gstin="33ZZZPP9999K1Z1",
                document_no="CONF-INV-888",
            ),
            inv.id,
        )
        test_db_session.commit()

        joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
        assert "secret_operator@clientcorp.com" not in joined_logs
        assert "secret_admin@clientcorp.com" not in joined_logs
        assert "Confidential Supplier Ltd" not in joined_logs
        assert "33ZZZPP9999K1Z1" not in joined_logs
        assert "CONF-INV-888" not in joined_logs
