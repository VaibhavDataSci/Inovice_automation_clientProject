import tempfile
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.services.auth_service import clear_rate_limit_buckets, create_user
from backend.app.services.storage import LocalStorageService
import backend.app.services.storage as storage_module
from backend.app.config import get_settings


@pytest.fixture(autouse=True)
def default_test_settings(monkeypatch):
    """Ensure tests run with clean default settings unless explicitly monkeypatched."""
    settings = get_settings()
    monkeypatch.setattr(settings, "synthetic_mobile_start", None)
    monkeypatch.setattr(settings, "synthetic_mobile_end", None)
    monkeypatch.setattr(settings, "synthetic_mobile_prefixes", "1,2,3,4,5")
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "session_cookie_secure", None)
    clear_rate_limit_buckets()


@pytest.fixture(scope="session")
def temp_dir():
    with tempfile.TemporaryDirectory() as tmp:
        yield Path(tmp)


@pytest.fixture(scope="function")
def test_db_session(temp_dir):
    db_path = temp_dir / "test_app.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def test_storage(temp_dir):
    storage_dir = temp_dir / "storage"
    service = LocalStorageService(base_dir=str(storage_dir))
    return service


def _configure_test_overrides(test_db_session, test_storage, monkeypatch):
    def override_get_db():
        yield test_db_session

    app.dependency_overrides[get_db] = override_get_db

    # Monkeypatch storage service across modules
    monkeypatch.setattr(storage_module, "get_storage_service", lambda: test_storage)

    import backend.app.api.routes.invoices as invoices_route_module
    monkeypatch.setattr(invoices_route_module, "get_storage_service", lambda: test_storage)

    import backend.app.api.routes.health as health_route_module
    monkeypatch.setattr(health_route_module, "get_storage_service", lambda: test_storage)

    import backend.app.api.routes.export as export_route_module
    monkeypatch.setattr(export_route_module, "get_storage_service", lambda: test_storage)

    import backend.app.services.excel_exporter as exporter_module
    monkeypatch.setattr(exporter_module, "get_storage_service", lambda: test_storage)

    import backend.app.api.routes.store_export as store_export_route_module
    monkeypatch.setattr(store_export_route_module, "get_storage_service", lambda: test_storage)

    import backend.app.services.store_excel_exporter as store_exporter_module
    monkeypatch.setattr(store_exporter_module, "get_storage_service", lambda: test_storage)


@pytest.fixture(scope="function")
def unauth_client(test_db_session, test_storage, monkeypatch):
    """Unauthenticated FastAPI TestClient for testing login, 401 blocks, and public health checks."""
    _configure_test_overrides(test_db_session, test_storage, monkeypatch)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def client(test_db_session, test_storage, monkeypatch):
    """Authenticated FastAPI TestClient (signed in as an active CLIENT operator with CSRF header)."""
    _configure_test_overrides(test_db_session, test_storage, monkeypatch)

    create_user(
        test_db_session,
        email="operator@client.local",
        full_name="Test Operator",
        password="TestOperatorPassword!1",
        role="CLIENT",
    )

    with TestClient(app) as test_client:
        login_res = test_client.post(
            "/api/auth/login",
            json={"email": "operator@client.local", "password": "TestOperatorPassword!1"},
        )
        assert login_res.status_code == 200, login_res.text
        csrf_token = login_res.json()["csrf_token"]
        test_client.headers["X-CSRF-Token"] = csrf_token
        yield test_client

    app.dependency_overrides.clear()

