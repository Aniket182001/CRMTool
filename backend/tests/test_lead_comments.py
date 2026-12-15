"""Tests for Phase 8.2: LeadComment model, unified chronological activity feed, and archived read-only rules."""
from datetime import datetime, timedelta, timezone
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Lead,
    LeadAccess,
    LeadActivity,
    LeadComment,
    LeadPermission,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
)
from tests.test_db_utils import (
    create_test_engine,
    get_test_database_url,
    setup_test_database,
    teardown_test_database,
)

TEST_DB_URL = get_test_database_url()


@pytest_asyncio.fixture(scope="function")
async def db_session():
    """Isolated test database session supporting SQLite (default) and PostgreSQL."""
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
    """HTTP client with get_db overridden to test session."""

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        yield ac
    app.dependency_overrides.pop(get_db, None)


def auth_header(user: User) -> dict:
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


def csrf_origin_headers() -> dict:
    csrf = generate_csrf_token()
    return {
        "Origin": "http://localhost:5173",
        "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf}",
        settings.CSRF_HEADER_NAME: csrf,
    }


async def _setup_org_and_users(db_session: AsyncSession):
    org = Organization(name="AIQM Feed Org", slug=f"feed-{uuid.uuid4().hex[:6]}")
    admin = User(
        name="Org Admin",
        email="admin.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    owner = User(
        name="Lead Owner",
        email="owner.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    editor = User(
        name="Shared Editor",
        email="editor.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    viewer = User(
        name="Shared Viewer",
        email="viewer.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    outsider = User(
        name="Unrelated Member",
        email="outsider.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    suspended = User(
        name="Suspended Member",
        email="suspended.feed@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    db_session.add_all([org, admin, owner, editor, viewer, outsider, suspended])
    await db_session.commit()

    db_session.add_all([
        OrganizationMembership(organization_id=org.id, user_id=admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=owner.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=editor.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=viewer.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=outsider.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=suspended.id, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value),
    ])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="Priya",
        last_name="Verma",
        phone_1="9876543210",
        notes="Original static profile note",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()

    db_session.add_all([
        LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value, granted_by_id=owner.id),
        LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value, granted_by_id=owner.id),
    ])
    await db_session.commit()
    return org, lead, admin, owner, editor, viewer, outsider, suspended


@pytest.mark.asyncio
async def test_create_comment_and_unified_chronological_feed(
    client: AsyncClient, db_session: AsyncSession
):
    """Comments and LeadActivities merge chronologically without duplicating records or exposing emails."""
    org, lead, admin, owner, editor, viewer, _, _ = await _setup_org_and_users(db_session)

    # 1. Owner posts comment -> 201 Created, no actor_email, Lead.notes untouched
    res_c = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments",
        json={"content": "  Spoke with candidate about MBA batch  "},
        headers=auth_header(owner),
    )
    assert res_c.status_code == 201
    c_data = res_c.json()
    assert c_data["kind"] == "comment"
    assert c_data["content"] == "Spoke with candidate about MBA batch"
    assert c_data["actor_id"] == str(owner.id)
    assert c_data["actor_name"] == owner.name
    assert "actor_email" not in c_data
    assert owner.email not in res_c.text

    # 2. Trigger system activity via status change PATCH
    res_patch = await client.patch(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}",
        json={"status": "Interested"},
        headers=auth_header(editor),
    )
    assert res_patch.status_code == 200

    # 3. Admin posts a second comment
    res_c2 = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments/",
        json={"content": "Approved scholarship inquiry"},
        headers=auth_header(admin),
    )
    assert res_c2.status_code == 201

    # Verify Lead.notes remained completely unchanged
    await db_session.refresh(lead)
    assert lead.notes == "Original static profile note"

    # Verify tables were NOT cross-duplicated
    c_count = (await db_session.execute(select(func.count()).select_from(LeadComment).where(LeadComment.lead_id == lead.id))).scalar_one()
    a_count = (await db_session.execute(select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalar_one()
    assert c_count == 2
    assert a_count == 1

    # 4. Shared VIEW user can inspect combined feed (GET /activities)
    res_feed_desc = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities",
        headers=auth_header(viewer),
    )
    assert res_feed_desc.status_code == 200
    feed_desc = res_feed_desc.json()
    assert feed_desc["total"] == 3
    assert [item["kind"] for item in feed_desc["items"]] == ["comment", "activity", "comment"]
    assert feed_desc["items"][1]["activity_type"] == "lead_status_changed"
    assert feed_desc["items"][1]["activity_metadata"]["new_status"] == "Interested"
    for item in feed_desc["items"]:
        assert "actor_email" not in item
    assert "aiqm.edu" not in res_feed_desc.text

    # 5. Ascending chronological order & entry_type filters
    res_asc = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities?sort_order=asc",
        headers=auth_header(viewer),
    )
    assert [item["content"] for item in res_asc.json()["items"]][0] == "Spoke with candidate about MBA batch"

    res_only_comments = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities?entry_type=comment",
        headers=auth_header(viewer),
    )
    assert res_only_comments.json()["total"] == 2
    assert all(i["kind"] == "comment" for i in res_only_comments.json()["items"])

    res_only_activities = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities?entry_type=activity",
        headers=auth_header(viewer),
    )
    assert res_only_activities.json()["total"] == 1
    assert res_only_activities.json()["items"][0]["kind"] == "activity"


@pytest.mark.asyncio
async def test_feed_deterministic_tie_breaking_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    """Equal timestamps paginate deterministically without duplicates or dropped items."""
    org, lead, _, owner, _, _, _, _ = await _setup_org_and_users(db_session)
    same_ts = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

    items = [
        LeadComment(
            id=uuid.UUID(f"00000000-0000-4000-8000-00000000000{i}"),
            lead_id=lead.id,
            author_id=owner.id,
            content=f"Comment {i}",
            created_at=same_ts,
            updated_at=same_ts,
        )
        for i in range(1, 4)
    ]
    items.append(
        LeadActivity(
            id=uuid.UUID("00000000-0000-4000-8000-000000000009"),
            lead_id=lead.id,
            actor_id=owner.id,
            activity_type="lead_status_changed",
            description="Status changed",
            activity_metadata={"new_status": "Interested"},
            created_at=same_ts,
        )
    )
    db_session.add_all(items)
    await db_session.commit()

    p1 = (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities?page=1&page_size=2", headers=auth_header(owner))).json()
    p2 = (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities?page=2&page_size=2", headers=auth_header(owner))).json()
    assert p1["total"] == 4
    assert p2["total"] == 4
    ids_p1 = [i["id"] for i in p1["items"]]
    ids_p2 = [i["id"] for i in p2["items"]]
    assert len(set(ids_p1 + ids_p2)) == 4


@pytest.mark.asyncio
async def test_comment_authorization_cross_org_archived_and_deleted_author(
    client: AsyncClient, db_session: AsyncSession
):
    """Verify VIEW cannot comment, outsider/cross-org denied, archived is read-only, deleted author safe."""
    org, lead, admin, owner, editor, viewer, outsider, suspended = await _setup_org_and_users(db_session)

    # Other org admin
    other_org = Organization(name="Other Org", slug=f"other-{uuid.uuid4().hex[:6]}")
    other_admin = User(name="Other Admin", email="other.adm@aiqm.edu", password_hash=hash_password("Pass12345!"))
    db_session.add_all([other_org, other_admin])
    await db_session.commit()
    db_session.add(OrganizationMembership(organization_id=other_org.id, user_id=other_admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value))
    await db_session.commit()

    # 1. Shared VIEW user cannot POST comment -> 403
    r_view = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments",
        json={"content": "Viewer trying to post"},
        headers=auth_header(viewer),
    )
    assert r_view.status_code == 403

    # 2. Unrelated org member -> 403 on GET and POST
    assert (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities", headers=auth_header(outsider))).status_code == 403
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "Hi"}, headers=auth_header(outsider))).status_code == 403

    # 3. Suspended member & cross-org user -> 404
    assert (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities", headers=auth_header(suspended))).status_code == 404
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "Hi"}, headers=auth_header(other_admin))).status_code == 404

    # 4. Unauthenticated -> 401
    assert (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities")).status_code == 401
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "Hi"}, headers=csrf_origin_headers())).status_code == 401

    # 5. Validation errors: whitespace, oversized, extra field -> 422
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "   "}, headers=auth_header(owner))).status_code == 422
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "x" * 5001}, headers=auth_header(owner))).status_code == 422
    assert (await client.post(f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments", json={"content": "Valid", "extra": 1}, headers=auth_header(owner))).status_code == 422

    # 6. Post comment by editor, then delete editor -> feed still loads safely with actor_name=None
    r_ed = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments",
        json={"content": "Editor note before departure"},
        headers=auth_header(editor),
    )
    assert r_ed.status_code == 201
    await db_session.delete(editor)
    await db_session.commit()

    feed_after_del = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities",
        headers=auth_header(owner),
    )
    assert feed_after_del.status_code == 200
    assert feed_after_del.json()["items"][0]["actor_id"] is None
    assert feed_after_del.json()["items"][0]["actor_name"] is None
    assert feed_after_del.json()["items"][0]["content"] == "Editor note before departure"

    # 7. Archive lead -> GET /activities succeeds (200), POST /comments rejected (400)
    arch_res = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/archive",
        headers=auth_header(admin),
    )
    assert arch_res.status_code == 200

    assert (await client.get(f"/api/v1/organizations/{org.id}/leads/{lead.id}/activities", headers=auth_header(viewer))).status_code == 200
    r_arch_comment = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead.id}/comments",
        json={"content": "Should fail while archived"},
        headers=auth_header(owner),
    )
    assert r_arch_comment.status_code == 400
    assert "archived" in r_arch_comment.json()["detail"].lower()
