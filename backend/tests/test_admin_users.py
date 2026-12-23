"""Tests for single-system Admin User Management, User Profile, and System Icon endpoints."""
import base64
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
    system = Organization(name="Main System", slug=f"system-{suffix}")
    db.add(system)
    await db.flush()

    admin = User(
        name="System Admin",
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
    unassigned = User(
        name="Unassigned User",
        email=f"unassigned-{suffix}@example.com",
        password_hash=hash_password("UnassignedPass123!"),
        is_active=True,
    )
    db.add_all([admin, member, unassigned])
    await db.flush()

    db.add_all(
        [
            OrganizationMembership(
                organization_id=system.id,
                user_id=admin.id,
                role=OrgRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                organization_id=system.id,
                user_id=member.id,
                role=OrgRole.MEMBER.value,
                status=MembershipStatus.ACTIVE.value,
            ),
        ]
    )
    await db.commit()
    return system, admin, member, unassigned


@pytest.mark.asyncio
async def test_admin_users_rbac_blocks_members_and_unassigned_users(
    client: AsyncClient, db_session: AsyncSession
):
    _, _, member, unassigned = await _seed_admin_fixture(db_session)

    # Regular member gets 403 ("admins of the system")
    res_member = await client.get("/api/v1/users", headers=auth_headers(member))
    assert res_member.status_code == 403
    assert "admins of the system" in res_member.json()["detail"].lower()

    res_create = await client.post(
        "/api/v1/users",
        headers=auth_headers(member),
        json={"name": "New", "email": "new@example.com", "password": "Password123!", "role": "MEMBER"},
    )
    assert res_create.status_code == 403

    # Active user without active system access gets 403
    res_unassigned = await client.get("/api/v1/users", headers=auth_headers(unassigned))
    assert res_unassigned.status_code == 403


@pytest.mark.asyncio
async def test_admin_can_list_create_and_update_user_with_password_reset(
    client: AsyncClient, db_session: AsyncSession
):
    _, admin, member, _ = await _seed_admin_fixture(db_session)

    # List existing system users
    res_list = await client.get("/api/v1/users", headers=auth_headers(admin))
    assert res_list.status_code == 200
    items = res_list.json()
    assert len(items) == 2
    by_email = {u["email"]: u for u in items}
    assert by_email[member.email]["role"] == "MEMBER"
    assert "has_other_organizations" not in by_email[member.email]

    # Create user
    res_create = await client.post(
        "/api/v1/users",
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
        "/api/v1/users",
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
        f"/api/v1/users/{created_id}",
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


@pytest.mark.asyncio
async def test_admin_self_and_last_admin_protections(client: AsyncClient, db_session: AsyncSession):
    system, admin, member, _ = await _seed_admin_fixture(db_session)

    # Add a second admin so we can test both self-protection and last-admin protection
    second_admin = User(
        name="Second Admin",
        email="second.admin@example.com",
        password_hash=hash_password("SecondAdmin123!"),
        is_active=True,
    )
    db_session.add(second_admin)
    await db_session.flush()
    db_session.add(
        OrganizationMembership(
            organization_id=system.id,
            user_id=second_admin.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.ACTIVE.value,
        )
    )
    await db_session.commit()

    # Self-demotion / self-delete blocked
    res_self_demote = await client.patch(
        f"/api/v1/users/{admin.id}",
        headers=auth_headers(admin),
        json={"role": "MEMBER"},
    )
    assert res_self_demote.status_code == 400

    res_self_delete = await client.delete(
        f"/api/v1/users/{admin.id}",
        headers=auth_headers(admin),
    )
    assert res_self_delete.status_code == 400

    # Admin can demote second_admin while admin remains active
    res_demote_second = await client.patch(
        f"/api/v1/users/{second_admin.id}",
        headers=auth_headers(admin),
        json={"role": "MEMBER"},
    )
    assert res_demote_second.status_code == 200

    # Now only one active admin (`admin`) remains; self-demotion/suspension/deletion stays blocked
    res_last_self_suspend = await client.patch(
        f"/api/v1/users/{admin.id}",
        headers=auth_headers(admin),
        json={"membership_status": "SUSPENDED"},
    )
    assert res_last_self_suspend.status_code == 400

    # Regular member has 0 leads -> delete removes user completely
    res_del_member = await client.delete(
        f"/api/v1/users/{member.id}",
        headers=auth_headers(admin),
    )
    assert res_del_member.status_code == 200
    assert res_del_member.json()["action"] == "deleted_user"
    assert await db_session.scalar(select(User).where(User.id == member.id)) is None


@pytest.mark.asyncio
async def test_admin_delete_user_reassigns_owned_leads(
    client: AsyncClient, db_session: AsyncSession
):
    system, admin, member, _ = await _seed_admin_fixture(db_session)

    lead = Lead(
        organization_id=system.id,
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
        f"/api/v1/users/{member.id}",
        headers=auth_headers(admin),
    )
    assert res_conflict.status_code == 409

    # Delete with transfer_to_user_id reassigns lead and deletes User record
    res_transfer = await client.delete(
        f"/api/v1/users/{member.id}?transfer_to_user_id={admin.id}",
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


@pytest.mark.asyncio
async def test_user_profile_edit_and_system_icon_rbac(
    client: AsyncClient, db_session: AsyncSession
):
    """Users can update name, phone, and avatar (email locked); system admins can set default system icon."""
    _, admin, member, unassigned = await _seed_admin_fixture(db_session)

    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00"
        b"\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    valid_png_data_url = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"

    # 1. Non-admin / unassigned user cannot set system icon -> 403
    res_member_icon = await client.patch(
        "/api/v1/system/icon",
        headers=auth_headers(member),
        json={"icon_url": valid_png_data_url},
    )
    assert res_member_icon.status_code == 403

    res_unassigned_icon = await client.patch(
        "/api/v1/system/icon",
        headers=auth_headers(unassigned),
        json={"icon_url": valid_png_data_url},
    )
    assert res_unassigned_icon.status_code == 403

    # 2. System admin sets default system icon -> exposed on GET /auth/me for member & admin
    res_admin_icon = await client.patch(
        "/api/v1/system/icon",
        headers=auth_headers(admin),
        json={"icon_url": valid_png_data_url},
    )
    assert res_admin_icon.status_code == 200
    assert res_admin_icon.json()["icon_url"] == valid_png_data_url

    res_me_member = await client.get("/api/v1/auth/me", headers=auth_headers(member))
    assert res_me_member.status_code == 200
    member_me = res_me_member.json()
    assert member_me["avatar_url"] is None
    assert member_me["role"] == "MEMBER"
    assert member_me["system_icon_url"] == valid_png_data_url

    # 3. Member cannot change email via PATCH /auth/me (locked, extra forbidden -> 422)
    res_email_attempt = await client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(member),
        json={"name": "Member Name", "email": "hacked@example.com"},
    )
    assert res_email_attempt.status_code == 422

    # 4. SVG data URL is rejected with 422
    res_svg = await client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(member),
        json={"avatar_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
    )
    assert res_svg.status_code == 422

    # 5. Member updates name, phone, and personal avatar photo
    res_update_profile = await client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(member),
        json={
            "name": "Updated Member",
            "phone": "+91 9876543210",
            "avatar_url": valid_png_data_url,
        },
    )
    assert res_update_profile.status_code == 200
    updated_me = res_update_profile.json()
    assert updated_me["name"] == "Updated Member"
    assert updated_me["phone"] == "+91 9876543210"
    assert updated_me["avatar_url"] == valid_png_data_url
    assert updated_me["email"] == member.email

    # 6. Member removes personal avatar -> reverts to null while system_icon_url remains available
    res_clear_avatar = await client.patch(
        "/api/v1/auth/me",
        headers=auth_headers(member),
        json={"avatar_url": None},
    )
    assert res_clear_avatar.status_code == 200
    cleared = res_clear_avatar.json()
    assert cleared["avatar_url"] is None
    assert cleared["system_icon_url"] == valid_png_data_url

    # 7. System admin clears system icon
    res_clear_system_icon = await client.patch(
        "/api/v1/system/icon",
        headers=auth_headers(admin),
        json={"icon_url": None},
    )
    assert res_clear_system_icon.status_code == 200
    assert res_clear_system_icon.json()["icon_url"] is None
