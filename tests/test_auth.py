"""Comprehensive automated security & workflow tests for Client Authentication."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from backend.app.cli.create_admin import main as create_admin_cli_main
from backend.app.config import get_settings
from backend.app.database import migrate_auth_schema
from backend.app.main import app
from backend.app.models.auth import User, UserSession
from backend.app.models.invoice import Invoice
from backend.app.services.auth_service import (
    InitialAdminExistsError,
    PASSWORD_HASHER,
    create_initial_admin,
    create_user,
    get_signing_secret,
)


def _login(test_client: TestClient, email: str, password: str):
    return test_client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )


class TestPasswordHashingAndBootstrap:
    def test_password_hashed_with_argon2id(self, test_db_session):
        user = create_user(
            test_db_session,
            email="hashcheck@company.local",
            full_name="Hash Check",
            password="StrongPassword!123",
            role="CLIENT",
        )
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD_HASHER.verify(user.password_hash, "StrongPassword!123")

    def test_initial_admin_bootstrap_prevents_multiple_initial_admins(self, test_db_session):
        admin = create_initial_admin(
            test_db_session,
            email="admin@company.local",
            full_name="First Admin",
            password="AdminPassword!123",
        )
        assert admin.role == "ADMIN"
        assert admin.is_active is True

        with pytest.raises(InitialAdminExistsError):
            create_initial_admin(
                test_db_session,
                email="second_admin@company.local",
                full_name="Second Admin",
                password="AnotherPassword!123",
            )

    def test_initial_admin_cli_script_with_env_vars(self, temp_dir, monkeypatch):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        import backend.app.cli.create_admin as cli_mod

        cli_db = temp_dir / "cli_admin_test.db"
        cli_engine = create_engine(f"sqlite:///{cli_db}", connect_args={"check_same_thread": False})
        cli_session_local = sessionmaker(autocommit=False, autoflush=False, bind=cli_engine)

        monkeypatch.setattr(cli_mod, "engine", cli_engine)
        monkeypatch.setattr(cli_mod, "SessionLocal", cli_session_local)
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "cli.admin@company.local")
        monkeypatch.setenv("INITIAL_ADMIN_NAME", "CLI Admin")
        monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "CliAdminSecret!99")

        rc1 = create_admin_cli_main([])
        assert rc1 == 0

        # Second invocation must be blocked
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "rogue.admin@company.local")
        rc2 = create_admin_cli_main([])
        assert rc2 == 2

    def test_auth_schema_migration_preserves_business_data(self, test_db_session):
        inv = Invoice(
            filename="existing.pdf",
            file_path="pdfs/existing.pdf",
            page_count=1,
            processing_status="extracted",
        )
        test_db_session.add(inv)
        test_db_session.commit()

        # Re-run auth migration idempotently
        migrate_auth_schema(test_db_session.get_bind())
        migrate_auth_schema(test_db_session.get_bind())

        assert test_db_session.query(Invoice).filter_by(filename="existing.pdf").count() == 1


class TestLoginLogoutAndSessions:
    def test_unauthenticated_access_blocked_on_all_sensitive_routes(self, unauth_client: TestClient, test_db_session):
        # Public endpoints remain accessible
        assert unauth_client.get("/").status_code == 200
        assert unauth_client.get("/api/health").status_code == 200

        # Protected endpoints must reject with 401
        protected_requests = [
            ("GET", "/api/auth/me"),
            ("GET", "/api/invoices"),
            ("POST", "/api/invoices/upload"),
            ("GET", "/api/invoices/nonexistent"),
            ("GET", "/api/invoices/nonexistent/file"),
            ("GET", "/api/invoices/nonexistent/pdf"),
            ("POST", "/api/invoices/nonexistent/extract"),
            ("DELETE", "/api/invoices/nonexistent"),
            ("GET", "/api/invoices/nonexistent/products"),
            ("PATCH", "/api/invoices/nonexistent/products/row1"),
            ("POST", "/api/invoices/nonexistent/products/row1/approve"),
            ("POST", "/api/export/preview"),
            ("POST", "/api/export/generate"),
            ("GET", "/api/export/batches"),
            ("GET", "/api/export/batches/b1/download"),
            ("GET", "/api/stores"),
            ("GET", "/api/stores/s1"),
            ("PATCH", "/api/stores/s1"),
            ("POST", "/api/stores/s1/approve"),
            ("POST", "/api/export/stores/preview"),
            ("POST", "/api/export/stores/generate"),
            ("GET", "/api/export/stores/batches"),
            ("GET", "/api/export/stores/batches/b1/download"),
            ("GET", "/api/auth/admin/users"),
        ]
        for method, path in protected_requests:
            res = unauth_client.request(method, path)
            assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"

    def test_successful_login_sets_httponly_cookie_and_restores_session(
        self, unauth_client: TestClient, test_db_session
    ):
        create_user(
            test_db_session,
            email="client.user@company.local",
            full_name="Client Operator",
            password="ClientPassword!1",
            role="CLIENT",
        )

        res = _login(unauth_client, "CLIENT.USER@company.local", "ClientPassword!1")
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["email"] == "client.user@company.local"
        assert body["user"]["role"] == "CLIENT"
        assert body["csrf_token"]

        # Verify cookie attributes from Set-Cookie headers
        set_cookies = res.headers.get_list("set-cookie")
        session_cookie_hdr = next(c for c in set_cookies if c.startswith("invoice_session="))
        csrf_cookie_hdr = next(c for c in set_cookies if c.startswith("invoice_csrf="))
        assert "HttpOnly" in session_cookie_hdr
        assert "samesite=lax" in session_cookie_hdr.lower()
        assert "HttpOnly" not in csrf_cookie_hdr

        # Persistent session restoration on subsequent GET /api/auth/me & GET /api/invoices
        me = unauth_client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "client.user@company.local"

        inv_list = unauth_client.get("/api/invoices")
        assert inv_list.status_code == 200

    def test_incorrect_password_and_invalid_email_rejected(
        self, unauth_client: TestClient, test_db_session
    ):
        create_user(
            test_db_session,
            email="valid@company.local",
            full_name="Valid User",
            password="CorrectPassword!1",
            role="CLIENT",
        )

        # Wrong password -> 401
        r_wrong = _login(unauth_client, "valid@company.local", "WrongPassword!9")
        assert r_wrong.status_code == 401
        assert "invalid email or password" in r_wrong.json()["detail"].lower()

        # Unknown email -> same generic 401
        r_unknown = _login(unauth_client, "nobody@company.local", "WrongPassword!9")
        assert r_unknown.status_code == 401
        assert r_unknown.json()["detail"] == r_wrong.json()["detail"]

        # Malformed email -> 422
        r_malformed = _login(unauth_client, "not-an-email", "Anything!123")
        assert r_malformed.status_code == 422

    def test_logout_invalidates_server_session_and_rejects_old_cookie(
        self, unauth_client: TestClient, test_db_session
    ):
        create_user(
            test_db_session,
            email="logout@company.local",
            full_name="Logout Tester",
            password="LogoutPassword!1",
            role="CLIENT",
        )
        res = _login(unauth_client, "logout@company.local", "LogoutPassword!1")
        assert res.status_code == 200
        session_cookie = res.cookies.get("invoice_session")
        csrf_token = res.json()["csrf_token"]
        assert session_cookie

        r_out = unauth_client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
        assert r_out.status_code == 200

        # Cookie cleared & server session marked revoked
        assert unauth_client.get("/api/auth/me").status_code == 401
        sess = test_db_session.query(UserSession).first()
        assert sess.is_revoked is True

        # Replaying old session cookie explicitly must fail with 401
        with TestClient(app) as replay_client:
            replay_client.cookies.set("invoice_session", session_cookie)
            r_replay = replay_client.get("/api/invoices")
            assert r_replay.status_code == 401

    def test_expired_session_rejected_with_401(self, unauth_client: TestClient, test_db_session):
        user = create_user(
            test_db_session,
            email="expire@company.local",
            full_name="Expiry User",
            password="ExpirePassword!1",
            role="CLIENT",
        )
        res = _login(unauth_client, "expire@company.local", "ExpirePassword!1")
        assert res.status_code == 200

        sess = test_db_session.query(UserSession).filter_by(user_id=user.id).one()
        sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        test_db_session.commit()

        r_me = unauth_client.get("/api/auth/me")
        assert r_me.status_code == 401
        assert "expired" in r_me.json()["detail"].lower()

        test_db_session.refresh(sess)
        assert sess.is_revoked is True


class TestSecurityControlsAndRBAC:
    def test_csrf_protection_enforced_on_state_changing_requests(
        self, unauth_client: TestClient, test_db_session
    ):
        create_user(
            test_db_session,
            email="csrf@company.local",
            full_name="CSRF User",
            password="CsrfPassword!1",
            role="CLIENT",
        )
        login_res = _login(unauth_client, "csrf@company.local", "CsrfPassword!1")
        csrf_token = login_res.json()["csrf_token"]

        # GET succeeds without X-CSRF-Token header
        assert unauth_client.get("/api/invoices").status_code == 200

        # Unsafe methods WITHOUT X-CSRF-Token fail with 403
        r_no_csrf = unauth_client.post("/api/export/stores/preview", json={})
        assert r_no_csrf.status_code == 403

        # Unsafe methods with WRONG X-CSRF-Token fail with 403
        r_bad_csrf = unauth_client.post(
            "/api/export/stores/preview",
            json={},
            headers={"X-CSRF-Token": "wrong-csrf-token"},
        )
        assert r_bad_csrf.status_code == 403

        # Unsafe methods WITH valid X-CSRF-Token succeed
        r_ok = unauth_client.post(
            "/api/export/stores/preview",
            json={},
            headers={"X-CSRF-Token": csrf_token},
        )
        assert r_ok.status_code == 200

    def test_login_rate_limiting_blocks_brute_force(
        self, unauth_client: TestClient, test_db_session, monkeypatch
    ):
        settings = get_settings()
        monkeypatch.setattr(settings, "login_rate_limit_max_attempts", 3)
        monkeypatch.setattr(settings, "login_rate_limit_window_seconds", 60)

        create_user(
            test_db_session,
            email="brute@company.local",
            full_name="Brute Target",
            password="CorrectPassword!1",
            role="CLIENT",
        )

        # First 2 wrong attempts -> 401
        for _ in range(2):
            assert _login(unauth_client, "brute@company.local", "BadGuess!1").status_code == 401

        # 3rd attempt hits threshold -> 429 Too Many Requests
        r_lock = _login(unauth_client, "brute@company.local", "BadGuess!1")
        assert r_lock.status_code == 429
        assert "Retry-After" in r_lock.headers

        # Even correct password blocked during lockout window
        r_blocked = _login(unauth_client, "brute@company.local", "CorrectPassword!1")
        assert r_blocked.status_code == 429

    def test_production_cookie_secure_flag_and_secret_requirement(
        self, unauth_client: TestClient, test_db_session, monkeypatch
    ):
        settings = get_settings()
        monkeypatch.setattr(settings, "environment", "production")
        monkeypatch.setattr(settings, "auth_secret_key", None)

        # Production mode refuses to boot without strong AUTH_SECRET_KEY
        with pytest.raises(RuntimeError):
            get_signing_secret(settings)

        monkeypatch.setattr(settings, "auth_secret_key", "super-strong-production-secret-key-0123456789")
        assert settings.effective_cookie_secure is True

        create_user(
            test_db_session,
            email="prod@company.local",
            full_name="Prod User",
            password="ProdPassword!123",
            role="CLIENT",
        )
        res = _login(unauth_client, "prod@company.local", "ProdPassword!123")
        assert res.status_code == 200
        set_cookies = res.headers.get_list("set-cookie")
        session_hdr = next(c for c in set_cookies if c.startswith("invoice_session="))
        assert "; secure" in session_hdr.lower()
        assert "httponly" in session_hdr.lower()
        assert "samesite=lax" in session_hdr.lower()

    def test_client_user_restricted_from_admin_endpoints(
        self, client: TestClient, test_db_session
    ):
        # `client` fixture is an authenticated CLIENT user
        assert client.get("/api/auth/admin/users").status_code == 403
        assert (
            client.post(
                "/api/auth/admin/users",
                json={
                    "email": "unauthorized@company.local",
                    "full_name": "Should Fail",
                    "password": "Password!123",
                    "role": "CLIENT",
                },
            ).status_code
            == 403
        )
        assert client.post("/api/auth/admin/users/some-id/deactivate").status_code == 403
        assert client.post("/api/auth/admin/users/some-id/reset-token").status_code == 403

    def test_admin_user_creation_deactivation_and_password_workflows(
        self, test_db_session, test_storage, monkeypatch
    ):
        from tests.conftest import _configure_test_overrides

        _configure_test_overrides(test_db_session, test_storage, monkeypatch)
        create_initial_admin(
            test_db_session,
            email="boss@company.local",
            full_name="Boss Admin",
            password="BossAdminPassword!1",
        )

        with TestClient(app) as admin_client, TestClient(app) as op_client:
            # 1. Admin logs in
            r_adm = _login(admin_client, "boss@company.local", "BossAdminPassword!1")
            assert r_adm.status_code == 200
            admin_csrf = r_adm.json()["csrf_token"]
            admin_headers = {"X-CSRF-Token": admin_csrf}

            # 2. Admin creates a CLIENT user
            r_create = admin_client.post(
                "/api/auth/admin/users",
                json={
                    "email": "staff@company.local",
                    "full_name": "Staff Member",
                    "password": "TempPassword!123",
                    "role": "CLIENT",
                    "must_change_password": True,
                },
                headers=admin_headers,
            )
            assert r_create.status_code == 201
            staff_id = r_create.json()["id"]

            # 3. Staff logs in & sees must_change_password=True
            r_staff = _login(op_client, "staff@company.local", "TempPassword!123")
            assert r_staff.status_code == 200
            assert r_staff.json()["user"]["must_change_password"] is True
            staff_csrf = r_staff.json()["csrf_token"]

            # 4. Staff changes own password
            r_chg = op_client.post(
                "/api/auth/change-password",
                json={
                    "current_password": "TempPassword!123",
                    "new_password": "PersonalSecret!456",
                },
                headers={"X-CSRF-Token": staff_csrf},
            )
            assert r_chg.status_code == 200
            assert r_chg.json()["must_change_password"] is False

            # Old password no longer works
            with TestClient(app) as fresh:
                assert _login(fresh, "staff@company.local", "TempPassword!123").status_code == 401
                assert _login(fresh, "staff@company.local", "PersonalSecret!456").status_code == 200

            # 5. Admin issues single-use password reset token & staff resets password
            r_tok = admin_client.post(
                f"/api/auth/admin/users/{staff_id}/reset-token",
                headers=admin_headers,
            )
            assert r_tok.status_code == 200
            reset_token = r_tok.json()["reset_token"]

            with TestClient(app) as anon:
                r_confirm = anon.post(
                    "/api/auth/password-reset/confirm",
                    json={
                        "email": "staff@company.local",
                        "token": reset_token,
                        "new_password": "ResetDonePassword!789",
                    },
                )
                assert r_confirm.status_code == 200

                # Reusing the same reset token must fail
                r_reuse = anon.post(
                    "/api/auth/password-reset/confirm",
                    json={
                        "email": "staff@company.local",
                        "token": reset_token,
                        "new_password": "AnotherPassword!789",
                    },
                )
                assert r_reuse.status_code == 400

            # Staff's earlier session was revoked on password reset
            assert op_client.get("/api/auth/me").status_code == 401

            # Staff logs back in with reset password
            r_staff2 = _login(op_client, "staff@company.local", "ResetDonePassword!789")
            assert r_staff2.status_code == 200

            # 6. Admin deactivates staff -> immediate session revocation & login blocked
            r_deact = admin_client.post(
                f"/api/auth/admin/users/{staff_id}/deactivate",
                headers=admin_headers,
            )
            assert r_deact.status_code == 200
            assert r_deact.json()["is_active"] is False

            assert op_client.get("/api/invoices").status_code == 401
            assert _login(op_client, "staff@company.local", "ResetDonePassword!789").status_code == 403

            # Admin cannot self-deactivate
            admin_id = r_adm.json()["user"]["id"]
            assert (
                admin_client.post(
                    f"/api/auth/admin/users/{admin_id}/deactivate",
                    headers=admin_headers,
                ).status_code
                == 422
            )

        app.dependency_overrides.clear()
