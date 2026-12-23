"""Integration tests for admin-only PDF Management Report generation."""
import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Lead,
    LeadService,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.models.crm import LeadPaymentStatus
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


@pytest.mark.asyncio
async def test_management_report_admin_only_and_variants(
    client: AsyncClient, db_session: AsyncSession
):
    org = Organization(name="Report Org", slug=f"rep-{uuid.uuid4().hex[:8]}")
    admin = User(
        name="Aarav Admin",
        email="admin@report.test",
        password_hash=hash_password("Pass123!"),
        is_active=True,
    )
    member = User(
        name="Normal Member",
        email="member@report.test",
        password_hash=hash_password("Pass123!"),
        is_active=True,
    )
    db_session.add_all([org, admin, member])
    await db_session.flush()
    db_session.add_all([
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
    ])

    now = datetime.now(timezone.utc)
    lead1 = Lead(
        organization_id=org.id,
        lead_code="LD0001",
        owner_id=admin.id,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        first_name="Aarav",
        last_name="Sharma",
        phone_1="+919876543210",
        service_type="Training",
        course="AI-Integrated Lean Six Sigma Master Black Belt & Enterprise Transformation Programme",
        source_project="Google Ads",
        city="Pune",
        state="Maharashtra",
        country="India",
        status=LeadStatus.ENROLLED.value,
        payment_status=LeadPaymentStatus.PARTIAL.value,
        payment_paid_amount=102345.0,
        payment_remaining_amount=42890.0,
        created_at=now - timedelta(days=2),
    )
    db_session.add(lead1)
    await db_session.flush()
    db_session.add(
        LeadService(
            organization_id=org.id,
            lead_id=lead1.id,
            service_name="AI-Integrated Lean Six Sigma Master Black Belt & Enterprise Transformation Programme",
            added_by_id=admin.id,
        )
    )
    await db_session.commit()

    # 1. Regular user is denied 403
    forbid_res = await client.post(
        "/api/v1/dashboard/report/pdf",
        json={
            "report_type": "complete",
            "filters": {"date_preset": "last_30_days", "timezone": "Asia/Kolkata"},
        },
        headers=auth_header(member),
    )
    assert forbid_res.status_code == 403

    # 2. Complete Management Report with custom bounded dates + Indian currency formatting + long course name wrap
    res = await client.post(
        "/api/v1/dashboard/report/pdf",
        json={
            "report_type": "complete",
            "sections": [
                "executive_summary",
                "kpi_overview",
                "lead_growth",
                "status_distribution",
                "lead_source",
                "course_service",
                "follow_up",
                "team_performance",
                "financial_overview",
                "geographical",
                "data_quality",
                "detailed_leads",
            ],
            "filters": {
                "date_preset": "custom",
                "start_date": (now.date() - timedelta(days=7)).isoformat(),
                "end_date": now.date().isoformat(),
                "timezone": "Asia/Kolkata",
                "granularity": "daily",
            },
        },
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert "TrackEdge-Management-Report-" in res.headers["content-disposition"]
    assert res.content.startswith(b"%PDF")

    reader = PdfReader(io.BytesIO(res.content))
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "TrackEdge ERP" in full_text
    assert "Complete Management Report" in full_text
    assert "Aarav Admin" in full_text
    assert "1,45,235" in full_text
    assert "1,02,345" in full_text
    assert "42,890" in full_text
    assert "LD0001" in full_text
    assert "Page 1 of" in full_text

    # 3. Executive short report + empty dataset graceful handling
    empty_res = await client.post(
        "/api/v1/dashboard/report/pdf",
        json={
            "report_type": "executive",
            "sections": ["executive_summary", "kpi_overview"],
            "filters": {
                "date_preset": "all_time",
                "timezone": "Asia/Kolkata",
                "statuses": ["Wrong Number"],
            },
        },
        headers=auth_header(admin),
    )
    assert empty_res.status_code == 200
    empty_reader = PdfReader(io.BytesIO(empty_res.content))
    empty_txt = "\n".join(p.extract_text() or "" for p in empty_reader.pages)
    assert "No active leads match the selected filters" in empty_txt
    assert len(empty_reader.pages) == 1

    # 4. Empty sections list rejected cleanly with 422
    bad_res = await client.post(
        "/api/v1/dashboard/report/pdf",
        json={"report_type": "custom", "sections": []},
        headers=auth_header(admin),
    )
    assert bad_res.status_code == 422
