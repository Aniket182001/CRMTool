"""Authentication endpoints: CSRF bootstrap, cookie login, logout, and current-user profile."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    validate_image_data_url,
    verify_password,
)
from app.models.crm import MembershipStatus, Organization, OrganizationMembership, User
from app.schemas.lead import validate_phone_number

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., max_length=128)


class CsrfTokenResponse(BaseModel):
    csrf_token: str


class UserMeResponse(BaseModel):
    id: str
    name: str
    email: str
    phone: Optional[str] = None
    avatar_url: Optional[str] = None
    role: Optional[Literal["ADMIN", "MEMBER"]] = None
    system_icon_url: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    """Self-service profile update payload. Email is intentionally excluded (admin-only)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)
    avatar_url: Optional[str] = Field(default=None, max_length=750000)

    @field_validator("name", mode="after")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned

    @field_validator("phone", mode="after")
    @classmethod
    def validate_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return validate_phone_number(value)

    @field_validator("avatar_url", mode="after")
    @classmethod
    def validate_avatar(cls, value: Optional[str]) -> Optional[str]:
        return validate_image_data_url(value)


class LoginResponse(BaseModel):
    authenticated: bool = True
    csrf_token: str
    user: UserMeResponse


class LogoutResponse(BaseModel):
    message: str = "Logged out successfully"


# ---------------------------------------------------------------------------
# Cookie & query helpers
# ---------------------------------------------------------------------------

_INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid credentials",
)


def _set_csrf_cookie(response: Response, csrf_token: str) -> None:
    """Attach the readable signed double-submit CSRF cookie."""
    max_age = settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
    expires = datetime.now(timezone.utc) + timedelta(seconds=max_age)
    kwargs = {
        "key": settings.CSRF_COOKIE_NAME,
        "value": csrf_token,
        "httponly": False,
        "secure": settings.effective_cookie_secure,
        "samesite": settings.COOKIE_SAMESITE,
        "path": settings.CSRF_COOKIE_PATH,
        "max_age": max_age,
        "expires": expires,
    }
    if settings.COOKIE_DOMAIN:
        kwargs["domain"] = settings.COOKIE_DOMAIN
    response.set_cookie(**kwargs)


def _set_auth_cookie(response: Response, jwt_token: str) -> None:
    """Attach the HttpOnly JWT authentication cookie."""
    max_age = settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
    expires = datetime.now(timezone.utc) + timedelta(seconds=max_age)
    kwargs = {
        "key": settings.AUTH_COOKIE_NAME,
        "value": jwt_token,
        "httponly": True,
        "secure": settings.effective_cookie_secure,
        "samesite": settings.COOKIE_SAMESITE,
        "path": settings.AUTH_COOKIE_PATH,
        "max_age": max_age,
        "expires": expires,
    }
    if settings.COOKIE_DOMAIN:
        kwargs["domain"] = settings.COOKIE_DOMAIN
    response.set_cookie(**kwargs)


def _clear_auth_cookies(response: Response) -> None:
    """Clear both auth and CSRF cookies using matching scope attributes."""
    common = {
        "secure": settings.effective_cookie_secure,
        "samesite": settings.COOKIE_SAMESITE,
    }
    if settings.COOKIE_DOMAIN:
        common["domain"] = settings.COOKIE_DOMAIN

    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        path=settings.AUTH_COOKIE_PATH,
        httponly=True,
        **common,
    )
    response.delete_cookie(
        key=settings.CSRF_COOKIE_NAME,
        path=settings.CSRF_COOKIE_PATH,
        httponly=False,
        **common,
    )


async def _fetch_system_access(
    user: User, db: AsyncSession
) -> tuple[Optional[Literal["ADMIN", "MEMBER"]], Optional[str]]:
    """Resolve the user's single-system active role and the system's default icon."""
    system = (
        await db.execute(
            select(Organization)
            .order_by(Organization.created_at.asc(), Organization.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if system is None:
        return None, None

    membership = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == system.id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            )
        )
    ).scalar_one_or_none()
    role: Optional[Literal["ADMIN", "MEMBER"]] = (
        membership.role
        if membership is not None and membership.role in ("ADMIN", "MEMBER")
        else None
    )
    return role, system.icon_url


def _build_user_me_response(
    user: User,
    role: Optional[Literal["ADMIN", "MEMBER"]],
    system_icon_url: Optional[str],
) -> UserMeResponse:
    return UserMeResponse(
        id=str(user.id),
        name=user.name,
        email=user.email,
        phone=user.phone,
        avatar_url=user.avatar_url,
        role=role,
        system_icon_url=system_icon_url,
        is_active=user.is_active,
        created_at=user.created_at,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/csrf", response_model=CsrfTokenResponse)
async def get_csrf_token(response: Response) -> CsrfTokenResponse:
    """Issue a signed double-submit CSRF token cookie before login or state changes."""
    csrf_token = generate_csrf_token()
    _set_csrf_cookie(response, csrf_token)
    response.headers["Cache-Control"] = "no-store"
    return CsrfTokenResponse(csrf_token=csrf_token)


@router.post("/login", response_model=LoginResponse)
async def login(
    body: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Authenticate with email + password and issue HttpOnly JWT + rotated CSRF cookies.

    The error response is identical for wrong email, wrong password,
    inactive account, and unset password hash — no information is
    disclosed about which condition triggered the failure.
    """
    email_clean = body.email.lower().strip()
    result = await db.execute(select(User).where(func.lower(User.email) == email_clean))
    user: User | None = result.scalar_one_or_none()

    # Password verification handles timing mitigation and malformed hashes safely.
    password_ok = verify_password(body.password, user.password_hash if user else None)

    if not password_ok or user is None or not user.is_active:
        raise _INVALID_CREDENTIALS

    token = create_access_token(subject=str(user.id), token_version=user.token_version)
    rotated_csrf = generate_csrf_token()

    _set_auth_cookie(response, token)
    _set_csrf_cookie(response, rotated_csrf)
    response.headers["Cache-Control"] = "no-store"

    role, system_icon_url = await _fetch_system_access(user, db)
    return LoginResponse(
        authenticated=True,
        csrf_token=rotated_csrf,
        user=_build_user_me_response(user, role, system_icon_url),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LogoutResponse:
    """Revoke all active JWTs for the user by incrementing token_version and clearing cookies.

    Note: Incrementing the user-level token_version invalidates all active tokens
    for that user across all devices/tabs immediately.
    """
    await db.execute(
        update(User)
        .where(User.id == current_user.id)
        .values(token_version=User.token_version + 1)
    )
    await db.commit()

    _clear_auth_cookies(response)
    response.headers["Cache-Control"] = "no-store"
    return LogoutResponse(message="Logged out successfully")


@router.get("/me", response_model=UserMeResponse)
async def me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserMeResponse:
    """Return the authenticated user's profile and active system role.

    ``password_hash`` is deliberately excluded from the response model.
    Suspended or unassigned users receive ``role = None``.
    """
    role, system_icon_url = await _fetch_system_access(current_user, db)
    return _build_user_me_response(current_user, role, system_icon_url)


@router.patch("/me", response_model=UserMeResponse)
@router.patch("/me/", response_model=UserMeResponse, include_in_schema=False)
async def update_me(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserMeResponse:
    """Update the authenticated user's own name, phone number, and/or profile photo.

    Email is locked and can only be edited by an admin of the system.
    """
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Update payload cannot be empty",
        )

    if "name" in updates:
        if updates["name"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Name cannot be null.",
            )
        current_user.name = updates["name"]

    if "phone" in updates:
        current_user.phone = updates["phone"]

    if "avatar_url" in updates:
        current_user.avatar_url = updates["avatar_url"]

    current_user.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(current_user)

    role, system_icon_url = await _fetch_system_access(current_user, db)
    return _build_user_me_response(current_user, role, system_icon_url)
