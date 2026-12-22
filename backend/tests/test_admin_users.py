"""Tests for organization-scoped Admin User Management endpoints."""
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password, verify_password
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


async def _seed_admin_fixture(db: AsyncSession):
    suffix = uuid.uuid4().hex[:6]
    org = Organization(name="Main Org", slug=f"main-{suffix}")
    other_org = Organization(name="Other Org", slug=f"other-{suffix}")
    db.add_all([org, other_org])
    await db.flush()

    admin = User(
        name="Org Admin",
        email=f"admin-{suffix}@example.com",
        password_hash=hash_password("AdminPass123!"),
        is_active=True,
    )
    member = User(
        name="Regular Member",
        email=f"member-{suffix}@example.com",
        password_hash=hash_password("MemberPass123!"),
        is_active=True,
    )
    other_org_user = User(
        name="Shared User",
        email=f"shared-{suffix}@example.com",
        password_hash=hash_password("SharedPass123!"),
        is_active=True,
    )
    outsider = User(
        name="Outsider Admin",
        email=f"outsider-{suffix}@example.com",
        password_hash=hash_password("OutsiderPass123!"),
        is_active=True,
    )
    db.add_all([admin, member, other_org_user, outsider])
    await db.flush()

    db.add_all(
        [
            OrganizationMembership(
                organization_id=org.id,
                user_id=admin.id,
                role=OrgRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                organization_id=org.id,
                user_id=member.id,
                role=OrgRole.MEMBER.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                organization_id=org.id,
                user_id=other_org_user.id,
                role=OrgRole.MEMBER.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                organization_id=other_org.id,
                user_id=other_org_user.id,
                role=OrgRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                organization_id=other_org.id,
                user_id=outsider.id,
                role=OrgRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
        ]
    )
    await db.commit()
    return org, other_org, admin, member, other_org_user, outsider


@pytest.mark.asyncio
async def test_admin_users_rbac_blocks_members_and_outsiders(client: AsyncClient, db_session: AsyncSession):
    org, _, _, member, _, outsider = await _seed_admin_fixture(db_session)

    # Regular member gets 403
    res_member = await client.get(f"/api/v1/organizations/{org.id}/users", headers=auth_headers(member))
    assert res_member.status_code == 403

    res_create = await client.post(
        f"/api/v1/organizations/{org.id}/users",
        headers=auth_headers(member),
        json={"name": "New", "email": "new@example.com", "password": "Password123!", "role": "MEMBER"},
    )
    assert res_create.status_code == 403

    # Non-member gets generic 404
    res_outsider = await client.get(f"/api/v1/organizations/{org.id}/users", headers=auth_headers(outsider))
    assert res_outsider.status_code == 404


@pytest.mark.asyncio
async def test_admin_can_list_create_and_update_user_with_password_reset(
    client: AsyncClient, db_session: AsyncSession
):
    org, _, admin, member, shared_user, _ = await _seed_admin_fixture(db_session)

    # List existing org users
    res_list = await client.get(f"/api/v1/organizations/{org.id}/users", headers=auth_headers(admin))
    assert res_list.status_code == 200
    items = res_list.json()
    assert len(items) == 3
    by_email = {u["email"]: u for u in items}
    assert by_email[shared_user.email]["has_other_organizations"] is True
    assert by_email[member.email]["has_other_organizations"] is False

    # Create user
    res_create = await client.post(
        f"/api/v1/organizations/{org.id}/users",
        headers=auth_headers(admin),
        json={
            "name": "Priya Verma",
            "email": "Priya.Verma@Example.com",
            "password": "InitialPass123!",
            "role": "MEMBER",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["email"] == "priya.verma@example.com"
    assert created["role"] == "MEMBER"
    assert created["membership_status"] == "ACTIVE"
    created_id = uuid.UUID(created["user_id"])

    # Duplicate email fails with 409
    res_dup = await client.post(
        f"/api/v1/organizations/{org.id}/users",
        headers=auth_headers(admin),
        json={
            "name": "Duplicate",
            "email": "priya.verma@example.com",
            "password": "AnotherPass123!",
            "role": "MEMBER",
        },
    )
    assert res_dup.status_code == 409

    # Update user's name, email, role, and password
    res_patch = await client.patch(
        f"/api/v1/organizations/{org.id}/users/{created_id}",
        headers=auth_headers(admin),
        json={
            "name": "Priya K Verma",
            "email": "priya.k@example.com",
            "password": "UpdatedPass456!",
            "role": "ADMIN",
            "membership_status": "ACTIVE",
        },
    )
    assert res_patch.status_code == 200
    updated = res_patch.json()
    assert updated["name"] == "Priya K Verma"
    assert updated["email"] == "priya.k@example.com"
    assert updated["role"] == "ADMIN"

    db_user = await db_session.scalar(select(User).where(User.id == created_id))
    assert db_user is not None
    assert db_user.token_version == 2
    assert verify_password("UpdatedPass456!", db_user.password_hash)

    # Multi-org user: role update allowed, global password/name/email blocked with 403
    res_shared_role = await client.patch(
        f"/api/v1/organizations/{org.id}/users/{shared_user.id}",
        headers=auth_headers(admin),
        json={"role": "ADMIN"},
    )
    assert res_shared_role.status_code == 200

    res_shared_pw = await client.patch(
        f"/api/v1/organizations/{org.id}/users/{shared_user.id}",
        headers=auth_headers(admin),
        json={"password": "HijackAttempt123!"},
    )
    assert res_shared_pw.status_code == 403


@pytest.mark.asyncio
async def test_admin_self_and_last_admin_protections(client: AsyncClient, db_session: AsyncSession):
    org, _, admin, member, _, _ = await _seed_admin_fixture(db_session)

    # Self-demotion / self-delete blocked
    res_self_demote = await client.patch(
        f"/api/v1/organizations/{org.id}/users/{admin.id}",
        headers=auth_headers(admin),
        json={"role": "MEMBER"},
    )
    assert res_self_demote.status_code == 400

    res_self_delete = await client.delete(
        f"/api/v1/organizations/{org.id}/users/{admin.id}",
        headers=auth_headers(admin),
    )
    assert res_self_delete.status_code == 400

    # Regular member has 0 leads -> delete removes user completely
    res_del_member = await client.delete(
        f"/api/v1/organizations/{org.id}/users/{member.id}",
        headers=auth_headers(admin),
    )
    assert res_del_member.status_code == 200
    assert res_del_member.json()["action"] == "deleted_user"
    assert await db_session.scalar(select(User).where(User.id == member.id)) is None


@pytest.mark.asyncio
async def test_admin_delete_user_reassigns_owned_leads_and_preserves_multi_org_user(
    client: AsyncClient, db_session: AsyncSession
):
    org, other_org, admin, member, shared_user, _ = await _seed_admin_fixture(db_session)

    lead = Lead(
        organization_id=org.id,
        owner_id=member.id,
        created_by_id=member.id,
        first_name="Kabir",
        phone_1="+919800001111",
    )
    db_session.add(lead)
    await db_session.flush()
    db_session.add(
        LeadAccess(
            lead_id=lead.id,
            user_id=admin.id,
            permission=LeadPermission.EDIT.value,
            granted_by_id=member.id,
        )
    )
    await db_session.commit()

    # Delete without transfer_to_user_id returns 409 Conflict
    res_conflict = await client.delete(
        f"/api/v1/organizations/{org.id}/users/{member.id}",
        headers=auth_headers(admin),
    )
    assert res_conflict.status_code == 409

    # Delete with transfer_to_user_id reassigns lead and deletes User record
    res_transfer = await client.delete(
        f"/api/v1/organizations/{org.id}/users/{member.id}?transfer_to_user_id={admin.id}",
        headers=auth_headers(admin),
    )
    assert res_transfer.status_code == 200
    payload = res_transfer.json()
    assert payload["action"] == "deleted_user"
    assert payload["reassigned_leads_count"] == 1

    refreshed_lead = await db_session.scalar(select(Lead).where(Lead.id == lead.id))
    assert refreshed_lead is not None
    assert refreshed_lead.owner_id == admin.id
    assert await db_session.scalar(select(User).where(User.id == member.id)) is None

    # Removing multi-org user only removes membership in org, preserving User and other_org membership
    res_shared_del = await client.delete(
        f"/api/v1/organizations/{org.id}/users/{shared_user.id}",
        headers=auth_headers(admin),
    )
    assert res_shared_del.status_code == 200
    assert res_shared_del.json()["action"] == "removed_from_organization"
    assert await db_session.scalar(select(User).where(User.id == shared_user.id)) is not None
    other_mem = await db_session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == other_org.id,
            OrganizationMembership.user_id == shared_user.id,
        )
    )
    assert other_mem is not None
