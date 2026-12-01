import re
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def normalize_email(value: str) -> str:
    cleaned = (value or "").strip().lower()
    if not cleaned or len(cleaned) > 255 or not EMAIL_REGEX.match(cleaned):
        raise ValueError("Invalid email address format")
    return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    role: Literal["ADMIN", "CLIENT"]
    is_active: bool
    must_change_password: bool = False
    last_login_at: Optional[datetime] = None
    created_at: datetime


class AuthSessionResponse(BaseModel):
    user: UserSummary
    csrf_token: str
    expires_at: datetime


class UserListResponse(BaseModel):
    total: int
    items: List[UserSummary]


class AdminCreateUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["ADMIN", "CLIENT"] = "CLIENT"
    must_change_password: bool = False

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            raise ValueError("Full name is required")
        return cleaned


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)
    must_change_password: bool = True


class PasswordResetTokenIssueResponse(BaseModel):
    user_id: str
    email: str
    reset_token: str
    expires_at: datetime


class PasswordResetConfirmRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    token: str = Field(..., min_length=10, max_length=255)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)
