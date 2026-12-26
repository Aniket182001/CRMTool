"""Tests for Phase 4.2: Lead Creation and Listing Endpoints.

Verifies:
- POST /api/v1/organizations/{organization_id}/leads:
  * Regular member creates lead defaulting to self as owner.
  * Org admin creates lead defaulting to self.
  * Org admin assigns owner_id to another active member of the org.
  * Org admin rejected (400) when assigning to cross-org, suspended, inactive, or non-existent user.
  * Regular member rejected (403) when attempting to supply owner_id.
  * Unauthenticated (401), non-member (404), suspended member (404).
  * Payload validation: missing required, empty first_name, invalid phone, extra fields, naive datetime (422).
  * Timezone-aware follow-up datetime accepted and normalized to UTC.
- GET /api/v1/organizations/{organization_id}/leads:
  * Org admin sees all leads in the organization.
  * Regular member sees only owned leads + shared leads (VIEW and EDIT).
  * Unrelated member cannot see unshared leads.
  * Cross-tenant isolation (leads from other orgs never leak).
  * Unauthenticated (401), non-member (404), suspended member (404).
  * Deterministic ordering (created_at DESC, id DESC).
  * Bounded pagination (page, page_size limits and bounds).
  * Trailing-slash flexibility for both POST and GET.
"""
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Base,
    Lead,
    LeadAccess,
    LeadActivity,
    LeadPermission,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.schemas.lead import LeadStatus
from tests.test_db_utils import (
    create_test_engine,
    setup_test_database,
    teardown_test_database,
    get_test_database_url,
)

TEST_DB_URL = get_test_database_url()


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


def csrf_origin_headers() -> dict:
    """Helper to generate valid Origin and signed CSRF headers without auth cookie."""
    csrf = generate_csrf_token()
    return {
        "Origin": "http://localhost:5173",
        "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf}",
        settings.CSRF_HEADER_NAME: csrf,
    }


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
# Helper model factories
# ---------------------------------------------------------------------------

async def create_user(
    db: AsyncSession,
    name: str = "Test User",
    email: str | None = None,
    is_active: bool = True,
) -> User:
    user = User(
        name=name,
        email=email or f"user_{uuid.uuid4().hex[:8]}@trackedge.test",
        password_hash=hash_password("Password123!"),
        is_active=is_active,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def create_organization(db: AsyncSession, name: str = "Test Org") -> Organization:
    org = Organization(
        name=name,
        slug=f"org-{uuid.uuid4().hex[:8]}",
    )
    db.add(org)
    await db.commit()
    await db.refresh(org)
    return org


async def add_membership(
    db: AsyncSession,
    org: Organization,
    user: User,
    role: str = OrgRole.MEMBER.value,
    status: str = MembershipStatus.ACTIVE.value,
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=role,
        status=status,
    )
    db.add(membership)
    await db.commit()
    await db.refresh(membership)
    return membership


async def create_db_lead(
    db: AsyncSession,
    org: Organization,
    owner: User,
    first_name: str = "LeadFirst",
    phone_1: str = "+91 9825054013",
    status: str = LeadStatus.NEW_LEADS.value,
    created_at: datetime | None = None,
) -> Lead:
    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        created_by_id=owner.id,
        updated_by_id=owner.id,
        first_name=first_name,
        phone_1=phone_1,
        status=status,
    )
    if created_at is not None:
        lead.created_at = created_at
    db.add(lead)
    await db.commit()
    await db.refresh(lead)
    return lead


# ===========================================================================
# 1. Lead Creation Tests (POST /organizations/{org_id}/leads)
# ===========================================================================

@pytest.mark.asyncio
async def test_create_lead_by_member_defaults_to_self(client: AsyncClient, db_session: AsyncSession):
    """Member creates a lead without owner_id; owner defaults to member."""
    org = await create_organization(db_session, "Ages Edu")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    payload = {
        "first_name": "Azharkhan",
        "last_name": "Pathan",
        "phone_1": "9825054013",
        "email": "azhar@example.com",
        "company_institute": "AIQM Institute",
        "course": "CRM Tech",
        "notes": "Interested in enrollment",
    }

    res = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(member),
    )
    assert res.status_code == 201
    data = res.json()
    assert data["first_name"] == "Azharkhan"
    assert data["last_name"] == "Pathan"
    assert data["phone_1"] == "9825054013"
    assert data["email"] == "azhar@example.com"
    assert data["status"] == "New Leads"
    assert data["organization_id"] == str(org.id)
    assert data["owner_id"] == str(member.id)
    assert data["created_by_id"] == str(member.id)
    assert data["updated_by_id"] == str(member.id)
    assert "id" in data
    assert "created_at" in data


@pytest.mark.asyncio
async def test_create_lead_by_admin_defaults_to_self(client: AsyncClient, db_session: AsyncSession):
    """Admin creates lead without owner_id; owner defaults to admin."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    payload = {
        "first_name": "Fatima",
        "phone_1": "+91 9123456789",
    }

    res = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(admin),
    )
    assert res.status_code == 201
    data = res.json()
    assert data["owner_id"] == str(admin.id)
    assert data["created_by_id"] == str(admin.id)


@pytest.mark.asyncio
async def test_create_lead_by_admin_assigns_to_another_member(client: AsyncClient, db_session: AsyncSession):
    """Admin creates lead and explicitly assigns owner_id to another active member."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Sales Rep")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    payload = {
        "first_name": "Rahul",
        "phone_1": "9876543210",
        "owner_id": str(member.id),
    }

    res = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(admin),
    )
    assert res.status_code == 201
    data = res.json()
    assert data["owner_id"] == str(member.id)
    assert data["created_by_id"] == str(admin.id)
    assert data["updated_by_id"] == str(admin.id)


@pytest.mark.asyncio
async def test_create_lead_by_member_specifying_owner_rejected(client: AsyncClient, db_session: AsyncSession):
    """Regular member attempting to specify owner_id is rejected with 403 Forbidden."""
    org = await create_organization(db_session, "Ages Edu")
    member1 = await create_user(db_session, "Member 1")
    member2 = await create_user(db_session, "Member 2")
    await add_membership(db_session, org, member1, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, member2, role=OrgRole.MEMBER.value)

    # Attempting to assign to member2
    payload = {
        "first_name": "Intruder Lead",
        "phone_1": "9876543210",
        "owner_id": str(member2.id),
    }
    res = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(member1),
    )
    assert res.status_code == 403
    assert "Only admins of the system can assign leads" in res.json()["detail"]

    # Even attempting to assign to self explicitly is rejected for regular members
    payload_self = {
        "first_name": "Intruder Lead",
        "phone_1": "9876543210",
        "owner_id": str(member1.id),
    }
    res_self = await client.post(
        "/api/v1/leads",
        json=payload_self,
        headers=auth_header(member1),
    )
    assert res_self.status_code == 403


@pytest.mark.asyncio
async def test_create_lead_by_admin_invalid_owner_scenarios(client: AsyncClient, db_session: AsyncSession):
    """Admin assigning invalid, unassigned, suspended, or inactive owner receives 400 Bad Request."""
    org = await create_organization(db_session, "System")

    admin = await create_user(db_session, "Admin 1")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    # Scenario 1: Non-existent user UUID
    random_user_id = str(uuid.uuid4())
    res1 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Test", "phone_1": "9876543210", "owner_id": random_user_id},
        headers=auth_header(admin),
    )
    assert res1.status_code == 400
    assert "Assigned owner must be an active" in res1.json()["detail"]

    # Scenario 2: Active user without active system access
    unassigned_user = await create_user(db_session, "Unassigned User")
    res2 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Test", "phone_1": "9876543210", "owner_id": str(unassigned_user.id)},
        headers=auth_header(admin),
    )
    assert res2.status_code == 400

    # Scenario 3: Suspended user in the system
    suspended_user = await create_user(db_session, "Suspended User")
    await add_membership(
        db_session, org, suspended_user, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value
    )
    res3 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Test", "phone_1": "9876543210", "owner_id": str(suspended_user.id)},
        headers=auth_header(admin),
    )
    assert res3.status_code == 400

    # Scenario 4: Deactivated User account (is_active=False)
    inactive_user = await create_user(db_session, "Inactive User", is_active=False)
    await add_membership(db_session, org, inactive_user, role=OrgRole.MEMBER.value)
    res4 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Test", "phone_1": "9876543210", "owner_id": str(inactive_user.id)},
        headers=auth_header(admin),
    )
    assert res4.status_code == 400


@pytest.mark.asyncio
async def test_create_lead_unauthenticated_and_unauthorized(client: AsyncClient, db_session: AsyncSession):
    """Unauthenticated (401), unassigned (403), and suspended user (403) requests fail appropriately."""
    org = await create_organization(db_session, "Ages Edu")
    user = await create_user(db_session, "External User")

    payload = {"first_name": "Test", "phone_1": "9876543210"}

    # 1. No token -> 401
    res1 = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=csrf_origin_headers(),
    )
    assert res1.status_code == 401

    # 2. Unassigned user -> 403
    res2 = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(user),
    )
    assert res2.status_code == 403

    # 3. Suspended user -> 403
    await add_membership(db_session, org, user, status=MembershipStatus.SUSPENDED.value)
    res3 = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(user),
    )
    assert res3.status_code == 403


@pytest.mark.asyncio
async def test_create_lead_validation_rules(client: AsyncClient, db_session: AsyncSession):
    """Validates required fields, phone formatting, extra fields, and timezone awareness."""
    org = await create_organization(db_session, "Ages Edu")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, member)

    # 1. Missing first_name -> 422
    res = await client.post(
        "/api/v1/leads",
        json={"phone_1": "9876543210"},
        headers=auth_header(member),
    )
    assert res.status_code == 422

    # 2. Empty / whitespace first_name -> 422
    res = await client.post(
        "/api/v1/leads",
        json={"first_name": "   ", "phone_1": "9876543210"},
        headers=auth_header(member),
    )
    assert res.status_code == 422

    # 3. Missing phone_1 -> 422
    res = await client.post(
        "/api/v1/leads",
        json={"first_name": "ValidName"},
        headers=auth_header(member),
    )
    assert res.status_code == 422

    # 4. Invalid phone_1 format -> 422
    res = await client.post(
        "/api/v1/leads",
        json={"first_name": "ValidName", "phone_1": "abc-not-phone"},
        headers=auth_header(member),
    )
    assert res.status_code == 422

    # 5. Unknown extra fields forbidden -> 422
    res = await client.post(
        "/api/v1/leads",
        json={"first_name": "ValidName", "phone_1": "9876543210", "unknown_field": 123},
        headers=auth_header(member),
    )
    assert res.status_code == 422

    # 6. Naive datetime for next_follow_up rejected -> 422
    res = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "ValidName",
            "phone_1": "9876543210",
            "next_follow_up": "2026-12-01T10:00:00",  # No offset/Z
        },
        headers=auth_header(member),
    )
    assert res.status_code == 422
    assert "timezone-aware" in res.text

    # 7. Timezone-aware datetime with offset accepted and normalized to UTC -> 201
    res = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "ValidName",
            "phone_1": "9876543210",
            "next_follow_up": "2026-12-01T15:30:00+05:30",
        },
        headers=auth_header(member),
    )
    assert res.status_code == 201
    data = res.json()
    assert data["next_follow_up"] is not None
    # 15:30 +05:30 is 10:00 UTC
    dt = datetime.fromisoformat(data["next_follow_up"])
    assert dt.hour == 10
    assert dt.minute == 0


# ===========================================================================
# 2. Lead Listing Tests (GET /organizations/{org_id}/leads)
# ===========================================================================

@pytest.mark.asyncio
async def test_list_leads_admin_sees_all_leads_in_system(client: AsyncClient, db_session: AsyncSession):
    """Admin of the system sees all leads across all owners in the installation."""
    org = await create_organization(db_session, "System")

    admin1 = await create_user(db_session, "Admin 1")
    member1 = await create_user(db_session, "Member 1")
    await add_membership(db_session, org, admin1, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member1, role=OrgRole.MEMBER.value)

    lead1 = await create_db_lead(db_session, org, admin1, first_name="LeadAdmin")
    lead2 = await create_db_lead(db_session, org, member1, first_name="LeadMember")

    res = await client.get(
        "/api/v1/leads",
        headers=auth_header(admin1),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    returned_ids = {item["id"] for item in data["items"]}
    assert str(lead1.id) in returned_ids
    assert str(lead2.id) in returned_ids


@pytest.mark.asyncio
async def test_list_leads_member_visibility_owned_and_shared(client: AsyncClient, db_session: AsyncSession):
    """Regular member sees only leads they own or have explicit LeadAccess to."""
    org = await create_organization(db_session, "Org 1")

    member_viewer = await create_user(db_session, "Viewer Member")
    member_owner = await create_user(db_session, "Owner Member")
    member_other = await create_user(db_session, "Other Member")

    await add_membership(db_session, org, member_viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, member_owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, member_other, role=OrgRole.MEMBER.value)

    # 1. Lead owned by viewer
    lead_owned = await create_db_lead(db_session, org, member_viewer, first_name="OwnedLead")

    # 2. Lead owned by owner, shared with viewer via VIEW
    lead_shared_view = await create_db_lead(db_session, org, member_owner, first_name="SharedViewLead")
    access_view = LeadAccess(
        lead_id=lead_shared_view.id,
        user_id=member_viewer.id,
        permission=LeadPermission.VIEW.value,
    )
    db_session.add(access_view)

    # 3. Lead owned by owner, shared with viewer via EDIT
    lead_shared_edit = await create_db_lead(db_session, org, member_owner, first_name="SharedEditLead")
    access_edit = LeadAccess(
        lead_id=lead_shared_edit.id,
        user_id=member_viewer.id,
        permission=LeadPermission.EDIT.value,
    )
    db_session.add(access_edit)

    # 4. Lead owned by other member, NOT shared with viewer
    lead_unshared = await create_db_lead(db_session, org, member_other, first_name="UnsharedLead")

    await db_session.commit()

    # Query as member_viewer
    res = await client.get(
        "/api/v1/leads",
        headers=auth_header(member_viewer),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 3
    assert len(data["items"]) == 3

    returned_ids = {item["id"] for item in data["items"]}
    assert str(lead_owned.id) in returned_ids
    assert str(lead_shared_view.id) in returned_ids
    assert str(lead_shared_edit.id) in returned_ids
    assert str(lead_unshared.id) not in returned_ids


@pytest.mark.asyncio
async def test_list_leads_unauthenticated_and_unassigned(client: AsyncClient, db_session: AsyncSession):
    """Unauthenticated requests return 401; unassigned users return 403."""
    await create_organization(db_session, "System")
    user = await create_user(db_session, "Unassigned User")

    # 1. Unauthenticated -> 401
    res1 = await client.get("/api/v1/leads")
    assert res1.status_code == 401

    # 2. Unassigned user -> 403
    res2 = await client.get(
        "/api/v1/leads",
        headers=auth_header(user),
    )
    assert res2.status_code == 403


@pytest.mark.asyncio
async def test_list_leads_deterministic_ordering_newest_first(client: AsyncClient, db_session: AsyncSession):
    """Leads are returned ordered by created_at DESC, id DESC."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    t0 = datetime.now(timezone.utc) - timedelta(minutes=10)
    t1 = datetime.now(timezone.utc) - timedelta(minutes=5)
    t2 = datetime.now(timezone.utc)

    lead_old = await create_db_lead(db_session, org, admin, first_name="Old", created_at=t0)
    lead_mid = await create_db_lead(db_session, org, admin, first_name="Mid", created_at=t1)
    lead_new = await create_db_lead(db_session, org, admin, first_name="New", created_at=t2)

    res = await client.get(
        "/api/v1/leads",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()
    items = data["items"]
    assert len(items) == 3
    assert items[0]["id"] == str(lead_new.id)
    assert items[1]["id"] == str(lead_mid.id)
    assert items[2]["id"] == str(lead_old.id)


@pytest.mark.asyncio
async def test_list_leads_pagination(client: AsyncClient, db_session: AsyncSession):
    """Tests page and page_size pagination behavior and parameter validation."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    # Create 5 leads
    leads = []
    base_time = datetime.now(timezone.utc) - timedelta(minutes=10)
    for i in range(5):
        lead = await create_db_lead(
            db_session,
            org,
            admin,
            first_name=f"Lead_{i}",
            created_at=base_time + timedelta(minutes=i),
        )
        leads.append(lead)

    # Page 1, page_size 2 -> returns latest 2 (Lead_4, Lead_3)
    res_p1 = await client.get(
        "/api/v1/leads?page=1&page_size=2",
        headers=auth_header(admin),
    )
    assert res_p1.status_code == 200
    d1 = res_p1.json()
    assert d1["total"] == 5
    assert d1["page"] == 1
    assert d1["page_size"] == 2
    assert len(d1["items"]) == 2
    assert d1["items"][0]["first_name"] == "Lead_4"
    assert d1["items"][1]["first_name"] == "Lead_3"

    # Page 2, page_size 2 -> returns next 2 (Lead_2, Lead_1)
    res_p2 = await client.get(
        "/api/v1/leads?page=2&page_size=2",
        headers=auth_header(admin),
    )
    assert res_p2.status_code == 200
    d2 = res_p2.json()
    assert d2["total"] == 5
    assert d2["page"] == 2
    assert d2["page_size"] == 2
    assert len(d2["items"]) == 2
    assert d2["items"][0]["first_name"] == "Lead_2"
    assert d2["items"][1]["first_name"] == "Lead_1"

    # Page 3, page_size 2 -> returns final 1 (Lead_0)
    res_p3 = await client.get(
        "/api/v1/leads?page=3&page_size=2",
        headers=auth_header(admin),
    )
    assert res_p3.status_code == 200
    d3 = res_p3.json()
    assert d3["total"] == 5
    assert len(d3["items"]) == 1
    assert d3["items"][0]["first_name"] == "Lead_0"

    # Invalid page bounds (page=0, page_size=0, page_size=101) -> 422
    assert (await client.get("/api/v1/leads?page=0", headers=auth_header(admin))).status_code == 422
    assert (await client.get("/api/v1/leads?page_size=0", headers=auth_header(admin))).status_code == 422
    assert (await client.get("/api/v1/leads?page_size=101", headers=auth_header(admin))).status_code == 422


@pytest.mark.asyncio
async def test_endpoint_slash_flexibility(client: AsyncClient, db_session: AsyncSession):
    """Endpoints respond cleanly whether trailing slash is present or omitted."""
    org = await create_organization(db_session, "Ages Edu")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, member)

    payload = {"first_name": "SlashTest", "phone_1": "9825054013"}

    # POST with trailing slash
    res_post_slash = await client.post(
        "/api/v1/leads/",
        json=payload,
        headers=auth_header(member),
    )
    assert res_post_slash.status_code == 201

    # POST without trailing slash
    res_post_no_slash = await client.post(
        "/api/v1/leads",
        json=payload,
        headers=auth_header(member),
    )
    assert res_post_no_slash.status_code == 201

    # GET with trailing slash
    res_get_slash = await client.get(
        "/api/v1/leads/",
        headers=auth_header(member),
    )
    assert res_get_slash.status_code == 200
    assert res_get_slash.json()["total"] == 2

    # GET without trailing slash
    res_get_no_slash = await client.get(
        "/api/v1/leads",
        headers=auth_header(member),
    )
    assert res_get_no_slash.status_code == 200
    assert res_get_no_slash.json()["total"] == 2


# ===========================================================================
# 3. Listing Regression Tests (Identified in Phase 4.2.1 Audit)
# ===========================================================================

@pytest.mark.asyncio
async def test_list_leads_suspended_member_returns_403(client: AsyncClient, db_session: AsyncSession):
    """Suspended user attempting to list leads receives 403 Forbidden."""
    org = await create_organization(db_session, "Ages Edu")
    user = await create_user(db_session, "Suspended User")
    await add_membership(db_session, org, user, status=MembershipStatus.SUSPENDED.value)

    res = await client.get(
        "/api/v1/leads",
        headers=auth_header(user),
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_list_leads_inactive_user_returns_401(client: AsyncClient, db_session: AsyncSession):
    """Deactivated user account attempting to list leads receives 401 Unauthorized."""
    org = await create_organization(db_session, "Ages Edu")
    user = await create_user(db_session, "Inactive User", is_active=False)
    await add_membership(db_session, org, user)

    res = await client.get(
        "/api/v1/leads",
        headers=auth_header(user),
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Could not validate credentials"
    assert "WWW-Authenticate" not in res.headers


# ===========================================================================
# 4. Individual Lead Retrieval Tests (GET /organizations/{org_id}/leads/{lead_id})
# ===========================================================================

@pytest.mark.asyncio
async def test_get_lead_by_admin(client: AsyncClient, db_session: AsyncSession):
    """Org Admin can retrieve any lead in the organization."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, member, first_name="Azharkhan")

    res = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(lead.id)
    assert data["first_name"] == "Azharkhan"
    assert data["organization_id"] == str(org.id)
    assert data["owner_id"] == str(member.id)


@pytest.mark.asyncio
async def test_get_lead_by_owner(client: AsyncClient, db_session: AsyncSession):
    """Lead owner can retrieve their own lead."""
    org = await create_organization(db_session, "Ages Edu")
    member = await create_user(db_session, "Owner Member")
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, member, first_name="OwnerLead")

    res = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(member),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(lead.id)
    assert data["first_name"] == "OwnerLead"


@pytest.mark.asyncio
async def test_get_lead_by_view_shared_member(client: AsyncClient, db_session: AsyncSession):
    """Member with explicit VIEW access grant can retrieve the lead."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner Member")
    viewer = await create_user(db_session, "Viewer Member")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="SharedLead")
    access = LeadAccess(
        lead_id=lead.id,
        user_id=viewer.id,
        permission=LeadPermission.VIEW.value,
    )
    db_session.add(access)
    await db_session.commit()

    res = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(viewer),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(lead.id)
    assert data["first_name"] == "SharedLead"


@pytest.mark.asyncio
async def test_get_lead_by_edit_shared_member(client: AsyncClient, db_session: AsyncSession):
    """Member with explicit EDIT access grant can retrieve the lead."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner Member")
    editor = await create_user(db_session, "Editor Member")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="EditorLead")
    access = LeadAccess(
        lead_id=lead.id,
        user_id=editor.id,
        permission=LeadPermission.EDIT.value,
    )
    db_session.add(access)
    await db_session.commit()

    res = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(editor),
    )
    assert res.status_code == 200
    assert res.json()["id"] == str(lead.id)


@pytest.mark.asyncio
async def test_get_lead_by_unrelated_member_rejected(client: AsyncClient, db_session: AsyncSession):
    """Active org member with no ownership or LeadAccess receives 403 Forbidden."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner Member")
    unrelated = await create_user(db_session, "Unrelated Member")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="PrivateLead")

    res = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(unrelated),
    )
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_get_lead_nonexistent_returns_404(client: AsyncClient, db_session: AsyncSession):
    """Non-existent lead ID returns 404 without leaking existence."""
    org = await create_organization(db_session, "System")

    user1 = await create_user(db_session, "User 1")
    await add_membership(db_session, org, user1, role=OrgRole.ADMIN.value)

    fake_id = uuid.uuid4()
    res_nonexistent = await client.get(
        f"/api/v1/leads/{fake_id}",
        headers=auth_header(user1),
    )
    assert res_nonexistent.status_code == 404
    assert res_nonexistent.json()["detail"] == "Lead not found"


@pytest.mark.asyncio
async def test_get_lead_unauthenticated_inactive_and_suspended(client: AsyncClient, db_session: AsyncSession):
    """Unauthenticated (401), inactive user (401), and suspended user (403) are denied retrieval."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    # 1. Unauthenticated -> 401
    res1 = await client.get(f"/api/v1/leads/{lead.id}")
    assert res1.status_code == 401

    # 2. Inactive user -> 401
    inactive_user = await create_user(db_session, "Inactive", is_active=False)
    await add_membership(db_session, org, inactive_user)
    res2 = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(inactive_user),
    )
    assert res2.status_code == 401

    # 3. Suspended user -> 403
    suspended_user = await create_user(db_session, "Suspended")
    await add_membership(db_session, org, suspended_user, status=MembershipStatus.SUSPENDED.value)
    res3 = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(suspended_user),
    )
    assert res3.status_code == 403


@pytest.mark.asyncio
async def test_get_lead_slash_flexibility(client: AsyncClient, db_session: AsyncSession):
    """Retrieval endpoint works with and without trailing slash."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    # Without trailing slash
    res1 = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(owner),
    )
    assert res1.status_code == 200

    # With trailing slash
    res2 = await client.get(
        f"/api/v1/leads/{lead.id}/",
        headers=auth_header(owner),
    )
    assert res2.status_code == 200


# ===========================================================================
# 5. Partial Update Tests (PATCH /organizations/{org_id}/leads/{lead_id})
# ===========================================================================

@pytest.mark.asyncio
async def test_update_lead_by_admin(client: AsyncClient, db_session: AsyncSession):
    """Admin updates fields on any lead in the org; updated_by_id reflects admin."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, member, first_name="OriginalName")

    payload = {
        "first_name": "AdminUpdatedName",
        "status": "Interested",
    }
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["first_name"] == "AdminUpdatedName"
    assert data["status"] == "Interested"
    assert data["owner_id"] == str(member.id)
    assert data["updated_by_id"] == str(admin.id)
    assert data["created_by_id"] == str(member.id)


@pytest.mark.asyncio
async def test_update_lead_by_owner(client: AsyncClient, db_session: AsyncSession):
    """Owner updates their own lead; updated_by_id reflects owner."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="OldFirst")

    payload = {"first_name": "NewFirst", "notes": "Updated by owner"}
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["first_name"] == "NewFirst"
    assert data["notes"] == "Updated by owner"
    assert data["updated_by_id"] == str(owner.id)


@pytest.mark.asyncio
async def test_update_lead_by_edit_shared_member(client: AsyncClient, db_session: AsyncSession):
    """Member with explicit EDIT permission can update the lead."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="OldName")
    access = LeadAccess(
        lead_id=lead.id,
        user_id=editor.id,
        permission=LeadPermission.EDIT.value,
    )
    db_session.add(access)
    await db_session.commit()

    payload = {"notes": "Editor updated notes on candidate"}
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(editor),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["notes"] == "Editor updated notes on candidate"
    assert data["updated_by_id"] == str(editor.id)
    assert data["owner_id"] == str(owner.id)


@pytest.mark.asyncio
async def test_update_lead_by_view_shared_member_rejected_403(client: AsyncClient, db_session: AsyncSession):
    """Member with explicit VIEW permission receives 403 Forbidden when attempting update."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    viewer = await create_user(db_session, "Viewer User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="ProtectedName")
    access = LeadAccess(
        lead_id=lead.id,
        user_id=viewer.id,
        permission=LeadPermission.VIEW.value,
    )
    db_session.add(access)
    await db_session.commit()

    payload = {"first_name": "ViewerTryingToEdit"}
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(viewer),
    )
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_update_lead_by_unrelated_member_rejected_403(client: AsyncClient, db_session: AsyncSession):
    """Unrelated org member receives 403 Forbidden when attempting update."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    unrelated = await create_user(db_session, "Unrelated User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="ProtectedName")

    payload = {"notes": "Intruder trying to update notes"}
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(unrelated),
    )
    assert res.status_code == 403
    assert res.json()["detail"] == "Operation not permitted"


@pytest.mark.asyncio
async def test_update_lead_nonexistent_returns_404(client: AsyncClient, db_session: AsyncSession):
    """Nonexistent lead ID returns 404."""
    org = await create_organization(db_session, "System")

    admin1 = await create_user(db_session, "Admin 1")
    await add_membership(db_session, org, admin1, role=OrgRole.ADMIN.value)

    payload = {"first_name": "MissingUpdate"}

    fake_id = uuid.uuid4()
    res_nonexistent = await client.patch(
        f"/api/v1/leads/{fake_id}",
        json=payload,
        headers=auth_header(admin1),
    )
    assert res_nonexistent.status_code == 404


@pytest.mark.asyncio
async def test_update_lead_empty_payload_returns_400(client: AsyncClient, db_session: AsyncSession):
    """Empty update payload receives HTTP 400 Bad Request."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={},
        headers=auth_header(owner),
    )
    assert res.status_code == 400
    assert "Update payload cannot be empty" in res.json()["detail"]


@pytest.mark.asyncio
async def test_update_lead_explicit_null_on_required_fields_rejected_422(client: AsyncClient, db_session: AsyncSession):
    """Explicit null on first_name, phone_1, or status returns 422."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    for field in ["first_name", "phone_1", "status"]:
        res = await client.patch(
            f"/api/v1/leads/{lead.id}",
            json={field: None},
            headers=auth_header(owner),
        )
        assert res.status_code == 422, f"Expected 422 for null {field}, got {res.status_code}"


@pytest.mark.asyncio
async def test_update_lead_clearable_fields_cleared(client: AsyncClient, db_session: AsyncSession):
    """Clearable nullable fields (email, notes, company_institute, next_follow_up) can be cleared to None."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    lead = await create_db_lead(db_session, org, owner)
    lead.email = "student@aiqm.edu"
    lead.notes = "Existing notes"
    lead.company_institute = "AIQM Institute"
    lead.next_follow_up = datetime.now(timezone.utc)
    await db_session.commit()
    await db_session.refresh(lead)

    payload = {
        "email": None,
        "notes": None,
        "company_institute": None,
        "next_follow_up": None,
    }
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["email"] is None
    assert data["notes"] is None
    assert data["company_institute"] is None
    assert data["next_follow_up"] is None


@pytest.mark.asyncio
async def test_update_lead_unknown_and_server_managed_fields_rejected_422(client: AsyncClient, db_session: AsyncSession):
    """Attempts to supply server-managed or unknown fields are rejected with 422."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    forbidden_payloads = [
        {"owner_id": str(uuid.uuid4())},
        {"organization_id": str(uuid.uuid4())},
        {"created_by_id": str(uuid.uuid4())},
        {"updated_by_id": str(uuid.uuid4())},
        {"id": str(uuid.uuid4())},
        {"created_at": "2026-01-01T00:00:00Z"},
        {"updated_at": "2026-01-01T00:00:00Z"},
        {"hacker_field": "exploit"},
    ]
    for forbidden in forbidden_payloads:
        res = await client.patch(
            f"/api/v1/leads/{lead.id}",
            json=forbidden,
            headers=auth_header(owner),
        )
        assert res.status_code == 422, f"Expected 422 for {forbidden}, got {res.status_code}"


@pytest.mark.asyncio
async def test_update_lead_actor_and_audit_fields_behavior(client: AsyncClient, db_session: AsyncSession):
    """Verify updated_by_id changes, created_by_id and created_at remain untouched, omitted fields are preserved."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    original_created_at = datetime.now(timezone.utc) - timedelta(days=1)
    lead = await create_db_lead(
        db_session,
        org,
        member,
        first_name="PreserveFirst",
        phone_1="+91 9825054013",
        created_at=original_created_at,
    )
    original_id = lead.id
    original_owner_id = lead.owner_id
    original_created_by_id = lead.created_by_id

    # Admin updates only the notes
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"notes": "Updated by admin"},
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()

    # Omitted fields preserved
    assert data["first_name"] == "PreserveFirst"
    assert data["phone_1"] == "+91 9825054013"
    assert data["status"] == "New Leads"

    # Server-managed fields invariant
    assert data["id"] == str(original_id)
    assert data["organization_id"] == str(org.id)
    assert data["owner_id"] == str(original_owner_id)
    assert data["created_by_id"] == str(original_created_by_id)

    # Actor fields properly updated
    assert data["updated_by_id"] == str(admin.id)
    assert data["notes"] == "Updated by admin"


@pytest.mark.asyncio
async def test_update_lead_datetime_validation(client: AsyncClient, db_session: AsyncSession):
    """Naive datetime rejected (422); timezone-aware datetime normalized to UTC."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    # 1. Naive datetime rejected
    res_naive = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"next_follow_up": "2026-12-05T10:00:00"},
        headers=auth_header(owner),
    )
    assert res_naive.status_code == 422
    assert "timezone-aware" in res_naive.text

    # 2. Timezone-aware datetime accepted and converted to UTC
    # 18:30 +05:30 is 13:00 UTC
    res_aware = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"next_follow_up": "2026-12-05T18:30:00+05:30"},
        headers=auth_header(owner),
    )
    assert res_aware.status_code == 200
    data = res_aware.json()
    dt = datetime.fromisoformat(data["next_follow_up"])
    assert dt.hour == 13
    assert dt.minute == 0


@pytest.mark.asyncio
async def test_update_lead_inactive_and_suspended_denied(client: AsyncClient, db_session: AsyncSession):
    """Inactive users (401) and suspended users (403) cannot update leads."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    payload = {"first_name": "AttemptedUpdate"}

    # Inactive user -> 401
    inactive_user = await create_user(db_session, "Inactive User", is_active=False)
    await add_membership(db_session, org, inactive_user)
    res_inactive = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(inactive_user),
    )
    assert res_inactive.status_code == 401

    # Suspended user -> 403
    suspended_user = await create_user(db_session, "Suspended User")
    await add_membership(db_session, org, suspended_user, status=MembershipStatus.SUSPENDED.value)
    res_suspended = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json=payload,
        headers=auth_header(suspended_user),
    )
    assert res_suspended.status_code == 403


@pytest.mark.asyncio
async def test_update_lead_slash_flexibility(client: AsyncClient, db_session: AsyncSession):
    """Partial update endpoint works with and without trailing slash."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    # Without trailing slash
    res1 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"notes": "Without slash"},
        headers=auth_header(owner),
    )
    assert res1.status_code == 200
    assert res1.json()["notes"] == "Without slash"

    # With trailing slash
    res2 = await client.patch(
        f"/api/v1/leads/{lead.id}/",
        json={"notes": "With slash"},
        headers=auth_header(owner),
    )
    assert res2.status_code == 200
    assert res2.json()["notes"] == "With slash"


# ===========================================================================
# 6. Mobile Number Protection Tests (Phase 5 Mandatory Matrix)
# ===========================================================================

@pytest.mark.asyncio
async def test_mobile_protection_member_owner_patch_phone1_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER owner cannot update phone_1 (HTTP 403)."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, phone_1="+91 9825054013")

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_1": "+91 9999988888"},
        headers=auth_header(owner),
    )
    assert res.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res.json()["detail"]


@pytest.mark.asyncio
async def test_mobile_protection_member_owner_patch_phone2_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER owner cannot update phone_2 (HTTP 403)."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner)

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_2": "+91 9888877777"},
        headers=auth_header(owner),
    )
    assert res.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res.json()["detail"]


@pytest.mark.asyncio
async def test_mobile_protection_member_owner_clear_phone2_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER owner cannot clear phone_2 to null (HTTP 403)."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner)
    lead.phone_2 = "+91 9888877777"
    await db_session.commit()

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_2": None},
        headers=auth_header(owner),
    )
    assert res.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res.json()["detail"]


@pytest.mark.asyncio
async def test_mobile_protection_member_owner_same_phone_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER owner submitting existing/identical phone number is still rejected with 403."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, phone_1="+91 9825054013")
    lead.phone_2 = "+91 9111122222"
    await db_session.commit()

    # Submitting identical phone_1
    res1 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_1": "+91 9825054013"},
        headers=auth_header(owner),
    )
    assert res1.status_code == 403

    # Submitting identical phone_2
    res2 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_2": "+91 9111122222"},
        headers=auth_header(owner),
    )
    assert res2.status_code == 403


@pytest.mark.asyncio
async def test_mobile_protection_member_owner_combined_fields_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER owner submitting phone along with valid field returns 403; neither is updated."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, first_name="OriginalName", phone_1="+91 9825054013")

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"first_name": "NewName", "phone_1": "+91 9999988888"},
        headers=auth_header(owner),
    )
    assert res.status_code == 403

    # Verify database state was NOT modified
    await db_session.refresh(lead)
    assert lead.first_name == "OriginalName"
    assert lead.phone_1 == "+91 9825054013"


@pytest.mark.asyncio
async def test_mobile_protection_member_edit_permission_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER with EDIT permission cannot update or clear phone_1 or phone_2."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, phone_1="+91 9825054013")

    access = LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value)
    db_session.add(access)
    await db_session.commit()

    # Attempting to change phone_1 -> 403
    res1 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_1": "+91 9111100000"},
        headers=auth_header(editor),
    )
    assert res1.status_code == 403

    # Attempting to set phone_2 -> 403
    res2 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_2": "+91 9111100000"},
        headers=auth_header(editor),
    )
    assert res2.status_code == 403


@pytest.mark.asyncio
async def test_mobile_protection_member_edit_permission_non_mobile_succeeds(client: AsyncClient, db_session: AsyncSession):
    """MEMBER with EDIT permission can update non-mobile fields."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner)

    access = LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value)
    db_session.add(access)
    await db_session.commit()

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"notes": "Updated notes by editor"},
        headers=auth_header(editor),
    )
    assert res.status_code == 200
    assert res.json()["notes"] == "Updated notes by editor"


@pytest.mark.asyncio
async def test_mobile_protection_admin_can_update_and_clear_phones(client: AsyncClient, db_session: AsyncSession):
    """ADMIN can update phone_1, phone_2, and clear optional phone_2."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, member, phone_1="+91 9825054013")

    # 1. Admin updates phone_1 and phone_2
    res1 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_1": "+91 9777788888", "phone_2": "+91 9666655555"},
        headers=auth_header(admin),
    )
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["phone_1"] == "+91 9777788888"
    assert data1["phone_2"] == "+91 9666655555"

    # 2. Admin clears optional phone_2 to null
    res2 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_2": None},
        headers=auth_header(admin),
    )
    assert res2.status_code == 200
    assert res2.json()["phone_2"] is None


@pytest.mark.asyncio
async def test_mobile_protection_transferred_member_owner_cannot_update_phones(client: AsyncClient, db_session: AsyncSession):
    """After ownership transfer to a MEMBER, the new owner still cannot update mobile numbers."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    new_owner = await create_user(db_session, "New Owner Member")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, new_owner, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, admin)

    # Admin transfers ownership to new_owner
    res_transfer = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(new_owner.id)},
        headers=auth_header(admin),
    )
    assert res_transfer.status_code == 200
    assert res_transfer.json()["owner_id"] == str(new_owner.id)

    # New owner attempts to change phone_1 -> 403
    res_patch = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"phone_1": "+91 9555544444"},
        headers=auth_header(new_owner),
    )
    assert res_patch.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res_patch.json()["detail"]


@pytest.mark.asyncio
async def test_mobile_protection_shared_edit_member_simultaneous_dual_phones_rejected(client: AsyncClient, db_session: AsyncSession):
    """MEMBER with explicit EDIT access submitting both phone_1 and phone_2 in one PATCH returns 403; neither phone nor unrelated field updates."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(
        db_session,
        org,
        owner,
        first_name="OriginalName",
        phone_1="+91 9825054013",
    )
    lead.phone_2 = "+91 9111122222"
    await db_session.commit()

    access = LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value)
    db_session.add(access)
    await db_session.commit()

    # Capture activity count prior to request
    act_count_before = (
        await db_session.execute(
            select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalar_one()

    # Submit one PATCH request containing both phone_1 and phone_2 along with an unrelated field (first_name)
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={
            "phone_1": "+91 9999900000",
            "phone_2": "+91 9888800000",
            "first_name": "AttemptedUpdate",
        },
        headers=auth_header(editor),
    )
    assert res.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res.json()["detail"]

    # Verify database state: neither phone changed, no unrelated field partially updated
    await db_session.refresh(lead)
    assert lead.phone_1 == "+91 9825054013"
    assert lead.phone_2 == "+91 9111122222"
    assert lead.first_name == "OriginalName"

    # Verify no misleading successful activity record was created
    act_count_after = (
        await db_session.execute(
            select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalar_one()
    assert act_count_after == act_count_before


@pytest.mark.asyncio
async def test_mobile_protection_former_owner_retaining_edit_access_cannot_update_phones(client: AsyncClient, db_session: AsyncSession):
    """Former owner who retains explicit EDIT access can edit permitted non-mobile fields, but is blocked with 403 from updating mobile numbers."""
    org = await create_organization(db_session, "Ages Edu")
    former_owner = await create_user(db_session, "Former Owner User")
    new_owner = await create_user(db_session, "New Owner User")
    await add_membership(db_session, org, former_owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, new_owner, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(
        db_session,
        org,
        former_owner,
        first_name="OriginalName",
        phone_1="+91 9825054013",
    )
    lead.phone_2 = "+91 9111122222"
    lead.notes = "Original notes"
    await db_session.commit()

    # 1. Former owner holds an explicit EDIT grant before transfer that remains valid after transfer
    explicit_grant = LeadAccess(lead_id=lead.id, user_id=former_owner.id, permission=LeadPermission.EDIT.value)
    db_session.add(explicit_grant)
    await db_session.commit()

    # 2. Ownership is transferred to new_owner using the transfer workflow
    res_transfer = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(new_owner.id)},
        headers=auth_header(former_owner),
    )
    assert res_transfer.status_code == 200
    assert res_transfer.json()["owner_id"] == str(new_owner.id)

    # 3. Former owner retains explicit EDIT access: can retrieve lead
    res_get = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(former_owner),
    )
    assert res_get.status_code == 200

    # 4. Former owner can edit permitted non-mobile fields according to explicit EDIT grant
    res_valid_edit = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"first_name": "ValidUpdateName", "notes": "Updated by former owner"},
        headers=auth_header(former_owner),
    )
    assert res_valid_edit.status_code == 200
    assert res_valid_edit.json()["first_name"] == "ValidUpdateName"
    assert res_valid_edit.json()["notes"] == "Updated by former owner"

    # Capture activity count prior to attempted phone update
    act_count_before = (
        await db_session.execute(
            select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalar_one()

    # 5. Former owner attempts to update phone_1 and phone_2 along with an unrelated field (notes) -> 403
    res_phone = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={
            "phone_1": "+91 9999900000",
            "phone_2": "+91 9888800000",
            "notes": "AttemptedUnauthorizedNotes",
        },
        headers=auth_header(former_owner),
    )
    assert res_phone.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res_phone.json()["detail"]

    # Verify database state: neither phone changed and no partial update occurred
    await db_session.refresh(lead)
    assert lead.phone_1 == "+91 9825054013"
    assert lead.phone_2 == "+91 9111122222"
    assert lead.first_name == "ValidUpdateName"
    assert lead.notes == "Updated by former owner"

    # Verify no misleading successful activity record was created
    act_count_after = (
        await db_session.execute(
            select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalar_one()
    assert act_count_after == act_count_before


# ===========================================================================
# 7. Lead Access Listing Tests (GET /leads/{id}/access)
# ===========================================================================

@pytest.mark.asyncio
async def test_list_access_by_owner_and_admin(client: AsyncClient, db_session: AsyncSession):
    """Owner and Admin can list explicit grants; excludes owner and inactive users."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User", email="owner@test.com")
    admin = await create_user(db_session, "Admin User", email="admin@test.com")
    user1 = await create_user(db_session, "User 1", email="user1@test.com")
    user2 = await create_user(db_session, "User 2", email="user2@test.com")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, user1, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, user2, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner)

    # Add grants for user1 and user2
    g1 = LeadAccess(lead_id=lead.id, user_id=user1.id, permission=LeadPermission.VIEW.value, granted_by_id=owner.id)
    g2 = LeadAccess(lead_id=lead.id, user_id=user2.id, permission=LeadPermission.EDIT.value, granted_by_id=owner.id)
    db_session.add_all([g1, g2])
    await db_session.commit()

    # 1. Owner lists access
    res_owner = await client.get(
        f"/api/v1/leads/{lead.id}/access",
        headers=auth_header(owner),
    )
    assert res_owner.status_code == 200
    data_owner = res_owner.json()
    assert len(data_owner) == 2
    user_ids = [d["user_id"] for d in data_owner]
    assert str(user1.id) in user_ids
    assert str(user2.id) in user_ids
    # Verify no credential exposure
    assert "password" not in str(data_owner)
    assert "password_hash" not in str(data_owner)

    # 2. Admin lists access
    res_admin = await client.get(
        f"/api/v1/leads/{lead.id}/access",
        headers=auth_header(admin),
    )
    assert res_admin.status_code == 200
    assert len(res_admin.json()) == 2


@pytest.mark.asyncio
async def test_list_access_unauthorized_members_rejected_403(client: AsyncClient, db_session: AsyncSession):
    """Shared EDIT, Shared VIEW, and unrelated members cannot list access grants (HTTP 403)."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    viewer = await create_user(db_session, "Viewer User")
    unrelated = await create_user(db_session, "Unrelated User")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner)
    g_edit = LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value)
    g_view = LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value)
    db_session.add_all([g_edit, g_view])
    await db_session.commit()

    # Editor cannot list access
    res_edit = await client.get(
        f"/api/v1/leads/{lead.id}/access",
        headers=auth_header(editor),
    )
    assert res_edit.status_code == 403

    # Viewer cannot list access
    res_view = await client.get(
        f"/api/v1/leads/{lead.id}/access",
        headers=auth_header(viewer),
    )
    assert res_view.status_code == 403

    # Unrelated member cannot list access
    res_unrelated = await client.get(
        f"/api/v1/leads/{lead.id}/access",
        headers=auth_header(unrelated),
    )
    assert res_unrelated.status_code == 403


@pytest.mark.asyncio
async def test_list_access_nonexistent_returns_404(client: AsyncClient, db_session: AsyncSession):
    """Nonexistent lead ID returns 404."""
    org = await create_organization(db_session, "System")

    admin1 = await create_user(db_session, "Admin 1")
    await add_membership(db_session, org, admin1, role=OrgRole.ADMIN.value)

    res_fake = await client.get(
        f"/api/v1/leads/{uuid.uuid4()}/access",
        headers=auth_header(admin1),
    )
    assert res_fake.status_code == 404


# ===========================================================================
# 8. Grant & Update Access Tests (PUT /leads/{id}/access/{user_id})
# ===========================================================================

@pytest.mark.asyncio
async def test_grant_and_update_access_by_owner_and_admin(client: AsyncClient, db_session: AsyncSession):
    """Owner and Admin can grant VIEW/EDIT; updates existing grant and records activity."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    admin = await create_user(db_session, "Admin User")
    recipient = await create_user(db_session, "Recipient User")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, recipient, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner)

    # 1. Owner grants VIEW access -> 200, creates LeadActivity "lead_shared"
    res1 = await client.put(
        f"/api/v1/leads/{lead.id}/access/{recipient.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["permission"] == "VIEW"
    assert d1["user_id"] == str(recipient.id)
    assert d1["granted_by_id"] == str(owner.id)

    # Verify activity logged
    acts1 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts1) == 1
    assert acts1[0].activity_type == "lead_shared"
    assert acts1[0].activity_metadata["permission"] == "VIEW"

    # 2. Idempotent repeat: calling PUT with same permission VIEW does not create duplicate activity
    res_repeat = await client.put(
        f"/api/v1/leads/{lead.id}/access/{recipient.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res_repeat.status_code == 200
    acts_repeat = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts_repeat) == 1  # No duplicate activity event

    # 3. Admin updates permission to EDIT -> 200, creates LeadActivity "lead_access_updated"
    res2 = await client.put(
        f"/api/v1/leads/{lead.id}/access/{recipient.id}",
        json={"permission": "EDIT"},
        headers=auth_header(admin),
    )
    assert res2.status_code == 200
    assert res2.json()["permission"] == "EDIT"

    acts2 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts2) == 2
    assert acts2[1].activity_type == "lead_access_updated"
    assert acts2[1].activity_metadata["old_permission"] == "VIEW"
    assert acts2[1].activity_metadata["permission"] == "EDIT"


@pytest.mark.asyncio
async def test_grant_access_validation_and_rejections(client: AsyncClient, db_session: AsyncSession):
    """Rejects granting access to owner, unassigned users, inactive users, suspended members, invalid permission."""
    org = await create_organization(db_session, "System")

    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner)

    # 1. Cannot grant access to the lead owner (400)
    res_self = await client.put(
        f"/api/v1/leads/{lead.id}/access/{owner.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res_self.status_code == 400
    assert "Cannot grant explicit access to the lead owner" in res_self.json()["detail"]

    # 2. Unassigned recipient (400)
    unassigned_user = await create_user(db_session, "Unassigned User")
    res_unassigned = await client.put(
        f"/api/v1/leads/{lead.id}/access/{unassigned_user.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res_unassigned.status_code == 400

    # 3. Inactive recipient (400)
    inactive_user = await create_user(db_session, "Inactive User", is_active=False)
    await add_membership(db_session, org, inactive_user, role=OrgRole.MEMBER.value)
    res_inactive = await client.put(
        f"/api/v1/leads/{lead.id}/access/{inactive_user.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res_inactive.status_code == 400

    # 4. Suspended member recipient (400)
    suspended_user = await create_user(db_session, "Suspended User")
    await add_membership(db_session, org, suspended_user, status=MembershipStatus.SUSPENDED.value)
    res_suspended = await client.put(
        f"/api/v1/leads/{lead.id}/access/{suspended_user.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert res_suspended.status_code == 400

    # 5. Invalid permission (422)
    valid_member = await create_user(db_session, "Valid Member")
    await add_membership(db_session, org, valid_member, role=OrgRole.MEMBER.value)
    res_bad_perm = await client.put(
        f"/api/v1/leads/{lead.id}/access/{valid_member.id}",
        json={"permission": "SUPERUSER"},
        headers=auth_header(owner),
    )
    assert res_bad_perm.status_code == 422


# ===========================================================================
# 9. Revoke Access Tests (DELETE /leads/{id}/access/{user_id})
# ===========================================================================

@pytest.mark.asyncio
async def test_revoke_access_by_owner_and_admin(client: AsyncClient, db_session: AsyncSession):
    """Owner or Admin revokes grant; deletes LeadAccess, records activity, recipient loses access."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    admin = await create_user(db_session, "Admin User")
    recipient = await create_user(db_session, "Recipient User")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, recipient, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner)
    access = LeadAccess(lead_id=lead.id, user_id=recipient.id, permission=LeadPermission.VIEW.value)
    db_session.add(access)
    await db_session.commit()

    # Recipient can currently view
    res_check = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(recipient))
    assert res_check.status_code == 200

    # Owner revokes access
    res_del = await client.delete(
        f"/api/v1/leads/{lead.id}/access/{recipient.id}",
        headers=auth_header(owner),
    )
    assert res_del.status_code == 200
    assert res_del.json()["message"] == "Access grant revoked successfully"

    # Recipient now receives 403
    res_lost = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(recipient))
    assert res_lost.status_code == 403

    # Lead was NOT deleted
    res_lead = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(owner))
    assert res_lead.status_code == 200

    # Activity event recorded
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts) == 1
    assert acts[0].activity_type == "lead_access_revoked"
    assert acts[0].activity_metadata["revoked_permission"] == "VIEW"


@pytest.mark.asyncio
async def test_revoke_nonexistent_grant_returns_404(client: AsyncClient, db_session: AsyncSession):
    """Revoking a nonexistent grant returns 404 without recording false activity."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    other = await create_user(db_session, "Other User")
    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, other)
    lead = await create_db_lead(db_session, org, owner)

    res = await client.delete(
        f"/api/v1/leads/{lead.id}/access/{other.id}",
        headers=auth_header(owner),
    )
    assert res.status_code == 404
    assert res.json()["detail"] == "Access grant not found"

    # No activity event logged
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts) == 0


@pytest.mark.asyncio
async def test_revoke_by_unauthorized_member_rejected_403(client: AsyncClient, db_session: AsyncSession):
    """Shared EDIT member or unrelated member cannot revoke access grants (HTTP 403)."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    target = await create_user(db_session, "Target User")

    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, editor)
    await add_membership(db_session, org, target)

    lead = await create_db_lead(db_session, org, owner)
    db_session.add(LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value))
    db_session.add(LeadAccess(lead_id=lead.id, user_id=target.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    res = await client.delete(
        f"/api/v1/leads/{lead.id}/access/{target.id}",
        headers=auth_header(editor),
    )
    assert res.status_code == 403


# ===========================================================================
# 10. Ownership Transfer Tests (PATCH /leads/{id}/owner)
# ===========================================================================

@pytest.mark.asyncio
async def test_transfer_ownership_by_owner_and_admin(client: AsyncClient, db_session: AsyncSession):
    """Owner and Admin can transfer ownership; cleans redundant grant and records activity."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    new_owner = await create_user(db_session, "New Owner User")
    admin = await create_user(db_session, "Admin User")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, new_owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    lead = await create_db_lead(db_session, org, owner)

    # Pre-existing LeadAccess for new_owner to test redundant grant cleanup
    redundant_grant = LeadAccess(lead_id=lead.id, user_id=new_owner.id, permission=LeadPermission.VIEW.value)
    db_session.add(redundant_grant)
    await db_session.commit()

    # 1. Owner transfers ownership to new_owner
    res_transfer = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(new_owner.id)},
        headers=auth_header(owner),
    )
    assert res_transfer.status_code == 200
    data = res_transfer.json()
    assert data["owner_id"] == str(new_owner.id)
    assert data["updated_by_id"] == str(owner.id)

    # Redundant grant for new_owner was deleted
    grants = (await db_session.execute(select(LeadAccess).where(LeadAccess.lead_id == lead.id, LeadAccess.user_id == new_owner.id))).scalars().all()
    assert len(grants) == 0

    # Activity recorded
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts) == 1
    assert acts[0].activity_type == "lead_owner_transferred"
    assert acts[0].activity_metadata["old_owner_id"] == str(owner.id)
    assert acts[0].activity_metadata["new_owner_id"] == str(new_owner.id)

    # Former owner loses access because no explicit grant remains
    res_former = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(owner))
    assert res_former.status_code == 403

    # New owner has owner-level access
    res_new = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(new_owner))
    assert res_new.status_code == 200


@pytest.mark.asyncio
async def test_transfer_ownership_idempotent_current_owner(client: AsyncClient, db_session: AsyncSession):
    """Transfer to current owner is idempotent and emits no false activity event."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner)

    res = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(owner.id)},
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    assert res.json()["owner_id"] == str(owner.id)

    # No activity event logged
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts) == 0


@pytest.mark.asyncio
async def test_transfer_ownership_former_owner_retains_explicit_grant(client: AsyncClient, db_session: AsyncSession):
    """Former owner retains access if they have an explicit LeadAccess grant."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    new_owner = await create_user(db_session, "New Owner User")
    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, new_owner)

    lead = await create_db_lead(db_session, org, owner)

    # Explicit grant for owner
    explicit_grant = LeadAccess(lead_id=lead.id, user_id=owner.id, permission=LeadPermission.VIEW.value)
    db_session.add(explicit_grant)
    await db_session.commit()

    # Transfer ownership
    res = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(new_owner.id)},
        headers=auth_header(owner),
    )
    assert res.status_code == 200

    # Former owner retains VIEW access
    res_former = await client.get(f"/api/v1/leads/{lead.id}", headers=auth_header(owner))
    assert res_former.status_code == 200


@pytest.mark.asyncio
async def test_transfer_ownership_validation_rejections(client: AsyncClient, db_session: AsyncSession):
    """Rejects unassigned, inactive, or suspended new owner, and unauthorized actors."""
    org = await create_organization(db_session, "System")

    owner = await create_user(db_session, "Owner User")
    unauthorized = await create_user(db_session, "Unauthorized User")
    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, unauthorized)
    lead = await create_db_lead(db_session, org, owner)

    # 1. Unauthorized member cannot transfer ownership (403)
    valid_new = await create_user(db_session, "Valid New")
    await add_membership(db_session, org, valid_new)
    res_unauth = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(valid_new.id)},
        headers=auth_header(unauthorized),
    )
    assert res_unauth.status_code == 403

    # 2. Unassigned new owner (400)
    unassigned_user = await create_user(db_session, "Unassigned User")
    res_unassigned = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(unassigned_user.id)},
        headers=auth_header(owner),
    )
    assert res_unassigned.status_code == 400

    # 3. Inactive new owner (400)
    inactive_user = await create_user(db_session, "Inactive User", is_active=False)
    await add_membership(db_session, org, inactive_user)
    res_inactive = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(inactive_user.id)},
        headers=auth_header(owner),
    )
    assert res_inactive.status_code == 400

    # 4. Suspended new owner (400)
    suspended_user = await create_user(db_session, "Suspended User")
    await add_membership(db_session, org, suspended_user, status=MembershipStatus.SUSPENDED.value)
    res_suspended = await client.patch(
        f"/api/v1/leads/{lead.id}/owner",
        json={"new_owner_id": str(suspended_user.id)},
        headers=auth_header(owner),
    )
    assert res_suspended.status_code == 400


# ===========================================================================
# 10. Lead Status Lifecycle & Activity Audit Tests (Phase 6.1)
# ===========================================================================

@pytest.mark.asyncio
async def test_status_lifecycle_owner_changes_status_and_logs_activity(client: AsyncClient, db_session: AsyncSession):
    """Authorized owner changes lead status; verifies persistence and LeadActivity event."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Call Back"},
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    assert res.json()["status"] == "Call Back"

    # Verify database state
    await db_session.refresh(lead)
    assert lead.status == "Call Back"

    # Verify LeadActivity audit record
    acts = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts) == 1
    assert acts[0].activity_type == "lead_status_changed"
    assert acts[0].actor_id == owner.id
    assert acts[0].activity_metadata["previous_status"] == "New Leads"
    assert acts[0].activity_metadata["new_status"] == "Call Back"
    assert "Call Back" in acts[0].description


@pytest.mark.asyncio
async def test_status_lifecycle_admin_changes_status(client: AsyncClient, db_session: AsyncSession):
    """Organization admin changes lead status; verifies persistence and actor attribution."""
    org = await create_organization(db_session, "Ages Edu")
    admin = await create_user(db_session, "Admin User")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Prospects"},
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    assert res.json()["status"] == "Prospects"

    acts = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts) == 1
    assert acts[0].activity_type == "lead_status_changed"
    assert acts[0].actor_id == admin.id
    assert acts[0].activity_metadata["previous_status"] == "New Leads"
    assert acts[0].activity_metadata["new_status"] == "Prospects"


@pytest.mark.asyncio
async def test_status_lifecycle_shared_edit_member_changes_status(client: AsyncClient, db_session: AsyncSession):
    """Member with explicit EDIT access changes lead status successfully."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    grant = LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value)
    db_session.add(grant)
    await db_session.commit()

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Interested"},
        headers=auth_header(editor),
    )
    assert res.status_code == 200
    assert res.json()["status"] == "Interested"

    acts = (
        await db_session.execute(
            select(LeadActivity).where(
                LeadActivity.lead_id == lead.id,
                LeadActivity.activity_type == "lead_status_changed",
            )
        )
    ).scalars().all()
    assert len(acts) == 1
    assert acts[0].actor_id == editor.id
    assert acts[0].activity_metadata["previous_status"] == "New Leads"
    assert acts[0].activity_metadata["new_status"] == "Interested"


@pytest.mark.asyncio
async def test_status_lifecycle_shared_view_and_unrelated_members_cannot_change_status(client: AsyncClient, db_session: AsyncSession):
    """Shared VIEW members and unrelated org members receive 403; lead status is unchanged."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    viewer = await create_user(db_session, "Viewer User")
    unrelated = await create_user(db_session, "Unrelated User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    grant = LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value)
    db_session.add(grant)
    await db_session.commit()

    # 1. Shared VIEW member cannot update status (403)
    res_view = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Interested"},
        headers=auth_header(viewer),
    )
    assert res_view.status_code == 403

    # 2. Unrelated member cannot update status (403)
    res_unrelated = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Interested"},
        headers=auth_header(unrelated),
    )
    assert res_unrelated.status_code == 403

    # Verify status unchanged and zero status activity records
    await db_session.refresh(lead)
    assert lead.status == "New Leads"
    acts = (
        await db_session.execute(
            select(LeadActivity).where(
                LeadActivity.lead_id == lead.id,
                LeadActivity.activity_type == "lead_status_changed",
            )
        )
    ).scalars().all()
    assert len(acts) == 0


@pytest.mark.asyncio
async def test_status_lifecycle_unassigned_access_returns_403(client: AsyncClient, db_session: AsyncSession):
    """Unassigned user status update returns 403."""
    org = await create_organization(db_session, "System")
    unassigned = await create_user(db_session, "Unassigned User")
    owner1 = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner1)
    lead = await create_db_lead(db_session, org, owner1)

    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Interested"},
        headers=auth_header(unassigned),
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_status_lifecycle_invalid_and_null_status_rejected_with_422(client: AsyncClient, db_session: AsyncSession):
    """Invalid enum values and null status are rejected with 422; no activity logged."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    # 1. Invalid status string -> 422
    res_invalid = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "NotAValidStatus"},
        headers=auth_header(owner),
    )
    assert res_invalid.status_code == 422

    # 2. Null status -> 422
    res_null = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": None},
        headers=auth_header(owner),
    )
    assert res_null.status_code == 422

    # Verify status unchanged
    await db_session.refresh(lead)
    assert lead.status == "New Leads"
    acts = (
        await db_session.execute(
            select(LeadActivity).where(
                LeadActivity.lead_id == lead.id,
                LeadActivity.activity_type == "lead_status_changed",
            )
        )
    ).scalars().all()
    assert len(acts) == 0


@pytest.mark.asyncio
async def test_status_lifecycle_submitting_identical_status_does_not_create_duplicate_activity(client: AsyncClient, db_session: AsyncSession):
    """Submitting the current status returns 200 without creating duplicate activity records."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    # 1. Submitting identical status "New Leads" -> 200, no activity logged
    res1 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "New Leads"},
        headers=auth_header(owner),
    )
    assert res1.status_code == 200
    assert res1.json()["status"] == "New Leads"

    acts1 = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts1) == 0

    # 2. Submitting genuine status change -> 200, exactly 1 activity logged
    res2 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Call Back"},
        headers=auth_header(owner),
    )
    assert res2.status_code == 200
    assert res2.json()["status"] == "Call Back"

    acts2 = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts2) == 1
    assert acts2[0].activity_type == "lead_status_changed"

    # 3. Submitting identical status "Call Back" again -> 200, activity count remains 1
    res3 = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Call Back"},
        headers=auth_header(owner),
    )
    assert res3.status_code == 200

    acts3 = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts3) == 1


@pytest.mark.asyncio
async def test_status_lifecycle_member_status_change_with_phone_rejected_403_and_no_partial_update(client: AsyncClient, db_session: AsyncSession):
    """MEMBER submitting status change alongside phone is rejected with 403; no partial update or activity logged."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    lead = await create_db_lead(db_session, org, owner, status="New Leads", phone_1="+91 9825054013")

    # Member owner attempts combined status + phone update -> 403
    res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"status": "Enrolled", "phone_1": "+91 9999900000"},
        headers=auth_header(owner),
    )
    assert res.status_code == 403
    assert "Only admins of the system are permitted to update mobile number fields" in res.json()["detail"]

    # Verify no partial update
    await db_session.refresh(lead)
    assert lead.status == "New Leads"
    assert lead.phone_1 == "+91 9825054013"

    # Verify no activity was logged
    acts = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts) == 0


@pytest.mark.asyncio
async def test_status_lifecycle_commit_failure_rolls_back_status_and_activity(client: AsyncClient, db_session: AsyncSession):
    """Simulated database commit failure rolls back both the status change and the activity record."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)
    lead = await create_db_lead(db_session, org, owner, status="New Leads")

    # Patch commit to simulate a database failure
    with patch.object(AsyncSession, "commit", side_effect=Exception("Simulated commit error")):
        res = await client.patch(
            f"/api/v1/leads/{lead.id}",
            json={"status": "Interested"},
            headers=auth_header(owner),
        )

    assert res.status_code == 500
    assert res.json()["detail"] == "Failed to update lead"

    # Verify status in database remains "New Leads"
    await db_session.refresh(lead)
    assert lead.status == "New Leads"

    # Verify zero activity records committed
    acts = (
        await db_session.execute(
            select(LeadActivity).where(LeadActivity.lead_id == lead.id)
        )
    ).scalars().all()
    assert len(acts) == 0


# ===========================================================================
# 11. Follow-up Workflow Tests (Phase 6.2)
# ===========================================================================

@pytest.mark.asyncio
async def test_followup_upcoming_results(client: AsyncClient, db_session: AsyncSession):
    """Querying follow_up_status='upcoming' returns only leads scheduled at or after current UTC time."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    future = now + timedelta(days=2)
    past = now - timedelta(days=2)

    l_future = await create_db_lead(db_session, org, owner, first_name="FutureLead")
    l_future.next_follow_up = future
    l_past = await create_db_lead(db_session, org, owner, first_name="PastLead")
    l_past.next_follow_up = past
    l_none = await create_db_lead(db_session, org, owner, first_name="NoDateLead")
    l_none.next_follow_up = None
    await db_session.commit()

    res = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["first_name"] == "FutureLead"


@pytest.mark.asyncio
async def test_followup_overdue_results(client: AsyncClient, db_session: AsyncSession):
    """Querying follow_up_status='overdue' returns only non-null leads scheduled before current UTC time."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    future = now + timedelta(days=2)
    past = now - timedelta(days=2)

    l_future = await create_db_lead(db_session, org, owner, first_name="FutureLead")
    l_future.next_follow_up = future
    l_past = await create_db_lead(db_session, org, owner, first_name="PastLead")
    l_past.next_follow_up = past
    l_none = await create_db_lead(db_session, org, owner, first_name="NoDateLead")
    l_none.next_follow_up = None
    await db_session.commit()

    res = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "overdue"},
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["first_name"] == "PastLead"


@pytest.mark.asyncio
async def test_followup_no_date_leads_and_all_state_query(client: AsyncClient, db_session: AsyncSession):
    """Querying follow_up_status='all' or omitting it returns all leads including those with no follow-up date."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    l_future = await create_db_lead(db_session, org, owner, first_name="FutureLead")
    l_future.next_follow_up = now + timedelta(days=2)
    l_past = await create_db_lead(db_session, org, owner, first_name="PastLead")
    l_past.next_follow_up = now - timedelta(days=2)
    l_none = await create_db_lead(db_session, org, owner, first_name="NoDateLead")
    l_none.next_follow_up = None
    await db_session.commit()

    # 1. Explicit follow_up_status='all'
    res_all = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "all"},
        headers=auth_header(owner),
    )
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 3

    # 2. Omitted follow_up_status (default)
    res_default = await client.get(
        "/api/v1/leads",
        headers=auth_header(owner),
    )
    assert res_default.status_code == 200
    assert res_default.json()["total"] == 3


@pytest.mark.asyncio
async def test_followup_exact_boundary_conditions(client: AsyncClient, db_session: AsyncSession):
    """Validates exact boundary behavior at reference time and range endpoints."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    ref_time = datetime(2026, 11, 15, 10, 0, 0, tzinfo=timezone.utc)

    lead = await create_db_lead(db_session, org, owner, first_name="ExactLead")
    lead.next_follow_up = ref_time
    await db_session.commit()

    # When mocked now_utc is exactly ref_time:
    # upcoming (>= now_utc) includes ref_time
    # overdue (< now_utc) excludes ref_time
    with patch("app.api.v1.leads.datetime") as mock_dt:
        mock_dt.now.return_value = ref_time
        mock_dt.fromisoformat = datetime.fromisoformat

        res_up = await client.get(
            "/api/v1/leads",
            params={"follow_up_status": "upcoming"},
            headers=auth_header(owner),
        )
        assert res_up.status_code == 200
        assert res_up.json()["total"] == 1

        res_od = await client.get(
            "/api/v1/leads",
            params={"follow_up_status": "overdue"},
            headers=auth_header(owner),
        )
        assert res_od.status_code == 200
        assert res_od.json()["total"] == 0

    # Range boundary inclusion: start_date == ref_time and end_date == ref_time
    res_range = await client.get(
        "/api/v1/leads",
        params={
            "start_date": ref_time.isoformat(),
            "end_date": ref_time.isoformat(),
        },
        headers=auth_header(owner),
    )
    assert res_range.status_code == 200
    assert res_range.json()["total"] == 1


@pytest.mark.asyncio
async def test_followup_start_and_end_date_filtering(client: AsyncClient, db_session: AsyncSession):
    """Timezone-aware start_date and end_date filters correctly constrain the returned leads."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    t1 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)

    l1 = await create_db_lead(db_session, org, owner, first_name="L1")
    l1.next_follow_up = t1
    l2 = await create_db_lead(db_session, org, owner, first_name="L2")
    l2.next_follow_up = t2
    l3 = await create_db_lead(db_session, org, owner, first_name="L3")
    l3.next_follow_up = t3
    await db_session.commit()

    # 1. Closed window [t2, t3]
    res_window = await client.get(
        "/api/v1/leads",
        params={
            "start_date": datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc).isoformat(),
            "end_date": datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc).isoformat(),
        },
        headers=auth_header(owner),
    )
    assert res_window.status_code == 200
    data_window = res_window.json()
    assert data_window["total"] == 1
    assert data_window["items"][0]["first_name"] == "L2"

    # 2. Lower bound only (>= t2)
    res_lower = await client.get(
        "/api/v1/leads",
        params={"start_date": t2.isoformat()},
        headers=auth_header(owner),
    )
    assert res_lower.status_code == 200
    assert res_lower.json()["total"] == 2

    # 3. Upper bound only (<= t2)
    res_upper = await client.get(
        "/api/v1/leads",
        params={"end_date": t2.isoformat()},
        headers=auth_header(owner),
    )
    assert res_upper.status_code == 200
    assert res_upper.json()["total"] == 2


@pytest.mark.asyncio
async def test_followup_naive_datetime_rejected_with_422(client: AsyncClient, db_session: AsyncSession):
    """Naive datetime strings in start_date or end_date are rejected with HTTP 422."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # Naive start_date
    res_start = await client.get(
        "/api/v1/leads",
        params={"start_date": "2026-10-24T12:00:00"},
        headers=auth_header(owner),
    )
    assert res_start.status_code == 422
    assert "timezone-aware" in res_start.text

    # Naive end_date
    res_end = await client.get(
        "/api/v1/leads",
        params={"end_date": "2026-10-24T12:00:00"},
        headers=auth_header(owner),
    )
    assert res_end.status_code == 422
    assert "timezone-aware" in res_end.text


@pytest.mark.asyncio
async def test_followup_aware_datetime_normalized_consistently(client: AsyncClient, db_session: AsyncSession):
    """Timezone offsets are normalized to UTC for accurate cross-timezone querying."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    target_utc = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
    lead = await create_db_lead(db_session, org, owner, first_name="OffsetLead")
    lead.next_follow_up = target_utc
    await db_session.commit()

    # Query with +05:30 offset matching 12:00:00 UTC (17:30:00 +05:30)
    res_match = await client.get(
        "/api/v1/leads",
        params={
            "start_date": "2026-12-10T17:30:00+05:30",
            "end_date": "2026-12-10T17:30:00+05:30",
        },
        headers=auth_header(owner),
    )
    assert res_match.status_code == 200
    assert res_match.json()["total"] == 1

    # Query with +05:30 offset after the target (17:31:00 +05:30) -> excluded
    res_miss = await client.get(
        "/api/v1/leads",
        params={"start_date": "2026-12-10T17:31:00+05:30"},
        headers=auth_header(owner),
    )
    assert res_miss.status_code == 200
    assert res_miss.json()["total"] == 0


@pytest.mark.asyncio
async def test_followup_start_later_than_end_rejected(client: AsyncClient, db_session: AsyncSession):
    """Supplying a start_date later than end_date is rejected with an error status."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    res = await client.get(
        "/api/v1/leads",
        params={
            "start_date": "2026-12-10T15:00:00Z",
            "end_date": "2026-12-10T10:00:00Z",
        },
        headers=auth_header(owner),
    )
    assert res.status_code in (400, 422)


@pytest.mark.asyncio
async def test_followup_invalid_status_rejected_with_422(client: AsyncClient, db_session: AsyncSession):
    """Invalid follow_up_status value returns HTTP 422."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    res = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "unrecognized_state"},
        headers=auth_header(owner),
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_followup_authorization_and_visibility_matrix(client: AsyncClient, db_session: AsyncSession):
    """Admin, owner, and shared (VIEW/EDIT) members see follow-ups; unrelated members see 0; suspended/unassigned get 403."""
    org = await create_organization(db_session, "System")

    admin = await create_user(db_session, "Admin User")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    viewer = await create_user(db_session, "Viewer User")
    unrelated = await create_user(db_session, "Unrelated User")
    suspended = await create_user(db_session, "Suspended User")
    unassigned = await create_user(db_session, "Unassigned User")

    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, suspended, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value)

    now = datetime.now(timezone.utc)
    lead1 = await create_db_lead(db_session, org, owner, first_name="LeadOwnerOnly")
    lead1.next_follow_up = now + timedelta(days=2)
    lead2 = await create_db_lead(db_session, org, owner, first_name="LeadSharedEdit")
    lead2.next_follow_up = now + timedelta(days=3)
    lead3 = await create_db_lead(db_session, org, owner, first_name="LeadSharedView")
    lead3.next_follow_up = now + timedelta(days=4)

    db_session.add(LeadAccess(lead_id=lead2.id, user_id=editor.id, permission=LeadPermission.EDIT.value))
    db_session.add(LeadAccess(lead_id=lead3.id, user_id=viewer.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    # 1. Admin sees all 3 system leads
    res_admin = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(admin),
    )
    assert res_admin.status_code == 200
    assert res_admin.json()["total"] == 3

    # 2. Owner sees all 3 owned leads
    res_owner = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(owner),
    )
    assert res_owner.status_code == 200
    assert res_owner.json()["total"] == 3

    # 3. Editor sees only lead2
    res_editor = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(editor),
    )
    assert res_editor.status_code == 200
    data_ed = res_editor.json()
    assert data_ed["total"] == 1
    assert data_ed["items"][0]["first_name"] == "LeadSharedEdit"

    # 4. Viewer sees only lead3
    res_viewer = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(viewer),
    )
    assert res_viewer.status_code == 200
    data_vw = res_viewer.json()
    assert data_vw["total"] == 1
    assert data_vw["items"][0]["first_name"] == "LeadSharedView"

    # 5. Unrelated member sees 0 leads
    res_unrelated = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(unrelated),
    )
    assert res_unrelated.status_code == 200
    assert res_unrelated.json()["total"] == 0

    # 6. Suspended user receives 403
    res_suspended = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(suspended),
    )
    assert res_suspended.status_code == 403

    # 7. Unassigned user receives 403
    res_unassigned = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(unassigned),
    )
    assert res_unassigned.status_code == 403


@pytest.mark.asyncio
async def test_followup_pagination_and_deterministic_ordering_and_count(client: AsyncClient, db_session: AsyncSession):
    """Pagination and count metadata accurately reflect filtered follow-up records."""
    org = await create_organization(db_session, "Ages Edu")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    for i in range(5):
        l = await create_db_lead(db_session, org, owner, first_name=f"Lead_{i}")
        l.next_follow_up = now + timedelta(days=i + 1)
        await db_session.commit()

    # Page 1 (size 2) -> total=5, items=2
    res_p1 = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming", "page": 1, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_p1.status_code == 200
    d1 = res_p1.json()
    assert d1["total"] == 5
    assert len(d1["items"]) == 2
    assert d1["page"] == 1

    # Page 2 (size 2) -> total=5, items=2
    res_p2 = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming", "page": 2, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_p2.status_code == 200
    d2 = res_p2.json()
    assert d2["total"] == 5
    assert len(d2["items"]) == 2
    assert d2["page"] == 2

    # Page 3 (size 2) -> total=5, items=1
    res_p3 = await client.get(
        "/api/v1/leads",
        params={"follow_up_status": "upcoming", "page": 3, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_p3.status_code == 200
    d3 = res_p3.json()
    assert d3["total"] == 5
    assert len(d3["items"]) == 1
    assert d3["page"] == 3


# ===========================================================================
# Phase 6.3: Lead Search, Filtering & Sorting Tests
# ===========================================================================

@pytest.mark.asyncio
async def test_search_across_multiple_fields(client: AsyncClient, db_session: AsyncSession):
    """Case-insensitive literal search across all 9 supported fields."""
    org = await create_organization(db_session, "Search Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # 1. first_name
    l1 = await create_db_lead(db_session, org, owner, first_name="Ariadne")
    # 2. last_name
    l2 = await create_db_lead(db_session, org, owner, first_name="Other1")
    l2.last_name = "Vanderbilt"
    # 3. email
    l3 = await create_db_lead(db_session, org, owner, first_name="Other2")
    l3.email = "unique_student@trackedge.edu"
    # 4. phone_1
    l4 = await create_db_lead(db_session, org, owner, first_name="Other3", phone_1="+91 9123456789")
    # 5. phone_2
    l5 = await create_db_lead(db_session, org, owner, first_name="Other4")
    l5.phone_2 = "+1 8005550199"
    # 6. company_institute
    l6 = await create_db_lead(db_session, org, owner, first_name="Other5")
    l6.company_institute = "Stanford University"
    # 7. course
    l7 = await create_db_lead(db_session, org, owner, first_name="Other6")
    l7.course = "Biomedical Engineering"
    # 8. specialization
    l8 = await create_db_lead(db_session, org, owner, first_name="Other7")
    l8.specialization = "Genomic Sequencing"
    # 9. source_project
    l9 = await create_db_lead(db_session, org, owner, first_name="Other8")
    l9.source_project = "Campus Referral 2026"
    await db_session.commit()

    test_queries = [
        ("ariad", l1.id),
        ("VANDER", l2.id),
        ("unique_student", l3.id),
        ("123456", l4.id),
        ("5550199", l5.id),
        ("stanford", l6.id),
        ("biomedical", l7.id),
        ("GENOMIC", l8.id),
        ("referral", l9.id),
    ]

    for term, expected_lead_id in test_queries:
        res = await client.get(
            "/api/v1/leads",
            params={"search": term},
            headers=auth_header(owner),
        )
        assert res.status_code == 200
        items = res.json()["items"]
        lead_ids = [item["id"] for item in items]
        assert str(expected_lead_id) in lead_ids, f"Failed searching for '{term}'"


@pytest.mark.asyncio
async def test_search_whitespace_handling(client: AsyncClient, db_session: AsyncSession):
    """Whitespace trimmed; empty/whitespace-only searches ignored."""
    org = await create_organization(db_session, "WS Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    await create_db_lead(db_session, org, owner, first_name="Alice")
    await create_db_lead(db_session, org, owner, first_name="Bob")

    # 1. Surrounding whitespace trimmed
    res_trimmed = await client.get(
        "/api/v1/leads",
        params={"search": "   Alice   "},
        headers=auth_header(owner),
    )
    assert res_trimmed.status_code == 200
    assert res_trimmed.json()["total"] == 1
    assert res_trimmed.json()["items"][0]["first_name"] == "Alice"

    # 2. Whitespace-only search ignored (returns both)
    res_ws_only = await client.get(
        "/api/v1/leads",
        params={"search": "     "},
        headers=auth_header(owner),
    )
    assert res_ws_only.status_code == 200
    assert res_ws_only.json()["total"] == 2

    # 3. Empty search ignored
    res_empty = await client.get(
        "/api/v1/leads",
        params={"search": ""},
        headers=auth_header(owner),
    )
    assert res_empty.status_code == 200
    assert res_empty.json()["total"] == 2


@pytest.mark.asyncio
async def test_search_wildcard_escaping(client: AsyncClient, db_session: AsyncSession):
    """SQL wildcards (%) and (_) are matched literally and not expanded."""
    org = await create_organization(db_session, "Wildcard Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # Lead with literal %
    l_pct = await create_db_lead(db_session, org, owner, first_name="Alice")
    l_pct.company_institute = "100% Cotton Inc"
    # Lead without literal %
    l_pct_no = await create_db_lead(db_session, org, owner, first_name="Bob")
    l_pct_no.company_institute = "1000 Cotton Inc"

    # Lead with literal _
    l_under = await create_db_lead(db_session, org, owner, first_name="john_doe")
    # Lead with single char replacing _
    l_under_no = await create_db_lead(db_session, org, owner, first_name="johnadoe")

    await db_session.commit()

    # Search with %
    res_pct = await client.get(
        "/api/v1/leads",
        params={"search": "100%"},
        headers=auth_header(owner),
    )
    assert res_pct.status_code == 200
    items_pct = res_pct.json()["items"]
    assert len(items_pct) == 1
    assert items_pct[0]["id"] == str(l_pct.id)

    # Search with _
    res_under = await client.get(
        "/api/v1/leads",
        params={"search": "john_doe"},
        headers=auth_header(owner),
    )
    assert res_under.status_code == 200
    items_under = res_under.json()["items"]
    assert len(items_under) == 1
    assert items_under[0]["id"] == str(l_under.id)


@pytest.mark.asyncio
async def test_search_special_characters_backslash_quotes_and_case_insensitivity(client: AsyncClient, db_session: AsyncSession):
    """Search matches literal backslashes, single quotes, double quotes, and preserves case-insensitivity."""
    org = await create_organization(db_session, "Special Chars Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # Lead with literal backslash
    l_slash = await create_db_lead(db_session, org, owner, first_name="AC\\DC")
    l_slash.company_institute = "Rock\\Roll Corp"

    l_no_slash = await create_db_lead(db_session, org, owner, first_name="ACDC")
    l_no_slash.company_institute = "RockRoll Corp"

    # Lead with quotes
    l_quote = await create_db_lead(db_session, org, owner, first_name="Conor")
    l_quote.last_name = "O'Connor"
    l_quote.course = 'Special "AI" Mastery'

    l_no_quote = await create_db_lead(db_session, org, owner, first_name="Conor")
    l_no_quote.last_name = "OConnor"
    l_no_quote.course = "Special AI Mastery"

    await db_session.commit()

    # 1. Search with literal backslash (exact and case-insensitive)
    res_slash = await client.get(
        "/api/v1/leads",
        params={"search": "AC\\DC"},
        headers=auth_header(owner),
    )
    assert res_slash.status_code == 200
    items_slash = res_slash.json()["items"]
    assert len(items_slash) == 1
    assert items_slash[0]["id"] == str(l_slash.id)

    res_slash_lower = await client.get(
        "/api/v1/leads",
        params={"search": "ac\\dc"},
        headers=auth_header(owner),
    )
    assert res_slash_lower.status_code == 200
    assert len(res_slash_lower.json()["items"]) == 1
    assert res_slash_lower.json()["items"][0]["id"] == str(l_slash.id)

    # 2. Search with single quote
    res_quote = await client.get(
        "/api/v1/leads",
        params={"search": "O'Connor"},
        headers=auth_header(owner),
    )
    assert res_quote.status_code == 200
    items_quote = res_quote.json()["items"]
    assert len(items_quote) == 1
    assert items_quote[0]["id"] == str(l_quote.id)

    # 3. Search with double quote (case-insensitive substring)
    res_dquote = await client.get(
        "/api/v1/leads",
        params={"search": '"ai"'},
        headers=auth_header(owner),
    )
    assert res_dquote.status_code == 200
    items_dquote = res_dquote.json()["items"]
    assert len(items_dquote) == 1
    assert items_dquote[0]["id"] == str(l_quote.id)


@pytest.mark.asyncio
async def test_filter_status_and_rejection_of_invalid(client: AsyncClient, db_session: AsyncSession):
    """Canonical LeadStatus filters match exactly; invalid status returns 422."""
    org = await create_organization(db_session, "Status Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    await create_db_lead(db_session, org, owner, first_name="L1", status=LeadStatus.NEW_LEADS.value)
    await create_db_lead(db_session, org, owner, first_name="L2", status=LeadStatus.INTERESTED.value)
    await create_db_lead(db_session, org, owner, first_name="L3", status=LeadStatus.ENROLLED.value)

    res = await client.get(
        "/api/v1/leads",
        params={"status": "Interested"},
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert data["items"][0]["first_name"] == "L2"
    assert data["items"][0]["status"] == "Interested"

    # Invalid status returns 422
    res_invalid = await client.get(
        "/api/v1/leads",
        params={"status": "NonexistentStatus"},
        headers=auth_header(owner),
    )
    assert res_invalid.status_code == 422


@pytest.mark.asyncio
async def test_filter_owner_id_and_visibility_boundaries(client: AsyncClient, db_session: AsyncSession):
    """Admin can filter by any member; non-admin filtering respects visibility boundaries."""
    org = await create_organization(db_session, "Owner Filter Org")
    admin = await create_user(db_session, "Admin User")
    member_a = await create_user(db_session, "Member A")
    member_b = await create_user(db_session, "Member B")

    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member_a, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, member_b, role=OrgRole.MEMBER.value)

    lead_a = await create_db_lead(db_session, org, member_a, first_name="LeadA")
    lead_b = await create_db_lead(db_session, org, member_b, first_name="LeadB")

    # 1. Admin filters by member_a
    res_admin = await client.get(
        "/api/v1/leads",
        params={"owner_id": str(member_a.id)},
        headers=auth_header(admin),
    )
    assert res_admin.status_code == 200
    assert res_admin.json()["total"] == 1
    assert res_admin.json()["items"][0]["id"] == str(lead_a.id)

    # 2. Member A filters by member_b (no grant yet -> 0 results)
    res_ma_mb = await client.get(
        "/api/v1/leads",
        params={"owner_id": str(member_b.id)},
        headers=auth_header(member_a),
    )
    assert res_ma_mb.status_code == 200
    assert res_ma_mb.json()["total"] == 0

    # 3. Share lead_b with member_a (VIEW grant)
    db_session.add(LeadAccess(lead_id=lead_b.id, user_id=member_a.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    # Now Member A filters by member_b -> sees lead_b!
    res_ma_mb_shared = await client.get(
        "/api/v1/leads",
        params={"owner_id": str(member_b.id)},
        headers=auth_header(member_a),
    )
    assert res_ma_mb_shared.status_code == 200
    assert res_ma_mb_shared.json()["total"] == 1
    assert res_ma_mb_shared.json()["items"][0]["id"] == str(lead_b.id)


@pytest.mark.asyncio
async def test_filter_source_course_company(client: AsyncClient, db_session: AsyncSession):
    """Source, course, and company filters are exact and case-insensitive, supporting aliases."""
    org = await create_organization(db_session, "Field Filter Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    l1 = await create_db_lead(db_session, org, owner, first_name="Lead1")
    l1.source_project = "Facebook Campaign"
    l1.course = "Data Science"
    l1.company_institute = "Harvard Business School"

    l2 = await create_db_lead(db_session, org, owner, first_name="Lead2")
    l2.source_project = "Google Ads"
    l2.course = "Machine Learning"
    l2.company_institute = "Stanford University"
    await db_session.commit()

    # source (case-insensitive exact)
    res_src = await client.get(
        "/api/v1/leads",
        params={"source": "facebook campaign"},
        headers=auth_header(owner),
    )
    assert res_src.status_code == 200
    assert res_src.json()["total"] == 1
    assert res_src.json()["items"][0]["id"] == str(l1.id)

    # source_project alias
    res_src_alias = await client.get(
        "/api/v1/leads",
        params={"source_project": "GOOGLE ADS"},
        headers=auth_header(owner),
    )
    assert res_src_alias.status_code == 200
    assert res_src_alias.json()["total"] == 1
    assert res_src_alias.json()["items"][0]["id"] == str(l2.id)

    # partial source must NOT match (exact match required)
    res_src_partial = await client.get(
        "/api/v1/leads",
        params={"source": "Facebook"},
        headers=auth_header(owner),
    )
    assert res_src_partial.status_code == 200
    assert res_src_partial.json()["total"] == 0

    # course
    res_course = await client.get(
        "/api/v1/leads",
        params={"course": "data science"},
        headers=auth_header(owner),
    )
    assert res_course.status_code == 200
    assert res_course.json()["total"] == 1
    assert res_course.json()["items"][0]["id"] == str(l1.id)

    # company
    res_company = await client.get(
        "/api/v1/leads",
        params={"company": "harvard business school"},
        headers=auth_header(owner),
    )
    assert res_company.status_code == 200
    assert res_company.json()["total"] == 1
    assert res_company.json()["items"][0]["id"] == str(l1.id)

    # company_institute alias
    res_comp_alias = await client.get(
        "/api/v1/leads",
        params={"company_institute": "STANFORD UNIVERSITY"},
        headers=auth_header(owner),
    )
    assert res_comp_alias.status_code == 200
    assert res_comp_alias.json()["total"] == 1
    assert res_comp_alias.json()["items"][0]["id"] == str(l2.id)


@pytest.mark.asyncio
async def test_sorting_by_all_fields_asc_and_desc(client: AsyncClient, db_session: AsyncSession):
    """All 6 sort fields support asc and desc directions."""
    org = await create_organization(db_session, "Sort Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    l1 = await create_db_lead(db_session, org, owner, first_name="Alice", status=LeadStatus.NEW_LEADS.value)
    l1.last_name = "Baker"
    l1.created_at = now - timedelta(hours=3)
    l1.updated_at = now - timedelta(hours=1)
    l1.next_follow_up = now + timedelta(days=1)

    l2 = await create_db_lead(db_session, org, owner, first_name="Charlie", status=LeadStatus.INTERESTED.value)
    l2.last_name = "Adams"
    l2.created_at = now - timedelta(hours=1)
    l2.updated_at = now - timedelta(hours=3)
    l2.next_follow_up = now + timedelta(days=2)
    await db_session.commit()

    # 1. first_name asc -> Alice, Charlie; desc -> Charlie, Alice
    res_fn_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "first_name", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert [item["first_name"] for item in res_fn_asc.json()["items"]] == ["Alice", "Charlie"]

    res_fn_desc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "first_name", "sort_order": "desc"},
        headers=auth_header(owner),
    )
    assert [item["first_name"] for item in res_fn_desc.json()["items"]] == ["Charlie", "Alice"]

    # 2. last_name asc -> Adams (Charlie), Baker (Alice)
    res_ln_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "last_name", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert [item["last_name"] for item in res_ln_asc.json()["items"]] == ["Adams", "Baker"]

    # 3. created_at asc -> l1 (3h ago), l2 (1h ago)
    res_ca_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "created_at", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert [item["id"] for item in res_ca_asc.json()["items"]] == [str(l1.id), str(l2.id)]

    # 4. updated_at asc -> l2 (3h ago), l1 (1h ago)
    res_ua_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "updated_at", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert [item["id"] for item in res_ua_asc.json()["items"]] == [str(l2.id), str(l1.id)]

    # 5. status asc -> Interested (Charlie), New Leads (Alice)
    res_st_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "status", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert [item["status"] for item in res_st_asc.json()["items"]] == ["Interested", "New Leads"]


@pytest.mark.asyncio
async def test_sorting_invalid_parameters_rejected_422(client: AsyncClient, db_session: AsyncSession):
    """Invalid sort_by or sort_order return 422 Unprocessable Entity."""
    org = await create_organization(db_session, "Invalid Sort Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # Invalid sort_by
    res_inv_col = await client.get(
        "/api/v1/leads",
        params={"sort_by": "password_hash"},
        headers=auth_header(owner),
    )
    assert res_inv_col.status_code == 422

    # Invalid sort_order
    res_inv_ord = await client.get(
        "/api/v1/leads",
        params={"sort_order": "diagonal"},
        headers=auth_header(owner),
    )
    assert res_inv_ord.status_code == 422


@pytest.mark.asyncio
async def test_deterministic_pagination_with_tied_values(client: AsyncClient, db_session: AsyncSession):
    """Secondary tie-breaker Lead.id.desc() ensures deterministic pagination with identical sort values."""
    org = await create_organization(db_session, "Tie Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # 4 leads with identical first_name and status
    for _ in range(4):
        await create_db_lead(db_session, org, owner, first_name="SameName")

    res_p1 = await client.get(
        "/api/v1/leads",
        params={"sort_by": "first_name", "sort_order": "asc", "page": 1, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_p1.status_code == 200
    p1_ids = [item["id"] for item in res_p1.json()["items"]]
    assert len(p1_ids) == 2

    res_p2 = await client.get(
        "/api/v1/leads",
        params={"sort_by": "first_name", "sort_order": "asc", "page": 2, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_p2.status_code == 200
    p2_ids = [item["id"] for item in res_p2.json()["items"]]
    assert len(p2_ids) == 2

    # No duplicates, no missing leads
    assert set(p1_ids).isdisjoint(set(p2_ids))
    assert len(set(p1_ids + p2_ids)) == 4


@pytest.mark.asyncio
async def test_null_followup_date_sorting(client: AsyncClient, db_session: AsyncSession):
    """When sorting by next_follow_up, leads with NULL follow-up sort to the end in both ASC and DESC."""
    org = await create_organization(db_session, "Null Followup Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    l_early = await create_db_lead(db_session, org, owner, first_name="Early")
    l_early.next_follow_up = now + timedelta(days=1)

    l_late = await create_db_lead(db_session, org, owner, first_name="Late")
    l_late.next_follow_up = now + timedelta(days=10)

    l_null = await create_db_lead(db_session, org, owner, first_name="NoFollowup")
    l_null.next_follow_up = None
    await db_session.commit()

    # 1. Ascending: Early, Late, NoFollowup (NULL last)
    res_asc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "next_follow_up", "sort_order": "asc"},
        headers=auth_header(owner),
    )
    assert res_asc.status_code == 200
    asc_names = [item["first_name"] for item in res_asc.json()["items"]]
    assert asc_names == ["Early", "Late", "NoFollowup"]

    # 2. Descending: Late, Early, NoFollowup (NULL last)
    res_desc = await client.get(
        "/api/v1/leads",
        params={"sort_by": "next_follow_up", "sort_order": "desc"},
        headers=auth_header(owner),
    )
    assert res_desc.status_code == 200
    desc_names = [item["first_name"] for item in res_desc.json()["items"]]
    assert desc_names == ["Late", "Early", "NoFollowup"]


@pytest.mark.asyncio
async def test_search_and_filter_combinations_with_followup_status(client: AsyncClient, db_session: AsyncSession):
    """Search, status, course, and follow-up filters combine with logical AND."""
    org = await create_organization(db_session, "Combo Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)

    # Lead 1: Matches ALL criteria
    l1 = await create_db_lead(db_session, org, owner, first_name="Devin", status=LeadStatus.INTERESTED.value)
    l1.course = "Computer Science"
    l1.next_follow_up = now + timedelta(days=2)

    # Lead 2: Matches search & status & course, but overdue (not upcoming)
    l2 = await create_db_lead(db_session, org, owner, first_name="Devon", status=LeadStatus.INTERESTED.value)
    l2.course = "Computer Science"
    l2.next_follow_up = now - timedelta(days=2)

    # Lead 3: Matches search & upcoming, but different status
    l3 = await create_db_lead(db_session, org, owner, first_name="Devante", status=LeadStatus.NEW_LEADS.value)
    l3.course = "Computer Science"
    l3.next_follow_up = now + timedelta(days=2)

    await db_session.commit()

    res = await client.get(
        "/api/v1/leads",
        params={
            "search": "dev",
            "status": "Interested",
            "course": "computer science",
            "follow_up_status": "upcoming",
        },
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert data["items"][0]["id"] == str(l1.id)


@pytest.mark.asyncio
async def test_search_and_filter_visibility_matrix(client: AsyncClient, db_session: AsyncSession):
    """Search and filters strictly adhere to authorization boundaries across roles and sharing grants."""
    org = await create_organization(db_session, "Matrix Org")
    admin = await create_user(db_session, "Admin User")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    viewer = await create_user(db_session, "Viewer User")
    unrelated = await create_user(db_session, "Unrelated User")

    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)

    # All leads share keyword "SpecialLead"
    await create_db_lead(db_session, org, owner, first_name="SpecialLead_Owned")
    l_edit = await create_db_lead(db_session, org, owner, first_name="SpecialLead_EditShared")
    l_view = await create_db_lead(db_session, org, owner, first_name="SpecialLead_ViewShared")
    await create_db_lead(db_session, org, owner, first_name="SpecialLead_Unshared")

    db_session.add(LeadAccess(lead_id=l_edit.id, user_id=editor.id, permission=LeadPermission.EDIT.value))
    db_session.add(LeadAccess(lead_id=l_view.id, user_id=viewer.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    # 1. Admin sees all 4
    res_admin = await client.get(
        "/api/v1/leads",
        params={"search": "SpecialLead"},
        headers=auth_header(admin),
    )
    assert res_admin.json()["total"] == 4

    # 2. Owner sees all 4 (they own them)
    res_owner = await client.get(
        "/api/v1/leads",
        params={"search": "SpecialLead"},
        headers=auth_header(owner),
    )
    assert res_owner.json()["total"] == 4

    # 3. Editor sees only edit-shared lead
    res_editor = await client.get(
        "/api/v1/leads",
        params={"search": "SpecialLead"},
        headers=auth_header(editor),
    )
    assert res_editor.json()["total"] == 1
    assert res_editor.json()["items"][0]["id"] == str(l_edit.id)

    # 4. Viewer sees only view-shared lead
    res_viewer = await client.get(
        "/api/v1/leads",
        params={"search": "SpecialLead"},
        headers=auth_header(viewer),
    )
    assert res_viewer.json()["total"] == 1
    assert res_viewer.json()["items"][0]["id"] == str(l_view.id)

    # 5. Unrelated sees 0
    res_unrelated = await client.get(
        "/api/v1/leads",
        params={"search": "SpecialLead"},
        headers=auth_header(unrelated),
    )
    assert res_unrelated.json()["total"] == 0


@pytest.mark.asyncio
async def test_search_and_filter_member_visibility_isolation(client: AsyncClient, db_session: AsyncSession):
    """Search and filters only return leads visible to the caller."""
    org = await create_organization(db_session, "System")

    user1 = await create_user(db_session, "User 1")
    user2 = await create_user(db_session, "User 2")

    await add_membership(db_session, org, user1)
    await add_membership(db_session, org, user2)

    l_user1 = await create_db_lead(db_session, org, user1, first_name="IdenticalLead")
    l_user1.course = "Robotics"

    l_user2 = await create_db_lead(db_session, org, user2, first_name="IdenticalLead")
    l_user2.course = "Robotics"
    await db_session.commit()

    res = await client.get(
        "/api/v1/leads",
        params={"search": "IdenticalLead", "course": "robotics"},
        headers=auth_header(user1),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert data["items"][0]["id"] == str(l_user1.id)


@pytest.mark.asyncio
async def test_search_filter_pagination_and_count_consistency(client: AsyncClient, db_session: AsyncSession):
    """Total count remains consistent across paginated requests with search and filters."""
    org = await create_organization(db_session, "Count Consistency Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    for i in range(5):
        l = await create_db_lead(
            db_session, org, owner,
            first_name=f"FilterTarget_{i}",
            status=LeadStatus.INTERESTED.value,
        )
        l.course = "Cybersecurity"

    # Non-matching leads
    for i in range(3):
        l = await create_db_lead(
            db_session, org, owner,
            first_name=f"Other_{i}",
            status=LeadStatus.NEW_LEADS.value,
        )
        l.course = "History"
    await db_session.commit()

    # Page 1 (size 2)
    res_p1 = await client.get(
        "/api/v1/leads",
        params={
            "search": "FilterTarget",
            "status": "Interested",
            "course": "cybersecurity",
            "page": 1,
            "page_size": 2,
        },
        headers=auth_header(owner),
    )
    assert res_p1.status_code == 200
    d1 = res_p1.json()
    assert d1["total"] == 5
    assert len(d1["items"]) == 2
    assert d1["page"] == 1

    # Page 2 (size 2)
    res_p2 = await client.get(
        "/api/v1/leads",
        params={
            "search": "FilterTarget",
            "status": "Interested",
            "course": "cybersecurity",
            "page": 2,
            "page_size": 2,
        },
        headers=auth_header(owner),
    )
    assert res_p2.status_code == 200
    d2 = res_p2.json()
    assert d2["total"] == 5
    assert len(d2["items"]) == 2
    assert d2["page"] == 2

    # Page 3 (size 2)
    res_p3 = await client.get(
        "/api/v1/leads",
        params={
            "search": "FilterTarget",
            "status": "Interested",
            "course": "cybersecurity",
            "page": 3,
            "page_size": 2,
        },
        headers=auth_header(owner),
    )
    assert res_p3.status_code == 200
    d3 = res_p3.json()
    assert d3["total"] == 5
    assert len(d3["items"]) == 1
    assert d3["page"] == 3


# ===========================================================================
# Phase 6.4: Lead Archiving and Restoration Tests
# ===========================================================================

@pytest.mark.asyncio
async def test_owner_and_admin_archive_and_restore(client: AsyncClient, db_session: AsyncSession):
    """Owner and Admin can archive and restore leads using POST and PATCH methods."""
    org = await create_organization(db_session, "Archive Perms Org")
    admin = await create_user(db_session, "Admin User")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)

    lead1 = await create_db_lead(db_session, org, owner, first_name="Lead1")
    lead2 = await create_db_lead(db_session, org, owner, first_name="Lead2")

    # 1. Owner archives lead1 via POST
    res_own_arch = await client.post(
        f"/api/v1/leads/{lead1.id}/archive",
        headers=auth_header(owner),
    )
    assert res_own_arch.status_code == 200
    assert res_own_arch.json()["archived_at"] is not None

    # 2. Owner restores lead1 via PATCH
    res_own_rest = await client.patch(
        f"/api/v1/leads/{lead1.id}/restore",
        headers=auth_header(owner),
    )
    assert res_own_rest.status_code == 200
    assert res_own_rest.json()["archived_at"] is None

    # 3. Admin archives lead2 (owned by owner) via POST
    res_adm_arch = await client.post(
        f"/api/v1/leads/{lead2.id}/archive",
        headers=auth_header(admin),
    )
    assert res_adm_arch.status_code == 200
    assert res_adm_arch.json()["archived_at"] is not None

    # 4. Admin restores lead2 via PATCH
    res_adm_rest = await client.patch(
        f"/api/v1/leads/{lead2.id}/restore",
        headers=auth_header(admin),
    )
    assert res_adm_rest.status_code == 200
    assert res_adm_rest.json()["archived_at"] is None


@pytest.mark.asyncio
async def test_archive_restore_forbidden_for_edit_and_view_and_unrelated(client: AsyncClient, db_session: AsyncSession):
    """Shared EDIT, VIEW, and unrelated members cannot archive or restore leads (HTTP 403)."""
    org = await create_organization(db_session, "Forbidden Archive Org")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    viewer = await create_user(db_session, "Viewer User")
    unrelated = await create_user(db_session, "Unrelated User")

    await add_membership(db_session, org, owner, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, editor, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, unrelated, role=OrgRole.MEMBER.value)

    lead = await create_db_lead(db_session, org, owner, first_name="TargetLead")
    db_session.add(LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value))
    db_session.add(LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    # 1. Editor cannot archive or restore
    res_ed_arch = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(editor),
    )
    assert res_ed_arch.status_code == 403

    res_ed_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(editor),
    )
    assert res_ed_rest.status_code == 403

    # 2. Viewer cannot archive or restore
    res_vw_arch = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(viewer),
    )
    assert res_vw_arch.status_code == 403

    res_vw_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(viewer),
    )
    assert res_vw_rest.status_code == 403

    # 3. Unrelated member cannot archive or restore
    res_un_arch = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(unrelated),
    )
    assert res_un_arch.status_code == 403

    res_un_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(unrelated),
    )
    assert res_un_rest.status_code == 403


@pytest.mark.asyncio
async def test_archive_restore_unassigned_and_inactive_and_suspended(client: AsyncClient, db_session: AsyncSession):
    """Unassigned returns 403; suspended returns 403; inactive user returns 401."""
    org = await create_organization(db_session, "System")

    owner = await create_user(db_session, "Owner User")
    unassigned = await create_user(db_session, "Unassigned User")
    suspended = await create_user(db_session, "Suspended User")
    inactive = await create_user(db_session, "Inactive User", is_active=False)

    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, suspended, status=MembershipStatus.SUSPENDED.value)
    await add_membership(db_session, org, inactive)

    lead = await create_db_lead(db_session, org, owner, first_name="TargetLead")

    # Unassigned user attempting to archive -> 403
    res_unassigned = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(unassigned),
    )
    assert res_unassigned.status_code == 403

    # Unassigned user attempting to restore -> 403
    res_unassigned_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(unassigned),
    )
    assert res_unassigned_rest.status_code == 403

    # Suspended user attempting to archive -> 403
    res_susp = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(suspended),
    )
    assert res_susp.status_code == 403

    # Suspended user attempting to restore -> 403
    res_susp_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(suspended),
    )
    assert res_susp_rest.status_code == 403

    # Inactive user attempting to archive -> 401
    res_inact = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(inactive),
    )
    assert res_inact.status_code == 401

    # Inactive user attempting to restore -> 401
    res_inact_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(inactive),
    )
    assert res_inact_rest.status_code == 401


@pytest.mark.asyncio
async def test_active_listings_exclude_archived_and_archived_listings_include_only_archived(client: AsyncClient, db_session: AsyncSession):
    """Active listings exclude archived leads; explicit archived listings return only archived leads."""
    org = await create_organization(db_session, "Listings Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    l_active1 = await create_db_lead(db_session, org, owner, first_name="Active1")
    l_active2 = await create_db_lead(db_session, org, owner, first_name="Active2")
    l_archived = await create_db_lead(db_session, org, owner, first_name="Archived1")

    # Archive l_archived
    res_arch = await client.post(
        f"/api/v1/leads/{l_archived.id}/archive",
        headers=auth_header(owner),
    )
    assert res_arch.status_code == 200

    # 1. Normal active listing (archived=False by default)
    res_active = await client.get(
        "/api/v1/leads",
        headers=auth_header(owner),
    )
    assert res_active.status_code == 200
    active_items = res_active.json()["items"]
    active_ids = [item["id"] for item in active_items]
    assert res_active.json()["total"] == 2
    assert str(l_active1.id) in active_ids
    assert str(l_active2.id) in active_ids
    assert str(l_archived.id) not in active_ids

    # 2. Archived query via query parameter ?archived=true
    res_arch_param = await client.get(
        "/api/v1/leads",
        params={"archived": "true"},
        headers=auth_header(owner),
    )
    assert res_arch_param.status_code == 200
    arch_items = res_arch_param.json()["items"]
    assert res_arch_param.json()["total"] == 1
    assert len(arch_items) == 1
    assert arch_items[0]["id"] == str(l_archived.id)

    # 3. Archived listing via dedicated route /archived
    res_arch_route = await client.get(
        "/api/v1/leads/archived",
        headers=auth_header(owner),
    )
    assert res_arch_route.status_code == 200
    route_items = res_arch_route.json()["items"]
    assert res_arch_route.json()["total"] == 1
    assert route_items[0]["id"] == str(l_archived.id)

    # 4. Restoration returns lead to normal active listing
    res_rest = await client.post(
        f"/api/v1/leads/{l_archived.id}/restore",
        headers=auth_header(owner),
    )
    assert res_rest.status_code == 200

    res_active_after = await client.get(
        "/api/v1/leads",
        headers=auth_header(owner),
    )
    assert res_active_after.json()["total"] == 3
    after_ids = [item["id"] for item in res_active_after.json()["items"]]
    assert str(l_archived.id) in after_ids


@pytest.mark.asyncio
async def test_archived_counts_and_pagination_consistency(client: AsyncClient, db_session: AsyncSession):
    """Counts and pagination apply strictly after archive filtering."""
    org = await create_organization(db_session, "Paging Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    # 5 active leads
    for i in range(5):
        await create_db_lead(db_session, org, owner, first_name=f"Active_{i}")

    # 4 archived leads
    now = datetime.now(timezone.utc)
    for i in range(4):
        lead = await create_db_lead(db_session, org, owner, first_name=f"Archived_{i}")
        lead.archived_at = now
    await db_session.commit()

    # Active page 1 (size 2) -> total=5, items=2
    res_act1 = await client.get(
        "/api/v1/leads",
        params={"page": 1, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_act1.json()["total"] == 5
    assert len(res_act1.json()["items"]) == 2

    # Archived page 1 (size 2) -> total=4, items=2
    res_arc1 = await client.get(
        "/api/v1/leads",
        params={"archived": "true", "page": 1, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_arc1.json()["total"] == 4
    assert len(res_arc1.json()["items"]) == 2

    # Archived page 2 (size 2) -> total=4, items=2
    res_arc2 = await client.get(
        "/api/v1/leads",
        params={"archived": "true", "page": 2, "page_size": 2},
        headers=auth_header(owner),
    )
    assert res_arc2.json()["total"] == 4
    assert len(res_arc2.json()["items"]) == 2


@pytest.mark.asyncio
async def test_search_filters_and_followup_respect_archive_state(client: AsyncClient, db_session: AsyncSession):
    """Search, status, course, follow-up, and sorting filters apply strictly within the archive partition."""
    org = await create_organization(db_session, "Filter Respect Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)

    # Active lead matching filters
    l_active = await create_db_lead(db_session, org, owner, first_name="TargetLead", status=LeadStatus.INTERESTED.value)
    l_active.course = "Robotics"
    l_active.next_follow_up = now + timedelta(days=2)

    # Archived lead matching identical filters
    l_archived = await create_db_lead(db_session, org, owner, first_name="TargetLead", status=LeadStatus.INTERESTED.value)
    l_archived.course = "Robotics"
    l_archived.next_follow_up = now + timedelta(days=2)
    l_archived.archived_at = now
    await db_session.commit()

    # Query active list with search & filters
    res_act = await client.get(
        "/api/v1/leads",
        params={
            "search": "TargetLead",
            "status": "Interested",
            "course": "robotics",
            "follow_up_status": "upcoming",
        },
        headers=auth_header(owner),
    )
    assert res_act.status_code == 200
    assert res_act.json()["total"] == 1
    assert res_act.json()["items"][0]["id"] == str(l_active.id)

    # Query archived list with identical search & filters
    res_arc = await client.get(
        "/api/v1/leads",
        params={
            "archived": "true",
            "search": "TargetLead",
            "status": "Interested",
            "course": "robotics",
            "follow_up_status": "upcoming",
        },
        headers=auth_header(owner),
    )
    assert res_arc.status_code == 200
    assert res_arc.json()["total"] == 1
    assert res_arc.json()["items"][0]["id"] == str(l_archived.id)


@pytest.mark.asyncio
async def test_ownership_sharing_and_detail_retrieval_preserved_across_archive(client: AsyncClient, db_session: AsyncSession):
    """Archiving preserves ownership and LeadAccess grants; detail endpoint remains retrievable for authorized users."""
    org = await create_organization(db_session, "Preserve Grants Org")
    owner = await create_user(db_session, "Owner User")
    editor = await create_user(db_session, "Editor User")
    viewer = await create_user(db_session, "Viewer User")

    await add_membership(db_session, org, owner)
    await add_membership(db_session, org, editor)
    await add_membership(db_session, org, viewer)

    lead = await create_db_lead(db_session, org, owner, first_name="PreserveTarget")
    db_session.add(LeadAccess(lead_id=lead.id, user_id=editor.id, permission=LeadPermission.EDIT.value))
    db_session.add(LeadAccess(lead_id=lead.id, user_id=viewer.id, permission=LeadPermission.VIEW.value))
    await db_session.commit()

    # Archive the lead
    res_arch = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(owner),
    )
    assert res_arch.status_code == 200

    # Verify ownership unchanged
    await db_session.refresh(lead)
    assert lead.owner_id == owner.id

    # Verify grants in DB are untouched
    grants = (await db_session.execute(select(LeadAccess).where(LeadAccess.lead_id == lead.id))).scalars().all()
    assert len(grants) == 2

    # Verify detail retrieval GET /{lead_id} remains compatible for Owner, Editor, Viewer
    res_own_get = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(owner),
    )
    assert res_own_get.status_code == 200
    assert res_own_get.json()["archived_at"] is not None

    res_ed_get = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(editor),
    )
    assert res_ed_get.status_code == 200

    res_vw_get = await client.get(
        f"/api/v1/leads/{lead.id}",
        headers=auth_header(viewer),
    )
    assert res_vw_get.status_code == 200

    # Restore the lead
    res_rest = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(owner),
    )
    assert res_rest.status_code == 200

    # Verify ownership and grants still untouched
    await db_session.refresh(lead)
    assert lead.owner_id == owner.id
    grants_after = (await db_session.execute(select(LeadAccess).where(LeadAccess.lead_id == lead.id))).scalars().all()
    assert len(grants_after) == 2


@pytest.mark.asyncio
async def test_archive_restore_activity_logging_and_idempotency(client: AsyncClient, db_session: AsyncSession):
    """Archive and restore events log exactly once per state transition; redundant calls are idempotent."""
    org = await create_organization(db_session, "Audit Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    lead = await create_db_lead(db_session, org, owner, first_name="AuditTarget")

    # Initial activity count: 0
    acts0 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts0) == 0

    # 1. First archive -> 200, activity logged
    res1 = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(owner),
    )
    assert res1.status_code == 200
    assert res1.json()["archived_at"] is not None

    acts1 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts1) == 1
    assert acts1[0].activity_type == "lead_archived"
    assert acts1[0].actor_id == owner.id

    # 2. Second archive (redundant) -> 200, no duplicate activity logged
    res2 = await client.post(
        f"/api/v1/leads/{lead.id}/archive",
        headers=auth_header(owner),
    )
    assert res2.status_code == 200
    acts2 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts2) == 1

    # 3. First restore -> 200, activity logged
    res3 = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(owner),
    )
    assert res3.status_code == 200
    assert res3.json()["archived_at"] is None

    acts3 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts3) == 2
    assert acts3[1].activity_type == "lead_restored"
    assert acts3[1].actor_id == owner.id

    # 4. Second restore (redundant) -> 200, no duplicate activity logged
    res4 = await client.post(
        f"/api/v1/leads/{lead.id}/restore",
        headers=auth_header(owner),
    )
    assert res4.status_code == 200
    acts4 = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead.id))).scalars().all()
    assert len(acts4) == 2


@pytest.mark.asyncio
async def test_archive_restore_transaction_failure_rollback(client: AsyncClient, db_session: AsyncSession):
    """Transaction failures during archive or restore rollback cleanly with no partial state or orphan activity."""
    org = await create_organization(db_session, "Rollback Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    lead = await create_db_lead(db_session, org, owner, first_name="RollbackTarget")
    org_id = org.id
    lead_id = lead.id
    headers = auth_header(owner)

    # 1. Archive transaction failure
    with patch.object(AsyncSession, "commit", side_effect=Exception("Simulated commit error")):
        res_arch = await client.post(
            f"/api/v1/leads/{lead_id}/archive",
            headers=headers,
        )
        assert res_arch.status_code == 500

    # Verify lead is still NOT archived in DB and no activity logged
    lead_db1 = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert lead_db1.archived_at is None
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead_id))).scalars().all()
    assert len(acts) == 0

    # Now archive it successfully
    res_arch_ok = await client.post(
        f"/api/v1/leads/{lead_id}/archive",
        headers=headers,
    )
    assert res_arch_ok.status_code == 200
    lead_db2 = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert lead_db2.archived_at is not None

    # 2. Restore transaction failure
    with patch.object(AsyncSession, "commit", side_effect=Exception("Simulated commit error")):
        res_rest = await client.post(
            f"/api/v1/leads/{lead_id}/restore",
            headers=headers,
        )
        assert res_rest.status_code == 500

    # Verify lead remains archived in DB and no restore activity logged
    lead_db3 = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert lead_db3.archived_at is not None
    acts_after = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead_id))).scalars().all()
    assert len(acts_after) == 1
    assert acts_after[0].activity_type == "lead_archived"


@pytest.mark.asyncio
async def test_occupation_role_service_type_and_suggestions_endpoint(client: AsyncClient, db_session: AsyncSession):
    """Leads store dynamic occupation/role/service_type fields and expose org-scoped service-type suggestions."""
    org = await create_organization(db_session, "Service Org")
    admin = await create_user(db_session, "Admin User")
    member1 = await create_user(db_session, "Member One")
    member2 = await create_user(db_session, "Member Two")
    await add_membership(db_session, org, admin, role="ADMIN")
    await add_membership(db_session, org, member1, role="MEMBER")
    await add_membership(db_session, org, member2, role="MEMBER")

    # Member1 creates a Working Professional lead with custom service type
    res1 = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Riya",
            "phone_1": "+919800000001",
            "occupation": "Working Professional",
            "company_institute": "Infosys",
            "role": "Senior Analyst",
            "service_type": "Executive MBA Advisory",
        },
        headers=auth_header(member1),
    )
    assert res1.status_code == 201
    lead1 = res1.json()
    assert lead1["occupation"] == "Working Professional"
    assert lead1["company_institute"] == "Infosys"
    assert lead1["role"] == "Senior Analyst"
    assert lead1["service_type"] == "Executive MBA Advisory"

    # Member2 creates a Student lead with another service type
    res2 = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Arjun",
            "phone_1": "+919800000002",
            "occupation": "Student",
            "course": "B.Tech",
            "specialization": "Computer Science",
            "company_institute": "IIT Delhi",
            "service_type": "Abroad Admissions",
        },
        headers=auth_header(member2),
    )
    assert res2.status_code == 201

    # Admin sees all distinct sorted service types; Member1 sees only their visible lead's service types
    res_admin_svcs = await client.get(
        "/api/v1/leads/service-types",
        headers=auth_header(admin),
    )
    assert res_admin_svcs.status_code == 200
    assert res_admin_svcs.json() == ["Abroad Admissions", "Executive MBA Advisory"]

    res_m1_svcs = await client.get(
        "/api/v1/leads/service-types",
        headers=auth_header(member1),
    )
    assert res_m1_svcs.status_code == 200
    assert res_m1_svcs.json() == ["Executive MBA Advisory"]

    # Search matches role and service_type
    res_search = await client.get(
        "/api/v1/leads",
        params={"search": "Senior Analyst"},
        headers=auth_header(admin),
    )
    assert res_search.status_code == 200
    assert [item["first_name"] for item in res_search.json()["items"]] == ["Riya"]

    # Switching occupation to Housewife clears role/company via PATCH
    res_patch = await client.patch(
        f"/api/v1/leads/{lead1['id']}",
        json={
            "occupation": "Housewife",
            "company_institute": None,
            "role": None,
        },
        headers=auth_header(member1),
    )
    assert res_patch.status_code == 200
    patched = res_patch.json()
    assert patched["occupation"] == "Housewife"
    assert patched["company_institute"] is None
    assert patched["role"] is None
    assert patched["service_type"] == "Executive MBA Advisory"


@pytest.mark.asyncio
async def test_sequential_lead_code_generation_and_search(client: AsyncClient, db_session: AsyncSession):
    """Created leads receive sequential LD0001..LD9999, expanding to 5+ digits past 9999."""
    org = await create_organization(db_session, "Sequential Code System")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role="ADMIN")

    r1 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Alpha", "phone_1": "+919800001001"},
        headers=auth_header(admin),
    )
    assert r1.status_code == 201
    code1 = r1.json()["lead_code"]
    assert code1 == "LD0001"

    r2 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Beta", "phone_1": "+919800001002"},
        headers=auth_header(admin),
    )
    assert r2.status_code == 201
    code2 = r2.json()["lead_code"]
    assert code2 == "LD0002"

    # Passing 9999 expands cleanly to 5 digits (LD10000) and stays numerically ordered afterward
    lead_9999 = Lead(
        lead_code="LD9999",
        organization_id=org.id,
        owner_id=admin.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Boundary9999",
        phone_1="+919800009999",
        status="New Leads",
    )
    db_session.add(lead_9999)
    await db_session.commit()

    r_10000 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Rollover10000", "phone_1": "+919800010000"},
        headers=auth_header(admin),
    )
    assert r_10000.status_code == 201
    assert r_10000.json()["lead_code"] == "LD10000"

    r_10001 = await client.post(
        "/api/v1/leads",
        json={"first_name": "Rollover10001", "phone_1": "+919800010001"},
        headers=auth_header(admin),
    )
    assert r_10001.status_code == 201
    assert r_10001.json()["lead_code"] == "LD10001"

    # Exact prefix 'LD' or 'LD-' must NOT dump all leads
    for trivial_term in ("LD", "LD-"):
        s_trivial = await client.get(
            "/api/v1/leads",
            params={"search": trivial_term},
            headers=auth_header(admin),
        )
        assert s_trivial.status_code == 200
        assert s_trivial.json()["items"] == []

    # Search by full code (case-insensitive)
    s_full = await client.get(
        "/api/v1/leads",
        params={"search": code2.lower()},
        headers=auth_header(admin),
    )
    assert s_full.status_code == 200
    assert [i["first_name"] for i in s_full.json()["items"]] == ["Beta"]

    # Search 5-digit code LD10000
    s_5digit = await client.get(
        "/api/v1/leads",
        params={"search": "ld10000"},
        headers=auth_header(admin),
    )
    assert s_5digit.status_code == 200
    assert [i["first_name"] for i in s_5digit.json()["items"]] == ["Rollover10000"]

    # Search by exact UUID primary key
    s_uuid = await client.get(
        "/api/v1/leads",
        params={"search": r1.json()["id"]},
        headers=auth_header(admin),
    )
    assert s_uuid.status_code == 200
    assert [i["first_name"] for i in s_uuid.json()["items"]] == ["Alpha"]


@pytest.mark.asyncio
async def test_universal_search_strict_field_isolation(client: AsyncClient, db_session: AsyncSession):
    """Universal search lets any org member check phone, email, or lead ID with strict field-only projection."""
    org = await create_organization(db_session, "Universal Org")
    owner = await create_user(db_session, "Lead Owner")
    other_member = await create_user(db_session, "Other Rep")
    await add_membership(db_session, org, owner, role="MEMBER")
    await add_membership(db_session, org, other_member, role="MEMBER")

    create_res = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Karan",
            "last_name": "Mehta",
            "phone_1": "+91 98765-43210",
            "phone_2": "+91 91234-00000",
            "email": "karan.mehta@example.com",
        },
        headers=auth_header(owner),
    )
    assert create_res.status_code == 201
    lead_data = create_res.json()
    lead_code = lead_data["lead_code"]

    # 1. Non-owner org member searches by phone (without dashes/spaces): gets ONLY name, lead_code, matched phone (NO email)
    res_phone = await client.get(
        "/api/v1/leads/universal-search",
        params={"q": "9876543210"},
        headers=auth_header(other_member),
    )
    assert res_phone.status_code == 200
    phone_body = res_phone.json()
    assert phone_body["query_type"] == "phone"
    assert phone_body["too_broad"] is False
    assert len(phone_body["items"]) == 1
    p_item = phone_body["items"][0]
    assert p_item["full_name"] == "Karan Mehta"
    assert p_item["owner_name"] == "Lead Owner"
    assert p_item["lead_code"] == lead_code
    assert p_item["matched_field"] == "phone"
    assert p_item["matched_value"] == "+91 98765-43210"
    assert p_item["has_access"] is False
    assert "karan.mehta@example.com" not in res_phone.text

    # 2. Non-owner org member searches by email: gets ONLY name, lead_code, email (NO phone)
    res_email = await client.get(
        "/api/v1/leads/universal-search",
        params={"q": "karan.mehta@example.com"},
        headers=auth_header(other_member),
    )
    assert res_email.status_code == 200
    email_body = res_email.json()
    assert email_body["query_type"] == "email"
    assert len(email_body["items"]) == 1
    e_item = email_body["items"][0]
    assert e_item["full_name"] == "Karan Mehta"
    assert e_item["owner_name"] == "Lead Owner"
    assert e_item["lead_code"] == lead_code
    assert e_item["matched_field"] == "email"
    assert e_item["matched_value"] == "karan.mehta@example.com"
    assert "98765" not in res_email.text
    assert "91234" not in res_email.text

    # 3. Searches by Lead ID: gets ONLY name & lead_code (NO phone and NO email; matched_value is None)
    res_id = await client.get(
        "/api/v1/leads/universal-search",
        params={"q": lead_code},
        headers=auth_header(other_member),
    )
    assert res_id.status_code == 200
    id_body = res_id.json()
    assert id_body["query_type"] == "lead_id"
    assert len(id_body["items"]) == 1
    i_item = id_body["items"][0]
    assert i_item["full_name"] == "Karan Mehta"
    assert i_item["owner_name"] == "Lead Owner"
    assert i_item["lead_code"] == lead_code
    assert i_item["matched_field"] == "lead_id"
    assert i_item["matched_value"] is None
    assert "98765" not in res_id.text
    assert "karan.mehta@example.com" not in res_id.text

    # 4. Name search, too-short phone, bare '@', and incomplete/dashed LD queries are rejected as too_broad
    for broad_q in ("Karan", "987", "@", "LD", "LD-", "LD000"):
        res_broad = await client.get(
            "/api/v1/leads/universal-search",
            params={"q": broad_q},
            headers=auth_header(other_member),
        )
        assert res_broad.status_code == 200
        assert res_broad.json()["items"] == []
        assert res_broad.json()["too_broad"] is True

    # 5. Owner searching gets has_access=True
    res_owner = await client.get(
        "/api/v1/leads/universal-search",
        params={"q": lead_code},
        headers=auth_header(owner),
    )
    assert res_owner.status_code == 200
    assert res_owner.json()["items"][0]["has_access"] is True


@pytest.mark.asyncio
async def test_lead_services_history_and_permissions(client: AsyncClient, db_session: AsyncSession):
    """Initial service_type and added services/products are tracked in lead_services with proper permissions."""
    org = await create_organization(db_session, "Courses Org")
    owner = await create_user(db_session, "Course Owner")
    viewer = await create_user(db_session, "Course Viewer")
    await add_membership(db_session, org, owner, role="MEMBER")
    await add_membership(db_session, org, viewer, role="MEMBER")

    create_res = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Sneha",
            "phone_1": "+919876540001",
            "service_type": "IELTS Coaching",
        },
        headers=auth_header(owner),
    )
    assert create_res.status_code == 201
    lead_id = create_res.json()["id"]

    # Share VIEW access with viewer
    share_res = await client.put(
        f"/api/v1/leads/{lead_id}/access/{viewer.id}",
        json={"permission": "VIEW"},
        headers=auth_header(owner),
    )
    assert share_res.status_code == 200

    # Initial service from lead creation is present
    list_res1 = await client.get(
        f"/api/v1/leads/{lead_id}/services",
        headers=auth_header(viewer),
    )
    assert list_res1.status_code == 200
    assert list_res1.json()["total"] == 1
    assert list_res1.json()["items"][0]["service_name"] == "IELTS Coaching"

    # VIEW user cannot add a service/product
    forbidden_res = await client.post(
        f"/api/v1/leads/{lead_id}/services",
        json={"service_name": "GRE Prep"},
        headers=auth_header(viewer),
    )
    assert forbidden_res.status_code == 403

    # Owner adds another service/product
    add_res = await client.post(
        f"/api/v1/leads/{lead_id}/services",
        json={"service_name": "MBA Admissions Consulting"},
        headers=auth_header(owner),
    )
    assert add_res.status_code == 201
    assert add_res.json()["service_name"] == "MBA Admissions Consulting"
    assert add_res.json()["added_by_name"] == "Course Owner"

    # Both services appear in history
    list_res2 = await client.get(
        f"/api/v1/leads/{lead_id}/services",
        headers=auth_header(owner),
    )
    assert list_res2.status_code == 200
    assert list_res2.json()["total"] == 2
    names = {item["service_name"] for item in list_res2.json()["items"]}
    assert names == {"IELTS Coaching", "MBA Admissions Consulting"}

    # Suggestions endpoint includes both services
    svc_types_res = await client.get(
        "/api/v1/leads/service-types",
        headers=auth_header(owner),
    )
    assert svc_types_res.status_code == 200
    assert svc_types_res.json() == ["IELTS Coaching", "MBA Admissions Consulting"]

    # VIEW user cannot remove a service/product
    added_service_id = add_res.json()["id"]
    del_forbidden = await client.delete(
        f"/api/v1/leads/{lead_id}/services/{added_service_id}",
        headers=auth_header(viewer),
    )
    assert del_forbidden.status_code == 403

    # Owner removes the newest service -> lead.service_type falls back to remaining service
    del_res = await client.delete(
        f"/api/v1/leads/{lead_id}/services/{added_service_id}",
        headers=auth_header(owner),
    )
    assert del_res.status_code == 200
    lead_after_del = await client.get(
        f"/api/v1/leads/{lead_id}",
        headers=auth_header(owner),
    )
    assert lead_after_del.status_code == 200
    assert lead_after_del.json()["service_type"] == "IELTS Coaching"

    # Archived lead blocks adding/removing services
    remaining_service_id = list_res1.json()["items"][0]["id"]
    arch_res = await client.post(
        f"/api/v1/leads/{lead_id}/archive",
        headers=auth_header(owner),
    )
    assert arch_res.status_code == 200
    blocked_res = await client.post(
        f"/api/v1/leads/{lead_id}/services",
        json={"service_name": "Visa Filing"},
        headers=auth_header(owner),
    )
    assert blocked_res.status_code == 400
    blocked_del = await client.delete(
        f"/api/v1/leads/{lead_id}/services/{remaining_service_id}",
        headers=auth_header(owner),
    )
    assert blocked_del.status_code == 400


@pytest.mark.asyncio
async def test_member_one_time_enrollment_lock_and_admin_payment_tracking(
    client: AsyncClient, db_session: AsyncSession
):
    """Members can enroll a lead once (without payment fields), locking it from further member edits; admins keep full status/edit/payment control."""
    org = await create_organization(db_session, "Admissions Payment Org")
    admin = await create_user(db_session, "Admin User")
    member_owner = await create_user(db_session, "Member Owner")
    shared_editor = await create_user(db_session, "Shared Editor")
    await add_membership(db_session, org, admin, role="ADMIN")
    await add_membership(db_session, org, member_owner, role="MEMBER")
    await add_membership(db_session, org, shared_editor, role="MEMBER")

    # 1. Non-admin cannot create or update a lead with payment fields
    res_create_enroll_pay_forbidden = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "BlockedCreate",
            "phone_1": "+919811110001",
            "status": "Enrolled",
            "payment_status": "FULL",
        },
        headers=auth_header(member_owner),
    )
    assert res_create_enroll_pay_forbidden.status_code == 403

    res_create_pay_forbidden = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "BlockedPaymentCreate",
            "phone_1": "+919811110002",
            "payment_status": "FULL",
            "payment_paid_amount": 10000,
        },
        headers=auth_header(member_owner),
    )
    assert res_create_pay_forbidden.status_code == 403

    # Member creates a normal lead and shares EDIT access with shared_editor
    res_lead = await client.post(
        "/api/v1/leads",
        json={"first_name": "Riya", "phone_1": "+919811110003", "status": "Interested"},
        headers=auth_header(member_owner),
    )
    assert res_lead.status_code == 201
    lead_id = res_lead.json()["id"]

    res_share = await client.put(
        f"/api/v1/leads/{lead_id}/access/{shared_editor.id}",
        json={"permission": "EDIT"},
        headers=auth_header(member_owner),
    )
    assert res_share.status_code in (200, 201)

    res_patch_pay_forbidden = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"payment_status": "FULL", "payment_paid_amount": 50000},
        headers=auth_header(member_owner),
    )
    assert res_patch_pay_forbidden.status_code == 403

    # 2. Member owner CAN enroll the lead once (without payment details)
    res_member_enroll = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "Enrolled"},
        headers=auth_header(member_owner),
    )
    assert res_member_enroll.status_code == 200
    assert res_member_enroll.json()["status"] == "Enrolled"

    # 2b. Once Enrolled, neither the member owner nor shared EDIT user can change status, edit fields, add services, or archive
    res_member_revert = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "Prospects"},
        headers=auth_header(member_owner),
    )
    assert res_member_revert.status_code == 403
    assert "Enrolled leads are locked" in res_member_revert.json()["detail"]

    res_member_edit_field = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"email": "riya.updated@example.com"},
        headers=auth_header(member_owner),
    )
    assert res_member_edit_field.status_code == 403

    res_shared_editor_blocked = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "Call Back"},
        headers=auth_header(shared_editor),
    )
    assert res_shared_editor_blocked.status_code == 403

    res_member_service_blocked = await client.post(
        f"/api/v1/leads/{lead_id}/services",
        json={"service_name": "Extra Service"},
        headers=auth_header(member_owner),
    )
    assert res_member_service_blocked.status_code == 403

    res_member_archive_blocked = await client.post(
        f"/api/v1/leads/{lead_id}/archive",
        headers=auth_header(member_owner),
    )
    assert res_member_archive_blocked.status_code == 403

    # 2c. Admin can change status back from Enrolled to Prospects, unlocking member edits again; then test Admin enrollment
    res_admin_revert = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "Prospects"},
        headers=auth_header(admin),
    )
    assert res_admin_revert.status_code == 200
    assert res_admin_revert.json()["status"] == "Prospects"

    res_member_edit_after_unlock = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"email": "riya.prospect@example.com"},
        headers=auth_header(member_owner),
    )
    assert res_member_edit_after_unlock.status_code == 200

    # 3. Admin enrolling without payment_status gets 422
    res_missing_payment = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "Enrolled"},
        headers=auth_header(admin),
    )
    assert res_missing_payment.status_code == 422

    # 4. Admin enrolling with PARTIAL remaining <= 0 gets 422
    res_bad_partial = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={
            "status": "Enrolled",
            "payment_status": "PARTIAL",
            "payment_paid_amount": 15000,
            "payment_remaining_amount": 0,
        },
        headers=auth_header(admin),
    )
    assert res_bad_partial.status_code == 422

    # 5. Admin enrolls lead with PARTIAL payment (Paid 15,000, Remaining 35,000)
    res_enroll_partial = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={
            "status": "Enrolled",
            "payment_status": "PARTIAL",
            "payment_paid_amount": 15000,
            "payment_remaining_amount": 35000,
        },
        headers=auth_header(admin),
    )
    assert res_enroll_partial.status_code == 200
    body_partial = res_enroll_partial.json()
    assert body_partial["status"] == "Enrolled"
    assert body_partial["payment_status"] == "PARTIAL"
    assert body_partial["payment_paid_amount"] == 15000.0
    assert body_partial["payment_remaining_amount"] == 35000.0
    assert body_partial["payment_total_amount"] == 50000.0
    assert body_partial["payment_updated_at"] is not None

    # 6. Non-admin owner reading the lead still sees Enrolled status, but payment amounts are masked (None)
    res_owner_read = await client.get(
        f"/api/v1/leads/{lead_id}",
        headers=auth_header(member_owner),
    )
    assert res_owner_read.status_code == 200
    owner_body = res_owner_read.json()
    assert owner_body["status"] == "Enrolled"
    assert owner_body["payment_status"] is None
    assert owner_body["payment_paid_amount"] is None
    assert owner_body["payment_remaining_amount"] is None
    assert owner_body["payment_total_amount"] is None

    # 7. Admin updates payment later to 100% complete (FULL)
    res_pay_full = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={
            "payment_status": "FULL",
            "payment_paid_amount": 50000,
            "payment_remaining_amount": 0,
        },
        headers=auth_header(admin),
    )
    assert res_pay_full.status_code == 200
    full_body = res_pay_full.json()
    assert full_body["payment_status"] == "FULL"
    assert full_body["payment_paid_amount"] == 50000.0
    assert full_body["payment_remaining_amount"] == 0.0
    assert full_body["payment_total_amount"] == 50000.0

    # 8. Admin can create a lead directly as Enrolled with FULL payment (optional paid amount)
    res_admin_direct = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "DirectEnroll",
            "phone_1": "+919811110004",
            "status": "Enrolled",
            "payment_status": "FULL",
        },
        headers=auth_header(admin),
    )
    assert res_admin_direct.status_code == 201
    direct_body = res_admin_direct.json()
    assert direct_body["status"] == "Enrolled"
    assert direct_body["payment_status"] == "FULL"
    assert direct_body["payment_remaining_amount"] == 0.0
    assert direct_body["payment_paid_amount"] is None
    assert direct_body["payment_total_amount"] is None

    # 9. Member can create a lead directly as Enrolled without payment fields, and it is immediately locked from edits
    res_member_direct = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "MemberDirectEnroll",
            "phone_1": "+919811110005",
            "status": "Enrolled",
        },
        headers=auth_header(member_owner),
    )
    assert res_member_direct.status_code == 201
    member_direct_id = res_member_direct.json()["id"]
    res_member_direct_edit = await client.patch(
        f"/api/v1/leads/{member_direct_id}",
        json={"status": "Interested"},
        headers=auth_header(member_owner),
    )
    assert res_member_direct_edit.status_code == 403

    # Verify payment activity logged on timeline
    acts = (
        await db_session.execute(
            select(LeadActivity).where(
                LeadActivity.lead_id == uuid.UUID(lead_id),
                LeadActivity.activity_type == "lead_payment_updated",
            )
        )
    ).scalars().all()
    assert len(acts) == 2


async def test_training_corporate_service_type_and_courses_endpoint(
    client: AsyncClient, db_session: AsyncSession
):
    """Shared 87-course catalogue seeds once, admins add courses without duplicates, members cannot add courses, and Corporate stores service_name."""
    org = await create_organization(db_session, "Training Corporate Org")
    admin = await create_user(db_session, "Training Admin")
    owner = await create_user(db_session, "Training Owner")
    await add_membership(db_session, org, admin, role="ADMIN")
    await add_membership(db_session, org, owner, role="MEMBER")

    # 1. Shared catalogue starts with the 87 extracted AIQM programmes and is readable by members
    owner_courses = await client.get("/api/v1/leads/courses", headers=auth_header(owner))
    assert owner_courses.status_code == 200
    initial_catalog = owner_courses.json()
    assert len(initial_catalog) == 87
    assert "Lean Six Sigma Black Belt" in initial_catalog
    assert "Online Certified TQM Manager Course" in initial_catalog

    # 2. Regular member cannot add a course to the catalogue or pass an unlisted Training course
    member_add_forbidden = await client.post(
        "/api/v1/leads/courses",
        json={"name": "Member Invented Course"},
        headers=auth_header(owner),
    )
    assert member_add_forbidden.status_code == 403

    member_unlisted_lead = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Blocked",
            "phone_1": "+919800001100",
            "service_type": "Training",
            "course": "Member Invented Course",
        },
        headers=auth_header(owner),
    )
    assert member_unlisted_lead.status_code == 403

    # 3. Admin prevents duplicates (case/whitespace insensitive) and adds a new shared course
    dup_res = await client.post(
        "/api/v1/leads/courses",
        json={"name": "  lean   six sigma black belt  "},
        headers=auth_header(admin),
    )
    assert dup_res.status_code == 409

    add_course_res = await client.post(
        "/api/v1/leads/courses",
        json={"name": "AI Reliability Engineering"},
        headers=auth_header(admin),
    )
    assert add_course_res.status_code == 201
    assert add_course_res.json()["name"] == "AI Reliability Engineering"

    # Both admin and regular member now see 88 courses including the new course
    owner_courses_after = await client.get("/api/v1/leads/courses", headers=auth_header(owner))
    assert owner_courses_after.status_code == 200
    assert len(owner_courses_after.json()) == 88
    assert "AI Reliability Engineering" in owner_courses_after.json()

    # 4. Member creates a Training lead selecting the shared course
    res_tr = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Kiran",
            "phone_1": "+919800001101",
            "occupation": "Working Professional",
            "service_type": "Training",
            "course": "AI Reliability Engineering",
        },
        headers=auth_header(owner),
    )
    assert res_tr.status_code == 201
    tr_body = res_tr.json()
    assert tr_body["service_type"] == "Training"
    assert tr_body["course"] == "AI Reliability Engineering"
    assert tr_body["service_name"] is None

    tr_svcs = await client.get(
        f"/api/v1/leads/{tr_body['id']}/services",
        headers=auth_header(owner),
    )
    assert tr_svcs.status_code == 200
    assert [item["service_name"] for item in tr_svcs.json()["items"]] == ["AI Reliability Engineering"]

    # 5. Corporate path stores service_name and makes it searchable
    res_corp = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Meenakshi",
            "phone_1": "+919800001102",
            "service_type": "Corporate",
            "service_name": "Enterprise Agile Workshop",
        },
        headers=auth_header(owner),
    )
    assert res_corp.status_code == 201
    corp_body = res_corp.json()
    assert corp_body["service_type"] == "Corporate"
    assert corp_body["service_name"] == "Enterprise Agile Workshop"

    search_corp = await client.get(
        "/api/v1/leads",
        params={"search": "Agile Workshop"},
        headers=auth_header(owner),
    )
    assert search_corp.status_code == 200
    assert [item["id"] for item in search_corp.json()["items"]] == [corp_body["id"]]

    # 6. Updating Training lead to Corporate updates service_name
    patch_corp = await client.patch(
        f"/api/v1/leads/{tr_body['id']}",
        json={
            "service_type": "Corporate",
            "service_name": "Custom Corporate Mentorship",
        },
        headers=auth_header(owner),
    )
    assert patch_corp.status_code == 200
    assert patch_corp.json()["service_type"] == "Corporate"
    assert patch_corp.json()["service_name"] == "Custom Corporate Mentorship"

    # 7. Member updating another field on a lead with a legacy/pre-existing unlisted course preserves it
    legacy_lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="LegacyTraining",
        phone_1="+919800001109",
        service_type="Training",
        course="Older Custom Programme",
    )
    db_session.add(legacy_lead)
    await db_session.commit()

    preserve_res = await client.patch(
        f"/api/v1/leads/{legacy_lead.id}",
        json={"city": "Pune", "course": "Older Custom Programme"},
        headers=auth_header(owner),
    )
    assert preserve_res.status_code == 200
    assert preserve_res.json()["course"] == "Older Custom Programme"
    assert preserve_res.json()["city"] == "Pune"


async def test_degree_field_and_sources_endpoint(
    client: AsyncClient, db_session: AsyncSession
):
    """Leads store degree_field separately from Training course, search matches degree_field, and /sources lists visible sources."""
    org = await create_organization(db_session, "Degree Source Org")
    owner = await create_user(db_session, "Degree Owner")
    other = await create_user(db_session, "Other Owner")
    await add_membership(db_session, org, owner, role="MEMBER")
    await add_membership(db_session, org, other, role="MEMBER")

    create_res = await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Ritu",
            "phone_1": "+919800009901",
            "occupation": "Student",
            "degree_field": "B.Tech in Computer Science",
            "company_institute": "IIT Bombay",
            "service_type": "Training",
            "course": "Lean Six Sigma Black Belt",
            "source_project": "Email marketing & cold email campaigns",
        },
        headers=auth_header(owner),
    )
    assert create_res.status_code == 201
    body = create_res.json()
    assert body["degree_field"] == "B.Tech in Computer Science"
    assert body["course"] == "Lean Six Sigma Black Belt"
    assert body["source_project"] == "Email marketing & cold email campaigns"

    # Private source on other user's lead should not appear in owner's /sources
    await client.post(
        "/api/v1/leads",
        json={
            "first_name": "Private",
            "phone_1": "+919800009902",
            "source_project": "Hidden Partner Event",
        },
        headers=auth_header(other),
    )

    search_res = await client.get(
        "/api/v1/leads",
        params={"search": "Computer Science"},
        headers=auth_header(owner),
    )
    assert search_res.status_code == 200
    assert [item["id"] for item in search_res.json()["items"]] == [body["id"]]

    sources_res = await client.get("/api/v1/leads/sources", headers=auth_header(owner))
    assert sources_res.status_code == 200
    assert sources_res.json() == ["Email marketing & cold email campaigns"]

