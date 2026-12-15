"""Tests for TrackEdge CRM Phase 2 relational models and database constraints."""
import uuid
from datetime import datetime, timezone
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    Base,
    Organization,
    User,
    OrganizationMembership,
    OrgRole,
    MembershipStatus,
    Lead,
    LeadAccess,
    LeadPermission,
    LeadActivity,
    LeadComment,
)
from tests.test_db_utils import (
    create_test_engine,
    setup_test_database,
    teardown_test_database,
    get_test_database_url,
)

# Test-isolated database
TEST_DB_URL = get_test_database_url()


@pytest_asyncio.fixture(scope="function")
async def db_session():
    """Create an isolated test database session supporting SQLite (default) and PostgreSQL."""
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
async def test_create_organization_and_user(db_session: AsyncSession):
    """Verify Organization and User can be persisted with valid defaults."""
    org = Organization(
        name="AI Quality Management",
        slug="aiqm",
    )
    user = User(
        name="Admin User",
        email="admin@aiqm.edu",
        password_hash="argon2id$hashed",
        is_active=True,
    )
    db_session.add_all([org, user])
    await db_session.commit()

    assert org.id is not None
    assert isinstance(org.id, uuid.UUID)
    assert org.slug == "aiqm"
    assert org.created_at is not None

    assert user.id is not None
    assert isinstance(user.id, uuid.UUID)
    assert user.email == "admin@aiqm.edu"
    assert user.is_active is True


@pytest.mark.asyncio
async def test_user_email_uniqueness(db_session: AsyncSession):
    """Enforce uniqueness constraint on user email."""
    user1 = User(name="User One", email="same@aiqm.edu")
    user2 = User(name="User Two", email="same@aiqm.edu")
    db_session.add(user1)
    await db_session.commit()

    db_session.add(user2)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_organization_slug_uniqueness(db_session: AsyncSession):
    """Enforce uniqueness constraint on organization slug."""
    org1 = Organization(name="Org One", slug="my-org")
    org2 = Organization(name="Org Two", slug="my-org")
    db_session.add(org1)
    await db_session.commit()

    db_session.add(org2)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_create_valid_organization_membership(db_session: AsyncSession):
    """Verify OrganizationMembership associates user to organization with a role."""
    org = Organization(name="Org", slug="org-1")
    user = User(name="Member", email="member@org.com")
    db_session.add_all([org, user])
    await db_session.commit()

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=OrgRole.ADMIN.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add(membership)
    await db_session.commit()

    assert membership.id is not None
    assert membership.role == "ADMIN"
    assert membership.status == "ACTIVE"


@pytest.mark.asyncio
async def test_prevent_duplicate_organization_membership(db_session: AsyncSession):
    """Enforce unique constraint uq_org_membership_org_user."""
    org = Organization(name="Org", slug="org-2")
    user = User(name="User", email="user2@org.com")
    db_session.add_all([org, user])
    await db_session.commit()

    mem1 = OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrgRole.MEMBER.value)
    db_session.add(mem1)
    await db_session.commit()

    mem2 = OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrgRole.ADMIN.value)
    db_session.add(mem2)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_create_lead_with_valid_organization_and_owner(db_session: AsyncSession):
    """Verify Lead creation with owner, organization, contact details, and follow-up."""
    org = Organization(name="AIQM", slug="aiqm-leads")
    owner = User(name="Sales Rep", email="sales@aiqm.edu")
    creator = User(name="Lead Creator", email="creator@aiqm.edu")
    db_session.add_all([org, owner, creator])
    await db_session.commit()

    followup_time = datetime.now(timezone.utc)
    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        created_by_id=creator.id,
        first_name="Azharkhan",
        last_name="Pathan",
        phone_1="9825054013",
        phone_2="9825054013",
        email="azhar@example.com",
        company_institute="MITSDE",
        course="Lean Six Sigma Green Belt",
        specialization="Quality",
        source_project="Google lead",
        city="Pune",
        state="Maharashtra",
        country="India",
        status="New Leads",
        notes="Initial enquiry for Green Belt",
        next_follow_up=followup_time,
    )
    db_session.add(lead)
    await db_session.commit()

    assert lead.id is not None
    assert isinstance(lead.id, uuid.UUID)
    assert lead.organization_id == org.id
    assert lead.owner_id == owner.id
    assert lead.created_by_id == creator.id
    assert lead.status == "New Leads"
    assert lead.course == "Lean Six Sigma Green Belt"


@pytest.mark.asyncio
async def test_lead_foreign_key_enforcement(db_session: AsyncSession):
    """Enforce foreign key checks when referencing non-existent organization or owner."""
    fake_id = uuid.uuid4()
    lead = Lead(
        organization_id=fake_id,
        owner_id=fake_id,
        first_name="Ghost",
        phone_1="1234567890",
        status="New Leads",
    )
    db_session.add(lead)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_create_lead_access_and_prevent_duplicates(db_session: AsyncSession):
    """Verify explicit LeadAccess grant and uniqueness per (lead_id, user_id)."""
    org = Organization(name="AIQM", slug="aiqm-access")
    owner = User(name="Owner", email="owner@aiqm.edu")
    collaborator = User(name="Collaborator", email="collab@aiqm.edu")
    db_session.add_all([org, owner, collaborator])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="Student",
        phone_1="9999999999",
        status="Interested",
    )
    db_session.add(lead)
    await db_session.commit()

    # Grant EDIT access to collaborator
    access = LeadAccess(
        lead_id=lead.id,
        user_id=collaborator.id,
        permission=LeadPermission.EDIT.value,
        granted_by_id=owner.id,
    )
    db_session.add(access)
    await db_session.commit()

    assert access.id is not None
    assert access.permission == "EDIT"
    assert access.granted_by_id == owner.id

    # Attempt to grant access again for the same user and lead
    duplicate_access = LeadAccess(
        lead_id=lead.id,
        user_id=collaborator.id,
        permission=LeadPermission.VIEW.value,
        granted_by_id=owner.id,
    )
    db_session.add(duplicate_access)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_lead_sharing_does_not_change_owner(db_session: AsyncSession):
    """Confirm sharing a lead creates a LeadAccess row without changing lead.owner_id."""
    org = Organization(name="AIQM", slug="aiqm-share")
    owner = User(name="Owner", email="owner2@aiqm.edu")
    shared_user = User(name="Shared User", email="shared@aiqm.edu")
    db_session.add_all([org, owner, shared_user])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="Prospect",
        phone_1="8888888888",
        status="Call Back",
    )
    db_session.add(lead)
    await db_session.commit()

    access = LeadAccess(
        lead_id=lead.id,
        user_id=shared_user.id,
        permission=LeadPermission.VIEW.value,
        granted_by_id=owner.id,
    )
    db_session.add(access)
    await db_session.commit()

    # Query lead back from database
    result = await db_session.execute(select(Lead).where(Lead.id == lead.id))
    persisted_lead = result.scalar_one()

    assert persisted_lead.owner_id == owner.id
    assert persisted_lead.owner_id != shared_user.id


@pytest.mark.asyncio
async def test_lead_activity_recording(db_session: AsyncSession):
    """Verify recording lead activities with structured metadata."""
    org = Organization(name="AIQM", slug="aiqm-act")
    actor = User(name="Agent", email="agent@aiqm.edu")
    db_session.add_all([org, actor])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=actor.id,
        first_name="ActivityLead",
        phone_1="7777777777",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()

    activity = LeadActivity(
        lead_id=lead.id,
        actor_id=actor.id,
        activity_type="STATUS_CHANGE",
        description="Lead status changed from New Leads to Interested",
        activity_metadata={"old_status": "New Leads", "new_status": "Interested", "source": "call"},
    )
    db_session.add(activity)
    await db_session.commit()

    assert activity.id is not None
    assert activity.activity_type == "STATUS_CHANGE"
    assert activity.activity_metadata["new_status"] == "Interested"


@pytest.mark.asyncio
async def test_enum_types_and_roles_validation():
    """Verify Enum role and permission definitions."""
    assert OrgRole.ADMIN.value == "ADMIN"
    assert OrgRole.MEMBER.value == "MEMBER"
    assert LeadPermission.VIEW.value == "VIEW"
    assert LeadPermission.EDIT.value == "EDIT"
    assert MembershipStatus.ACTIVE.value == "ACTIVE"
    assert MembershipStatus.SUSPENDED.value == "SUSPENDED"


# --- TASK A: GUID Type Compatibility Unit Tests ---

def test_guid_type_decorator_binding():
    """Verify GUID TypeDecorator binds uuid.UUID on postgresql and str on sqlite."""
    from unittest.mock import Mock
    from app.models.crm import GUID

    guid_type = GUID()
    pg_dialect = Mock()
    pg_dialect.name = "postgresql"

    sqlite_dialect = Mock()
    sqlite_dialect.name = "sqlite"

    sample_uuid = uuid.uuid4()
    sample_uuid_str = str(sample_uuid)

    # 1. Given a uuid.UUID object
    assert guid_type.process_bind_param(sample_uuid, pg_dialect) == sample_uuid
    assert isinstance(guid_type.process_bind_param(sample_uuid, pg_dialect), uuid.UUID)

    assert guid_type.process_bind_param(sample_uuid, sqlite_dialect) == sample_uuid_str
    assert isinstance(guid_type.process_bind_param(sample_uuid, sqlite_dialect), str)

    # 2. Given a UUID string
    assert guid_type.process_bind_param(sample_uuid_str, pg_dialect) == sample_uuid
    assert isinstance(guid_type.process_bind_param(sample_uuid_str, pg_dialect), uuid.UUID)

    assert guid_type.process_bind_param(sample_uuid_str, sqlite_dialect) == sample_uuid_str
    assert isinstance(guid_type.process_bind_param(sample_uuid_str, sqlite_dialect), str)

    # 3. Given None
    assert guid_type.process_bind_param(None, pg_dialect) is None
    assert guid_type.process_bind_param(None, sqlite_dialect) is None

    # 4. Given invalid string
    with pytest.raises(ValueError, match="Invalid UUID value"):
        guid_type.process_bind_param("not-a-valid-uuid", pg_dialect)

    # 5. Process result value
    assert guid_type.process_result_value(sample_uuid_str, sqlite_dialect) == sample_uuid
    assert guid_type.process_result_value(sample_uuid, pg_dialect) == sample_uuid
    assert guid_type.process_result_value(None, pg_dialect) is None


# --- TASK B: Four Relationship Tests ---

@pytest.mark.asyncio
async def test_owner_deletion_protection(db_session: AsyncSession):
    """1. Owner deletion protection:
    Attempting to delete a User who is referenced by Lead.owner_id must be rejected
    by the database due to ondelete='RESTRICT'.
    """
    org = Organization(name="AIQM Org", slug="owner-delete-org")
    owner = User(name="Owner User", email="owner.delete@aiqm.edu")
    db_session.add_all([org, owner])
    await db_session.commit()
    owner_id = owner.id

    lead = Lead(
        organization_id=org.id,
        owner_id=owner_id,
        first_name="Protected",
        phone_1="1122334455",
        status="New Leads",
    )
    db_session.add(lead)
    await db_session.commit()
    lead_id = lead.id

    # Attempt to delete the owner user
    await db_session.delete(owner)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Verify the owner and lead still exist intact using fresh scalar queries
    res_owner = await db_session.execute(select(User).where(User.id == owner_id))
    assert res_owner.scalar_one() is not None

    res_lead = await db_session.execute(select(Lead).where(Lead.id == lead_id))
    assert res_lead.scalar_one() is not None


@pytest.mark.asyncio
async def test_organization_cascade_deletion(db_session: AsyncSession):
    """2. Organization cascade:
    Verify that deleting an Organization cascades to delete its dependent
    leads, memberships, and lead activities.
    """
    org = Organization(name="AIQM Cascade", slug="org-cascade")
    user = User(name="Cascade User", email="cascade@aiqm.edu")
    db_session.add_all([org, user])
    await db_session.commit()
    org_id = org.id
    user_id = user.id

    membership = OrganizationMembership(
        organization_id=org_id,
        user_id=user_id,
        role=OrgRole.ADMIN.value,
    )
    lead = Lead(
        organization_id=org_id,
        owner_id=user_id,
        first_name="LeadCascade",
        phone_1="9988776655",
        status="New Leads",
    )
    db_session.add_all([membership, lead])
    await db_session.commit()
    membership_id = membership.id
    lead_id = lead.id

    activity = LeadActivity(
        lead_id=lead_id,
        actor_id=user_id,
        activity_type="NOTE",
        description="Initial lead note",
    )
    db_session.add(activity)
    await db_session.commit()
    activity_id = activity.id

    # Delete the organization
    await db_session.delete(org)
    await db_session.commit()

    # Clear identity map so fresh database state is loaded
    db_session.expunge_all()

    # Verify dependent entities are deleted
    res_lead = await db_session.execute(select(Lead).where(Lead.id == lead_id))
    assert res_lead.scalar_one_or_none() is None

    res_mem = await db_session.execute(
        select(OrganizationMembership).where(OrganizationMembership.id == membership_id)
    )
    assert res_mem.scalar_one_or_none() is None

    res_act = await db_session.execute(select(LeadActivity).where(LeadActivity.id == activity_id))
    assert res_act.scalar_one_or_none() is None

    # The user itself was not cascaded and must still exist
    res_user = await db_session.execute(select(User).where(User.id == user_id))
    assert res_user.scalar_one() is not None


@pytest.mark.asyncio
async def test_multi_organization_membership(db_session: AsyncSession):
    """3. Multi-organization membership:
    Verify that one User can belong to two organizations simultaneously with different roles.
    """
    user = User(name="Multi Org User", email="multiorg@aiqm.edu")
    org1 = Organization(name="AIQM Branch 1", slug="aiqm-branch-1")
    org2 = Organization(name="AIQM Branch 2", slug="aiqm-branch-2")
    db_session.add_all([user, org1, org2])
    await db_session.commit()

    # User is ADMIN in Org 1
    mem1 = OrganizationMembership(
        organization_id=org1.id,
        user_id=user.id,
        role=OrgRole.ADMIN.value,
        status=MembershipStatus.ACTIVE.value,
    )
    # User is MEMBER in Org 2
    mem2 = OrganizationMembership(
        organization_id=org2.id,
        user_id=user.id,
        role=OrgRole.MEMBER.value,
        status=MembershipStatus.ACTIVE.value,
    )
    db_session.add_all([mem1, mem2])
    await db_session.commit()

    # Verify both memberships exist
    res = await db_session.execute(
        select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)
    )
    memberships = res.scalars().all()
    assert len(memberships) == 2

    roles = {m.organization_id: m.role for m in memberships}
    assert roles[org1.id] == "ADMIN"
    assert roles[org2.id] == "MEMBER"


@pytest.mark.asyncio
async def test_audit_actor_preservation_on_user_deletion(db_session: AsyncSession):
    """4. Audit actor preservation:
    Verify that deleting a User referenced by LeadActivity.actor_id preserves
    the activity record and sets actor_id to NULL due to ondelete='SET NULL'.
    """
    org = Organization(name="AIQM Audit", slug="aiqm-audit")
    owner = User(name="Lead Owner", email="owner.audit@aiqm.edu")
    actor = User(name="Departing Agent", email="departing.agent@aiqm.edu")
    db_session.add_all([org, owner, actor])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="AuditedStudent",
        phone_1="1231231234",
        status="Call Back",
    )
    db_session.add(lead)
    await db_session.commit()

    activity = LeadActivity(
        lead_id=lead.id,
        actor_id=actor.id,
        activity_type="CALL_LOG",
        description="Logged telephone conversation",
    )
    db_session.add(activity)
    await db_session.commit()
    activity_id = activity.id

    # Delete the actor user (departing agent)
    await db_session.delete(actor)
    await db_session.commit()

    # Expunge all cached objects in session so reload fetches updated foreign keys from DB
    db_session.expunge_all()

    # Verify the activity record was preserved and actor_id is now None
    res = await db_session.execute(select(LeadActivity).where(LeadActivity.id == activity_id))
    persisted_act = res.scalar_one()

    assert persisted_act is not None
    assert persisted_act.actor_id is None
    assert persisted_act.activity_type == "CALL_LOG"
    assert persisted_act.description == "Logged telephone conversation"


@pytest.mark.asyncio
async def test_lead_comment_persistence_and_constraints(db_session: AsyncSession):
    """LeadComment persists timestamps/content and rejects blank content."""
    org = Organization(name="AIQM Comments", slug="aiqm-comments")
    owner = User(name="Comment Owner", email="comment.owner@aiqm.edu")
    db_session.add_all([org, owner])
    await db_session.commit()

    assert owner.token_version == 1

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="CommentLead",
        phone_1="9876543210",
    )
    db_session.add(lead)
    await db_session.commit()

    comment = LeadComment(
        lead_id=lead.id,
        author_id=owner.id,
        content="Called prospect, asked to follow up Friday.",
    )
    db_session.add(comment)
    await db_session.commit()

    assert comment.id is not None
    assert isinstance(comment.id, uuid.UUID)
    assert comment.created_at is not None
    assert comment.updated_at is not None

    blank_comment = LeadComment(
        lead_id=lead.id,
        author_id=owner.id,
        content="   ",
    )
    db_session.add(blank_comment)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_lead_comment_author_set_null_and_lead_cascade_delete(db_session: AsyncSession):
    """Deleting author sets author_id=NULL; deleting lead cascades comments."""
    org = Organization(name="AIQM Cascade", slug="aiqm-cascade-c")
    owner = User(name="Owner", email="c.owner@aiqm.edu")
    author = User(name="Departing Author", email="c.author@aiqm.edu")
    db_session.add_all([org, owner, author])
    await db_session.commit()

    lead = Lead(
        organization_id=org.id,
        owner_id=owner.id,
        first_name="Student",
        phone_1="9988776655",
    )
    db_session.add(lead)
    await db_session.commit()

    comment = LeadComment(
        lead_id=lead.id,
        author_id=author.id,
        content="Follow-up note before leaving",
    )
    db_session.add(comment)
    await db_session.commit()
    comment_id = comment.id
    lead_id = lead.id

    await db_session.delete(author)
    await db_session.commit()
    db_session.expunge_all()

    res = await db_session.execute(select(LeadComment).where(LeadComment.id == comment_id))
    kept = res.scalar_one()
    assert kept.author_id is None
    assert kept.content == "Follow-up note before leaving"

    lead_obj = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    await db_session.delete(lead_obj)
    await db_session.commit()
    db_session.expunge_all()

    res_after = await db_session.execute(select(LeadComment).where(LeadComment.id == comment_id))
    assert res_after.scalar_one_or_none() is None

