"""Service helpers for creating user-scoped notifications and syncing follow-up reminders."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crm import (
    Lead,
    LeadAccess,
    MembershipStatus,
    OrganizationMembership,
    User,
    UserNotification,
)

logger = logging.getLogger(__name__)

FOLLOWUP_UPCOMING_WINDOW_MINUTES = 15


def format_lead_label(lead: Lead) -> str:
    """Build a human-readable lead name with code (when available)."""
    full_name = f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name
    if lead.lead_code:
        return f"{full_name} ({lead.lead_code})"
    return full_name


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def get_lead_notification_recipients(
    db: AsyncSession,
    lead: Lead,
    *,
    exclude_user_id: Optional[uuid.UUID] = None,
) -> List[uuid.UUID]:
    """Return active users in the system who own or have shared access to a lead."""
    access_rows = (
        await db.execute(select(LeadAccess.user_id).where(LeadAccess.lead_id == lead.id))
    ).scalars().all()

    candidate_ids = {lead.owner_id, *access_rows}
    if exclude_user_id is not None:
        candidate_ids.discard(exclude_user_id)
    if not candidate_ids:
        return []

    active_ids = (
        await db.execute(
            select(User.id)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                User.id.in_(candidate_ids),
                User.is_active.is_(True),
                OrganizationMembership.organization_id == lead.organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            )
        )
    ).scalars().all()
    return list(dict.fromkeys(active_ids))


async def enqueue_notifications(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    recipient_user_ids: Iterable[uuid.UUID],
    event_type: str,
    title: str,
    message: str,
    actor_id: Optional[uuid.UUID] = None,
    lead_id: Optional[uuid.UUID] = None,
    lead_code: Optional[str] = None,
    dedupe_key: Optional[str] = None,
) -> List[UserNotification]:
    """Stage UserNotification rows in the current session for active eligible recipients."""
    unique_candidates = [
        uid for uid in dict.fromkeys(recipient_user_ids)
        if uid is not None and uid != actor_id
    ]
    if not unique_candidates:
        return []

    active_recipients = (
        await db.execute(
            select(User.id)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                User.id.in_(unique_candidates),
                User.is_active.is_(True),
                OrganizationMembership.organization_id == system_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            )
        )
    ).scalars().all()

    created: List[UserNotification] = []
    for uid in active_recipients:
        if dedupe_key is not None:
            exists = await db.scalar(
                select(UserNotification.id).where(
                    UserNotification.user_id == uid,
                    UserNotification.dedupe_key == dedupe_key,
                )
            )
            if exists is not None:
                continue

        notif = UserNotification(
            organization_id=system_id,
            user_id=uid,
            actor_id=actor_id,
            lead_id=lead_id,
            event_type=event_type,
            title=title[:180],
            message=message,
            lead_code=lead_code,
            is_read=False,
            dedupe_key=dedupe_key,
        )
        db.add(notif)
        created.append(notif)
    return created


async def sync_followup_notifications_for_user(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    user_id: uuid.UUID,
    window_minutes: int = FOLLOWUP_UPCOMING_WINDOW_MINUTES,
) -> int:
    """Create deduplicated due-soon and overdue follow-up reminders for one user.

    Only considers active, unarchived leads where the user is either the owner or
    holds an explicit LeadAccess share, preventing cross-rep spam and duplicates across refreshes.
    """
    now_utc = datetime.now(timezone.utc)
    horizon_utc = now_utc + timedelta(minutes=window_minutes)

    shared_lead_ids = select(LeadAccess.lead_id).where(LeadAccess.user_id == user_id)
    stmt = select(Lead).where(
        Lead.organization_id == system_id,
        Lead.archived_at.is_(None),
        Lead.next_follow_up.is_not(None),
        Lead.next_follow_up <= horizon_utc,
        (Lead.owner_id == user_id) | Lead.id.in_(shared_lead_ids),
    )
    due_leads: Sequence[Lead] = (await db.execute(stmt)).scalars().all()
    if not due_leads:
        return 0

    candidates: List[tuple[Lead, str, str, str, str]] = []
    dedupe_keys: List[str] = []
    for lead in due_leads:
        if lead.next_follow_up is None:
            continue
        due_utc = _normalize_utc(lead.next_follow_up)
        label = format_lead_label(lead)
        if due_utc <= now_utc:
            ev = "followup_overdue"
            title = "Follow-up overdue"
            msg = f"Follow-up for {label} is overdue."
        else:
            ev = "followup_due_soon"
            title = "Follow-up due soon"
            msg = f"Follow-up for {label} is scheduled within {window_minutes} minutes."
        dkey = f"{ev}:{lead.id}:{due_utc.isoformat()}"
        candidates.append((lead, ev, title, msg, dkey))
        dedupe_keys.append(dkey)

    existing_keys = set(
        (
            await db.execute(
                select(UserNotification.dedupe_key).where(
                    UserNotification.user_id == user_id,
                    UserNotification.dedupe_key.in_(dedupe_keys),
                )
            )
        ).scalars().all()
    )

    inserted = 0
    for lead, ev, title, msg, dkey in candidates:
        if dkey in existing_keys:
            continue
        try:
            async with db.begin_nested():
                db.add(
                    UserNotification(
                        organization_id=system_id,
                        user_id=user_id,
                        actor_id=None,
                        lead_id=lead.id,
                        event_type=ev,
                        title=title,
                        message=msg,
                        lead_code=lead.lead_code,
                        is_read=False,
                        dedupe_key=dkey,
                    )
                )
                await db.flush()
            existing_keys.add(dkey)
            inserted += 1
        except IntegrityError:
            # Concurrent request/tab inserted the same deduplicated reminder first.
            existing_keys.add(dkey)

    if inserted > 0:
        await db.commit()
    return inserted
