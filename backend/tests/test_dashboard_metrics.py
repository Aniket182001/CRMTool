"""Tests for Phase 6.5: Dashboard Metrics API.

Verifies:
1. Admin receives organization-wide active-lead totals.
2. Admin receives status counts for every canonical status, including zero-count statuses.
3. Member metrics include owned and explicitly shared leads only.
4. VIEW and EDIT grants both provide metric visibility.
5. Hidden leads do not affect member totals.
6. Shared leads are not counted as owned leads.
7. Archived leads are excluded from all active metrics.
8. Upcoming, overdue, and unscheduled follow-up counts are correct.
9. Seven-day and 30-day creation windows respect their boundaries.
10. Admin owner breakdown includes active organization members with zero leads.
11. Suspended memberships (404) and inactive users (401) are rejected.
12. Cross-organization access is rejected safely (404).
13. Empty organizations return valid zero-valued metrics.
14. Count results remain consistent with existing list and follow-up query semantics.
15. Trailing slash compatibility on /dashboard/metrics.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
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
    next_follow_up: datetime | None = None,
    archived_at: datetime | None = None,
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
    if next_follow_up is not None:
        lead.next_follow_up = next_follow_up
    if archived_at is not None:
        lead.archived_at = archived_at
    db.add(lead)
    await db.commit()
    await db.refresh(lead)
    return lead


# ===========================================================================
# Dashboard Metrics Integration Tests
# ===========================================================================

@pytest.mark.asyncio
async def test_admin_receives_org_wide_totals_and_canonical_status_breakdown(
    client: AsyncClient, db_session: AsyncSession
):
    """Admin receives organization-wide active lead totals and all 7 canonical statuses (including zeroes)."""
    org = await create_organization(db_session, "Metrics Org")
    admin = await create_user(db_session, "Admin User")
    member = await create_user(db_session, "Member User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, member, role=OrgRole.MEMBER.value)

    # Populate leads with various statuses
    await create_db_lead(db_session, org, admin, first_name="L1", status=LeadStatus.NEW_LEADS.value)
    await create_db_lead(db_session, org, admin, first_name="L2", status=LeadStatus.NEW_LEADS.value)
    await create_db_lead(db_session, org, member, first_name="L3", status=LeadStatus.INTERESTED.value)
    await create_db_lead(db_session, org, member, first_name="L4", status=LeadStatus.ENROLLED.value)

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()

    assert data["organization_id"] == str(org.id)
    assert data["lead_totals"]["total_active"] == 4
    assert data["user_owned_leads"] == 2

    by_status = data["lead_totals"]["by_status"]
    # All canonical statuses must exist
    for canonical_status in LeadStatus:
        assert canonical_status.value in by_status

    assert by_status[LeadStatus.NEW_LEADS.value] == 2
    assert by_status[LeadStatus.INTERESTED.value] == 1
    assert by_status[LeadStatus.ENROLLED.value] == 1
    assert by_status[LeadStatus.CALL_BACK.value] == 0
    assert by_status[LeadStatus.PROSPECTS.value] == 0
    assert by_status[LeadStatus.NOT_INTERESTED.value] == 0
    assert by_status[LeadStatus.WRONG_NUMBER.value] == 0


@pytest.mark.asyncio
async def test_member_visibility_owned_and_shared_grants_and_hidden_leads(
    client: AsyncClient, db_session: AsyncSession
):
    """Member sees only owned and shared (VIEW/EDIT) leads; hidden leads do not leak; shared leads not counted as owned."""
    org = await create_organization(db_session, "Visibility Org")
    owner1 = await create_user(db_session, "Owner 1")
    member_viewer = await create_user(db_session, "Member Viewer")
    other_member = await create_user(db_session, "Other Member")

    await add_membership(db_session, org, owner1, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, member_viewer, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, other_member, role=OrgRole.MEMBER.value)

    # 1. Lead owned by member_viewer
    await create_db_lead(db_session, org, member_viewer, first_name="ViewerOwned", status=LeadStatus.NEW_LEADS.value)

    # 2. Lead owned by owner1, shared with member_viewer (VIEW grant)
    lead_view = await create_db_lead(db_session, org, owner1, first_name="SharedView", status=LeadStatus.INTERESTED.value)
    db_session.add(LeadAccess(lead_id=lead_view.id, user_id=member_viewer.id, permission=LeadPermission.VIEW.value))

    # 3. Lead owned by owner1, shared with member_viewer (EDIT grant)
    lead_edit = await create_db_lead(db_session, org, owner1, first_name="SharedEdit", status=LeadStatus.PROSPECTS.value)
    db_session.add(LeadAccess(lead_id=lead_edit.id, user_id=member_viewer.id, permission=LeadPermission.EDIT.value))

    # 4. Hidden lead owned by other_member (NOT shared with member_viewer)
    await create_db_lead(db_session, org, other_member, first_name="HiddenLead", status=LeadStatus.ENROLLED.value)
    await db_session.commit()

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(member_viewer),
    )
    assert res.status_code == 200
    data = res.json()

    # Member sees 3 active leads: 1 owned + 2 shared (VIEW & EDIT). The hidden lead (total 4 in org) is NOT counted.
    assert data["lead_totals"]["total_active"] == 3

    # Member owns strictly 1 lead
    assert data["user_owned_leads"] == 1

    # Member does NOT receive owner_breakdown (must be None)
    assert data["owner_breakdown"] is None

    # Status breakdown reflects strictly the 3 visible leads
    by_status = data["lead_totals"]["by_status"]
    assert by_status[LeadStatus.NEW_LEADS.value] == 1
    assert by_status[LeadStatus.INTERESTED.value] == 1
    assert by_status[LeadStatus.PROSPECTS.value] == 1
    assert by_status[LeadStatus.ENROLLED.value] == 0  # Hidden lead is Enrolled, must be 0


@pytest.mark.asyncio
async def test_archived_leads_excluded_from_all_metrics(
    client: AsyncClient, db_session: AsyncSession
):
    """Archived leads (archived_at IS NOT NULL) do not contribute to any active dashboard metrics."""
    org = await create_organization(db_session, "Archive Exclusion Org")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    now = datetime.now(timezone.utc)
    # 1 active lead
    await create_db_lead(
        db_session, org, admin, first_name="ActiveLead",
        status=LeadStatus.NEW_LEADS.value, next_follow_up=now + timedelta(days=2)
    )

    # 2 archived leads
    await create_db_lead(
        db_session, org, admin, first_name="Archived1",
        status=LeadStatus.NEW_LEADS.value, next_follow_up=now + timedelta(days=2),
        archived_at=now
    )
    await create_db_lead(
        db_session, org, admin, first_name="Archived2",
        status=LeadStatus.INTERESTED.value, next_follow_up=now - timedelta(days=2),
        archived_at=now
    )

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()

    # Only 1 active lead
    assert data["lead_totals"]["total_active"] == 1
    assert data["user_owned_leads"] == 1
    assert data["lead_totals"]["by_status"][LeadStatus.NEW_LEADS.value] == 1
    assert data["lead_totals"]["by_status"][LeadStatus.INTERESTED.value] == 0
    assert data["follow_up_metrics"]["upcoming"] == 1
    assert data["follow_up_metrics"]["overdue"] == 0


@pytest.mark.asyncio
async def test_followup_metrics_upcoming_overdue_and_unscheduled(
    client: AsyncClient, db_session: AsyncSession
):
    """Active leads are accurately partitioned into upcoming, overdue, and unscheduled follow-ups."""
    org = await create_organization(db_session, "Followup Metrics Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    # Upcoming: >= now
    await create_db_lead(db_session, org, owner, first_name="Up1", next_follow_up=now + timedelta(hours=5))
    await create_db_lead(db_session, org, owner, first_name="Up2", next_follow_up=now + timedelta(days=3))

    # Overdue: < now
    await create_db_lead(db_session, org, owner, first_name="Over1", next_follow_up=now - timedelta(hours=1))
    await create_db_lead(db_session, org, owner, first_name="Over2", next_follow_up=now - timedelta(days=4))
    await create_db_lead(db_session, org, owner, first_name="Over3", next_follow_up=now - timedelta(days=1))

    # Unscheduled: None
    await create_db_lead(db_session, org, owner, first_name="None1", next_follow_up=None)

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()

    assert data["lead_totals"]["total_active"] == 6
    fu = data["follow_up_metrics"]
    assert fu["upcoming"] == 2
    assert fu["overdue"] == 3
    assert fu["unscheduled"] == 1
    # Check sum of partitions equals total
    assert fu["upcoming"] + fu["overdue"] + fu["unscheduled"] == 6


@pytest.mark.asyncio
async def test_creation_windows_7_days_and_30_days_rolling(
    client: AsyncClient, db_session: AsyncSession
):
    """7-day and 30-day creation metrics respect rolling UTC windows."""
    org = await create_organization(db_session, "Rolling Windows Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    # Created 2 days ago -> within 7d and within 30d
    await create_db_lead(db_session, org, owner, first_name="Recent", created_at=now - timedelta(days=2))

    # Created 15 days ago -> outside 7d, within 30d
    await create_db_lead(db_session, org, owner, first_name="Medium", created_at=now - timedelta(days=15))

    # Created 45 days ago -> outside 7d and outside 30d
    await create_db_lead(db_session, org, owner, first_name="Old", created_at=now - timedelta(days=45))

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(owner),
    )
    assert res.status_code == 200
    data = res.json()

    assert data["lead_totals"]["total_active"] == 3
    assert data["lead_totals"]["created_last_7_days"] == 1
    assert data["lead_totals"]["created_last_30_days"] == 2


@pytest.mark.asyncio
async def test_admin_owner_breakdown_includes_zero_count_members(
    client: AsyncClient, db_session: AsyncSession
):
    """Admin receives owner breakdown of active members including those with zero leads; excludes suspended/inactive."""
    org = await create_organization(db_session, "Owner Breakdown Org")
    admin = await create_user(db_session, "Admin User")
    user_with_leads = await create_user(db_session, "User Active Leads")
    user_zero_leads = await create_user(db_session, "User Zero Leads")
    user_suspended = await create_user(db_session, "User Suspended")
    user_inactive = await create_user(db_session, "User Inactive", is_active=False)

    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)
    await add_membership(db_session, org, user_with_leads, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, user_zero_leads, role=OrgRole.MEMBER.value)
    await add_membership(db_session, org, user_suspended, role=OrgRole.MEMBER.value, status=MembershipStatus.SUSPENDED.value)
    await add_membership(db_session, org, user_inactive, role=OrgRole.MEMBER.value)

    # user_with_leads owns 2 leads
    await create_db_lead(db_session, org, user_with_leads, first_name="L1")
    await create_db_lead(db_session, org, user_with_leads, first_name="L2")
    # admin owns 1 lead
    await create_db_lead(db_session, org, admin, first_name="AdminLead")

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()

    breakdown = data["owner_breakdown"]
    assert breakdown is not None
    # Must include exactly the 3 active users: admin, user_with_leads, user_zero_leads
    member_ids = [item["user_id"] for item in breakdown]
    assert str(admin.id) in member_ids
    assert str(user_with_leads.id) in member_ids
    assert str(user_zero_leads.id) in member_ids
    assert str(user_suspended.id) not in member_ids
    assert str(user_inactive.id) not in member_ids

    # Check counts
    counts_by_user = {item["user_id"]: item["lead_count"] for item in breakdown}
    assert counts_by_user[str(user_with_leads.id)] == 2
    assert counts_by_user[str(admin.id)] == 1
    assert counts_by_user[str(user_zero_leads.id)] == 0


@pytest.mark.asyncio
async def test_empty_organization_returns_valid_zero_metrics(
    client: AsyncClient, db_session: AsyncSession
):
    """Empty organization with only an admin returns structured valid zero metrics."""
    org = await create_organization(db_session, "Empty Org")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role=OrgRole.ADMIN.value)

    res = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    data = res.json()

    assert data["lead_totals"]["total_active"] == 0
    assert data["lead_totals"]["created_last_7_days"] == 0
    assert data["lead_totals"]["created_last_30_days"] == 0
    assert data["follow_up_metrics"]["upcoming"] == 0
    assert data["follow_up_metrics"]["overdue"] == 0
    assert data["follow_up_metrics"]["unscheduled"] == 0
    assert data["user_owned_leads"] == 0

    # All canonical statuses are 0
    for canonical_status in LeadStatus:
        assert data["lead_totals"]["by_status"][canonical_status.value] == 0

    # Admin is listed in owner breakdown with 0 leads
    assert len(data["owner_breakdown"]) == 1
    assert data["owner_breakdown"][0]["user_id"] == str(admin.id)
    assert data["owner_breakdown"][0]["lead_count"] == 0


@pytest.mark.asyncio
async def test_authorization_cross_org_and_inactive_and_suspended_rejected(
    client: AsyncClient, db_session: AsyncSession
):
    """Cross-org returns 404; suspended membership returns 404; inactive user returns 401."""
    org1 = await create_organization(db_session, "Org 1")
    org2 = await create_organization(db_session, "Org 2")

    user1 = await create_user(db_session, "User 1")
    user2 = await create_user(db_session, "User 2")
    suspended = await create_user(db_session, "Suspended User")
    inactive = await create_user(db_session, "Inactive User", is_active=False)

    await add_membership(db_session, org1, user1)
    await add_membership(db_session, org2, user2)
    await add_membership(db_session, org1, suspended, status=MembershipStatus.SUSPENDED.value)
    await add_membership(db_session, org1, inactive)

    # 1. Cross-org user attempting to access Org 1 metrics -> 404
    res_cross = await client.get(
        f"/api/v1/organizations/{org1.id}/dashboard/metrics",
        headers=auth_header(user2),
    )
    assert res_cross.status_code == 404

    # 2. Suspended member attempting to access Org 1 metrics -> 404
    res_susp = await client.get(
        f"/api/v1/organizations/{org1.id}/dashboard/metrics",
        headers=auth_header(suspended),
    )
    assert res_susp.status_code == 404

    # 3. Inactive user attempting to access Org 1 metrics -> 401
    res_inact = await client.get(
        f"/api/v1/organizations/{org1.id}/dashboard/metrics",
        headers=auth_header(inactive),
    )
    assert res_inact.status_code == 401


@pytest.mark.asyncio
async def test_dashboard_metrics_consistency_with_lead_listing_endpoints(
    client: AsyncClient, db_session: AsyncSession
):
    """Metric counts match results from existing GET /leads list and follow-up query filters."""
    org = await create_organization(db_session, "Consistency Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    now = datetime.now(timezone.utc)
    # Upcoming
    await create_db_lead(db_session, org, owner, first_name="UpLead", next_follow_up=now + timedelta(days=2))
    # Overdue
    await create_db_lead(db_session, org, owner, first_name="OverLead", next_follow_up=now - timedelta(days=2))
    # Unscheduled
    await create_db_lead(db_session, org, owner, first_name="NoneLead", next_follow_up=None)
    # Archived (should NOT be counted in active listings or metrics)
    await create_db_lead(db_session, org, owner, first_name="ArchLead", archived_at=now)

    # 1. Fetch dashboard metrics
    res_metrics = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(owner),
    )
    assert res_metrics.status_code == 200
    metrics = res_metrics.json()

    # 2. Fetch active leads via list endpoint
    res_list = await client.get(
        f"/api/v1/organizations/{org.id}/leads",
        headers=auth_header(owner),
    )
    assert res_list.status_code == 200
    list_data = res_list.json()

    # 3. Fetch upcoming leads via list endpoint
    res_upcoming = await client.get(
        f"/api/v1/organizations/{org.id}/leads",
        params={"follow_up_status": "upcoming"},
        headers=auth_header(owner),
    )
    assert res_upcoming.status_code == 200
    up_data = res_upcoming.json()

    # 4. Fetch overdue leads via list endpoint
    res_overdue = await client.get(
        f"/api/v1/organizations/{org.id}/leads",
        params={"follow_up_status": "overdue"},
        headers=auth_header(owner),
    )
    assert res_overdue.status_code == 200
    over_data = res_overdue.json()

    # Compare metrics with listing queries
    assert metrics["lead_totals"]["total_active"] == list_data["total"] == 3
    assert metrics["follow_up_metrics"]["upcoming"] == up_data["total"] == 1
    assert metrics["follow_up_metrics"]["overdue"] == over_data["total"] == 1


@pytest.mark.asyncio
async def test_trailing_slash_flexibility_on_dashboard_metrics(
    client: AsyncClient, db_session: AsyncSession
):
    """Both /dashboard/metrics and /dashboard/metrics/ succeed identically."""
    org = await create_organization(db_session, "Slash Org")
    owner = await create_user(db_session, "Owner User")
    await add_membership(db_session, org, owner)

    res_no_slash = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics",
        headers=auth_header(owner),
    )
    assert res_no_slash.status_code == 200

    res_slash = await client.get(
        f"/api/v1/organizations/{org.id}/dashboard/metrics/",
        headers=auth_header(owner),
    )
    assert res_slash.status_code == 200
    assert res_no_slash.json() == res_slash.json()
