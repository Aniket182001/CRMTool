"""Authentication endpoints: CSRF bootstrap, cookie login, logout, and current-user profile."""
import logging
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, verify_password
from app.models.crm import MembershipStatus, Organization, OrganizationMembership, User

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


class UserMembershipItemResponse(BaseModel):
    organization_id: str
    organization_name: str
    role: str
    is_active: bool


class UserMeResponse(BaseModel):
    id: str
    name: str
    email: str
    is_active: bool
    created_at: datetime
    memberships: List[UserMembershipItemResponse] = []

    model_config = {"from_attributes": True}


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


async def _fetch_active_memberships(
    user: User, db: AsyncSession
) -> List[UserMembershipItemResponse]:
    """Load only active organization memberships belonging to the authenticated user."""
    stmt = (
        select(OrganizationMembership, Organization)
        .join(Organization, OrganizationMembership.organization_id == Organization.id)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
        )
        .order_by(OrganizationMembership.created_at.asc(), Organization.id.asc())
    )
    res = await db.execute(stmt)
    return [
        UserMembershipItemResponse(
            organization_id=str(org.id),
            organization_name=org.name,
            role=membership.role,
            is_active=True,
        )
        for membership, org in res.all()
    ]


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

    memberships = await _fetch_active_memberships(user, db)
    return LoginResponse(
        authenticated=True,
        csrf_token=rotated_csrf,
        user=UserMeResponse(
            id=str(user.id),
            name=user.name,
            email=user.email,
            is_active=user.is_active,
            created_at=user.created_at,
            memberships=memberships,
        ),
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
    """Return the authenticated user's profile and active organization memberships.

    ``password_hash`` is deliberately excluded from the response model.
    Suspended or inactive memberships are omitted.
    """
    memberships = await _fetch_active_memberships(current_user, db)
    return UserMeResponse(
        id=str(current_user.id),
        name=current_user.name,
        email=current_user.email,
        is_active=current_user.is_active,
        created_at=current_user.created_at,
        memberships=memberships,
    )
