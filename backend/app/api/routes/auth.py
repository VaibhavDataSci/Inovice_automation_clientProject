"""Authentication, session lifecycle, password management, and admin user routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from backend.app.orm_compat import Session

from backend.app.api.dependencies.auth import (
    require_admin_user,
    require_authenticated_session,
    require_authenticated_user,
)
from backend.app.config import Settings, get_settings
from backend.app.database import get_db
from backend.app.models.auth import User, UserSession
from backend.app.schemas.auth import (
    AdminCreateUserRequest,
    AdminResetPasswordRequest,
    AuthSessionResponse,
    ChangePasswordRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetTokenIssueResponse,
    UserListResponse,
    UserSummary,
)
from backend.app.services.auth_service import (
    InactiveAccountError,
    InvalidCredentialsError,
    RateLimitExceededError,
    ValidationAuthError,
    admin_reset_password,
    authenticate_user,
    change_password,
    confirm_password_reset,
    create_password_reset_token,
    create_user,
    list_users,
    revoke_session,
    set_user_active_status,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        first_hop = forwarded.split(",")[0].strip()
        if first_hop:
            return first_hop
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _set_auth_cookies(
    response: Response,
    *,
    raw_session_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    max_age = max(60, settings.session_ttl_minutes * 60)
    secure = settings.effective_cookie_secure
    samesite = settings.effective_cookie_samesite
    domain = settings.effective_cookie_domain

    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        domain=domain,
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite=samesite,
        domain=domain,
        path="/",
        max_age=max_age,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    secure = settings.effective_cookie_secure
    samesite = settings.effective_cookie_samesite
    domain = settings.effective_cookie_domain
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        domain=domain,
        secure=secure,
        samesite=samesite,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        domain=domain,
        secure=secure,
        samesite=samesite,
    )


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    summary="Sign in with email and password",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    client_ip = _get_client_ip(request)
    user_agent = request.headers.get("User-Agent")

    try:
        user, session, raw_token = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
            client_ip=client_ip,
            user_agent=user_agent,
            settings=settings,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except InactiveAccountError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        raw_session_token=raw_token,
        csrf_token=session.csrf_token,
        settings=settings,
    )
    return AuthSessionResponse(
        user=UserSummary.model_validate(user),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


@router.post(
    "/logout",
    summary="Sign out and invalidate the current session",
)
def logout(
    response: Response,
    auth_ctx: tuple[User, UserSession] = Depends(require_authenticated_session),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    _, session = auth_ctx
    revoke_session(db, session)
    _clear_auth_cookies(response, settings)
    return {"signed_out": True}


@router.get(
    "/me",
    response_model=AuthSessionResponse,
    summary="Get the currently authenticated user and CSRF token",
)
def get_me(
    response: Response,
    auth_ctx: tuple[User, UserSession] = Depends(require_authenticated_session),
):
    settings = get_settings()
    user, session = auth_ctx
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=session.csrf_token,
        httponly=False,
        secure=settings.effective_cookie_secure,
        samesite=settings.effective_cookie_samesite,
        domain=settings.effective_cookie_domain,
        path="/",
        max_age=max(60, settings.session_ttl_minutes * 60),
    )
    return AuthSessionResponse(
        user=UserSummary.model_validate(user),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


@router.post(
    "/change-password",
    response_model=UserSummary,
    summary="Change password for the currently authenticated user",
)
def change_own_password(
    payload: ChangePasswordRequest,
    auth_ctx: tuple[User, UserSession] = Depends(require_authenticated_session),
    db: Session = Depends(get_db),
):
    user, session = auth_ctx
    try:
        updated = change_password(
            db,
            user=user,
            current_password=payload.current_password,
            new_password=payload.new_password,
            current_session_id=session.id,
        )
        return UserSummary.model_validate(updated)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except ValidationAuthError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/password-reset/confirm",
    summary="Confirm a single-use admin-issued password reset token",
)
def reset_password_confirm(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        confirm_password_reset(
            db,
            email=payload.email,
            raw_token=payload.token,
            new_password=payload.new_password,
            client_ip=_get_client_ip(request),
        )
        return {"reset": True, "message": "Password updated. You may now sign in with your new password."}
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValidationAuthError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Administrator User Management Routes
# ---------------------------------------------------------------------------

@router.get(
    "/admin/users",
    response_model=UserListResponse,
    summary="List all user accounts (ADMIN only)",
)
def admin_list_users(
    _: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    users = list_users(db)
    return UserListResponse(
        total=len(users),
        items=[UserSummary.model_validate(u) for u in users],
    )


@router.post(
    "/admin/users",
    response_model=UserSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user account (ADMIN only)",
)
def admin_create_user(
    payload: AdminCreateUserRequest,
    _: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    try:
        created = create_user(
            db,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
            must_change_password=payload.must_change_password,
        )
        return UserSummary.model_validate(created)
    except ValidationAuthError as exc:
        code = (
            status.HTTP_409_CONFLICT
            if "already exists" in str(exc).lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post(
    "/admin/users/{user_id}/deactivate",
    response_model=UserSummary,
    summary="Deactivate a user account and revoke all active sessions (ADMIN only)",
)
def admin_deactivate_user(
    user_id: str,
    admin_user: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    try:
        updated = set_user_active_status(
            db,
            target_user_id=user_id,
            is_active=False,
            acting_user_id=admin_user.id,
        )
        return UserSummary.model_validate(updated)
    except ValidationAuthError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post(
    "/admin/users/{user_id}/activate",
    response_model=UserSummary,
    summary="Reactivate a deactivated user account (ADMIN only)",
)
def admin_activate_user(
    user_id: str,
    admin_user: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    try:
        updated = set_user_active_status(
            db,
            target_user_id=user_id,
            is_active=True,
            acting_user_id=admin_user.id,
        )
        return UserSummary.model_validate(updated)
    except ValidationAuthError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post(
    "/admin/users/{user_id}/reset-password",
    response_model=UserSummary,
    summary="Set a temporary password for a user and revoke active sessions (ADMIN only)",
)
def admin_set_user_password(
    user_id: str,
    payload: AdminResetPasswordRequest,
    _: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    try:
        updated = admin_reset_password(
            db,
            target_user_id=user_id,
            new_password=payload.new_password,
            must_change_password=payload.must_change_password,
        )
        return UserSummary.model_validate(updated)
    except ValidationAuthError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post(
    "/admin/users/{user_id}/reset-token",
    response_model=PasswordResetTokenIssueResponse,
    summary="Issue a single-use short-lived password reset token for out-of-band delivery (ADMIN only)",
)
def admin_issue_reset_token(
    user_id: str,
    admin_user: User = Depends(require_admin_user),
    db: Session = Depends(get_db),
):
    try:
        user, raw_token, expires_at = create_password_reset_token(
            db,
            target_user_id=user_id,
            admin_user_id=admin_user.id,
        )
        return PasswordResetTokenIssueResponse(
            user_id=user.id,
            email=user.email,
            reset_token=raw_token,
            expires_at=expires_at,
        )
    except ValidationAuthError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=str(exc)) from exc
