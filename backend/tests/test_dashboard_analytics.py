"""Integration tests for TrackEdge ERP Analytics Dashboard backend engine."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models.crm import LeadPaymentStatus
from app.models import (
    Course,
    Lead,
    LeadAccess,
    LeadActivity,
    LeadComment,
    LeadPermission,
    LeadService,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.core.config import settings
from app.schemas.lead import LeadStatus
from tests.test_db_utils import (
    create_test_engine,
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


async def _seed_org_users(db: AsyncSession):
    org = Organization(name="Analytics Test System", slug=f"sys-{uuid.uuid4().hex[:8]}")
    admin = User(
        name="Aarav Admin",
        email="admin@analytics.test",
        password_hash=hash_password("Pass123!"),
        is_active=True,
    )
    rep1 = User(
        name="Priya Owner",
        email="priya@analytics.test",
        password_hash=hash_password("Pass123!"),
        is_active=True,
    )
    rep2 = User(
        name="Rohan Rep",
        email="rohan@analytics.test",
        password_hash=hash_password("Pass123!"),
        is_active=True,
    )
    db.add_all([org, admin, rep1, rep2])
    await db.flush()
    db.add_all([
        OrganizationMembership(
            organization_id=org.id,
            user_id=admin.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.ACTIVE.value,
        ),
        OrganizationMembership(
            organization_id=org.id,
            user_id=rep1.id,
            role=OrgRole.MEMBER.value,
            status=MembershipStatus.ACTIVE.value,
        ),
        OrganizationMembership(
            organization_id=org.id,
            user_id=rep2.id,
            role=OrgRole.MEMBER.value,
            status=MembershipStatus.ACTIVE.value,
        ),
    ])
    await db.commit()
    return org, admin, rep1, rep2


@pytest.mark.asyncio
async def test_analytics_calculations_multi_course_payments_and_filters(
    client: AsyncClient, db_session: AsyncSession
):
    org, admin, rep1, rep2 = await _seed_org_users(db_session)
    now = datetime.now(timezone.utc)

    db_session.add_all([
        Course(organization_id=org.id, name="Course A", normalized_name="course a", created_by_id=admin.id),
        Course(organization_id=org.id, name="Course B", normalized_name="course b", created_by_id=admin.id),
    ])

    # Build a diverse dataset including financial precision, ageing, multi-course, and follow-up timing
    l1 = Lead(
        organization_id=org.id,
        lead_code="LD0001",
        owner_id=rep1.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Student",
        last_name="One",
        phone_1="+919800000001",
        service_type="Training",
        course="Course A",
        source_project="Google Ads",
        city="Pune",
        state="Maharashtra",
        country="India",
        status=LeadStatus.ENROLLED.value,
        payment_status=LeadPaymentStatus.FULL.value,
        payment_paid_amount=60000.0,
        payment_remaining_amount=0.0,
        created_at=now - timedelta(days=5),
        next_follow_up=None,
    )
    l2 = Lead(
        organization_id=org.id,
        lead_code="LD0002",
        owner_id=rep1.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Student",
        last_name="Two",
        phone_1="+919800000002",
        service_type="Training",
        course="Course A",
        source_project=None,  # Missing source
        city="Mumbai",
        state="Maharashtra",
        country="India",
        status=LeadStatus.INTERESTED.value,
        payment_status=LeadPaymentStatus.PARTIAL.value,
        payment_paid_amount=42345.0,
        payment_remaining_amount=42890.0,
        created_at=now - timedelta(days=20),
        next_follow_up=now - timedelta(hours=2),  # Overdue (and likely due today overlap depending on UTC/IST time)
    )
    l3 = Lead(
        organization_id=org.id,
        lead_code="LD0003",
        owner_id=rep2.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Corp",
        last_name="Lead",
        phone_1="+919800000003",
        service_type="Corporate",
        service_name="AI Advisory",
        source_project="Referral",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        status=LeadStatus.NEW_LEADS.value,
        created_at=now - timedelta(days=2),
        next_follow_up=now + timedelta(days=2),  # Due next 7 days
    )
    l4_archived = Lead(
        organization_id=org.id,
        lead_code="LD0004",
        owner_id=admin.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Archived",
        phone_1="+919800000004",
        status=LeadStatus.ENROLLED.value,
        payment_status=LeadPaymentStatus.FULL.value,
        payment_paid_amount=999999.0,
        payment_remaining_amount=0.0,
        archived_at=now,
    )
    db_session.add_all([l1, l2, l3, l4_archived])
    await db_session.flush()

    # Multi-course assignment on l2 (Course A + Course B) + duplicate LeadService matching lead.course on l1
    db_session.add_all([
        LeadService(
            organization_id=org.id,
            lead_id=l1.id,
            service_name="Course A",
            added_by_id=admin.id,
        ),
        LeadService(
            organization_id=org.id,
            lead_id=l2.id,
            service_name="Course A",
            added_by_id=admin.id,
        ),
        LeadService(
            organization_id=org.id,
            lead_id=l2.id,
            service_name="Course B",
            added_by_id=admin.id,
        ),
        LeadAccess(
            lead_id=l2.id,
            user_id=rep2.id,
            permission=LeadPermission.VIEW.value,
            granted_by_id=admin.id,
        ),
        LeadComment(
            lead_id=l2.id,
            author_id=rep1.id,
            content="PRIVATE COMMENT MUST NEVER APPEAR IN ANALYTICS",
            created_at=now - timedelta(days=1),
        ),
        LeadActivity(
            lead_id=l1.id,
            actor_id=admin.id,
            activity_type="lead_status_changed",
            description="Status changed from 'Prospects' to 'Enrolled'",
            activity_metadata={"previous_status": "Prospects", "new_status": "Enrolled"},
            created_at=now - timedelta(days=3),
        ),
    ])
    await db_session.commit()

    res = await client.get(
        "/api/v1/dashboard/analytics",
        params={"date_preset": "last_30_days", "timezone": "UTC"},
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    body = res.json()

    assert body["is_admin"] is True
    assert "PRIVATE COMMENT MUST NEVER APPEAR IN ANALYTICS" not in res.text

    kpis = body["kpis"]
    assert kpis["total_leads"] == 3
    assert kpis["new_leads"] == 1
    assert kpis["interested_leads"] == 1
    assert kpis["enrolled_leads"] == 1
    assert kpis["enrolment_rate"] == 33.3
    assert kpis["overdue_follow_ups"] == 1
    assert kpis["upcoming_follow_ups"] == 1
    assert kpis["due_next_7_days_follow_ups"] == 1
    assert kpis["unscheduled_follow_ups"] == 1

    # Financial reconciliation: 60000 + 42345 = 102345 paid, 42890 remaining => 145235 total
    fin = body["financial_analytics"]
    assert fin["total_recorded_fees"] == 145235.0
    assert fin["payments_received"] == 102345.0
    assert fin["outstanding_payments"] == 42890.0
    assert fin["collection_rate"] == 70.5
    assert fin["fully_paid_leads"] == 1
    assert fin["partially_paid_leads"] == 1
    assert fin["unrecorded_payment_leads"] == 1

    # Team performance must NOT double-count shared leads against viewer rep2!
    team = {row["user_id"]: row for row in body["team_performance"]}
    assert team[str(rep1.id)]["total_owned_leads"] == 2
    assert team[str(rep1.id)]["enrolled"] == 1
    assert team[str(rep1.id)]["payments_received"] == 102345.0
    assert team[str(rep2.id)]["total_owned_leads"] == 1  # Does not include shared l2!

    # Multi-course counts distinct leads per course cleanly
    courses = {c["label"]: c for c in body["course_and_service_analytics"]["most_enquired_courses"]}
    assert courses["Course A"]["total_leads"] == 2
    assert courses["Course A"]["enrolled_leads"] == 1
    assert courses["Course B"]["total_leads"] == 1
    assert body["course_and_service_analytics"]["multi_course_lead_count"] == 1

    # Enrolment transition came strictly from status-change log
    assert body["growth_trend"]["enrolment_series_available"] is True

    # Open lead ageing excludes Closed (l1 Enrolled) -> 2 open leads (l3=2d -> 0-3d, l2=20d -> 15-30d)
    assert body["lead_ageing"]["open_leads_count"] == 2
    assert body["lead_ageing"]["closed_excluded_count"] == 1

    # Combined filters narrow correctly
    filt_res = await client.get(
        "/api/v1/dashboard/analytics",
        params={"date_preset": "all_time", "status": ["Interested"], "city": ["Mumbai"]},
        headers=auth_header(admin),
    )
    assert filt_res.status_code == 200
    assert filt_res.json()["kpis"]["total_leads"] == 1
    assert filt_res.json()["financial_analytics"]["outstanding_payments"] == 42890.0

    # Invalid custom date range returns 422
    bad_res = await client.get(
        "/api/v1/dashboard/analytics",
        params={"date_preset": "custom", "start_date": "2026-12-20", "end_date": "2026-12-10"},
        headers=auth_header(admin),
    )
    assert bad_res.status_code == 422


@pytest.mark.asyncio
async def test_regular_user_isolation_and_restricted_fields_omitted(
    client: AsyncClient, db_session: AsyncSession
):
    org, admin, rep1, rep2 = await _seed_org_users(db_session)

    owned_lead = Lead(
        organization_id=org.id,
        lead_code="LD0001",
        owner_id=rep1.id,
        created_by_id=rep1.id,
        updated_by_id=rep1.id,
        first_name="Owned",
        phone_1="+919800000011",
        status=LeadStatus.NEW_LEADS.value,
        payment_status=LeadPaymentStatus.FULL.value,
        payment_paid_amount=50000.0,
        payment_remaining_amount=0.0,
    )
    shared_lead = Lead(
        organization_id=org.id,
        lead_code="LD0002",
        owner_id=rep2.id,
        created_by_id=rep2.id,
        updated_by_id=rep2.id,
        first_name="Shared",
        phone_1="+919800000012",
        status=LeadStatus.INTERESTED.value,
    )
    hidden_lead = Lead(
        organization_id=org.id,
        lead_code="LD0003",
        owner_id=admin.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="HiddenSecretLead",
        phone_1="+919800000013",
        status=LeadStatus.ENROLLED.value,
        city="SecretCity",
        payment_status=LeadPaymentStatus.FULL.value,
        payment_paid_amount=120000.0,
        payment_remaining_amount=0.0,
    )
    db_session.add_all([owned_lead, shared_lead, hidden_lead])
    await db_session.flush()
    grant = LeadAccess(
        lead_id=shared_lead.id,
        user_id=rep1.id,
        permission=LeadPermission.VIEW.value,
        granted_by_id=admin.id,
    )
    db_session.add(grant)
    await db_session.commit()

    # 1. Member sees only owned + shared (2 leads), NO financial_analytics, NO team_performance, NO payment_statuses
    res = await client.get(
        "/api/v1/dashboard/analytics",
        params={"date_preset": "all_time"},
        headers=auth_header(rep1),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["is_admin"] is False
    assert data["kpis"]["total_leads"] == 2
    assert "financial_analytics" not in data
    assert "team_performance" not in data
    assert "payment_statuses" not in data["filter_options"]
    assert "SecretCity" not in res.text
    assert "120000" not in res.text

    # 2. Regular user attempting payment_status filter receives 403 Forbidden
    forbid_res = await client.get(
        "/api/v1/dashboard/analytics",
        params={"payment_status": ["FULL"]},
        headers=auth_header(rep1),
    )
    assert forbid_res.status_code == 403

    # 3. Revoking LeadAccess immediately updates analytics scope
    await db_session.delete(grant)
    await db_session.commit()
    res_after = await client.get(
        "/api/v1/dashboard/analytics",
        params={"date_preset": "all_time"},
        headers=auth_header(rep1),
    )
    assert res_after.status_code == 200
    assert res_after.json()["kpis"]["total_leads"] == 1
