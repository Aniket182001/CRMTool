"""Tests for Phase 4.1: Lead API Foundation, Pydantic Schemas, and Query Helpers."""
import re
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.api.v1 import api_router
from app.api.v1.leads import (
    build_lead_scoped_query,
    build_org_leads_query,
    get_lead_in_org,
    router as leads_router,
)
from app.main import app
from app.models import Base, Lead, LeadAccess, LeadPermission, Organization, User
from app.schemas.lead import (
    LeadCreate,
    LeadListResponse,
    LeadResponse,
    LeadStatus,
    LeadUpdate,
    validate_phone_number,
)
from tests.test_db_utils import (
    create_test_engine,
    setup_test_database,
    teardown_test_database,
    get_test_database_url,
)

TEST_DB_URL = get_test_database_url()


# ---------------------------------------------------------------------------
# Router Registration Verification
# ---------------------------------------------------------------------------

def test_leads_router_registered_in_api_v1():
    """Verify leads_router is mounted under /api/v1 with organization path prefix."""
    assert leads_router.prefix == "/organizations/{organization_id}/leads"
    # Check that leads_router is included in api_router's routes
    included_routers = [
        r.include_context.included_router
        for r in api_router.routes
        if hasattr(r, "include_context")
    ]
    assert leads_router in included_routers


# ---------------------------------------------------------------------------
# Schema Validation Tests: LeadCreate
# ---------------------------------------------------------------------------

def test_lead_create_valid_minimal():
    """LeadCreate succeeds with only required fields (first_name, phone_1)."""
    lead = LeadCreate(
        first_name="Azharkhan",
        phone_1="9825054013",
    )
    assert lead.first_name == "Azharkhan"
    assert lead.phone_1 == "9825054013"
    assert lead.status == LeadStatus.NEW_LEADS
    assert lead.email is None
    assert lead.last_name is None
    assert lead.next_follow_up is None


def test_lead_create_valid_full():
    """LeadCreate succeeds with all valid fields."""
    dt = datetime(2026, 11, 15, 14, 30, tzinfo=timezone.utc)
    lead = LeadCreate(
        first_name="Vikas",
        last_name="Motwani",
        phone_1="+91 9876543210",
        phone_2="020-12345678",
        email="Vikas.Motwani@Example.COM",
        company_institute="Symbiosis",
        course="MBA",
        specialization="Finance",
        source_project="Google lead",
        country="India",
        state="Maharashtra",
        city="Pune",
        postal_code="411001",
        address="Senapati Bapat Road",
        status=LeadStatus.INTERESTED,
        notes="High intent prospective student",
        next_follow_up=dt,
    )
    assert lead.first_name == "Vikas"
    assert lead.last_name == "Motwani"
    assert lead.phone_1 == "+91 9876543210"
    assert lead.phone_2 == "020-12345678"
    assert lead.email == "vikas.motwani@example.com"  # Normalized to lower
    assert lead.status == LeadStatus.INTERESTED
    assert lead.next_follow_up == dt


def test_lead_create_status_values():
    """All 7 supported lead statuses are valid."""
    statuses = [
        "New Leads",
        "Call Back",
        "Interested",
        "Prospects",
        "Enrolled",
        "Not Interested",
        "Wrong Number",
    ]
    for s in statuses:
        lead = LeadCreate(first_name="Test", phone_1="9876543210", status=s)
        assert lead.status == s


def test_lead_create_invalid_status_rejected():
    """Unsupported status strings are rejected with ValidationError."""
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", status="Unknown Status")


def test_lead_create_extra_fields_forbidden():
    """Server-managed fields or unexpected fields cannot be passed."""
    # Attempting to supply organization_id
    with pytest.raises(ValidationError) as exc:
        LeadCreate(first_name="Test", phone_1="9876543210", organization_id=str(uuid.uuid4()))
    assert "extra_forbidden" in str(exc.value)

    # Attempting to supply id
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", id=str(uuid.uuid4()))

    # Attempting to supply created_by_id
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", created_by_id=str(uuid.uuid4()))

    # Attempting to supply updated_by_id
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", updated_by_id=str(uuid.uuid4()))

    # Attempting to supply created_at
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", created_at=datetime.now())

    # Random unknown field
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", hacker_field="malicious")


def test_lead_create_owner_id_optional():
    """LeadCreate accepts optional owner_id for admin assignment."""
    target_owner = uuid.uuid4()
    lead = LeadCreate(
        first_name="Test",
        phone_1="9876543210",
        owner_id=target_owner,
    )
    assert lead.owner_id == target_owner

    # Also accepts valid string UUID
    lead_str = LeadCreate(
        first_name="Test",
        phone_1="9876543210",
        owner_id=str(target_owner),
    )
    assert lead_str.owner_id == target_owner

    # Invalid UUID string rejected
    with pytest.raises(ValidationError):
        LeadCreate(
            first_name="Test",
            phone_1="9876543210",
            owner_id="not-a-valid-uuid",
        )


def test_lead_create_empty_first_name_rejected():
    """First name cannot be empty string or whitespace only."""
    with pytest.raises(ValidationError):
        LeadCreate(first_name="", phone_1="9876543210")

    with pytest.raises(ValidationError):
        LeadCreate(first_name="   ", phone_1="9876543210")


def test_lead_create_phone_validation():
    """Test flexible phone number validation."""
    valid_numbers = [
        "9825054013",
        "+91 9825054013",
        "+1 (555) 123-4567",
        "+44-20-7946-0958",
        "020 7946 0958",
        "98765-43210",
        "12345",
    ]
    for num in valid_numbers:
        lead = LeadCreate(first_name="Test", phone_1=num)
        assert lead.phone_1 == num.strip()

    invalid_numbers = [
        "123",              # Too short (< 5 chars)
        "12-34",            # Fewer than 5 digits
        "phone12345",       # Contains letters
        "<script>alert</script>", # Injection
        "a" * 31,           # Too long (> 30 chars)
    ]
    for num in invalid_numbers:
        with pytest.raises(ValidationError):
            LeadCreate(first_name="Test", phone_1=num)


def test_lead_create_phone_2_optional_handling():
    """phone_2 can be None or empty string, or valid phone."""
    lead_none = LeadCreate(first_name="Test", phone_1="9876543210", phone_2=None)
    assert lead_none.phone_2 is None

    lead_empty = LeadCreate(first_name="Test", phone_1="9876543210", phone_2="   ")
    assert lead_empty.phone_2 is None

    lead_valid = LeadCreate(first_name="Test", phone_1="9876543210", phone_2="+91 9999988888")
    assert lead_valid.phone_2 == "+91 9999988888"


def test_lead_create_email_normalization():
    """Email is normalized to lowercase and stripped."""
    lead = LeadCreate(
        first_name="Test",
        phone_1="9876543210",
        email="  Student.Name@AIQM.EDU  ",
    )
    assert lead.email == "student.name@aiqm.edu"

    # Invalid email rejected
    with pytest.raises(ValidationError):
        LeadCreate(first_name="Test", phone_1="9876543210", email="not-an-email")


def test_lead_create_timezone_awareness():
    """Naive datetime is rejected; timezone-aware datetime is normalized to UTC."""
    naive_dt = datetime(2026, 12, 1, 9, 0, 0)
    with pytest.raises(ValidationError) as exc:
        LeadCreate(
            first_name="Test",
            phone_1="9876543210",
            next_follow_up=naive_dt,
        )
    assert "Datetime must be timezone-aware" in str(exc.value)

    # Timezone-aware datetime with offset (e.g. +05:30) is normalized to UTC
    aware_dt = datetime(2026, 12, 1, 14, 30, 0, tzinfo=timezone.utc)
    lead = LeadCreate(
        first_name="Test",
        phone_1="9876543210",
        next_follow_up=aware_dt,
    )
    assert lead.next_follow_up is not None
    assert lead.next_follow_up.tzinfo == timezone.utc
    assert lead.next_follow_up.hour == 14


# ---------------------------------------------------------------------------
# Schema Validation Tests: LeadUpdate
# ---------------------------------------------------------------------------

def test_lead_update_empty_payload_valid():
    """LeadUpdate permits an empty update dictionary."""
    update = LeadUpdate()
    assert update.first_name is None
    assert update.status is None


def test_lead_update_partial_fields():
    """LeadUpdate validates partial updates correctly."""
    update = LeadUpdate(
        status=LeadStatus.ENROLLED,
        notes="Student paid registration deposit",
        phone_1="+91 9123456789",
    )
    assert update.status == LeadStatus.ENROLLED
    assert update.notes == "Student paid registration deposit"
    assert update.phone_1 == "+91 9123456789"


def test_lead_update_extra_fields_forbidden():
    """Extra fields are rejected on update as well."""
    with pytest.raises(ValidationError):
        LeadUpdate(notes="Updating notes", organization_id=str(uuid.uuid4()))


def test_lead_update_non_nullable_fields_reject_null():
    """LeadUpdate rejects explicit null on first_name, phone_1, and status."""
    with pytest.raises(ValidationError) as exc:
        LeadUpdate.model_validate({"first_name": None})
    assert "First name cannot be null" in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        LeadUpdate.model_validate({"phone_1": None})
    assert "Phone 1 cannot be null" in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        LeadUpdate.model_validate({"status": None})
    assert "Status cannot be null" in str(exc.value)


def test_lead_update_clearable_optional_fields_permit_null():
    """LeadUpdate permits explicit null to clear optional fields."""
    update = LeadUpdate.model_validate({
        "last_name": None,
        "phone_2": None,
        "email": None,
        "notes": None,
        "company_institute": None,
        "next_follow_up": None,
    })
    dump = update.model_dump(exclude_unset=True)
    assert dump["last_name"] is None
    assert dump["phone_2"] is None
    assert dump["email"] is None
    assert dump["notes"] is None
    assert dump["company_institute"] is None
    assert dump["next_follow_up"] is None


def test_lead_update_timezone_awareness():
    """LeadUpdate rejects naive datetimes and normalizes aware datetimes to UTC."""
    naive_dt = datetime(2026, 12, 1, 9, 0, 0)
    with pytest.raises(ValidationError) as exc:
        LeadUpdate(next_follow_up=naive_dt)
    assert "Datetime must be timezone-aware" in str(exc.value)

    aware_dt = datetime(2026, 12, 1, 14, 30, 0, tzinfo=timezone.utc)
    update = LeadUpdate(next_follow_up=aware_dt)
    assert update.next_follow_up == aware_dt


# ---------------------------------------------------------------------------
# Schema Validation Tests: LeadResponse
# ---------------------------------------------------------------------------

def test_lead_response_from_orm_mapping():
    """LeadResponse properly models attributes from an ORM Lead object."""
    lead_id = uuid.uuid4()
    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    lead_obj = Lead(
        id=lead_id,
        organization_id=org_id,
        owner_id=owner_id,
        created_by_id=owner_id,
        updated_by_id=None,
        first_name="Harpreet",
        last_name=None,
        phone_1="9871502546",
        phone_2=None,
        email="harpreet.epr@gmail.com",
        company_institute="AIQM",
        course="TQM",
        specialization=None,
        source_project=None,
        country="India",
        state="Punjab",
        city="Ludhiana",
        postal_code=None,
        address=None,
        status="Interested",
        notes="Follow up next week",
        next_follow_up=now,
        created_at=now,
        updated_at=now,
    )

    resp = LeadResponse.model_validate(lead_obj)
    assert resp.id == lead_id
    assert resp.organization_id == org_id
    assert resp.owner_id == owner_id
    assert resp.first_name == "Harpreet"
    assert resp.course == "TQM"
    assert resp.status == "Interested"


# ---------------------------------------------------------------------------
# Query Helpers Tests (Database Integration)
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


@pytest.mark.asyncio
async def test_query_helper_build_lead_scoped_query(db_session: AsyncSession):
    """Test get_lead_in_org respects organization scoping."""
    org1 = Organization(name="Org One", slug="org-one")
    org2 = Organization(name="Org Two", slug="org-two")
    user = User(name="Test User", email="user@aiqm.edu", is_active=True)
    db_session.add_all([org1, org2, user])
    await db_session.commit()

    lead = Lead(
        organization_id=org1.id,
        owner_id=user.id,
        first_name="Alice",
        phone_1="9876543210",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()

    # Query matching org1 -> succeeds
    found = await get_lead_in_org(db_session, org1.id, lead.id)
    assert found is not None
    assert found.id == lead.id

    # Query with org2 -> returns None (strict tenant isolation)
    wrong_org = await get_lead_in_org(db_session, org2.id, lead.id)
    assert wrong_org is None

    # Query with random lead ID -> returns None
    missing = await get_lead_in_org(db_session, org1.id, uuid.uuid4())
    assert missing is None


@pytest.mark.asyncio
async def test_query_helper_build_org_leads_query_admin_vs_member(db_session: AsyncSession):
    """Test build_org_leads_query enforces admin vs member visibility."""
    org = Organization(name="Query Org", slug="query-org")
    admin = User(name="Admin", email="admin.q@aiqm.edu", is_active=True)
    owner1 = User(name="Owner 1", email="owner1.q@aiqm.edu", is_active=True)
    owner2 = User(name="Owner 2", email="owner2.q@aiqm.edu", is_active=True)
    shared_user = User(name="Shared User", email="shared.q@aiqm.edu", is_active=True)
    db_session.add_all([org, admin, owner1, owner2, shared_user])
    await db_session.commit()

    # Lead 1: Owned by owner1
    lead1 = Lead(organization_id=org.id, owner_id=owner1.id, first_name="Lead 1", phone_1="1111111111")
    # Lead 2: Owned by owner2, shared with shared_user
    lead2 = Lead(organization_id=org.id, owner_id=owner2.id, first_name="Lead 2", phone_1="2222222222")
    # Lead 3: Owned by owner2, NOT shared
    lead3 = Lead(organization_id=org.id, owner_id=owner2.id, first_name="Lead 3", phone_1="3333333333")
    db_session.add_all([lead1, lead2, lead3])
    await db_session.commit()

    # Share Lead 2 with shared_user
    acc = LeadAccess(
        lead_id=lead2.id,
        user_id=shared_user.id,
        permission=LeadPermission.VIEW.value,
        granted_by_id=owner2.id,
    )
    db_session.add(acc)
    await db_session.commit()

    # 1. Admin sees all 3 leads
    admin_stmt = build_org_leads_query(org.id, admin.id, is_admin=True)
    admin_res = await db_session.execute(admin_stmt)
    admin_leads = admin_res.scalars().all()
    assert len(admin_leads) == 3

    # 2. owner1 sees only Lead 1
    owner1_stmt = build_org_leads_query(org.id, owner1.id, is_admin=False)
    owner1_res = await db_session.execute(owner1_stmt)
    owner1_leads = owner1_res.scalars().all()
    assert len(owner1_leads) == 1
    assert owner1_leads[0].id == lead1.id

    # 3. shared_user sees only Lead 2 (shared with them)
    shared_stmt = build_org_leads_query(org.id, shared_user.id, is_admin=False)
    shared_res = await db_session.execute(shared_stmt)
    shared_leads = shared_res.scalars().all()
    assert len(shared_leads) == 1
    assert shared_leads[0].id == lead2.id


def test_lead_occupation_and_service_type_validation():
    """LeadCreate and LeadUpdate validate standardized occupations and normalize optional text."""
    created = LeadCreate(
        first_name="Neha",
        phone_1="+919876500001",
        occupation="Working Professional",
        company_institute="Acme Corp",
        role="Product Manager",
        service_type="Career Counseling",
    )
    assert created.occupation.value == "Working Professional"
    assert created.role == "Product Manager"
    assert created.service_type == "Career Counseling"

    cleared = LeadUpdate.model_validate({
        "occupation": "   ",
        "role": "",
        "service_type": "   ",
    })
    assert cleared.occupation is None
    assert cleared.role is None
    assert cleared.service_type is None

    with pytest.raises(ValidationError):
        LeadCreate(first_name="Bad", phone_1="9876500002", occupation="Freelancer")
