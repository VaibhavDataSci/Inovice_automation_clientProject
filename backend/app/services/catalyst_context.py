"""Per-request and background Zoho Catalyst SDK context management.

On AppSail, the Catalyst gateway injects X-ZC-* headers on every incoming HTTP request.
zcatalyst_sdk stores credentials on threading.local (ZCThreadUtil) and in a per-thread
_app_collection cache keyed by f'{name}_{threading.get_ident()}'. Because FastAPI
reuses worker threads across requests, we explicitly bind and clear the active
CatalystApp for the duration of each HTTP request (or fall back to CATALYST_AUTH
default credentials for CLI scripts and tests).
"""
from __future__ import annotations

import contextvars
import logging
import os
import threading
from typing import Any, Optional

logger = logging.getLogger("invoice_automation.catalyst")

_active_catalyst_app: contextvars.ContextVar[Optional[Any]] = contextvars.ContextVar(
    "active_catalyst_app", default=None
)


class CatalystContextError(RuntimeError):
    """Raised when Catalyst SDK initialization fails or credentials are unavailable."""


def has_catalyst_request_headers(request: Any) -> bool:
    """Return True if an incoming request carries Catalyst gateway X-ZC-* headers."""
    headers = getattr(request, "headers", None)
    if not headers:
        return False
    lowered = {str(k).lower(): v for k, v in dict(headers).items()}
    return bool(lowered.get("x-zc-projectid") and lowered.get("x-zc-admin-cred-token"))


def initialize_catalyst_app_from_request(request: Any, *, scope: str = "admin") -> Any:
    """Initialize a fresh CatalystApp from an incoming FastAPI Request."""
    import zcatalyst_sdk

    # Clear cached thread-local entry for the current worker thread so stale request
    # credentials from a previous HTTP request are never reused.
    tid = threading.get_ident()
    cache_key = f"{zcatalyst_sdk._DEFAULT_APP_NAME}_{tid}"
    with zcatalyst_sdk._app_lock:
        zcatalyst_sdk._app_collection.pop(cache_key, None)

    return zcatalyst_sdk.initialize(scope=scope, req=request)


def initialize_default_catalyst_app() -> Any:
    """Initialize CatalystApp from CATALYST_AUTH environment variable (for CLI/tests)."""
    import zcatalyst_sdk

    if not os.getenv("CATALYST_AUTH"):
        raise CatalystContextError(
            "Catalyst credentials are not available: neither Catalyst request headers nor CATALYST_AUTH env var is set."
        )

    tid = threading.get_ident()
    cache_key = f"{zcatalyst_sdk._DEFAULT_APP_NAME}_{tid}"
    with zcatalyst_sdk._app_lock:
        existing = zcatalyst_sdk._app_collection.get(cache_key)
        if existing is not None:
            return existing
    return zcatalyst_sdk.initialize_app()


def bind_catalyst_app(app_instance: Optional[Any]) -> contextvars.Token:
    """Bind a CatalystApp instance to the current execution context."""
    return _active_catalyst_app.set(app_instance)


def reset_catalyst_app(token: contextvars.Token) -> None:
    """Restore previous CatalystApp context binding."""
    _active_catalyst_app.reset(token)


def get_active_catalyst_app(request: Optional[Any] = None) -> Any:
    """Return the bound CatalystApp, initializing from request or CATALYST_AUTH if needed."""
    bound = _active_catalyst_app.get()
    if bound is not None:
        return bound

    if request is not None and has_catalyst_request_headers(request):
        app_instance = initialize_catalyst_app_from_request(request, scope="admin")
        _active_catalyst_app.set(app_instance)
        return app_instance

    return initialize_default_catalyst_app()
