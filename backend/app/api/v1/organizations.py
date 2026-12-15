"""Organization-scoped directory endpoints."""
import uuid
from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_org_membership
from app.core.database import get_db
from app.models.crm import MembershipStatus, OrganizationMembership, User
from app.schemas.organization import OrganizationMemberItemResponse

router = APIRouter(
    prefix="/organizations/{organization_id}",
    tags=["Organizations"],
)


@router.get(
    "/members",
    response_model=List[OrganizationMemberItemResponse],
    summary="List active members in organization",
)
@router.get(
    "/members/",
    response_model=List[OrganizationMemberItemResponse],
    include_in_schema=False,
)
async def list_organization_members(
    organization_id: uuid.UUID,
    _membership: OrganizationMembership = Depends(get_current_org_membership),
    db: AsyncSession = Depends(get_db),
) -> List[OrganizationMemberItemResponse]:
    """Return active members belonging to organization_id for UI selection pickers.

    - Accessible to any active organization member (ADMIN or MEMBER).
    - Non-members and SUSPENDED members receive generic 404 Organization not found.
    - Returns only active users with ACTIVE memberships, deterministically ordered by name.
    - Deliberately excludes email addresses and roles.
    """
    stmt = (
        select(User.id, User.name)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
        .order_by(func.lower(User.name).asc(), User.name.asc(), User.id.asc())
    )
    res = await db.execute(stmt)
    return [
        OrganizationMemberItemResponse(user_id=row.id, name=row.name)
        for row in res.all()
    ]
