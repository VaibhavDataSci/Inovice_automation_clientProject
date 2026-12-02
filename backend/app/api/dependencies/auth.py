"""Authentication & CSRF enforcement dependencies."""
from __future__ import annotations

import hmac
from fastapi import Depends, HTTPException, Request, status
from backend.app.orm_compat import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models.auth import User, UserSession
from backend.app.services.auth_service import (
    InactiveAccountError,
    SessionExpiredError,
    validate_session,
)

SAFE_HTTP_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_authenticated_session(
    request: Request,
) -> tuple[User, UserSession]:
    """Verify HTTP-only session cookie and enforce double-submit CSRF protection on unsafe methods."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )

    from backend.app.database import get_db

    db_provider = request.app.dependency_overrides.get(get_db, get_db)
    raw_db = db_provider(request) if db_provider is get_db else db_provider()
    is_iterator = hasattr(raw_db, "__next__")
    db = next(raw_db) if is_iterator else raw_db
    try:
        try:
            user, session = validate_session(db, raw_token, settings=settings)
        except SessionExpiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc
        except InactiveAccountError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc

        if settings.csrf_enabled and request.method.upper() not in SAFE_HTTP_METHODS:
            csrf_cookie = request.cookies.get(settings.csrf_cookie_name) or ""
            csrf_header = request.headers.get("X-CSRF-Token") or ""
            if (
                not csrf_cookie
                or not csrf_header
                or not hmac.compare_digest(csrf_cookie, csrf_header)
                or not hmac.compare_digest(csrf_header, session.csrf_token)
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="CSRF validation failed. Refresh the page and try again.",
                )

        request.state.current_user = user
        request.state.current_session = session
        return user, session
    finally:
        if is_iterator:
            try:
                next(raw_db)
            except StopIteration:
                pass
            finally:
                if hasattr(raw_db, "close"):
                    raw_db.close()


def require_authenticated_user(
    auth_ctx: tuple[User, UserSession] = Depends(require_authenticated_session),
) -> User:
    """Return the authenticated active User."""
    user, _ = auth_ctx
    return user


def require_admin_user(
    current_user: User = Depends(require_authenticated_user),
) -> User:
    """Require ADMIN role for privileged user-management actions."""
    if current_user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return current_user
