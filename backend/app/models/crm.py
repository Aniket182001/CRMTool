"""Database models for TrackEdge ERP."""
from datetime import datetime, timezone
import enum
import uuid
from typing import Optional, List, Dict, Any

from sqlalchemy import (
    String,
    Text,
    Boolean,
    Integer,
    Numeric,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    JSON,
    false,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator, CHAR

from app.core.database import Base


# Cross-database GUID type support (UUID on Postgres, CHAR(36) on SQLite)
class GUID(TypeDecorator):
    """Platform-independent GUID/UUID type.
    Uses PostgreSQL's native UUID type, otherwise uses CHAR(36).
    """
    impl = CHAR
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PG_UUID(as_uuid=True))
        else:
            return dialect.type_descriptor(CHAR(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return value
        if not isinstance(value, uuid.UUID):
            try:
                value = uuid.UUID(str(value))
            except (ValueError, AttributeError) as e:
                raise ValueError(f"Invalid UUID value: {value}") from e

        if dialect.name == "postgresql":
            return value
        else:
            return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return value
        if not isinstance(value, uuid.UUID):
            return uuid.UUID(str(value))
        return value


# Cross-database JSON type support (JSONB on Postgres, JSON on SQLite)
class CompatibleJSON(TypeDecorator):
    """Platform-independent JSON type.
    Uses PostgreSQL's JSONB for indexing/query efficiency, otherwise standard JSON.
    """
    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        else:
            return dialect.type_descriptor(JSON())


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class OrgRole(str, enum.Enum):
    """Organization membership roles."""
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class MembershipStatus(str, enum.Enum):
    """Organization membership status."""
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class LeadPermission(str, enum.Enum):
    """Explicit lead access permissions."""
    VIEW = "VIEW"
    EDIT = "EDIT"


class LeadPaymentStatus(str, enum.Enum):
    """Payment completion status for a lead."""
    FULL = "FULL"
    PARTIAL = "PARTIAL"


class Organization(Base):
    """Internal single-system configuration record for one TrackEdge ERP installation."""
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    singleton_key: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False, unique=True
    )
    icon_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint("singleton_key = 1", name="ck_organizations_singleton_key"),
    )

    # Relationships
    memberships: Mapped[List["OrganizationMembership"]] = relationship(
        "OrganizationMembership", back_populates="organization", cascade="all, delete-orphan"
    )
    leads: Mapped[List["Lead"]] = relationship(
        "Lead", back_populates="organization", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Organization id={self.id} slug={self.slug}>"


class User(Base):
    """User account entity across the system."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    notification_sound_muted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    memberships: Mapped[List["OrganizationMembership"]] = relationship(
        "OrganizationMembership", back_populates="user", cascade="all, delete-orphan"
    )
    owned_leads: Mapped[List["Lead"]] = relationship(
        "Lead", back_populates="owner", foreign_keys="[Lead.owner_id]"
    )
    granted_accesses: Mapped[List["LeadAccess"]] = relationship(
        "LeadAccess", back_populates="user", foreign_keys="[LeadAccess.user_id]", cascade="all, delete-orphan"
    )
    message_templates: Mapped[List["UserMessageTemplate"]] = relationship(
        "UserMessageTemplate", back_populates="user", cascade="all, delete-orphan"
    )
    email_lists: Mapped[List["UserEmailList"]] = relationship(
        "UserEmailList", back_populates="user", cascade="all, delete-orphan"
    )
    notifications: Mapped[List["UserNotification"]] = relationship(
        "UserNotification",
        back_populates="user",
        foreign_keys="[UserNotification.user_id]",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email}>"


class OrganizationMembership(Base):
    """Associates a User with an Organization and assigns an organizational role."""
    __tablename__ = "organization_memberships"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(
        String(20), default=OrgRole.MEMBER.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default=MembershipStatus.ACTIVE.value, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="memberships")
    user: Mapped["User"] = relationship("User", back_populates="memberships")

    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_membership_org_user"),
        Index("ix_org_membership_role", "organization_id", "role"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<OrgMembership org={self.organization_id} user={self.user_id} role={self.role}>"


class Lead(Base):
    """Central Lead entity scoped to an organization."""
    __tablename__ = "leads"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    lead_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Core student / contact details
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    phone_1: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    phone_2: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)

    # Occupation, profile & service context
    occupation: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    company_institute: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    course: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    specialization: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    degree_field: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    role: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    service_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    service_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    source_project: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Geographic / address details
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ERP operational workflow state
    status: Mapped[str] = mapped_column(String(50), default="New Leads", nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    next_follow_up: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    archived_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None, index=True
    )

    # Admin payment tracking
    payment_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    payment_paid_amount: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 2, asdecimal=False), nullable=True
    )
    payment_remaining_amount: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 2, asdecimal=False), nullable=True
    )
    payment_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="leads")
    owner: Mapped["User"] = relationship("User", foreign_keys=[owner_id], back_populates="owned_leads")
    creator: Mapped[Optional["User"]] = relationship("User", foreign_keys=[created_by_id])
    updater: Mapped[Optional["User"]] = relationship("User", foreign_keys=[updated_by_id])
    access_grants: Mapped[List["LeadAccess"]] = relationship(
        "LeadAccess", back_populates="lead", cascade="all, delete-orphan"
    )
    activities: Mapped[List["LeadActivity"]] = relationship(
        "LeadActivity", back_populates="lead", cascade="all, delete-orphan"
    )
    comments: Mapped[List["LeadComment"]] = relationship(
        "LeadComment", back_populates="lead", cascade="all, delete-orphan"
    )
    services: Mapped[List["LeadService"]] = relationship(
        "LeadService", back_populates="lead", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "lead_code", name="uq_leads_org_lead_code"),
        Index("ix_leads_org_status", "organization_id", "status"),
        Index("ix_leads_org_owner", "organization_id", "owner_id"),
        Index("ix_leads_org_followup", "organization_id", "next_follow_up"),
        Index("ix_leads_org_archived", "organization_id", "archived_at"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<Lead id={self.id} org={self.organization_id} status={self.status}>"


class LeadAccess(Base):
    """Explicit access permissions granted to users for a specific lead."""
    __tablename__ = "lead_access"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission: Mapped[str] = mapped_column(
        String(20), default=LeadPermission.VIEW.value, nullable=False
    )
    granted_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    # Relationships
    lead: Mapped["Lead"] = relationship("Lead", back_populates="access_grants")
    user: Mapped["User"] = relationship("User", foreign_keys=[user_id], back_populates="granted_accesses")
    granted_by: Mapped[Optional["User"]] = relationship("User", foreign_keys=[granted_by_id])

    __table_args__ = (
        UniqueConstraint("lead_id", "user_id", name="uq_lead_access_lead_user"),
        Index("ix_lead_access_user_permission", "user_id", "permission"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<LeadAccess lead={self.lead_id} user={self.user_id} perm={self.permission}>"


class LeadActivity(Base):
    """Audit log and timeline history of activities and events for a lead."""
    __tablename__ = "lead_activities"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    activity_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    activity_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        CompatibleJSON(), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )

    # Relationships
    lead: Mapped["Lead"] = relationship("Lead", back_populates="activities")
    actor: Mapped[Optional["User"]] = relationship("User")

    __table_args__ = (
        Index("ix_lead_activities_lead_created", "lead_id", "created_at"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<LeadActivity id={self.id} lead={self.lead_id} type={self.activity_type}>"


class LeadComment(Base):
    """Chronological user comments posted on a lead."""
    __tablename__ = "lead_comments"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    lead: Mapped["Lead"] = relationship("Lead", back_populates="comments")
    author: Mapped[Optional["User"]] = relationship("User")

    __table_args__ = (
        CheckConstraint("length(trim(content)) > 0", name="ck_lead_comments_content_nonempty"),
        Index("ix_lead_comments_lead_created_id", "lead_id", "created_at", "id"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<LeadComment id={self.id} lead={self.lead_id}>"


class LeadService(Base):
    """Tracks all services, courses, or products assigned to a lead over time."""
    __tablename__ = "lead_services"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    service_name: Mapped[str] = mapped_column(String(120), nullable=False)
    added_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    # Relationships
    lead: Mapped["Lead"] = relationship("Lead", back_populates="services")
    added_by: Mapped[Optional["User"]] = relationship("User")

    __table_args__ = (
        CheckConstraint("length(trim(service_name)) > 0", name="ck_lead_services_name_nonempty"),
        Index("ix_lead_services_lead_created", "lead_id", "created_at", "id"),
        Index("ix_lead_services_org_name", "organization_id", "service_name"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<LeadService id={self.id} lead={self.lead_id} service={self.service_name}>"


class Course(Base):
    """Shared system-wide Training course catalogue."""
    __tablename__ = "courses"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    created_by: Mapped[Optional["User"]] = relationship("User")

    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="ck_courses_name_nonempty"),
        UniqueConstraint("organization_id", "normalized_name", name="uq_courses_org_normalized_name"),
        Index("ix_courses_org_name", "organization_id", "name"),
    )

    def __repr__(self) -> str:
        return f"<Course id={self.id} name={self.name}>"


class UserMessageTemplate(Base):
    """Per-user reusable message templates for WhatsApp and Email."""
    __tablename__ = "user_message_templates"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    subject: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="message_templates")

    __table_args__ = (
        CheckConstraint("channel IN ('whatsapp', 'email')", name="ck_user_message_templates_channel"),
        CheckConstraint("length(trim(name)) > 0", name="ck_user_message_templates_name_nonempty"),
        CheckConstraint("length(trim(body)) > 0", name="ck_user_message_templates_body_nonempty"),
        Index("ix_user_templates_user_channel_updated", "user_id", "channel", "updated_at"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<UserMessageTemplate id={self.id} user={self.user_id} channel={self.channel} name={self.name}>"


class UserEmailList(Base):
    """Per-user saved email recipient lists for bulk Outlook messaging."""
    __tablename__ = "user_email_lists"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    emails: Mapped[List[str]] = mapped_column(CompatibleJSON(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="email_lists")

    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="ck_user_email_lists_name_nonempty"),
        Index("ix_user_email_lists_user_updated", "user_id", "updated_at"),
    )

    @property
    def payment_total_amount(self) -> Optional[float]:
        """Computed total fee when paid or positive remaining amount has been recorded."""
        if self.payment_paid_amount is not None:
            return round(
                float(self.payment_paid_amount) + float(self.payment_remaining_amount or 0),
                2,
            )
        if self.payment_remaining_amount is not None and float(self.payment_remaining_amount) > 0:
            return round(float(self.payment_remaining_amount), 2)
        return None

    def __repr__(self) -> str:
        return f"<UserEmailList id={self.id} user={self.user_id} name={self.name}>"


class UserNotification(Base):
    """Per-user notification log entry with deduplication support."""
    __tablename__ = "user_notifications"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    lead_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped["User"] = relationship(
        "User", foreign_keys=[user_id], back_populates="notifications"
    )
    actor: Mapped[Optional["User"]] = relationship("User", foreign_keys=[actor_id])
    lead: Mapped[Optional["Lead"]] = relationship("Lead")

    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_user_notifications_user_dedupe"),
        Index("ix_user_notifications_user_created", "user_id", "created_at", "id"),
        Index("ix_user_notifications_user_unread", "user_id", "is_read"),
    )

    def __repr__(self) -> str:
        return f"<UserNotification id={self.id} user={self.user_id} type={self.event_type}>"
