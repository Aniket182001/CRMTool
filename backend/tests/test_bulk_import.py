"""Integration tests for admin-only Bulk Add Leads template, validation, and atomic commit."""
import io
import uuid

import openpyxl
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import (
    Lead,
    LeadAccess,
    LeadActivity,
    LeadService,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgRole,
    User,
    UserNotification,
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


async def create_lead_row(
    db: AsyncSession,
    *,
    organization: Organization,
    owner: User,
    first_name: str,
    last_name: str | None = None,
    phone_1: str = "+919800000000",
    email: str | None = None,
) -> Lead:
    lead = Lead(
        organization_id=organization.id,
        owner_id=owner.id,
        created_by_id=owner.id,
        updated_by_id=owner.id,
        first_name=first_name,
        last_name=last_name,
        phone_1=phone_1,
        email=email,
        status="New Leads",
    )
    db.add(lead)
    await db.commit()
    await db.refresh(lead)
    return lead


def _build_xlsx(headers: list[str], rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_bulk_import_admin_only_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    org = await create_organization(db_session, "Bulk Auth Org")
    member = await create_user(db_session, "Regular Member")
    await add_membership(db_session, org, member, role="MEMBER")

    headers = auth_header(member)
    res_tpl = await client.get("/api/v1/leads/bulk-import/template", headers=headers)
    assert res_tpl.status_code == 403

    res_users = await client.get("/api/v1/leads/bulk-import/users", headers=headers)
    assert res_users.status_code == 403

    xlsx_bytes = _build_xlsx(["First Name *", "Phone 1 *"], [["Ravi", "+919800001001"]])
    res_prev = await client.post(
        "/api/v1/leads/bulk-import/preview",
        files={"file": ("leads.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert res_prev.status_code == 403

    res_commit = await client.post(
        "/api/v1/leads/bulk-import/commit",
        json={
            "rows": [
                {
                    "row_number": 2,
                    "first_name": "Ravi",
                    "phone_1": "+919800001001",
                    "owner_id": str(member.id),
                    "shared_access": [],
                }
            ]
        },
        headers=headers,
    )
    assert res_commit.status_code == 403


@pytest.mark.asyncio
async def test_bulk_import_template_structure_and_no_real_data(
    client: AsyncClient, db_session: AsyncSession
):
    org = await create_organization(db_session, "Template Org")
    admin = await create_user(db_session, "Admin User")
    await add_membership(db_session, org, admin, role="ADMIN")

    await create_lead_row(
        db_session,
        organization=org,
        owner=admin,
        first_name="ConfidentialClient",
        phone_1="+919999888877",
        email="secret.client@realcompany.com",
    )

    res = await client.get("/api/v1/leads/bulk-import/template", headers=auth_header(admin))
    assert res.status_code == 200
    assert "spreadsheetml.sheet" in res.headers["content-type"]

    wb = openpyxl.load_workbook(io.BytesIO(res.content))
    assert "Leads" in wb.sheetnames
    assert "Field Guide & Options" in wb.sheetnames

    ws_leads = wb["Leads"]
    headers = [cell.value for cell in ws_leads[1]]
    assert "First Name *" in headers
    assert "Phone 1 *" in headers
    assert "Degree and Field of Study" in headers
    assert "Service Type" in headers
    assert "Course Name" in headers
    assert "Lead Source" in headers

    assert ws_leads.max_row == 1
    ws_guide = wb["Field Guide & Options"]
    guide_text = " ".join(
        str(c.value)
        for row in ws_guide.iter_rows()
        for c in row
        if c.value is not None
    )
    assert "ConfidentialClient" not in guide_text
    assert "secret.client@realcompany.com" not in guide_text
    assert "Lean Six Sigma Black Belt" in guide_text
    assert "Email marketing & cold email campaigns" in guide_text


@pytest.mark.asyncio
async def test_bulk_import_preview_validation_duplicates_and_inactive_users(
    client: AsyncClient, db_session: AsyncSession
):
    org = await create_organization(db_session, "Validation Org")
    admin = await create_user(db_session, "Admin One")
    inactive_user = await create_user(db_session, "Inactive User", email="inactive@org.com", is_active=False)
    suspended_user = await create_user(db_session, "Suspended User", email="suspended@org.com", is_active=True)
    await add_membership(db_session, org, admin, role="ADMIN")
    await add_membership(db_session, org, inactive_user, role="MEMBER")
    await add_membership(db_session, org, suspended_user, role="MEMBER", status="SUSPENDED")

    await create_lead_row(
        db_session,
        organization=org,
        owner=admin,
        first_name="Existing",
        last_name="Lead",
        phone_1="+919811112222",
        email="existing@lead.com",
    )

    headers = [
        "First Name *",
        "Phone 1 *",
        "Email",
        "Service Type",
        "Course Name",
        "Initial Status",
        "Owner Email (Optional)",
    ]
    rows = [
        ["Neha", "+919800001001", "neha@test.com", "Training", "Lean Six Sigma Black Belt", "New Leads", admin.email],
        ["", "12", "bad-email", "Training", "Nonexistent Course", "Enrolled", "inactive@org.com"],
        ["DupDB", "9811112222", "existing@lead.com", "Corporate", "Some Course", "New Leads", "suspended@org.com"],
        ["DupFile", "+919800001001", "neha@test.com", "UnknownType", "", "New Leads", ""],
    ]

    xlsx_bytes = _build_xlsx(headers, rows)
    res = await client.post(
        "/api/v1/leads/bulk-import/preview",
        files={"file": ("invalid.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=auth_header(admin),
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total_rows"] == 4
    assert body["valid_count"] == 1
    assert body["error_count"] == 3
    assert body["can_import"] is False

    r3_errs = " | ".join(body["rows"][1]["errors"])
    assert "First Name is required" in r3_errs
    assert "Phone 1" in r3_errs
    assert "Email is not a valid email" in r3_errs
    assert "Enrolled" in r3_errs
    assert "not in the shared CRM course list" in r3_errs
    assert "inactive, suspended" in r3_errs

    r4_errs = " | ".join(body["rows"][2]["errors"])
    assert "Duplicate Phone 1 matches existing lead" in r4_errs
    assert "Duplicate Email matches existing lead" in r4_errs
    assert "Course Name cannot be set when Service Type is Corporate" in r4_errs
    assert "suspended@org.com" in r4_errs

    r5_errs = " | ".join(body["rows"][3]["errors"])
    assert "Duplicate Phone 1 within workbook" in r5_errs
    assert "Duplicate Email within workbook" in r5_errs
    assert "Invalid Service Type" in r5_errs


@pytest.mark.asyncio
async def test_bulk_import_atomic_commit_multi_owner_sharing_and_duplicate_guard(
    client: AsyncClient, db_session: AsyncSession
):
    org = await create_organization(db_session, "Commit Org")
    admin = await create_user(db_session, "Admin Boss", email="boss@org.com")
    rep1 = await create_user(db_session, "Rep One", email="rep1@org.com")
    rep2 = await create_user(db_session, "Rep Two", email="rep2@org.com")
    await add_membership(db_session, org, admin, role="ADMIN")
    await add_membership(db_session, org, rep1, role="MEMBER")
    await add_membership(db_session, org, rep2, role="MEMBER")

    users_res = await client.get("/api/v1/leads/bulk-import/users", headers=auth_header(admin))
    assert users_res.status_code == 200
    assert {u["email"] for u in users_res.json()} == {"boss@org.com", "rep1@org.com", "rep2@org.com"}

    headers = [
        "First Name *",
        "Last Name",
        "Phone 1 *",
        "Email",
        "Occupation",
        "Degree and Field of Study",
        "Univ/Inst or Company",
        "Service Type",
        "Course Name",
        "Service Name",
        "Lead Source",
    ]
    rows = [
        [
            "Asha",
            "Verma",
            "+919822000001",
            "asha@client.com",
            "Student",
            "B.Tech in CSE",
            "NIT Surat",
            "Training",
            "Lean Six Sigma Black Belt",
            "",
            "Email marketing & cold email campaigns",
        ],
        [
            "Rohan",
            "Mehta",
            "+919822000002",
            "rohan@client.com",
            "Working Professional",
            "",
            "TechCorp",
            "Corporate",
            "",
            "Quality Transformation Advisory",
            "Outbound calls / cold calling",
        ],
    ]
    preview_res = await client.post(
        "/api/v1/leads/bulk-import/preview",
        files={"file": ("valid.xlsx", _build_xlsx(headers, rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=auth_header(admin),
    )
    assert preview_res.status_code == 200
    prev_body = preview_res.json()
    assert prev_body["can_import"] is True
    assert prev_body["valid_count"] == 2

    commit_payload = {
        "rows": [
            {
                **{k: v for k, v in prev_body["rows"][0].items() if k not in ("suggested_owner_id", "suggested_owner_email", "is_valid", "errors")},
                "owner_id": str(rep1.id),
                "shared_access": [
                    {"user_id": str(rep1.id), "permission": "EDIT"},
                    {"user_id": str(rep2.id), "permission": "EDIT"},
                ],
            },
            {
                **{k: v for k, v in prev_body["rows"][1].items() if k not in ("suggested_owner_id", "suggested_owner_email", "is_valid", "errors")},
                "owner_id": str(rep2.id),
                "shared_access": [
                    {"user_id": str(rep1.id), "permission": "VIEW"},
                ],
            },
        ]
    }

    commit_res = await client.post(
        "/api/v1/leads/bulk-import/commit",
        json=commit_payload,
        headers=auth_header(admin),
    )
    assert commit_res.status_code == 201
    c_body = commit_res.json()
    assert c_body["imported_count"] == 2
    assert c_body["leads"][0]["lead_code"] == "LD0001"
    assert c_body["leads"][1]["lead_code"] == "LD0002"
    assert c_body["leads"][0]["owner_name"] == "Rep One"
    assert c_body["leads"][0]["shared_count"] == 1
    assert c_body["leads"][1]["owner_name"] == "Rep Two"
    assert c_body["leads"][1]["shared_count"] == 1

    lead1_id = uuid.UUID(c_body["leads"][0]["id"])
    lead2_id = uuid.UUID(c_body["leads"][1]["id"])
    svcs1 = (await db_session.execute(select(LeadService).where(LeadService.lead_id == lead1_id))).scalars().all()
    svcs2 = (await db_session.execute(select(LeadService).where(LeadService.lead_id == lead2_id))).scalars().all()
    assert [s.service_name for s in svcs1] == ["Lean Six Sigma Black Belt"]
    assert [s.service_name for s in svcs2] == ["Quality Transformation Advisory"]

    access1 = (await db_session.execute(select(LeadAccess).where(LeadAccess.lead_id == lead1_id))).scalars().all()
    assert len(access1) == 1
    assert access1[0].user_id == rep2.id and access1[0].permission == "EDIT"

    edit_own = await client.patch(
        f"/api/v1/leads/{lead1_id}",
        json={"city": "Surat"},
        headers=auth_header(rep1),
    )
    assert edit_own.status_code == 200

    edit_view_only = await client.patch(
        f"/api/v1/leads/{lead2_id}",
        json={"city": "Pune"},
        headers=auth_header(rep1),
    )
    assert edit_view_only.status_code == 403

    notifs_rep1 = (await db_session.execute(select(UserNotification).where(UserNotification.user_id == rep1.id))).scalars().all()
    assert {n.event_type for n in notifs_rep1} == {"lead_assigned", "lead_shared"}
    acts = (await db_session.execute(select(LeadActivity).where(LeadActivity.lead_id == lead1_id))).scalars().all()
    assert {a.activity_type for a in acts} >= {"lead_created", "lead_access_granted"}

    dup_commit = await client.post(
        "/api/v1/leads/bulk-import/commit",
        json=commit_payload,
        headers=auth_header(admin),
    )
    assert dup_commit.status_code == 409
