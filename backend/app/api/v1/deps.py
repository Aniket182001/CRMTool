"""FastAPI dependencies and single-system authorization services for TrackEdge ERP."""
import enum
import logging
import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.crm import (
    Lead,
    LeadAccess,
    LeadPermission,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
)

logger = logging.getLogger(__name__)


class LeadAction(str, enum.Enum):
    """Action types for lead authorization."""
    VIEW = "VIEW"
    EDIT = "EDIT"


async def get_single_system(db: AsyncSession = Depends(get_db)) -> Organization:
    """Resolve the single system record for this installation."""
    orgs = (
        await db.execute(
            select(Organization).order_by(Organization.created_at.asc(), Organization.id.asc()).limit(2)
        )
    ).scalars().all()
    if len(orgs) == 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ERP system is not initialized. Run bootstrap_admin.py first.",
        )
    if len(orgs) > 1:
        logger.error("Single-system invariant violated: found %d system records", len(orgs))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Multiple system records detected; single-system invariant violated.",
        )
    return orgs[0]


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Extract and validate the JWT from the HttpOnly auth cookie and return the active User.

    Strict cookie-only authentication: Authorization Bearer headers are never accepted.
    Verifies both user.is_active and user.token_version against the JWT 'tv' claim.
    Raises HTTP 401 on any missing, invalid, expired, or revoked credential.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
    )

    token: Optional[str] = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if not token or not token.strip():
        raise credentials_exception

    subject, token_version = decode_access_token(token)

    try:
        user_id = uuid.UUID(subject)
    except (ValueError, AttributeError):
        raise credentials_exception

    result = await db.execute(select(User).where(User.id == user_id))
    user: User | None = result.scalar_one_or_none()

    if user is None or not user.is_active or user.token_version != token_version:
        raise credentials_exception

    return user


async def get_current_system_membership(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrganizationMembership:
    """Resolve and return the authenticated user's active role record in this ERP system."""
    system = await get_single_system(db)
    stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == system.id,
        OrganizationMembership.user_id == current_user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    membership: OrganizationMembership | None = (await db.execute(stmt)).scalar_one_or_none()

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have active access to this ERP system.",
        )

    return membership


async def require_system_admin(
    membership: OrganizationMembership = Depends(get_current_system_membership),
) -> OrganizationMembership:
    """Require the authenticated user to be an active system admin."""
    if membership.role != OrgRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins of the system are permitted to perform this action.",
        )
    return membership


async def authorize_lead_access(
    lead_id: uuid.UUID,
    user: User,
    db: AsyncSession,
    action: LeadAction = LeadAction.VIEW,
) -> Lead:
    """Core single-system authorization service for lead access.

    Verifies:
      1. User is active (otherwise 401).
      2. User has active access to the single ERP system (otherwise 403).
      3. Lead exists in the system (otherwise 404).
      4. User has permission for requested action (otherwise 403):
         - System ADMIN can VIEW and EDIT all leads in the system.
         - Lead owner (owner_id == user.id) can VIEW and EDIT.
         - User with explicit LeadAccess:
           - EDIT permission can VIEW and EDIT.
           - VIEW permission can VIEW (attempt to EDIT returns 403).
         - All other users return 403.
    """
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    system = await get_single_system(db)
    mem_stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == system.id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    membership: OrganizationMembership | None = (await db.execute(mem_stmt)).scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have active access to this ERP system.",
        )

    lead_stmt = select(Lead).where(
        Lead.id == lead_id,
        Lead.organization_id == system.id,
    )
    lead: Lead | None = (await db.execute(lead_stmt)).scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found",
        )

    if membership.role == OrgRole.ADMIN.value:
        return lead

    if lead.owner_id == user.id:
        return lead

    access_stmt = select(LeadAccess).where(
        LeadAccess.lead_id == lead.id,
        LeadAccess.user_id == user.id,
    )
    access: LeadAccess | None = (await db.execute(access_stmt)).scalar_one_or_none()
    if access is not None:
        if access.permission == LeadPermission.EDIT.value:
            return lead
        if access.permission == LeadPermission.VIEW.value and action == LeadAction.VIEW:
            return lead

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Operation not permitted",
    )


async def require_lead_view(
    lead_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require VIEW permission on the lead."""
    return await authorize_lead_access(
        lead_id=lead_id,
        user=current_user,
        db=db,
        action=LeadAction.VIEW,
    )


async def require_lead_edit(
    lead_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require EDIT permission on the lead."""
    return await authorize_lead_access(
        lead_id=lead_id,
        user=current_user,
        db=db,
        action=LeadAction.EDIT,
    )


async def require_lead_owner_or_admin(
    lead_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require the caller to be the Lead Owner or a System Admin.

    Shared VIEW or EDIT permissions are explicitly NOT sufficient to manage
    access or transfer ownership.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    system = await get_single_system(db)
    mem_stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == system.id,
        OrganizationMembership.user_id == current_user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    membership: OrganizationMembership | None = (await db.execute(mem_stmt)).scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have active access to this ERP system.",
        )

    lead_stmt = select(Lead).where(
        Lead.id == lead_id,
        Lead.organization_id == system.id,
    )
    lead: Lead | None = (await db.execute(lead_stmt)).scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found",
        )

    is_admin = (membership.role == OrgRole.ADMIN.value)
    is_owner = (lead.owner_id == current_user.id)
    if not (is_admin or is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted",
        )

    return lead
