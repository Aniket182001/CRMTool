"""FastAPI dependencies and authorization services for TrackEdge."""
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
    OrganizationMembership,
    OrgRole,
    User,
)

logger = logging.getLogger(__name__)


class LeadAction(str, enum.Enum):
    """Action types for lead authorization."""
    VIEW = "VIEW"
    EDIT = "EDIT"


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


async def get_current_org_membership(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrganizationMembership:
    """Resolve and return active membership of the current user in organization_id.

    Raises:
        HTTP 404: If the user is not an active member of the organization, or
        if the organization does not exist. Generic 404 prevents disclosing
        the existence of organizations to unauthorized users.
    """
    stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == current_user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    result = await db.execute(stmt)
    membership: OrganizationMembership | None = result.scalar_one_or_none()

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )

    return membership


async def require_org_admin(
    membership: OrganizationMembership = Depends(get_current_org_membership),
) -> OrganizationMembership:
    """Require the resolved active membership to have the ADMIN role.

    Raises:
        HTTP 403: If the active member does not possess the ADMIN role.
    """
    if membership.role != OrgRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted",
        )
    return membership


async def authorize_lead_access(
    lead_id: uuid.UUID,
    organization_id: uuid.UUID,
    user: User,
    db: AsyncSession,
    action: LeadAction = LeadAction.VIEW,
) -> Lead:
    """Core authorization service function for lead access.

    Verifies:
      1. User is active (otherwise 401).
      2. User has active membership in organization_id (otherwise 404).
      3. Lead exists and belongs to organization_id (otherwise 404).
      4. User has permission for requested action (otherwise 403):
         - Org ADMIN can VIEW and EDIT all leads in the organization.
         - Lead owner (owner_id == user.id) can VIEW and EDIT.
         - User with explicit LeadAccess:
           - EDIT permission can VIEW and EDIT.
           - VIEW permission can VIEW (attempt to EDIT returns 403).
         - All other members return 403.

    Returns:
        The authorized Lead instance.
    """
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    # 1. Verify active membership in organization
    mem_stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    mem_res = await db.execute(mem_stmt)
    membership: OrganizationMembership | None = mem_res.scalar_one_or_none()

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )

    # 2. Verify lead exists and strictly belongs to organization_id
    lead_stmt = select(Lead).where(
        Lead.id == lead_id,
        Lead.organization_id == organization_id,
    )
    lead_res = await db.execute(lead_stmt)
    lead: Lead | None = lead_res.scalar_one_or_none()

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found",
        )

    # 3. Check role/permission
    # Org admin can view and edit all leads in the organization
    if membership.role == OrgRole.ADMIN.value:
        return lead

    # Lead owner can view and edit their own leads
    if lead.owner_id == user.id:
        return lead

    # Check explicit LeadAccess record
    access_stmt = select(LeadAccess).where(
        LeadAccess.lead_id == lead.id,
        LeadAccess.user_id == user.id,
    )
    access_res = await db.execute(access_stmt)
    access: LeadAccess | None = access_res.scalar_one_or_none()

    if access is not None:
        if access.permission == LeadPermission.EDIT.value:
            return lead
        if access.permission == LeadPermission.VIEW.value and action == LeadAction.VIEW:
            return lead

    # In all other cases, member lacks permission
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Operation not permitted",
    )


async def require_lead_view(
    lead_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require VIEW permission on the lead."""
    return await authorize_lead_access(
        lead_id=lead_id,
        organization_id=organization_id,
        user=current_user,
        db=db,
        action=LeadAction.VIEW,
    )


async def require_lead_edit(
    lead_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require EDIT permission on the lead."""
    return await authorize_lead_access(
        lead_id=lead_id,
        organization_id=organization_id,
        user=current_user,
        db=db,
        action=LeadAction.EDIT,
    )


async def require_lead_owner_or_admin(
    lead_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Lead:
    """FastAPI dependency: require the caller to be the Lead Owner or an Org Admin.

    Shared VIEW or EDIT permissions are explicitly NOT sufficient to manage
    access or transfer ownership.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    # 1. Verify active membership in organization
    mem_stmt = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == current_user.id,
        OrganizationMembership.status == MembershipStatus.ACTIVE.value,
    )
    mem_res = await db.execute(mem_stmt)
    membership: OrganizationMembership | None = mem_res.scalar_one_or_none()

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )

    # 2. Verify lead exists and strictly belongs to organization_id
    lead_stmt = select(Lead).where(
        Lead.id == lead_id,
        Lead.organization_id == organization_id,
    )
    lead_res = await db.execute(lead_stmt)
    lead: Lead | None = lead_res.scalar_one_or_none()

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found",
        )

    # 3. Check owner or admin
    is_admin = (membership.role == OrgRole.ADMIN.value)
    is_owner = (lead.owner_id == current_user.id)

    if not (is_admin or is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted",
        )

    return lead
