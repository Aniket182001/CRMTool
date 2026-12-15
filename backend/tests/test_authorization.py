"""Tests for Phase 3.2: Organization and Lead Authorization Foundation.

Verifies:
- Organization context resolution from path parameter (/organizations/{organization_id}/...).
- Active membership requirement (non-members and suspended members receive 404).
- Role-based authorization (require_org_admin returns 403 for non-admins).
- Lead view and edit authorization:
  * Org admin can view and edit all leads in their org.
  * Lead owner can view and edit their own leads.
  * User with VIEW access can view, but EDIT is rejected with 403.
  * User with EDIT access can view and edit.
  * Unrelated member is rejected with 403.
  * Cross-organization lead access is rejected with 404.
  * Suspended member cannot access leads even if they own or have LeadAccess (404).
"""
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.api.v1.deps import (
    LeadAction,
    authorize_lead_access,
    get_current_org_membership,
    require_lead_edit,
    require_lead_view,
    require_org_admin,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Base,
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
    setup_test_database,
    teardown_test_database,
    get_test_database_url,
)

TEST_DB_URL = get_test_database_url()

# ---------------------------------------------------------------------------
# Test Router: wires authorization dependencies to path parameters
# ---------------------------------------------------------------------------
authz_test_router = APIRouter(prefix="/api/v1/organizations/{organization_id}")


@authz_test_router.get("/test-membership")
async def _test_membership(
    membership: OrganizationMembership = Depends(get_current_org_membership),
):
    return {
        "org_id": str(membership.organization_id),
        "user_id": str(membership.user_id),
        "role": membership.role,
        "status": membership.status,
    }


@authz_test_router.get("/test-admin")
async def _test_admin(
    membership: OrganizationMembership = Depends(require_org_admin),
):
    return {
        "org_id": str(membership.organization_id),
        "user_id": str(membership.user_id),
        "role": membership.role,
    }


@authz_test_router.get("/leads/{lead_id}/test-view")
async def _test_lead_view(
    lead: Lead = Depends(require_lead_view),
):
    return {
        "lead_id": str(lead.id),
        "org_id": str(lead.organization_id),
        "owner_id": str(lead.owner_id),
        "action": "view_granted",
    }


@authz_test_router.get("/leads/{lead_id}/test-edit")
async def _test_lead_edit(
    lead: Lead = Depends(require_lead_edit),
):
    return {
        "lead_id": str(lead.id),
        "org_id": str(lead.organization_id),
        "owner_id": str(lead.owner_id),
        "action": "edit_granted",
    }


# Register router once on the app for test discovery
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
# Organization Membership Tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_current_org_membership_success(
    client: AsyncClient, db_session: AsyncSession
):
    """Active member can access organization-scoped resource."""
    org = Organization(name="AIQM Org", slug="aiqm-org")
    user = User(
        name="Org Member",
        email="member@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org, user])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org.id}/test-membership",
        headers=auth_header(user),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["org_id"] == str(org.id)
    assert data["role"] == "MEMBER"
    assert data["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_get_current_org_membership_non_member_returns_404(
    client: AsyncClient, db_session: AsyncSession
):
    """Authenticated user who is not a member receives 404 (no leak)."""
    org = Organization(name="Private Org", slug="private-org")
    user = User(
        name="Outsider",
        email="outsider@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org, user])
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org.id}/test-membership",
        headers=auth_header(user),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found"


@pytest.mark.asyncio
async def test_get_current_org_membership_suspended_member_returns_404(
    client: AsyncClient, db_session: AsyncSession
):
    """Suspended member receives 404."""
    org = Organization(name="Suspended Org", slug="suspended-org")
    user = User(
        name="Suspended User",
        email="suspended@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org, user])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.SUSPENDED.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org.id}/test-membership",
        headers=auth_header(user),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found"


@pytest.mark.asyncio
async def test_get_current_org_membership_non_existent_org_returns_404(
    client: AsyncClient, db_session: AsyncSession
):
    """Random non-existent organization UUID returns 404."""
    user = User(
        name="User A",
        email="user_a@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    random_org_id = uuid.uuid4()
    response = await client.get(
        f"/api/v1/organizations/{random_org_id}/test-membership",
        headers=auth_header(user),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found"


@pytest.mark.asyncio
async def test_get_current_org_membership_invalid_uuid_returns_422(
    client: AsyncClient, db_session: AsyncSession
):
    """Invalid UUID string in path returns 422 Unprocessable Entity."""
    user = User(
        name="User B",
        email="user_b@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    response = await client.get(
        "/api/v1/organizations/not-a-valid-uuid/test-membership",
        headers=auth_header(user),
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Admin Role Tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_require_org_admin_success(
    client: AsyncClient, db_session: AsyncSession
):
    """Admin member can access admin-only endpoint."""
    org = Organization(name="Admin Org", slug="admin-org")
    admin = User(
        name="Org Admin",
        email="admin@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org, admin])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=org.id,
        user_id=admin.id,
        role=OrgRole.ADMIN.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org.id}/test-admin",
        headers=auth_header(admin),
    )
    assert response.status_code == 200
    assert response.json()["role"] == "ADMIN"


@pytest.mark.asyncio
async def test_require_org_admin_forbidden_for_regular_member(
    client: AsyncClient, db_session: AsyncSession
):
    """Regular member receives 403 Forbidden on admin-only endpoint."""
    org = Organization(name="Regular Org", slug="regular-org")
    member = User(
        name="Regular Member",
        email="regular@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org, member])
    await db_session.commit()

    mem = OrganizationMembership(
        organization_id=org.id,
        user_id=member.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem)
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org.id}/test-admin",
        headers=auth_header(member),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_multi_org_admin_role_separation(
    client: AsyncClient, db_session: AsyncSession
):
    """User who is ADMIN in Org 1 and MEMBER in Org 2 has separate permissions."""
    org1 = Organization(name="Branch 1", slug="branch-1")
    org2 = Organization(name="Branch 2", slug="branch-2")
    user = User(
        name="Dual User",
        email="dual@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
        is_active=True,
    )
    db_session.add_all([org1, org2, user])
    await db_session.commit()

    mem1 = OrganizationMembership(
        organization_id=org1.id,
        user_id=user.id,
        role=OrgRole.ADMIN.value,
        status=MembershipStatus.ACTIVE.value,
    )
    mem2 = OrganizationMembership(
        organization_id=org2.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add_all([mem1, mem2])
    await db_session.commit()

    headers = auth_header(user)

    # In Org 1, user is ADMIN -> 200
    r1 = await client.get(
        f"/api/v1/organizations/{org1.id}/test-admin",
        headers=headers,
    )
    assert r1.status_code == 200

    # In Org 2, user is MEMBER -> 403
    r2 = await client.get(
        f"/api/v1/organizations/{org2.id}/test-admin",
        headers=headers,
    )
    assert r2.status_code == 403


# ---------------------------------------------------------------------------
# Lead Authorization Tests
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture
async def setup_lead_env(db_session: AsyncSession):
    """Fixture providing an organization, users with various roles, and a lead."""
    org = Organization(name="Sales Org", slug="sales-org")
    admin = User(name="Admin", email="admin.sales@aiqm.edu", is_active=True)
    owner = User(name="Owner", email="owner.sales@aiqm.edu", is_active=True)
    viewer = User(name="Viewer", email="viewer.sales@aiqm.edu", is_active=True)
    editor = User(name="Editor", email="editor.sales@aiqm.edu", is_active=True)
    unrelated = User(name="Unrelated", email="unrelated.sales@aiqm.edu", is_active=True)

    db_session.add_all([org, admin, owner, viewer, editor, unrelated])
    await db_session.commit()

    # Memberships in org
    m_admin = OrganizationMembership(
        organization_id=org.id, user_id=admin.id, role=OrgRole.ADMIN.value, status=MembershipStatus.ACTIVE.value
    )
    m_owner = OrganizationMembership(
        organization_id=org.id, user_id=owner.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value
    )
    m_viewer = OrganizationMembership(
        organization_id=org.id, user_id=viewer.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value
    )
    m_editor = OrganizationMembership(
        organization_id=org.id, user_id=editor.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value
    )
    m_unrelated = OrganizationMembership(
        organization_id=org.id, user_id=unrelated.id, role=OrgRole.MEMBER.value, status=MembershipStatus.ACTIVE.value
    )
    db_session.add_all([m_admin, m_owner, m_viewer, m_editor, m_unrelated])
    await db_session.commit()

    # Lead belonging to org, owned by owner
    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="Alice",
        last_name="Smith",
        phone_1="1234567890",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()

    # LeadAccess grants
    acc_view = LeadAccess(
        lead_id=lead.id,
        user_id=viewer.id,
        permission=LeadPermission.VIEW.value,
        granted_by_id=owner.id,
    )
    acc_edit = LeadAccess(
        lead_id=lead.id,
        user_id=editor.id,
        permission=LeadPermission.EDIT.value,
        granted_by_id=owner.id,
    )
    db_session.add_all([acc_view, acc_edit])
    await db_session.commit()

    return {
        "org": org,
        "lead": lead,
        "admin": admin,
        "owner": owner,
        "viewer": viewer,
        "editor": editor,
        "unrelated": unrelated,
    }


@pytest.mark.asyncio
async def test_lead_auth_org_admin_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """Org admin can view and edit any lead in their organization."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    headers = auth_header(env["admin"])

    r_view = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-view",
        headers=headers,
    )
    assert r_view.status_code == 200

    r_edit = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=headers,
    )
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_owner_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """Lead owner can view and edit their own lead."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    headers = auth_header(env["owner"])

    r_view = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-view",
        headers=headers,
    )
    assert r_view.status_code == 200

    r_edit = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=headers,
    )
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_view_access_cannot_edit(
    client: AsyncClient, setup_lead_env
):
    """User with VIEW access can view, but EDIT must return 403 Forbidden."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    headers = auth_header(env["viewer"])

    r_view = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-view",
        headers=headers,
    )
    assert r_view.status_code == 200

    r_edit = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=headers,
    )
    assert r_edit.status_code == 403
    assert r_edit.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_lead_auth_edit_access_can_view_and_edit(
    client: AsyncClient, setup_lead_env
):
    """User with EDIT access can view and edit the lead."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    headers = auth_header(env["editor"])

    r_view = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-view",
        headers=headers,
    )
    assert r_view.status_code == 200

    r_edit = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=headers,
    )
    assert r_edit.status_code == 200


@pytest.mark.asyncio
async def test_lead_auth_unrelated_member_denied(
    client: AsyncClient, setup_lead_env
):
    """Same-org member without lead permission receives 403 Forbidden."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    headers = auth_header(env["unrelated"])

    r_view = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-view",
        headers=headers,
    )
    assert r_view.status_code == 403
    assert r_view.json()["detail"] == "Operation not permitted"

    r_edit = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=headers,
    )
    assert r_edit.status_code == 403
    assert r_edit.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_lead_auth_cross_organization_access_denial(
    client: AsyncClient, db_session: AsyncSession, setup_lead_env
):
    """Lead belonging to Org A requested via Org B URL returns 404 (no leak)."""
    env = setup_lead_env
    lead_id = env["lead"].id
    owner = env["owner"]

    # Create Org 2 and add the lead owner as member of Org 2
    org2 = Organization(name="Other Org", slug="other-org")
    db_session.add(org2)
    await db_session.commit()

    mem_org2 = OrganizationMembership(
        organization_id=org2.id,
        user_id=owner.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(mem_org2)
    await db_session.commit()

    # Owner attempts to access Lead (from Org 1) via Org 2 path
    response = await client.get(
        f"/api/v1/organizations/{org2.id}/leads/{lead_id}/test-view",
        headers=auth_header(owner),
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Lead not found"


@pytest.mark.asyncio
async def test_lead_auth_suspended_membership_denies_access(
    client: AsyncClient, db_session: AsyncSession, setup_lead_env
):
    """User with LeadAccess whose membership is SUSPENDED receives 404."""
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id
    editor = env["editor"]

    # Suspend editor's membership in the organization
    from sqlalchemy import update
    await db_session.execute(
        update(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == editor.id,
        )
        .values(status=MembershipStatus.SUSPENDED.value)
    )
    await db_session.commit()

    response = await client.get(
        f"/api/v1/organizations/{org_id}/leads/{lead_id}/test-edit",
        headers=auth_header(editor),
    )
    # Organization not found (membership is suspended, does not disclose org or lead)
    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found"


@pytest.mark.asyncio
async def test_direct_service_authorize_lead_access(db_session: AsyncSession, setup_lead_env):
    """Direct programmatic invocation of authorize_lead_access service function."""
    from fastapi import HTTPException
    env = setup_lead_env
    org_id = env["org"].id
    lead_id = env["lead"].id

    # Admin view & edit
    l1 = await authorize_lead_access(lead_id, org_id, env["admin"], db_session, LeadAction.VIEW)
    assert l1.id == lead_id
    l2 = await authorize_lead_access(lead_id, org_id, env["admin"], db_session, LeadAction.EDIT)
    assert l2.id == lead_id

    # Owner view & edit
    l3 = await authorize_lead_access(lead_id, org_id, env["owner"], db_session, LeadAction.VIEW)
    assert l3.id == lead_id
    l4 = await authorize_lead_access(lead_id, org_id, env["owner"], db_session, LeadAction.EDIT)
    assert l4.id == lead_id

    # Viewer: VIEW succeeds, EDIT raises 403
    l5 = await authorize_lead_access(lead_id, org_id, env["viewer"], db_session, LeadAction.VIEW)
    assert l5.id == lead_id
    with pytest.raises(HTTPException) as exc_edit:
        await authorize_lead_access(lead_id, org_id, env["viewer"], db_session, LeadAction.EDIT)
    assert exc_edit.value.status_code == 403

    # Unrelated: both raise 403
    with pytest.raises(HTTPException) as exc_unrelated:
        await authorize_lead_access(lead_id, org_id, env["unrelated"], db_session, LeadAction.VIEW)
    assert exc_unrelated.value.status_code == 403

    # Inactive user raises 401
    inactive_user = User(name="Inactive", email="inactive.authz@aiqm.edu", is_active=False)
    db_session.add(inactive_user)
    await db_session.commit()
    with pytest.raises(HTTPException) as exc_inactive:
        await authorize_lead_access(lead_id, org_id, inactive_user, db_session, LeadAction.VIEW)
    assert exc_inactive.value.status_code == 401
