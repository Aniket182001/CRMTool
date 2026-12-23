"""User-scoped notifications API endpoints."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_system_membership, get_current_user
from app.core.database import get_db
from app.models.crm import OrganizationMembership, User, UserNotification
from app.schemas.notifications import (
    NotificationItemResponse,
    NotificationListResponse,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdateRequest,
    NotificationReadAllResponse,
    NotificationReadResponse,
)
from app.services.notifications import sync_followup_notifications_for_user

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_notification(
    item: UserNotification,
    actor_name: str | None,
) -> NotificationItemResponse:
    return NotificationItemResponse(
        id=item.id,
        event_type=item.event_type,
        title=item.title,
        message=item.message,
        lead_id=item.lead_id,
        lead_code=item.lead_code,
        actor_id=item.actor_id,
        actor_name=actor_name,
        is_read=item.is_read,
        read_at=_ensure_utc(item.read_at),
        created_at=_ensure_utc(item.created_at) or datetime.now(timezone.utc),
    )


async def _unread_count_for_user(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    user_id: uuid.UUID,
) -> int:
    count = await db.scalar(
        select(func.count(UserNotification.id)).where(
            UserNotification.organization_id == system_id,
            UserNotification.user_id == user_id,
            UserNotification.is_read.is_(False),
        )
    )
    return int(count or 0)


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="List notifications for the authenticated user",
)
@router.get(
    "/",
    response_model=NotificationListResponse,
    include_in_schema=False,
)
async def list_notifications(
    unread_only: bool = Query(False, description="Return only unread notifications"),
    limit: int = Query(30, ge=1, le=100, description="Maximum items to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> NotificationListResponse:
    """Sync due/overdue follow-up reminders and return the caller's notification log."""
    system_id = membership.organization_id
    await sync_followup_notifications_for_user(
        db,
        system_id=system_id,
        user_id=current_user.id,
    )

    filters = [
        UserNotification.organization_id == system_id,
        UserNotification.user_id == current_user.id,
    ]
    if unread_only:
        filters.append(UserNotification.is_read.is_(False))

    total = int(
        (await db.scalar(select(func.count(UserNotification.id)).where(*filters))) or 0
    )
    unread_count = await _unread_count_for_user(
        db,
        system_id=system_id,
        user_id=current_user.id,
    )

    rows = (
        await db.execute(
            select(UserNotification, User.name)
            .outerjoin(User, UserNotification.actor_id == User.id)
            .where(*filters)
            .order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()

    return NotificationListResponse(
        items=[_serialize_notification(n, actor_name) for n, actor_name in rows],
        total=total,
        unread_count=unread_count,
        sound_muted=bool(current_user.notification_sound_muted),
    )


@router.post(
    "/read-all",
    response_model=NotificationReadAllResponse,
    summary="Mark all notifications as read for the authenticated user",
)
@router.post(
    "/read-all/",
    response_model=NotificationReadAllResponse,
    include_in_schema=False,
)
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> NotificationReadAllResponse:
    """Mark every unread notification belonging to the current user as read."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(UserNotification)
        .where(
            UserNotification.organization_id == membership.organization_id,
            UserNotification.user_id == current_user.id,
            UserNotification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    marked = int(result.rowcount or 0)
    return NotificationReadAllResponse(marked_count=marked, unread_count=0)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
    summary="Mark one notification as read",
)
@router.post(
    "/{notification_id}/read/",
    response_model=NotificationReadResponse,
    include_in_schema=False,
)
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> NotificationReadResponse:
    """Mark a single notification belonging strictly to the current user as read."""
    system_id = membership.organization_id
    row = (
        await db.execute(
            select(UserNotification, User.name)
            .outerjoin(User, UserNotification.actor_id == User.id)
            .where(
                UserNotification.id == notification_id,
                UserNotification.organization_id == system_id,
                UserNotification.user_id == current_user.id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    notif, actor_name = row
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(notif)

    unread_count = await _unread_count_for_user(
        db,
        system_id=system_id,
        user_id=current_user.id,
    )
    return NotificationReadResponse(
        notification=_serialize_notification(notif, actor_name),
        unread_count=unread_count,
    )


@router.patch(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Update notification preferences for the authenticated user",
)
@router.patch(
    "/preferences/",
    response_model=NotificationPreferencesResponse,
    include_in_schema=False,
)
async def update_notification_preferences(
    body: NotificationPreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    _: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> NotificationPreferencesResponse:
    """Persist per-user notification sound mute state."""
    current_user.notification_sound_muted = body.sound_muted
    await db.commit()
    await db.refresh(current_user)
    return NotificationPreferencesResponse(
        sound_muted=bool(current_user.notification_sound_muted)
    )
