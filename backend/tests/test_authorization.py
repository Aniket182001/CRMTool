"""Tests for single-system and lead authorization foundation.

Verifies:
- Active system access resolution (get_current_system_membership).
- Unassigned and suspended users receive 403; uninitialized DB receives 503.
- Role-based authorization (require_system_admin returns 403 for non-admins).
- Lead view and edit authorization:
  * Admin of the system can view and edit all leads in the system.
  * Lead owner can view and edit their own leads.
  * User with VIEW access can view, but EDIT is rejected with 403.
  * User with EDIT access can view and edit.
  * Unrelated member is rejected with 403.
  * Suspended user cannot access leads even if they own or have LeadAccess (403).
"""
import uuid

import pytest
import pytest_asyncio
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.deps import (
    LeadAction,
    authorize_lead_access,
    get_current_system_membership,
    require_lead_edit,
    require_lead_view,
    require_system_admin,
)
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

# ---------------------------------------------------------------------------
# Test Router: wires single-system authorization dependencies
# ---------------------------------------------------------------------------
authz_test_router = APIRouter(prefix="/api/v1/test-authz")


@authz_test_router.get("/membership")
async def _test_membership(
    membership: OrganizationMembership = Depends(get_current_system_membership),
):
    return {
        "system_id": str(membership.organization_id),
        "user_id": str(membership.user_id),
        "role": membership.role,
        "status": membership.status,
    }


@authz_test_router.get("/admin")
async def _test_admin(
    membership: OrganizationMembership = Depends(require_system_admin),
):
    return {
        "system_id": str(membership.organization_id),
        "user_id": str(membership.user_id),
        "role": membership.role,
    }


@authz_test_router.get("/leads/{lead_id}/view")
async def _test_lead_view(
    lead: Lead = Depends(require_lead_view),
):
    return {
        "lead_id": str(lead.id),
        "system_id": str(lead.organization_id),
        "owner_id": str(lead.owner_id),
        "action": "view_granted",
    }


@authz_test_router.get("/leads/{lead_id}/edit")
async def _test_lead_edit(
    lead: Lead = Depends(require_lead_edit),
):
    return {
        "lead_id": str(lead.id),
        "system_id": str(lead.organization_id),
        "owner_id": str(lead.owner_id),
        "action": "edit_granted",
    }


app.include_router(authz_test_router, tags=["TestAuthz"])


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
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
    """Helper to generate strict cookie + CSRF/Origin headers for a user."""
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


# ---------------------------------------------------------------------------
# System Membership Tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_current_system_membership_success(
    client: AsyncClient, db_session: AsyncSession
):
    """Active user can access single-system protected resource."""
    system = Organization(name="AIQM System", slug="default")
    user = User(
        name="System Member",
        email="member@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, user])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=system.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/membership", headers=auth_header(user))
    assert response.status_code == 200
    data = response.json()
    assert data["system_id"] == str(system.id)
    assert data["role"] == "MEMBER"
    assert data["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_get_current_system_membership_unassigned_returns_403(
    client: AsyncClient, db_session: AsyncSession
):
    """Authenticated user without system access record receives 403 Forbidden."""
    system = Organization(name="AIQM System", slug="default")
    user = User(
        name="Unassigned",
        email="unassigned@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, user])
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/membership", headers=auth_header(user))
    assert response.status_code == 403
    assert "active access" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_get_current_system_membership_suspended_returns_403(
    client: AsyncClient, db_session: AsyncSession
):
    """Suspended user receives 403 Forbidden."""
    system = Organization(name="AIQM System", slug="default")
    user = User(
        name="Suspended User",
        email="suspended@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, user])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=system.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.SUSPENDED.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/membership", headers=auth_header(user))
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_current_system_uninitialized_returns_503(
    client: AsyncClient, db_session: AsyncSession
):
    """Uninitialized database without a system record returns 503 Service Unavailable."""
    user = User(
        name="User A",
        email="user_a@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/membership", headers=auth_header(user))
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_lead_invalid_uuid_returns_422(
    client: AsyncClient, db_session: AsyncSession
):
    """Invalid lead UUID string in path returns 422 Unprocessable Entity."""
    system = Organization(name="AIQM System", slug="default")
    user = User(
        name="User B",
        email="user_b@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, user])
    await db_session.flush()
    db_session.add(
        OrganizationMembership(
            organization_id=system.id,
            user_id=user.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.ACTIVE.value,
        )
    )
    await db_session.commit()

    response = await client.get(
        "/api/v1/test-authz/leads/not-a-valid-uuid/view",
        headers=auth_header(user),
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Admin Role Tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_require_system_admin_success(
    client: AsyncClient, db_session: AsyncSession
):
    """Admin of the system can access admin-only endpoint."""
    system = Organization(name="Admin System", slug="default")
    admin = User(
        name="System Admin",
        email="admin@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, admin])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=system.id,
        user_id=admin.id,
        role=OrgRole.ADMIN.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/admin", headers=auth_header(admin))
    assert response.status_code == 200
    assert response.json()["role"] == "ADMIN"


@pytest.mark.asyncio
async def test_require_system_admin_forbidden_for_regular_member(
    client: AsyncClient, db_session: AsyncSession
):
    """Regular member receives 403 Forbidden on system-admin-only endpoint."""
    system = Organization(name="Regular System", slug="default")
    member = User(
        name="Regular Member",
        email="regular@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([system, member])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=system.id,
        user_id=member.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get("/api/v1/test-authz/admin", headers=auth_header(member))
    assert response.status_code == 403
    assert response.json()["detail"] == "Only admins of the system are permitted to perform this action."


# ---------------------------------------------------------------------------
# Lead Authorization Tests
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture
async def setup_lead_env(db_session: AsyncSession):
    """Fixture providing a single system, users with various roles, and a lead."""
    system = Organization(name="Sales System", slug="default")
    admin = User(name="Admin", email="admin.sales@aiqm.edu", is_active=True)
    owner = User(name="Owner", email="owner.sales@aiqm.edu", is_active=True)
    viewer = User(name="Viewer", email="viewer.sales@aiqm.edu", is_active=True)
    editor = User(name="Editor", email="editor.sales@aiqm.edu", is_active=True)
    unrelated = User(name="Unrelated", email="unrelated.sales@aiqm.edu", is_active=True)

    db_session.add_all([system, admin, owner, viewer, editor, unrelated])
    await db_session.commit()

    db_session.add_all([
        OrganizationMembership(organization_id=system.id, user_id=admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=owner.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=viewer.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=editor.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
        OrganizationMembership(organization_id=system.id, user_id=unrelated.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value),
    ])
    await db_session.commit()

    lead = Lead(
        organization_id=system.id,
        owner_id=owner.id,
        first_name="Alice",
        last_name="Smith",
        phone_1="1234567890",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()

    db_session.add_all([
        LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value, granted_by_id=owner.id),
        LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value, granted_by_id=owner.id),
    ])
    await db_session.commit()

    return {
        "system": system,
        "lead": lead,
        "admin": admin,
        "owner": owner,
        "viewer": viewer,
        "editor": editor,
        "unrelated": unrelated,
    }


@pytest.mark.asyncio
async def test_lead_auth_system_admin_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """Admin of the system can view and edit any lead in the system."""
    env = setup_lead_env
    lead_id = env["lead"].id
    headers = auth_header(env["admin"])

    r_view = await client.get(f"/api/v1/test-authz/leads/{lead_id}/view", headers=headers)
    assert r_view.status_code == 200

    r_edit = await client.get(f"/api/v1/test-authz/leads/{lead_id}/edit", headers=headers)
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_owner_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """Lead owner can view and edit their own lead."""
    env = setup_lead_env
    lead_id = env["lead"].id
    headers = auth_header(env["owner"])

    r_view = await client.get(f"/api/v1/test-authz/leads/{lead_id}/view", headers=headers)
    assert r_view.status_code == 200

    r_edit = await client.get(f"/api/v1/test-authz/leads/{lead_id}/edit", headers=headers)
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_view_access_cannot_edit(
    client: AsyncClient, setup_lead_env
):
    """User with VIEW access can view, but EDIT must return 403 Forbidden."""
    env = setup_lead_env
    lead_id = env["lead"].id
    headers = auth_header(env["viewer"])

    r_view = await client.get(f"/api/v1/test-authz/leads/{lead_id}/view", headers=headers)
    assert r_view.status_code == 200

    r_edit = await client.get(f"/api/v1/test-authz/leads/{lead_id}/edit", headers=headers)
    assert r_edit.status_code == 403
    assert r_edit.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_lead_auth_edit_access_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """User with EDIT access can view and edit the lead."""
    env = setup_lead_env
    lead_id = env["lead"].id
    headers = auth_header(env["editor"])

    r_view = await client.get(f"/api/v1/test-authz/leads/{lead_id}/view", headers=headers)
    assert r_view.status_code == 200

    r_edit = await client.get(f"/api/v1/test-authz/leads/{lead_id}/edit", headers=headers)
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_unrelated_member_denied(
    client: AsyncClient, setup_lead_env
):
    """System member without lead permission receives 403 Forbidden."""
    env = setup_lead_env
    lead_id = env["lead"].id
    headers = auth_header(env["unrelated"])

    r_view = await client.get(f"/api/v1/test-authz/leads/{lead_id}/view", headers=headers)
    assert r_view.status_code == 403
    assert r_view.json()["detail"] == "Operation not permitted"

    r_edit = await client.get(f"/api/v1/test-authz/leads/{lead_id}/edit", headers=headers)
    assert r_edit.status_code == 403
    assert r_edit.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_lead_auth_missing_lead_returns_404(
    client: AsyncClient, setup_lead_env
):
    """Non-existent lead ID returns 404."""
    env = setup_lead_env
    response = await client.get(
        f"/api/v1/test-authz/leads/{uuid.uuid4()}/view",
        headers=auth_header(env["owner"]),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Lead not found"


@pytest.mark.asyncio
async def test_lead_auth_suspended_membership_denies_access(
    client: AsyncClient, db_session: AsyncSession, setup_lead_env
):
    """User with LeadAccess whose system access is SUSPENDED receives 403."""
    env = setup_lead_env
    system_id = env["system"].id
    lead_id = env["lead"].id
    editor = env["editor"]

    await db_session.execute(
        update(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == system_id,
            OrganizationMembership.user_id == editor.id,
        )
        .values(status=MembershipStatus.SUSPENDED.value)
    )
    await db_session.commit()

    response = await client.get(
        f"/api/v1/test-authz/leads/{lead_id}/edit",
        headers=auth_header(editor),
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_direct_service_authorize_lead_access(db_session: AsyncSession, setup_lead_env):
    """Direct programmatic invocation of authorize_lead_access service function."""
    from fastapi import HTTPException
    env = setup_lead_env
    lead_id = env["lead"].id

    l1 = await authorize_lead_access(lead_id, env["admin"], db_session, LeadAction.VIEW)
    assert l1.id == lead_id
    l2 = await authorize_lead_access(lead_id, env["admin"], db_session, LeadAction.EDIT)
    assert l2.id == lead_id

    l3 = await authorize_lead_access(lead_id, env["owner"], db_session, LeadAction.VIEW)
    assert l3.id == lead_id
    l4 = await authorize_lead_access(lead_id, env["owner"], db_session, LeadAction.EDIT)
    assert l4.id == lead_id

    l5 = await authorize_lead_access(lead_id, env["viewer"], db_session, LeadAction.VIEW)
    assert l5.id == lead_id
    with pytest.raises(HTTPException) as exc_edit:
        await authorize_lead_access(lead_id, env["viewer"], db_session, LeadAction.EDIT)
    assert exc_edit.value.status_code == 403

    with pytest.raises(HTTPException) as exc_unrelated:
        await authorize_lead_access(lead_id, env["unrelated"], db_session, LeadAction.VIEW)
    assert exc_unrelated.value.status_code == 403

    inactive_user = User(name="Inactive", email="inactive.authz@aiqm.edu", is_active=False)
    db_session.add(inactive_user)
    await db_session.commit()
    with pytest.raises(HTTPException) as exc_inactive:
        await authorize_lead_access(lead_id, inactive_user, db_session, LeadAction.VIEW)
    assert exc_inactive.value.status_code == 401
