"""Tests for per-user notifications, event triggers, follow-up deduplication, and preferences."""
from datetime import datetime, timedelta, timezone
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Lead,
    LeadAccess,
    LeadPermission,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
    UserNotification,
)
from tests.test_db_utils import (
    create_test_engine,
    get_test_database_url,
    setup_test_database,
    teardown_test_database,
)


@pytest_asyncio.fixture(scope="function")
async def db_session():
    engine = create_test_engine()
    await setup_test_database(engine)
    session_maker = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_maker() as session:
        yield session
    await teardown_test_database(engine)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        yield ac
    app.dependency_overrides.pop(get_db, None)


def auth_headers(user: User) -> dict:
    token = create_access_token(
        subject=str(user.id),
        token_version=getattr(user, "token_version", 1) or 1,
    )
    csrf = generate_csrf_token()
    return {
        "Origin": "http://localhost:5173",
        "Cookie": f"{settings.AUTH_COOKIE_NAME}={token}; {settings.CSRF_COOKIE_NAME}={csrf}",
        settings.CSRF_HEADER_NAME: csrf,
    }


async def _seed_system_users(db: AsyncSession):
    system = Organization(name="Notification ERP", slug="default")
    admin = User(
        name="Admin One",
        email="admin.notif@example.com",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    owner = User(
        name="Rep Owner",
        email="owner.notif@example.com",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    shared = User(
        name="Rep Shared",
        email="shared.notif@example.com",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    outsider = User(
        name="Rep Other",
        email="other.notif@example.com",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    suspended = User(
        name="Suspended User",
        email="susp.notif@example.com",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db.add_all([system, admin, owner, shared, outsider, suspended])
    await db.flush()
    db.add_all([
        OrganizationMembership(organization_id=system.id, user_id=admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=owner.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=shared.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=outsider.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=suspended.id, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value),
    ])
    await db.commit()
    return system, admin, owner, shared, outsider, suspended


@pytest.mark.asyncio
async def test_notification_events_assignment_sharing_comment_status_and_isolation(
    client: AsyncClient, db_session: AsyncSession
):
    _, admin, owner, shared, outsider, suspended = await _seed_system_users(db_session)

    # 1. Admin creates lead assigned to owner -> owner gets lead_assigned; admin does not
    res_create = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Kabir",
            "last_name": "Verma",
            "phone_1": "+919800001234",
            "owner_id": str(owner.id),
        },
        headers=auth_headers(admin),
    )
    assert res_create.status_code == 201
    lead_id = res_create.json()["id"]

    # Admin creates self-owned lead -> NO self-notification
    res_self_lead = await client.post(
        "/api/v1/leads",
        json={"first_name": "SelfLead", "phone_1": "+919800009999"},
        headers=auth_headers(admin),
    )
    assert res_self_lead.status_code == 201

    owner_feed = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert owner_feed["unread_count"] == 1
    assert owner_feed["items"][0]["event_type"] == "lead_assigned"
    assert "Kabir Verma" in owner_feed["items"][0]["message"]
    assert owner_feed["items"][0]["lead_id"] == lead_id

    admin_feed = (await client.get("/api/v1/notifications", headers=auth_headers(admin))).json()
    assert admin_feed["unread_count"] == 0
    assert admin_feed["items"] == []

    # 2. Owner shares lead with `shared` -> VIEW grant -> lead_shared; repeat VIEW -> no duplicate; upgrade to EDIT -> lead_access_updated
    assert (
        await client.put(
            f"/api/v1/leads/{lead_id}/access/{shared.id}",
            json={"permission": "VIEW"},
            headers=auth_headers(owner),
        )
    ).status_code == 200
    assert (
        await client.put(
            f"/api/v1/leads/{lead_id}/access/{shared.id}",
            json={"permission": "VIEW"},
            headers=auth_headers(owner),
        )
    ).status_code == 200
    assert (
        await client.put(
            f"/api/v1/leads/{lead_id}/access/{shared.id}",
            json={"permission": "EDIT"},
            headers=auth_headers(owner),
        )
    ).status_code == 200

    shared_feed = (await client.get("/api/v1/notifications", headers=auth_headers(shared))).json()
    assert shared_feed["unread_count"] == 2
    assert [i["event_type"] for i in shared_feed["items"]] == ["lead_access_updated", "lead_shared"]

    # 3. `shared` posts comment & changes status -> owner gets notifications; `shared` does not; `outsider` gets nothing
    assert (
        await client.post(
            f"/api/v1/leads/{lead_id}/comments",
            json={"content": "Candidate requested fee details."},
            headers=auth_headers(shared),
        )
    ).status_code == 201
    assert (
        await client.patch(
            f"/api/v1/leads/{lead_id}",
            json={"status": "Interested"},
            headers=auth_headers(shared),
        )
    ).status_code == 200

    owner_feed2 = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert owner_feed2["unread_count"] == 3
    assert [i["event_type"] for i in owner_feed2["items"]] == [
        "lead_status_changed",
        "lead_commented",
        "lead_assigned",
    ]
    outsider_feed = (await client.get("/api/v1/notifications", headers=auth_headers(outsider))).json()
    assert outsider_feed["unread_count"] == 0
    assert outsider_feed["items"] == []

    # 4. Per-user read isolation: `shared` cannot mark `owner`'s notification read -> 404
    target_notif_id = owner_feed2["items"][0]["id"]
    res_cross_read = await client.post(
        f"/api/v1/notifications/{target_notif_id}/read",
        headers=auth_headers(shared),
    )
    assert res_cross_read.status_code == 404

    # Owner marks one read -> unread_count drops 3 -> 2; mark-all drops 2 -> 0
    res_read_one = await client.post(
        f"/api/v1/notifications/{target_notif_id}/read",
        headers=auth_headers(owner),
    )
    assert res_read_one.status_code == 200
    assert res_read_one.json()["notification"]["is_read"] is True
    assert res_read_one.json()["unread_count"] == 2

    res_read_all = await client.post("/api/v1/notifications/read-all", headers=auth_headers(owner))
    assert res_read_all.status_code == 200
    assert res_read_all.json() == {"marked_count": 2, "unread_count": 0}
    assert (await client.get("/api/v1/notifications", headers=auth_headers(shared))).json()["unread_count"] == 2

    # 5. Suspended user blocked with 403
    assert (await client.get("/api/v1/notifications", headers=auth_headers(suspended))).status_code == 403
    assert (await client.get("/api/v1/notifications")).status_code == 401


@pytest.mark.asyncio
async def test_notification_followup_reminders_deduplicate_across_refreshes(
    client: AsyncClient, db_session: AsyncSession
):
    system, _, owner, shared, outsider, _ = await _seed_system_users(db_session)
    now = datetime.now(timezone.utc)

    due_soon = Lead(
        lead_code="LD0001",
        organization_id=system.id,
        owner_id=owner.id,
        first_name="Soon",
        phone_1="+919800001001",
        next_follow_up=now + timedelta(minutes=8),
    )
    overdue = Lead(
        lead_code="LD0002",
        organization_id=system.id,
        owner_id=owner.id,
        first_name="Overdue",
        phone_1="+919800001002",
        next_follow_up=now - timedelta(minutes=25),
    )
    archived_overdue = Lead(
        lead_code="LD0003",
        organization_id=system.id,
        owner_id=owner.id,
        first_name="ArchivedLead",
        phone_1="+919800001003",
        next_follow_up=now - timedelta(hours=1),
        archived_at=now,
    )
    future_lead = Lead(
        lead_code="LD0004",
        organization_id=system.id,
        owner_id=owner.id,
        first_name="FarFuture",
        phone_1="+919800001004",
        next_follow_up=now + timedelta(hours=4),
    )
    db_session.add_all([due_soon, overdue, archived_overdue, future_lead])
    await db_session.flush()
    db_session.add(
        LeadAccess(
            lead_id=overdue.id,
            user_id=shared.id,
            permission=LeadPermission.VIEW.value,
            granted_by_id=owner.id,
        )
    )
    await db_session.commit()

    # Initial poll generates due_soon + overdue for owner (excludes archived and far-future)
    first = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert first["unread_count"] == 2
    assert {i["event_type"] for i in first["items"]} == {"followup_due_soon", "followup_overdue"}

    # Repeated refreshes must NOT create duplicate reminders
    second = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert second["unread_count"] == 2
    assert second["total"] == 2

    # Shared user receives reminder only for the shared overdue lead; outsider gets 0
    shared_feed = (await client.get("/api/v1/notifications", headers=auth_headers(shared))).json()
    assert shared_feed["unread_count"] == 1
    assert shared_feed["items"][0]["lead_id"] == str(overdue.id)
    assert (await client.get("/api/v1/notifications", headers=auth_headers(outsider))).json()["total"] == 0

    # Rescheduling next_follow_up triggers a fresh reminder on the new timestamp
    new_due = (now - timedelta(minutes=5)).isoformat()
    res_reschedule = await client.patch(
        f"/api/v1/leads/{overdue.id}",
        json={"next_follow_up": new_due},
        headers=auth_headers(owner),
    )
    assert res_reschedule.status_code == 200
    third = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert third["total"] == 3


@pytest.mark.asyncio
async def test_notification_sound_preference_persists_per_user(
    client: AsyncClient, db_session: AsyncSession
):
    _, admin, owner, _, _, _ = await _seed_system_users(db_session)

    # Default is unmuted
    initial_owner = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert initial_owner["sound_muted"] is False

    # Owner mutes sound
    res_mute = await client.patch(
        "/api/v1/notifications/preferences",
        json={"sound_muted": True},
        headers=auth_headers(owner),
    )
    assert res_mute.status_code == 200
    assert res_mute.json() == {"sound_muted": True}

    # Persists on reload for owner, while admin remains unmuted
    reloaded_owner = (await client.get("/api/v1/notifications", headers=auth_headers(owner))).json()
    assert reloaded_owner["sound_muted"] is True
    admin_state = (await client.get("/api/v1/notifications", headers=auth_headers(admin))).json()
    assert admin_state["sound_muted"] is False


@pytest.mark.asyncio
async def test_ownership_transfer_notifies_new_owner_only(
    client: AsyncClient, db_session: AsyncSession
):
    system, admin, owner, shared, _, _ = await _seed_system_users(db_session)
    lead = Lead(
        lead_code="LD0010",
        organization_id=system.id,
        owner_id=owner.id,
        first_name="TransferTarget",
        phone_1="+919800001010",
    )
    db_session.add(lead)
    await db_session.commit()

    res = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(shared.id)},
        headers=auth_headers(admin),
    )
    assert res.status_code == 200

    shared_notifs = (await db_session.scalars(select(UserNotification).where(UserNotification.user_id == shared.id))).all()
    assert len(shared_notifs) == 1
    assert shared_notifs[0].event_type == "lead_assigned"
    assert (await db_session.scalars(select(UserNotification).where(UserNotification.user_id == admin.id))).all() == []
