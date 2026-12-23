"""Integration tests for admin-only lead data export across CSV, XLSX, JSON, and PDF."""
from datetime import datetime, timezone
import csv
import io
import json
import uuid

import openpyxl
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


async def create_user(
    db: AsyncSession,
    name: str,
    email: str | None = None,
) -> User:
    user = User(
        name=name,
        email=email or f"u_{uuid.uuid4().hex[:8]}@export.test",
        password_hash=hash_password("Password123!"),
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def create_organization(db: AsyncSession, name: str = "Export Org") -> Organization:
    org = Organization(name=name, slug=f"org-{uuid.uuid4().hex[:8]}")
    db.add(org)
    await db.commit()
    await db.refresh(org)
    return org


async def add_membership(
    db: AsyncSession,
    org: Organization,
    user: User,
    role: str = OrgRole.MEMBER.value,
) -> OrganizationMembership:
    m = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=role,
        status=MembershipStatus.ACTIVE.value,
    )
    db.add(m)
    await db.commit()
    await db.refresh(m)
    return m


@pytest.mark.asyncio
async def test_export_admin_only_permissions(client: AsyncClient, db_session: AsyncSession):
    org = await create_organization(db_session, "Auth Export Org")
    member = await create_user(db_session, "Normal User")
    await add_membership(db_session, org, member, role="MEMBER")

    headers = auth_header(member)
    meta_res = await client.get("/api/v1/leads/export/meta", headers=headers)
    assert meta_res.status_code == 403

    export_res = await client.post(
        "/api/v1/leads/export",
        json={"format": "csv", "mode": "all"},
        headers=headers,
    )
    assert export_res.status_code == 403


@pytest.mark.asyncio
async def test_export_all_formats_filters_related_data_and_isolation(
    client: AsyncClient, db_session: AsyncSession
):
    org1 = await create_organization(db_session, "Customer System A")

    admin1 = await create_user(db_session, "Admin A", "admina@sysa.com")
    rep1 = await create_user(db_session, "Priya Rep", "priya@sysa.com")
    viewer1 = await create_user(db_session, "Meera View", "meera@sysa.com")
    external_user = await create_user(db_session, "External User", "ext@other.com")

    await add_membership(db_session, org1, admin1, role="ADMIN")
    await add_membership(db_session, org1, rep1, role="MEMBER")
    await add_membership(db_session, org1, viewer1, role="MEMBER")

    lead_match = Lead(
        organization_id=org1.id,
        lead_code="LD0001",
        owner_id=rep1.id,
        created_by_id=admin1.id,
        updated_by_id=admin1.id,
        first_name="Aarav",
        last_name="Patel",
        phone_1="+919876543210",
        email="aarav@client.com",
        occupation="Student",
        degree_field="B.Tech in Computer Science",
        company_institute="NIT Trichy",
        service_type="Training",
        course="Lean Six Sigma Black Belt",
        source_project="Email marketing & cold email campaigns",
        status="Interested",
        notes="=SUM(1,1) safe check & long note for multi-line wrap",
        payment_status="PARTIAL",
        payment_paid_amount=15000.0,
        payment_remaining_amount=5000.0,
    )
    lead_other_status = Lead(
        organization_id=org1.id,
        lead_code="LD0002",
        owner_id=admin1.id,
        created_by_id=admin1.id,
        updated_by_id=admin1.id,
        first_name="Kavita",
        phone_1="+919800001111",
        status="New Leads",
    )
    lead_archived = Lead(
        organization_id=org1.id,
        lead_code="LD0003",
        owner_id=admin1.id,
        created_by_id=admin1.id,
        updated_by_id=admin1.id,
        first_name="ArchivedHiddenLead",
        phone_1="+919999000000",
        status="Interested",
        archived_at=datetime.now(timezone.utc),
    )
    db_session.add_all([lead_match, lead_other_status, lead_archived])
    await db_session.flush()

    db_session.add_all([
        LeadAccess(
            lead_id=lead_match.id,
            user_id=viewer1.id,
            permission=LeadPermission.VIEW.value,
            granted_by_id=admin1.id,
        ),
        LeadService(
            organization_id=org1.id,
            lead_id=lead_match.id,
            service_name="Lean Six Sigma Black Belt",
            added_by_id=admin1.id,
        ),
        LeadComment(
            lead_id=lead_match.id,
            author_id=rep1.id,
            content="Spoke with student; interested in weekend batch.",
        ),
        LeadActivity(
            lead_id=lead_match.id,
            actor_id=admin1.id,
            activity_type="lead_created",
            description="Lead created for testing",
        ),
    ])
    await db_session.commit()

    headers = auth_header(admin1)

    # 1. Meta endpoint count matches filters & rejects foreign owner_id
    meta_all = await client.get("/api/v1/leads/export/meta", headers=headers)
    assert meta_all.status_code == 200
    assert meta_all.json()["matching_count"] == 2

    meta_filtered = await client.get(
        "/api/v1/leads/export/meta",
        params={"status": "Interested", "owner_id": str(rep1.id)},
        headers=headers,
    )
    assert meta_filtered.status_code == 200
    assert meta_filtered.json()["matching_count"] == 1
    assert "Status: Interested" in meta_filtered.json()["active_filters"]
    assert "Owner: Priya Rep" in meta_filtered.json()["active_filters"]

    meta_archived = await client.get(
        "/api/v1/leads/export/meta",
        params={"include_archived": "true"},
        headers=headers,
    )
    assert meta_archived.status_code == 200
    assert meta_archived.json()["matching_count"] == 3

    meta_foreign = await client.get(
        "/api/v1/leads/export/meta",
        params={"owner_id": str(external_user.id)},
        headers=headers,
    )
    assert meta_foreign.status_code == 422

    # 2. CSV selected fields + formula neutralization + phone number preserved
    csv_res = await client.post(
        "/api/v1/leads/export",
        json={
            "format": "csv",
            "mode": "custom",
            "fields": ["lead_code", "full_name", "phone_1", "notes"],
            "status": "Interested",
            "owner_id": str(rep1.id),
        },
        headers=headers,
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_text = csv_res.content.decode("utf-8-sig")
    parsed_csv = list(csv.reader(io.StringIO(csv_text)))
    assert parsed_csv[0] == ["Lead ID", "Full Name", "Phone 1", "Static Notes"]
    assert len(parsed_csv) == 2
    assert parsed_csv[1][0] == "LD0001"
    assert parsed_csv[1][1] == "Aarav Patel"
    assert parsed_csv[1][2] == "+919876543210"
    assert parsed_csv[1][3].startswith("'=SUM(1,1)")
    assert "ArchivedHiddenLead" not in csv_text

    # 3. Excel (.xlsx) with all fields + related relational sheets
    xlsx_res = await client.post(
        "/api/v1/leads/export",
        json={"format": "xlsx", "mode": "all"},
        headers=headers,
    )
    assert xlsx_res.status_code == 200
    assert "spreadsheetml.sheet" in xlsx_res.headers["content-type"]
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
    assert {
        "Leads Export",
        "Export Summary",
        "Shared Access",
        "Services & Courses",
        "Comments",
        "Activities",
    } <= set(wb.sheetnames)
    assert wb["Leads Export"].max_row == 3  # header + 2 org1 leads (no foreign lead)
    assert wb["Comments"].max_row == 2
    assert wb["Services & Courses"].max_row == 2
    assert wb["Shared Access"].max_row == 2
    assert "ArchivedHiddenLead" not in " ".join(
        str(c.value) for row in wb["Leads Export"].iter_rows() for c in row if c.value is not None
    )

    # 4. JSON structured export
    json_res = await client.post(
        "/api/v1/leads/export",
        json={
            "format": "json",
            "mode": "custom",
            "fields": ["lead_code", "full_name", "shared_access", "comments_history"],
            "status": "Interested",
        },
        headers=headers,
    )
    assert json_res.status_code == 200
    j_body = json.loads(json_res.content.decode("utf-8"))
    assert j_body["metadata"]["total_leads"] == 1
    assert j_body["leads"][0]["lead_code"] == "LD0001"
    assert j_body["leads"][0]["shared_access"][0]["user_name"] == "Meera View"
    assert j_body["leads"][0]["comments_history"][0]["author"] == "Priya Rep"

    # 5. Selectable-text statement PDF (compact columns + full custom-card multi-page check)
    pdf_res = await client.post(
        "/api/v1/leads/export",
        json={
            "format": "pdf",
            "mode": "custom",
            "fields": ["lead_code", "full_name", "phone_1", "status", "owner_name"],
            "status": "Interested",
            "owner_id": str(rep1.id),
        },
        headers=headers,
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")

    reader = PdfReader(io.BytesIO(pdf_res.content))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "TrackEdge ERP" in extracted
    assert "Status: Interested" in extracted
    assert "LD0001" in extracted
    assert "Aarav Patel" in extracted
    assert "+919876543210" in extracted
    assert "Page 1 of" in extracted
    assert "ArchivedHiddenLead" not in extracted


@pytest.mark.asyncio
async def test_export_large_multipage_pdf_and_no_truncation(
    client: AsyncClient, db_session: AsyncSession
):
    org = await create_organization(db_session, "Large Export Org")
    admin = await create_user(db_session, "Scale Admin")
    await add_membership(db_session, org, admin, role="ADMIN")

    leads_batch = [
        Lead(
            organization_id=org.id,
            lead_code=f"LD{i:04d}",
            owner_id=admin.id,
            created_by_id=admin.id,
            updated_by_id=admin.id,
            first_name=f"Student{i:02d}",
            phone_1=f"+91980000{i:04d}",
            status="New Leads",
            notes=f"Extended statement wrap test note entry #{i} with enough text to wrap cleanly across cells.",
        )
        for i in range(1, 46)
    ]
    db_session.add_all(leads_batch)
    await db_session.commit()

    headers = auth_header(admin)
    pdf_res = await client.post(
        "/api/v1/leads/export",
        json={
            "format": "pdf",
            "mode": "custom",
            "fields": ["lead_code", "full_name", "phone_1", "status", "notes"],
        },
        headers=headers,
    )
    assert pdf_res.status_code == 200
    reader = PdfReader(io.BytesIO(pdf_res.content))
    assert len(reader.pages) >= 2
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "LD0001" in full_text
    assert "LD0045" in full_text
    assert f"Page {len(reader.pages)} of {len(reader.pages)}" in full_text

    # Custom mode with empty fields returns 422
    bad_req = await client.post(
        "/api/v1/leads/export",
        json={"format": "csv", "mode": "custom", "fields": []},
        headers=headers,
    )
    assert bad_req.status_code == 422
