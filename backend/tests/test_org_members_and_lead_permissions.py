"""Tests for Pre-8.3 backend additions: org members directory and LeadResponse.current_user_permission."""
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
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
    """Isolated test database session supporting SQLite and PostgreSQL."""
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


async def _seed_org_fixture(db_session: AsyncSession):
    org = Organization(name="Directory Org", slug=f"dir-{uuid.uuid4().hex[:6]}")
    other_org = Organization(name="Other Org", slug=f"other-{uuid.uuid4().hex[:6]}")

    admin = User(name="Zara Admin", email="zara.admin@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)
    owner = User(name="Alice Owner", email="alice.owner@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)
    editor = User(name="bob editor", email="bob.editor@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)
    viewer = User(name="Charlie Viewer", email="charlie.view@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)
    suspended_user = User(name="Suspended Member", email="susp@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)
    inactive_user = User(name="Inactive User", email="inactive@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=False)
    outsider = User(name="Outside User", email="outside@aiqm.edu", password_hash=hash_password("Pass12345!"), is_active=True)

    db_session.add_all([org, other_org, admin, owner, editor, viewer, suspended_user, inactive_user, outsider])
    await db_session.commit()

    db_session.add_all([
        OrganizationMembership(organization_id=org.id, user_id=admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=owner.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=editor.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=viewer.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=org.id, user_id=suspended_user.id, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value),
        OrganizationMembership(organization_id=org.id, user_id=inactive_user.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=other_org.id, user_id=outsider.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
    ])
    await db_session.commit()

    return {
        "org": org,
        "other_org": other_org,
        "admin": admin,
        "owner": owner,
        "editor": editor,
        "viewer": viewer,
        "suspended": suspended_user,
        "inactive": inactive_user,
        "outsider": outsider,
    }


@pytest.mark.asyncio
async def test_list_organization_members_security_filtering_and_privacy(
    client: AsyncClient, db_session: AsyncSession
):
    """Verify /members returns only active members without email/role, accessible to ADMIN and MEMBER."""
    env = await _seed_org_fixture(db_session)
    org = env["org"]

    # 1. Both ADMIN and regular MEMBER can list active members
    for caller in (env["admin"], env["owner"]):
        res = await client.get(
            f"/api/v1/organizations/{org.id}/members",
            headers=auth_headers(caller),
        )
        assert res.status_code == 200
        items = res.json()
        # Only 4 active users with ACTIVE membership (excludes suspended, inactive, outsider)
        assert [i["name"] for i in items] == [
            "Alice Owner",
            "bob editor",
            "Charlie Viewer",
            "Zara Admin",
        ]
        for item in items:
            assert set(item.keys()) == {"user_id", "name"}
        assert "aiqm.edu" not in res.text
        assert "ADMIN" not in res.text
        assert "MEMBER" not in res.text

    # 2. Trailing slash compatibility
    res_slash = await client.get(
        f"/api/v1/organizations/{org.id}/members/",
        headers=auth_headers(env["viewer"]),
    )
    assert res_slash.status_code == 200
    assert len(res_slash.json()) == 4

    # 3. Suspended member, cross-org outsider, and unknown org -> 404 Organization not found
    for blocked in (env["suspended"], env["outsider"]):
        r_blocked = await client.get(
            f"/api/v1/organizations/{org.id}/members",
            headers=auth_headers(blocked),
        )
        assert r_blocked.status_code == 404
        assert r_blocked.json()["detail"] == "Organization not found"

    r_unknown_org = await client.get(
        f"/api/v1/organizations/{uuid.uuid4()}/members",
        headers=auth_headers(env["admin"]),
    )
    assert r_unknown_org.status_code == 404

    # 4. Unauthenticated & deactivated user -> 401
    r_unauth = await client.get(f"/api/v1/organizations/{org.id}/members")
    assert r_unauth.status_code == 401

    r_inactive = await client.get(
        f"/api/v1/organizations/{org.id}/members",
        headers=auth_headers(env["inactive"]),
    )
    assert r_inactive.status_code == 401


@pytest.mark.asyncio
async def test_lead_response_current_user_permission_across_endpoints(
    client: AsyncClient, db_session: AsyncSession
):
    """Verify current_user_permission across single-lead, list, archived, update, and transfer endpoints."""
    env = await _seed_org_fixture(db_session)
    org = env["org"]
    admin = env["admin"]
    owner = env["owner"]
    editor = env["editor"]
    viewer = env["viewer"]

    # 1. POST /leads as ADMIN assigning owner=owner -> ADMIN
    res_create_admin = await client.post(
        f"/api/v1/organizations/{org.id}/leads",
        json={"first_name": "AdminAssigned", "phone_1": "9876500001", "owner_id": str(owner.id)},
        headers=auth_headers(admin),
    )
    assert res_create_admin.status_code == 201
    assert res_create_admin.json()["current_user_permission"] == "ADMIN"
    lead_shared_id = uuid.UUID(res_create_admin.json()["id"])

    # 2. POST /leads as MEMBER (owner=self) -> OWNER
    res_create_member = await client.post(
        f"/api/v1/organizations/{org.id}/leads",
        json={"first_name": "EditorOwned", "phone_1": "9876500002"},
        headers=auth_headers(editor),
    )
    assert res_create_member.status_code == 201
    assert res_create_member.json()["current_user_permission"] == "OWNER"
    lead_editor_owned_id = uuid.UUID(res_create_member.json()["id"])

    # Share lead_shared_id: editor -> EDIT, viewer -> VIEW
    # Share lead_editor_owned_id: viewer -> VIEW, owner -> VIEW (plus later tests)
    db_session.add_all([
        LeadAccess(lead_id=lead_shared_id, user_id=editor.id, permission=LeadPermission.EDIT.value, granted_by_id=owner.id),
        LeadAccess(lead_id=lead_shared_id, user_id=viewer.id, permission=LeadPermission.VIEW.value, granted_by_id=owner.id),
        LeadAccess(lead_id=lead_editor_owned_id, user_id=owner.id, permission=LeadPermission.VIEW.value, granted_by_id=editor.id),
    ])
    await db_session.commit()

    # 3. GET /leads/{lead_id} reflects exact caller permission
    for caller, expected in [
        (admin, "ADMIN"),
        (owner, "OWNER"),
        (editor, "EDIT"),
        (viewer, "VIEW"),
    ]:
        r_get = await client.get(
            f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}",
            headers=auth_headers(caller),
        )
        assert r_get.status_code == 200
        assert r_get.json()["current_user_permission"] == expected

    # 4. GET /leads list returns accurate mixed permissions for editor (OWNER + EDIT) & admin (ADMIN)
    r_list_editor = await client.get(
        f"/api/v1/organizations/{org.id}/leads",
        headers=auth_headers(editor),
    )
    assert r_list_editor.status_code == 200
    editor_perms = {item["first_name"]: item["current_user_permission"] for item in r_list_editor.json()["items"]}
    assert editor_perms == {"AdminAssigned": "EDIT", "EditorOwned": "OWNER"}

    r_list_admin = await client.get(
        f"/api/v1/organizations/{org.id}/leads",
        headers=auth_headers(admin),
    )
    assert r_list_admin.status_code == 200
    assert all(i["current_user_permission"] == "ADMIN" for i in r_list_admin.json()["items"])

    # 5. PATCH /leads/{lead_id} preserves caller permission
    r_patch_editor = await client.patch(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}",
        json={"notes": "Edited by shared editor"},
        headers=auth_headers(editor),
    )
    assert r_patch_editor.status_code == 200
    assert r_patch_editor.json()["current_user_permission"] == "EDIT"

    # 6. POST /archive, idempotent POST /archive, GET /leads/archived, and POST /restore preserve permission
    r_arch = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}/archive",
        headers=auth_headers(owner),
    )
    assert r_arch.status_code == 200
    assert r_arch.json()["current_user_permission"] == "OWNER"

    r_arch_idem = await client.patch(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}/archive",
        headers=auth_headers(admin),
    )
    assert r_arch_idem.status_code == 200
    assert r_arch_idem.json()["current_user_permission"] == "ADMIN"

    r_archived_list = await client.get(
        f"/api/v1/organizations/{org.id}/leads/archived",
        headers=auth_headers(viewer),
    )
    assert r_archived_list.status_code == 200
    assert len(r_archived_list.json()["items"]) == 1
    assert r_archived_list.json()["items"][0]["current_user_permission"] == "VIEW"

    r_restore = await client.post(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}/restore",
        headers=auth_headers(owner),
    )
    assert r_restore.status_code == 200
    assert r_restore.json()["current_user_permission"] == "OWNER"

    # 7. PATCH /owner transfer behavior:
    # Former non-admin owner transferring without residual grant -> current_user_permission becomes None
    r_transfer = await client.patch(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}/owner",
        json={"new_owner_id": str(viewer.id)},
        headers=auth_headers(owner),
    )
    assert r_transfer.status_code == 200
    assert r_transfer.json()["owner_id"] == str(viewer.id)
    assert r_transfer.json()["current_user_permission"] is None

    # New owner (viewer) now sees OWNER
    r_new_owner = await client.get(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}",
        headers=auth_headers(viewer),
    )
    assert r_new_owner.status_code == 200
    assert r_new_owner.json()["current_user_permission"] == "OWNER"

    # Admin transferring still retains ADMIN
    r_admin_transfer = await client.patch(
        f"/api/v1/organizations/{org.id}/leads/{lead_shared_id}/owner",
        json={"new_owner_id": str(owner.id)},
        headers=auth_headers(admin),
    )
    assert r_admin_transfer.status_code == 200
    assert r_admin_transfer.json()["current_user_permission"] == "ADMIN"
