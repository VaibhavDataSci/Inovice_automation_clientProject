"""Authentication, session management, Argon2id password hashing, CSRF & brute-force protection."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, List, Optional, Tuple

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from backend.app.orm_compat import Session

from backend.app.config import Settings, get_settings
from backend.app.models.auth import (
    ALLOWED_USER_ROLES,
    PasswordResetToken,
    User,
    UserSession,
)
from backend.app.schemas.auth import normalize_email

logger = logging.getLogger("invoice_automation.auth")

PASSWORD_HASHER = PasswordHasher(type=Type.ID)
_DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash("timing-equalization-placeholder-value!")
_DEV_EPHEMERAL_SECRET: Optional[str] = None
_SECRET_LOCK = threading.Lock()


class AuthError(Exception):
    """Base authentication error."""


class InvalidCredentialsError(AuthError):
    """Raised when login credentials are invalid."""


class InactiveAccountError(AuthError):
    """Raised when a valid account has been deactivated."""


class RateLimitExceededError(AuthError):
    """Raised when too many authentication attempts occur."""

    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = max(1, int(retry_after))


class SessionExpiredError(AuthError):
    """Raised when a session cookie exists but has expired or was revoked."""


class ValidationAuthError(AuthError):
    """Raised on domain validation error (password policy, duplicate email, role guard)."""


class InitialAdminExistsError(AuthError):
    """Raised when attempting to bootstrap a second initial administrator."""


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize SQLite naive datetimes or aware datetimes into UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_signing_secret(settings: Optional[Settings] = None) -> str:
    """Return configured HMAC secret key, enforcing strict requirements in production."""
    global _DEV_EPHEMERAL_SECRET
    cfg = settings or get_settings()
    secret = (cfg.auth_secret_key or "").strip()
    is_prod = (cfg.environment or "").strip().lower() == "production"

    if secret:
        lower = secret.lower()
        if is_prod and (
            len(secret) < 32
            or any(marker in lower for marker in ("change-me", "replace-with", "placeholder", "example"))
        ):
            raise RuntimeError(
                "AUTH_SECRET_KEY must be an unpredictable secret of at least 32 characters in production."
            )
        return secret

    if is_prod:
        raise RuntimeError(
            "AUTH_SECRET_KEY environment variable is required when ENVIRONMENT=production."
        )

    with _SECRET_LOCK:
        if _DEV_EPHEMERAL_SECRET is None:
            _DEV_EPHEMERAL_SECRET = secrets.token_hex(32)
            logger.warning(
                "AUTH_SECRET_KEY not set; generated ephemeral in-memory secret for %s mode. "
                "Set AUTH_SECRET_KEY in .env so sessions persist across server restarts.",
                cfg.environment,
            )
        return _DEV_EPHEMERAL_SECRET


def validate_startup_auth_config(settings: Optional[Settings] = None) -> None:
    """Validate critical auth settings at application startup."""
    cfg = settings or get_settings()
    if not cfg.auth_enabled:
        return
    get_signing_secret(cfg)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, stored_hash: str) -> Tuple[bool, bool]:
    """Verify password against Argon2id hash. Returns (is_valid, needs_rehash)."""
    try:
        PASSWORD_HASHER.verify(stored_hash, password)
        return True, PASSWORD_HASHER.check_needs_rehash(stored_hash)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False, False


def validate_password_strength(password: str, email: Optional[str] = None) -> None:
    """Validate password complexity without overly restrictive rules."""
    if not password or not password.strip():
        raise ValidationAuthError("Password cannot be empty or whitespace only.")
    if len(password) < 8:
        raise ValidationAuthError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValidationAuthError("Password cannot exceed 128 characters.")
    if email and password.strip().lower() == email.strip().lower():
        raise ValidationAuthError("Password cannot be identical to the email address.")


def hash_token(raw_token: str, settings: Optional[Settings] = None) -> str:
    """Hash an opaque session or reset token using HMAC-SHA256."""
    secret = get_signing_secret(settings)
    return hmac.new(secret.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter for login and reset attempts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)

    def _prune(self, dq: Deque[float], cutoff: float) -> None:
        while dq and dq[0] < cutoff:
            dq.popleft()

    def check(self, key: str, max_attempts: int, window_seconds: int) -> Tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._attempts[key]
            self._prune(dq, cutoff)
            if len(dq) >= max_attempts:
                retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
                return False, retry_after
            return True, 0

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._attempts[key]
            self._prune(dq, cutoff)
            dq.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear_all(self) -> None:
        with self._lock:
            self._attempts.clear()


_rate_limiter = SlidingWindowRateLimiter()


def clear_rate_limit_buckets() -> None:
    """Reset in-memory rate-limit counters (intended for isolated test runs)."""
    _rate_limiter.clear_all()


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    client_ip: str = "unknown",
    user_agent: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> Tuple[User, UserSession, str]:
    """Authenticate a user with brute-force protection and create a persistent session."""
    cfg = settings or get_settings()
    try:
        normalized_email = normalize_email(email)
    except ValueError:
        normalized_email = (email or "").strip().lower()

    max_attempts = max(1, cfg.login_rate_limit_max_attempts)
    window_seconds = max(10, cfg.login_rate_limit_window_seconds)
    ip_email_key = f"login:{client_ip}:{normalized_email}"
    ip_only_key = f"login_ip:{client_ip}"

    allowed, retry_after = _rate_limiter.check(ip_email_key, max_attempts, window_seconds)
    if not allowed:
        raise RateLimitExceededError(
            "Too many login attempts. Please wait before trying again.",
            retry_after=retry_after,
        )

    allowed_ip, retry_after_ip = _rate_limiter.check(ip_only_key, max_attempts * 4, window_seconds)
    if not allowed_ip:
        raise RateLimitExceededError(
            "Too many login attempts from this network address. Please wait before trying again.",
            retry_after=retry_after_ip,
        )

    user = db.query(User).filter(User.email == normalized_email).first()
    now = datetime.now(timezone.utc)

    # DB-level per-account lockout check (persists across multiple workers / restarts)
    if user and user.locked_until is not None:
        locked_until = ensure_utc(user.locked_until)
        if locked_until and locked_until > now:
            remaining = int((locked_until - now).total_seconds()) + 1
            raise RateLimitExceededError(
                "Account temporarily locked due to repeated failed login attempts.",
                retry_after=remaining,
            )
        # Lockout expired — reset counter
        user.locked_until = None
        user.failed_login_attempts = 0

    if user is None:
        # Equalize response timing with Argon2id dummy verification
        verify_password(password, _DUMMY_PASSWORD_HASH)
        _rate_limiter.record_failure(ip_email_key, window_seconds)
        _rate_limiter.record_failure(ip_only_key, window_seconds)
        raise InvalidCredentialsError("Invalid email or password.")

    valid, needs_rehash = verify_password(password, user.password_hash)
    if not valid:
        _rate_limiter.record_failure(ip_email_key, window_seconds)
        _rate_limiter.record_failure(ip_only_key, window_seconds)
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= max_attempts:
            user.locked_until = now + timedelta(seconds=window_seconds)
            db.commit()
            raise RateLimitExceededError(
                "Account temporarily locked due to repeated failed login attempts.",
                retry_after=window_seconds,
            )
        db.commit()
        raise InvalidCredentialsError("Invalid email or password.")

    if not user.is_active:
        raise InactiveAccountError("This account has been deactivated. Contact your administrator.")

    if needs_rehash:
        user.password_hash = hash_password(password)

    _rate_limiter.reset(ip_email_key)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    session, raw_token = create_user_session(
        db,
        user=user,
        ip_address=client_ip,
        user_agent=user_agent,
        settings=cfg,
    )
    return user, session, raw_token


def create_user_session(
    db: Session,
    *,
    user: User,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> Tuple[UserSession, str]:
    """Create and persist a new UserSession, returning (UserSession, raw_session_token)."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(minutes=max(1, cfg.session_ttl_minutes))

    # Opportunistic cleanup of stale expired sessions
    stale_cutoff = now - timedelta(days=1)
    db.query(UserSession).filter(UserSession.expires_at < stale_cutoff).delete(synchronize_session=False)

    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token, cfg),
        csrf_token=csrf_token,
        is_revoked=False,
        expires_at=expires_at,
        last_seen_at=now,
        ip_address=(ip_address or "")[:64] or None,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, raw_token


def validate_session(
    db: Session,
    raw_token: str,
    settings: Optional[Settings] = None,
) -> Tuple[User, UserSession]:
    """Validate an HTTP-only session cookie token against persistent storage."""
    cfg = settings or get_settings()
    token_hash = hash_token(raw_token, cfg)
    session = db.query(UserSession).filter(UserSession.token_hash == token_hash).first()

    if session is None:
        raise SessionExpiredError("Your session is invalid or has expired. Please sign in again.")

    if session.is_revoked:
        raise SessionExpiredError("Your session has been signed out. Please sign in again.")

    now = datetime.now(timezone.utc)
    expires_at = ensure_utc(session.expires_at)
    if expires_at is None or expires_at <= now:
        session.is_revoked = True
        db.commit()
        raise SessionExpiredError("Your session has expired. Please sign in again.")

    user = db.query(User).filter(User.id == session.user_id).first()
    if user is None or not user.is_active:
        session.is_revoked = True
        db.commit()
        raise InactiveAccountError("Your account is no longer active. Please contact your administrator.")

    last_seen = ensure_utc(session.last_seen_at)
    if last_seen is None or (now - last_seen) > timedelta(seconds=60):
        session.last_seen_at = now
        db.commit()

    return user, session


def revoke_session(db: Session, session: UserSession) -> None:
    """Invalidate a single session immediately."""
    # Re-load onto the active db session in case `session` came from a separate auth dependency session.
    db_session = db.query(UserSession).filter(UserSession.id == session.id).first()
    target = db_session if db_session is not None else session
    target.is_revoked = True
    db.commit()


def revoke_all_user_sessions(
    db: Session,
    user_id: str,
    *,
    except_session_id: Optional[str] = None,
) -> int:
    """Revoke all active sessions for a user (e.g., on deactivation or password change/reset)."""
    query = db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.is_revoked.is_(False),
    )
    if except_session_id:
        query = query.filter(UserSession.id != except_session_id)
    count = query.update({"is_revoked": True}, synchronize_session=False)
    db.commit()
    return int(count)


def create_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    role: str = "CLIENT",
    must_change_password: bool = False,
) -> User:
    """Create a new application user with normalized email and Argon2id password hash."""
    try:
        clean_email = normalize_email(email)
    except ValueError as exc:
        raise ValidationAuthError(str(exc)) from exc

    clean_role = (role or "CLIENT").strip().upper()
    if clean_role not in ALLOWED_USER_ROLES:
        raise ValidationAuthError(f"Unsupported role: {role}. Must be ADMIN or CLIENT.")

    clean_name = (full_name or "").strip()
    if not clean_name:
        raise ValidationAuthError("Full name is required.")

    validate_password_strength(password, email=clean_email)

    existing = db.query(User).filter(User.email == clean_email).first()
    if existing is not None:
        raise ValidationAuthError(f"A user with email '{clean_email}' already exists.")

    now = datetime.now(timezone.utc)
    user = User(
        email=clean_email,
        full_name=clean_name,
        role=clean_role,
        password_hash=hash_password(password),
        is_active=True,
        must_change_password=must_change_password,
        password_changed_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("Created user %s with role %s", user.id, user.role)
    return user


def create_initial_admin(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Bootstrap the sole initial administrator account securely.

    Refuses to run if any ADMIN user already exists.
    """
    existing_admin = db.query(User).filter(User.role == "ADMIN").first()
    if existing_admin is not None:
        raise InitialAdminExistsError(
            f"An administrator already exists ({existing_admin.email}). "
            "Multiple initial administrators cannot be created via bootstrap."
        )
    return create_user(
        db,
        email=email,
        full_name=full_name,
        password=password,
        role="ADMIN",
        must_change_password=False,
    )


def set_user_active_status(
    db: Session,
    *,
    target_user_id: str,
    is_active: bool,
    acting_user_id: str,
) -> User:
    """Activate or deactivate a user account; deactivation immediately revokes all sessions."""
    user = db.query(User).filter(User.id == target_user_id).first()
    if user is None:
        raise ValidationAuthError("User not found.")

    if not is_active and user.id == acting_user_id:
        raise ValidationAuthError("You cannot deactivate your own active administrator account.")

    user.is_active = bool(is_active)
    if not is_active:
        db.query(UserSession).filter(
            UserSession.user_id == user.id,
            UserSession.is_revoked.is_(False),
        ).update({"is_revoked": True}, synchronize_session=False)
    else:
        user.failed_login_attempts = 0
        user.locked_until = None

    db.commit()
    db.refresh(user)
    logger.info("Updated user %s is_active=%s by %s", user.id, user.is_active, acting_user_id)
    return user


def change_password(
    db: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
    current_session_id: Optional[str] = None,
) -> User:
    """Change the signed-in user's password and revoke all other sessions."""
    # Re-load onto the active db session in case `user` came from a separate auth dependency session.
    db_user = db.query(User).filter(User.id == user.id).first()
    if db_user is None:
        raise ValidationAuthError("User account not found.")
    user = db_user

    valid, _ = verify_password(current_password, user.password_hash)
    if not valid:
        raise InvalidCredentialsError("Current password is incorrect.")

    validate_password_strength(new_password, email=user.email)
    if hmac.compare_digest(current_password, new_password):
        raise ValidationAuthError("New password must be different from your current password.")

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    revoke_all_user_sessions(db, user.id, except_session_id=current_session_id)
    db.refresh(user)
    logger.info("Password changed for user %s", user.id)
    return user


def admin_reset_password(
    db: Session,
    *,
    target_user_id: str,
    new_password: str,
    must_change_password: bool = True,
) -> User:
    """Allow an administrator to reset another user's password and revoke existing sessions."""
    user = db.query(User).filter(User.id == target_user_id).first()
    if user is None:
        raise ValidationAuthError("User not found.")

    validate_password_strength(new_password, email=user.email)
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.must_change_password = must_change_password
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    revoke_all_user_sessions(db, user.id)
    db.refresh(user)
    logger.info("Admin reset password for user %s", user.id)
    return user


def create_password_reset_token(
    db: Session,
    *,
    target_user_id: str,
    admin_user_id: str,
    settings: Optional[Settings] = None,
) -> Tuple[User, str, datetime]:
    """Generate a single-use, short-lived hashed password reset token for a user."""
    cfg = settings or get_settings()
    user = db.query(User).filter(User.id == target_user_id).first()
    if user is None:
        raise ValidationAuthError("User not found.")
    if not user.is_active:
        raise ValidationAuthError("Cannot issue a password reset token for a deactivated user.")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=max(5, cfg.password_reset_token_ttl_minutes))
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token, cfg)

    # Invalidate previous unused reset tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": now}, synchronize_session=False)

    record = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        created_by_user_id=admin_user_id,
        expires_at=expires_at,
    )
    db.add(record)
    db.commit()
    logger.info("Issued single-use reset token for user %s by admin %s", user.id, admin_user_id)
    return user, raw_token, expires_at


def confirm_password_reset(
    db: Session,
    *,
    email: str,
    raw_token: str,
    new_password: str,
    client_ip: str = "unknown",
    settings: Optional[Settings] = None,
) -> User:
    """Confirm a single-use password reset token, update password, and revoke active sessions."""
    cfg = settings or get_settings()
    try:
        clean_email = normalize_email(email)
    except ValueError as exc:
        raise ValidationAuthError(str(exc)) from exc

    rate_key = f"reset:{client_ip}:{clean_email}"
    max_attempts = max(1, cfg.login_rate_limit_max_attempts)
    window_seconds = max(10, cfg.login_rate_limit_window_seconds)
    allowed, retry_after = _rate_limiter.check(rate_key, max_attempts, window_seconds)
    if not allowed:
        raise RateLimitExceededError(
            "Too many password reset attempts. Please wait before trying again.",
            retry_after=retry_after,
        )

    validate_password_strength(new_password, email=clean_email)

    user = db.query(User).filter(User.email == clean_email).first()
    if user is None or not user.is_active:
        _rate_limiter.record_failure(rate_key, window_seconds)
        raise InvalidCredentialsError("Invalid or expired password reset token.")

    token_hash = hash_token(raw_token.strip(), cfg)
    token_record = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.token_hash == token_hash,
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if (
        token_record is None
        or token_record.used_at is not None
        or (ensure_utc(token_record.expires_at) or now) <= now
    ):
        _rate_limiter.record_failure(rate_key, window_seconds)
        raise InvalidCredentialsError("Invalid or expired password reset token.")

    token_record.used_at = now
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    revoke_all_user_sessions(db, user.id)
    _rate_limiter.reset(rate_key)
    db.refresh(user)
    logger.info("Password reset confirmed via token for user %s", user.id)
    return user


def list_users(db: Session) -> List[User]:
    """Return all user accounts ordered by creation time."""
    return db.query(User).order_by(User.created_at.asc()).all()
