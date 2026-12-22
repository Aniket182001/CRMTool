"""Organization-scoped directory and admin user management endpoints."""
import uuid
from typing import List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_org_membership, require_org_admin
from app.core.database import get_db
from app.core.security import hash_password
from app.models.crm import (
    Lead,
    LeadAccess,
    MembershipStatus,
    OrgRole,
    OrganizationMembership,
    User,
)
from app.schemas.organization import (
    OrganizationMemberItemResponse,
    OrganizationUserAdminResponse,
    OrganizationUserCreateRequest,
    OrganizationUserDeleteResponse,
    OrganizationUserUpdateRequest,
)

router = APIRouter(
    prefix="/organizations/{organization_id}",
    tags=["Organizations"],
)


def _to_admin_user_response(
    user: User,
    membership: OrganizationMembership,
    owned_leads_count: int,
    has_other_organizations: bool,
) -> OrganizationUserAdminResponse:
    return OrganizationUserAdminResponse(
        user_id=user.id,
        name=user.name,
        email=user.email,
        role=membership.role,
        membership_status=membership.status,
        is_active=user.is_active,
        owned_leads_count=owned_leads_count,
        has_other_organizations=has_other_organizations,
        created_at=user.created_at,
    )


async def _has_other_org_memberships(
    db: AsyncSession,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> bool:
    other_id = await db.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id != organization_id,
        )
    )
    return other_id is not None


async def _count_other_active_admins(
    db: AsyncSession,
    organization_id: uuid.UUID,
    exclude_user_id: uuid.UUID,
) -> int:
    count = await db.scalar(
        select(func.count(OrganizationMembership.id))
        .join(User, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id != exclude_user_id,
            OrganizationMembership.role == OrgRole.ADMIN.value,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
    )
    return int(count or 0)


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


@router.get(
    "/users",
    response_model=List[OrganizationUserAdminResponse],
    summary="List organization users for admin management",
)
@router.get(
    "/users/",
    response_model=List[OrganizationUserAdminResponse],
    include_in_schema=False,
)
async def list_organization_users_admin(
    organization_id: uuid.UUID,
    _admin_membership: OrganizationMembership = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> List[OrganizationUserAdminResponse]:
    """Return all users belonging to organization_id with roles, status, and owned lead counts."""
    stmt = (
        select(User, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(func.lower(User.name).asc(), User.name.asc(), User.id.asc())
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    user_ids = [user.id for user, _ in rows]

    lead_counts_res = await db.execute(
        select(Lead.owner_id, func.count(Lead.id))
        .where(Lead.organization_id == organization_id)
        .group_by(Lead.owner_id)
    )
    lead_counts = {owner_id: int(total) for owner_id, total in lead_counts_res.all()}

    other_orgs_res = await db.execute(
        select(OrganizationMembership.user_id)
        .where(
            OrganizationMembership.user_id.in_(user_ids),
            OrganizationMembership.organization_id != organization_id,
        )
        .distinct()
    )
    other_org_users: Set[uuid.UUID] = {row[0] for row in other_orgs_res.all()}

    return [
        _to_admin_user_response(
            user=user,
            membership=membership,
            owned_leads_count=lead_counts.get(user.id, 0),
            has_other_organizations=user.id in other_org_users,
        )
        for user, membership in rows
    ]


@router.post(
    "/users",
    response_model=OrganizationUserAdminResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user inside the organization",
)
@router.post(
    "/users/",
    response_model=OrganizationUserAdminResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def create_organization_user(
    organization_id: uuid.UUID,
    payload: OrganizationUserCreateRequest,
    _admin_membership: OrganizationMembership = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationUserAdminResponse:
    """Create a new user account and attach it to the active organization."""
    normalized_email = str(payload.email).strip().lower()
    existing_user = await db.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    if existing_user is not None:
        in_this_org = await db.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == existing_user.id,
            )
        )
        if in_this_org is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already belongs to this organization.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    new_user = User(
        name=payload.name,
        email=normalized_email,
        password_hash=password_hash,
        is_active=True,
    )
    db.add(new_user)
    await db.flush()

    membership = OrganizationMembership(
        organization_id=organization_id,
        user_id=new_user.id,
        role=payload.role,
        status=MembershipStatus.ACTIVE.value,
    )
    db.add(membership)
    await db.commit()
    await db.refresh(new_user)
    await db.refresh(membership)

    return _to_admin_user_response(
        user=new_user,
        membership=membership,
        owned_leads_count=0,
        has_other_organizations=False,
    )


@router.patch(
    "/users/{user_id}",
    response_model=OrganizationUserAdminResponse,
    summary="Update an organization user's details, role, status, or password",
)
@router.patch(
    "/users/{user_id}/",
    response_model=OrganizationUserAdminResponse,
    include_in_schema=False,
)
async def update_organization_user(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: OrganizationUserUpdateRequest,
    admin_membership: OrganizationMembership = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationUserAdminResponse:
    """Update user identity, password, role, or status within the organization."""
    row = (
        await db.execute(
            select(User, OrganizationMembership)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                User.id == user_id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found in this organization",
        )

    target_user, target_membership = row
    has_other_orgs = await _has_other_org_memberships(db, target_user.id, organization_id)

    identity_fields_requested = any(
        val is not None
        for val in (payload.name, payload.email, payload.password, payload.is_active)
    )
    if has_other_orgs and identity_fields_requested:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify global credentials or profile for a user belonging to multiple organizations.",
        )

    next_role = payload.role if payload.role is not None else target_membership.role
    next_status = (
        payload.membership_status
        if payload.membership_status is not None
        else target_membership.status
    )
    next_is_active = payload.is_active if payload.is_active is not None else target_user.is_active

    # Prevent self-lockout
    if target_user.id == admin_membership.user_id and (
        next_role != OrgRole.ADMIN.value
        or next_status != MembershipStatus.ACTIVE.value
        or not next_is_active
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot demote, suspend, or deactivate your own admin account.",
        )

    # Prevent leaving the organization without an active admin
    was_active_admin = (
        target_membership.role == OrgRole.ADMIN.value
        and target_membership.status == MembershipStatus.ACTIVE.value
        and target_user.is_active
    )
    remains_active_admin = (
        next_role == OrgRole.ADMIN.value
        and next_status == MembershipStatus.ACTIVE.value
        and next_is_active
    )
    if was_active_admin and not remains_active_admin:
        other_admins = await _count_other_active_admins(db, organization_id, target_user.id)
        if other_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization must retain at least one active admin.",
            )

    if payload.email is not None:
        normalized_email = str(payload.email).strip().lower()
        if normalized_email != target_user.email.lower():
            duplicate = await db.scalar(
                select(User.id).where(
                    func.lower(User.email) == normalized_email,
                    User.id != target_user.id,
                )
            )
            if duplicate is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Another user with this email already exists.",
                )
            target_user.email = normalized_email

    if payload.name is not None:
        target_user.name = payload.name

    revoke_sessions = False
    if payload.password is not None:
        try:
            target_user.password_hash = hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
        revoke_sessions = True

    if payload.is_active is not None and payload.is_active != target_user.is_active:
        target_user.is_active = payload.is_active
        if not payload.is_active:
            revoke_sessions = True

    if revoke_sessions:
        target_user.token_version += 1

    target_membership.role = next_role
    target_membership.status = next_status

    await db.commit()
    await db.refresh(target_user)
    await db.refresh(target_membership)

    owned_leads_count = int(
        (
            await db.scalar(
                select(func.count(Lead.id)).where(
                    Lead.organization_id == organization_id,
                    Lead.owner_id == target_user.id,
                )
            )
        )
        or 0
    )

    return _to_admin_user_response(
        user=target_user,
        membership=target_membership,
        owned_leads_count=owned_leads_count,
        has_other_organizations=has_other_orgs,
    )


@router.delete(
    "/users/{user_id}",
    response_model=OrganizationUserDeleteResponse,
    summary="Remove or delete a user from the organization",
)
@router.delete(
    "/users/{user_id}/",
    response_model=OrganizationUserDeleteResponse,
    include_in_schema=False,
)
async def delete_organization_user(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    transfer_to_user_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Active member user_id to receive leads owned by the deleted user.",
    ),
    admin_membership: OrganizationMembership = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationUserDeleteResponse:
    """Remove a user from the organization (and delete the User record if unattached elsewhere)."""
    if user_id == admin_membership.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own admin account.",
        )

    row = (
        await db.execute(
            select(User, OrganizationMembership)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                User.id == user_id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found in this organization",
        )

    target_user, target_membership = row

    is_active_admin = (
        target_membership.role == OrgRole.ADMIN.value
        and target_membership.status == MembershipStatus.ACTIVE.value
        and target_user.is_active
    )
    if is_active_admin:
        other_admins = await _count_other_active_admins(db, organization_id, target_user.id)
        if other_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization must retain at least one active admin.",
            )

    owned_leads_count = int(
        (
            await db.scalar(
                select(func.count(Lead.id)).where(
                    Lead.organization_id == organization_id,
                    Lead.owner_id == target_user.id,
                )
            )
        )
        or 0
    )

    reassigned_count = 0
    if owned_leads_count > 0:
        if transfer_to_user_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"User owns {owned_leads_count} lead(s) in this organization. "
                    "Select a replacement owner to reassign them before deleting."
                ),
            )
        if transfer_to_user_id == target_user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Replacement owner must be a different organization member.",
            )
        replacement = await db.scalar(
            select(OrganizationMembership.id)
            .join(User, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == transfer_to_user_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                User.is_active.is_(True),
            )
        )
        if replacement is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Replacement owner must be an active member of this organization.",
            )

        owned_lead_ids_subq = select(Lead.id).where(
            Lead.organization_id == organization_id,
            Lead.owner_id == target_user.id,
        )
        await db.execute(
            delete(LeadAccess).where(
                LeadAccess.user_id == transfer_to_user_id,
                LeadAccess.lead_id.in_(owned_lead_ids_subq),
            )
        )
        await db.execute(
            update(Lead)
            .where(
                Lead.organization_id == organization_id,
                Lead.owner_id == target_user.id,
            )
            .values(owner_id=transfer_to_user_id)
        )
        reassigned_count = owned_leads_count

    # Revoke any explicit lead access grants in this organization for the removed user
    org_lead_ids_subq = select(Lead.id).where(Lead.organization_id == organization_id)
    await db.execute(
        delete(LeadAccess).where(
            LeadAccess.user_id == target_user.id,
            LeadAccess.lead_id.in_(org_lead_ids_subq),
        )
    )

    await db.delete(target_membership)
    await db.flush()

    remaining_memberships = int(
        (
            await db.scalar(
                select(func.count(OrganizationMembership.id)).where(
                    OrganizationMembership.user_id == target_user.id
                )
            )
        )
        or 0
    )
    remaining_owned_leads = int(
        (
            await db.scalar(
                select(func.count(Lead.id)).where(Lead.owner_id == target_user.id)
            )
        )
        or 0
    )

    if remaining_memberships == 0 and remaining_owned_leads == 0:
        await db.delete(target_user)
        action = "deleted_user"
    else:
        action = "removed_from_organization"

    await db.commit()

    return OrganizationUserDeleteResponse(
        deleted_user_id=user_id,
        action=action,
        reassigned_leads_count=reassigned_count,
    )
