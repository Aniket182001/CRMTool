"""Pydantic schemas and validation for TrackEdge Lead entity."""
import enum
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.crm import LeadPaymentStatus, LeadPermission


class LeadStatus(str, enum.Enum):
    """Supported operational workflow statuses for Leads."""
    NEW_LEADS = "New Leads"
    CALL_BACK = "Call Back"
    INTERESTED = "Interested"
    PROSPECTS = "Prospects"
    ENROLLED = "Enrolled"
    NOT_INTERESTED = "Not Interested"
    WRONG_NUMBER = "Wrong Number"


class LeadOccupation(str, enum.Enum):
    """Standardized occupation profiles for Leads."""
    STUDENT = "Student"
    WORKING_PROFESSIONAL = "Working Professional"
    SELF_EMPLOYED = "Self-Employed"
    HOUSEWIFE = "Housewife"
    UNEMPLOYED = "Unemployed"


class FollowUpStatus(str, enum.Enum):
    """Supported query filter states for lead follow-up scheduling."""
    ALL = "all"
    UPCOMING = "upcoming"
    OVERDUE = "overdue"


def validate_phone_number(value: str) -> str:
    """Validate phone number format flexibly without assuming a single country format.

    Allows digits, spaces, hyphens, parentheses, dots, and optional leading +.
    Requires between 5 and 30 characters and at least 5 digits.
    """
    cleaned = value.strip()
    if not (5 <= len(cleaned) <= 30):
        raise ValueError("Phone number must be between 5 and 30 characters.")
    if not re.match(r"^\+?[\d\s\-().]{5,30}$", cleaned):
        raise ValueError("Phone number contains invalid characters.")
    digit_count = sum(c.isdigit() for c in cleaned)
    if digit_count < 5:
        raise ValueError("Phone number must contain at least 5 digits.")
    return cleaned


def _round_optional_money(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 2)


def _validate_payment_fields(
    payment_status: Optional[LeadPaymentStatus],
    paid_amount: Optional[float],
    remaining_amount: Optional[float],
) -> tuple[Optional[LeadPaymentStatus], Optional[float], Optional[float]]:
    paid = _round_optional_money(paid_amount)
    remaining = _round_optional_money(remaining_amount)
    if payment_status == LeadPaymentStatus.FULL:
        if remaining is not None and remaining > 0:
            raise ValueError("Remaining amount must be 0 when payment is 100% complete.")
        remaining = 0.0
    elif payment_status == LeadPaymentStatus.PARTIAL:
        if remaining is None or remaining <= 0:
            raise ValueError("Remaining amount must be greater than 0 when payment has an amount left.")
        if paid is None:
            paid = 0.0
    return payment_status, paid, remaining


# ---------------------------------------------------------------------------
# Request Schemas (Strict: extra fields forbidden)
# ---------------------------------------------------------------------------

class LeadCreate(BaseModel):
    """Schema for creating a new Lead.

    Excludes server-managed fields (id, organization_id, audit fields, timestamps).
    Optional owner_id can be specified by organization administrators.
    Unknown fields are forbidden to prevent client errors.
    """
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    owner_id: Optional[uuid.UUID] = None

    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    phone_1: str = Field(..., max_length=30)
    phone_2: Optional[str] = Field(None, max_length=30)
    email: Optional[EmailStr] = None

    occupation: Optional[LeadOccupation] = None
    company_institute: Optional[str] = Field(None, max_length=255)
    course: Optional[str] = Field(None, max_length=100)
    specialization: Optional[str] = Field(None, max_length=100)
    degree_field: Optional[str] = Field(None, max_length=200)
    role: Optional[str] = Field(None, max_length=120)
    service_type: Optional[str] = Field(None, max_length=120)
    service_name: Optional[str] = Field(None, max_length=120)
    source_project: Optional[str] = Field(None, max_length=100)

    country: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    postal_code: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=2000)

    status: LeadStatus = LeadStatus.NEW_LEADS
    notes: Optional[str] = Field(None, max_length=5000)
    next_follow_up: Optional[datetime] = None
    payment_status: Optional[LeadPaymentStatus] = None
    payment_paid_amount: Optional[float] = Field(None, ge=0, le=9999999999.99)
    payment_remaining_amount: Optional[float] = Field(None, ge=0, le=9999999999.99)

    @field_validator("first_name", mode="after")
    @classmethod
    def validate_first_name(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("First name cannot be empty or whitespace only.")
        return v.strip()

    @field_validator("phone_1", mode="after")
    @classmethod
    def validate_phone_1(cls, v: str) -> str:
        return validate_phone_number(v)

    @field_validator("phone_2", mode="after")
    @classmethod
    def validate_phone_2(cls, v: Optional[str]) -> Optional[str]:
        if not v or not v.strip():
            return None
        return validate_phone_number(v)

    @field_validator("occupation", mode="before")
    @classmethod
    def normalize_occupation(cls, v: Any) -> Any:
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("role", "service_type", "service_name", "degree_field", "source_project", mode="after")
    @classmethod
    def normalize_optional_profile_text(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            return None
        return v

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, v: Optional[EmailStr]) -> Optional[str]:
        if v:
            return str(v).lower().strip()
        return None

    @field_validator("next_follow_up", mode="after")
    @classmethod
    def ensure_timezone_aware(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is not None:
            if v.tzinfo is None or v.tzinfo.utcoffset(v) is None:
                raise ValueError("Datetime must be timezone-aware (e.g. ISO 8601 with timezone offset).")
            return v.astimezone(timezone.utc)
        return v

    @model_validator(mode="after")
    def validate_payment_details(self) -> "LeadCreate":
        if (
            self.payment_status is None
            and self.payment_paid_amount is None
            and self.payment_remaining_amount is None
        ):
            return self
        p_status, paid, remaining = _validate_payment_fields(
            self.payment_status,
            self.payment_paid_amount,
            self.payment_remaining_amount,
        )
        self.payment_status = p_status
        if paid is not None:
            self.payment_paid_amount = paid
        if remaining is not None:
            self.payment_remaining_amount = remaining
        return self


class LeadUpdate(BaseModel):
    """Schema for updating an existing Lead.

    All fields are optional. Unknown fields are forbidden.
    Non-nullable fields (first_name, phone_1, status) cannot be set to null.
    """
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    phone_1: Optional[str] = Field(None, max_length=30)
    phone_2: Optional[str] = Field(None, max_length=30)
    email: Optional[EmailStr] = None

    occupation: Optional[LeadOccupation] = None
    company_institute: Optional[str] = Field(None, max_length=255)
    course: Optional[str] = Field(None, max_length=100)
    specialization: Optional[str] = Field(None, max_length=100)
    degree_field: Optional[str] = Field(None, max_length=200)
    role: Optional[str] = Field(None, max_length=120)
    service_type: Optional[str] = Field(None, max_length=120)
    service_name: Optional[str] = Field(None, max_length=120)
    source_project: Optional[str] = Field(None, max_length=100)

    country: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    postal_code: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=2000)

    status: Optional[LeadStatus] = None
    notes: Optional[str] = Field(None, max_length=5000)
    next_follow_up: Optional[datetime] = None
    payment_status: Optional[LeadPaymentStatus] = None
    payment_paid_amount: Optional[float] = Field(None, ge=0, le=9999999999.99)
    payment_remaining_amount: Optional[float] = Field(None, ge=0, le=9999999999.99)

    @field_validator("first_name", mode="after")
    @classmethod
    def validate_first_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("First name cannot be null.")
        if not v.strip():
            raise ValueError("First name cannot be empty or whitespace only.")
        return v.strip()

    @field_validator("phone_1", mode="after")
    @classmethod
    def validate_phone_1(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("Phone 1 cannot be null.")
        return validate_phone_number(v)

    @field_validator("status", mode="after")
    @classmethod
    def validate_status(cls, v: Optional[LeadStatus]) -> Optional[LeadStatus]:
        if v is None:
            raise ValueError("Status cannot be null.")
        return v

    @field_validator("phone_2", mode="after")
    @classmethod
    def validate_phone_2(cls, v: Optional[str]) -> Optional[str]:
        if not v or not v.strip():
            return None
        return validate_phone_number(v)

    @field_validator("occupation", mode="before")
    @classmethod
    def normalize_occupation(cls, v: Any) -> Any:
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("role", "service_type", "service_name", "degree_field", "source_project", mode="after")
    @classmethod
    def normalize_optional_profile_text(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            return None
        return v

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, v: Optional[EmailStr]) -> Optional[str]:
        if v:
            return str(v).lower().strip()
        return None

    @field_validator("next_follow_up", mode="after")
    @classmethod
    def ensure_timezone_aware(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is not None:
            if v.tzinfo is None or v.tzinfo.utcoffset(v) is None:
                raise ValueError("Datetime must be timezone-aware (e.g. ISO 8601 with timezone offset).")
            return v.astimezone(timezone.utc)
        return v

    @model_validator(mode="after")
    def validate_payment_details(self) -> "LeadUpdate":
        if (
            self.payment_status is None
            and self.payment_paid_amount is None
            and self.payment_remaining_amount is None
        ):
            return self
        p_status, paid, remaining = _validate_payment_fields(
            self.payment_status,
            self.payment_paid_amount,
            self.payment_remaining_amount,
        )
        if p_status is not None:
            self.payment_status = p_status
        if paid is not None:
            self.payment_paid_amount = paid
        if remaining is not None:
            self.payment_remaining_amount = remaining
        return self


# ---------------------------------------------------------------------------
# Response Schemas (from_attributes enabled for ORM mapping)
# ---------------------------------------------------------------------------

class LeadResponse(BaseModel):
    """Public representation of a Lead entity."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_code: Optional[str] = None
    organization_id: uuid.UUID
    owner_id: uuid.UUID
    created_by_id: Optional[uuid.UUID] = None
    updated_by_id: Optional[uuid.UUID] = None

    first_name: str
    last_name: Optional[str] = None
    phone_1: str
    phone_2: Optional[str] = None
    email: Optional[str] = None

    occupation: Optional[str] = None
    company_institute: Optional[str] = None
    course: Optional[str] = None
    specialization: Optional[str] = None
    degree_field: Optional[str] = None
    role: Optional[str] = None
    service_type: Optional[str] = None
    service_name: Optional[str] = None
    source_project: Optional[str] = None

    country: Optional[str] = None
    state: Optional[str] = None
    city: Optional[str] = None
    postal_code: Optional[str] = None
    address: Optional[str] = None

    status: str
    notes: Optional[str] = None
    next_follow_up: Optional[datetime] = None
    archived_at: Optional[datetime] = None

    payment_status: Optional[Literal["FULL", "PARTIAL"]] = None
    payment_paid_amount: Optional[float] = None
    payment_remaining_amount: Optional[float] = None
    payment_total_amount: Optional[float] = None
    payment_updated_at: Optional[datetime] = None

    created_at: datetime
    updated_at: datetime
    current_user_permission: Optional[Literal["ADMIN", "OWNER", "EDIT", "VIEW"]] = None


class LeadListResponse(BaseModel):
    """Paginated list representation of Leads."""
    model_config = ConfigDict(from_attributes=True)

    items: List[LeadResponse]
    total: int
    page: int
    page_size: int


class UniversalLeadSearchItem(BaseModel):
    """Privacy-preserving minimal projection for organization-wide Universal Search.

    Exposes ONLY lead_code, full_name, and the specific searched contact value:
    - matched_field='phone'   -> matched_value holds the matched phone (never email)
    - matched_field='email'   -> matched_value holds the email (never phone)
    - matched_field='lead_id' -> matched_value is None (never phone or email)
    """
    id: uuid.UUID
    lead_code: Optional[str] = None
    full_name: str
    owner_name: Optional[str] = None
    matched_field: Literal["phone", "email", "lead_id"]
    matched_value: Optional[str] = None
    is_archived: bool = False
    has_access: bool = False


class UniversalLeadSearchResponse(BaseModel):
    """Response wrapper for organization-wide Universal Search."""
    items: List[UniversalLeadSearchItem]
    query_type: Optional[Literal["phone", "email", "lead_id"]] = None
    too_broad: bool = False


# ---------------------------------------------------------------------------
# Phase 5 Schemas: Lead Sharing & Ownership Transfer
# ---------------------------------------------------------------------------

class LeadAccessItemResponse(BaseModel):
    """Public representation of an explicit LeadAccess grant."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str
    permission: str
    granted_at: datetime
    granted_by_id: Optional[uuid.UUID] = None


class LeadAccessGrantRequest(BaseModel):
    """Request payload for granting or updating explicit lead access."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    permission: LeadPermission = Field(..., description="Access permission: VIEW or EDIT")


class LeadAccessRevokeResponse(BaseModel):
    """Response payload for revoking lead access."""
    message: str = "Access grant revoked successfully"
    lead_id: uuid.UUID
    user_id: uuid.UUID


class LeadOwnerTransferRequest(BaseModel):
    """Request payload for transferring lead ownership."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    new_owner_id: uuid.UUID = Field(
        ...,
        description="UUID of the active organization member who will become the new owner",
    )


# ---------------------------------------------------------------------------
# Phase 8.2 Schemas: Lead Comments & Unified Activity Feed
# ---------------------------------------------------------------------------

class LeadCommentCreate(BaseModel):
    """Request payload for creating a chronological comment on a lead."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    content: str = Field(..., min_length=1, max_length=5000)

    @field_validator("content", mode="after")
    @classmethod
    def validate_content_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Comment content cannot be empty or whitespace only.")
        return v.strip()


class LeadTimelineItemResponse(BaseModel):
    """Unified timeline entry representing either a user comment or a system activity.

    Deliberately excludes actor email addresses to avoid unnecessary PII exposure.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: Literal["comment", "activity"]
    lead_id: uuid.UUID
    actor_id: Optional[uuid.UUID] = None
    actor_name: Optional[str] = None
    content: str
    activity_type: Optional[str] = None
    activity_metadata: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class LeadTimelineResponse(BaseModel):
    """Paginated unified chronological activity and comment feed for a lead."""
    model_config = ConfigDict(from_attributes=True)

    items: List[LeadTimelineItemResponse]
    total: int
    page: int
    page_size: int


class LeadServiceCreate(BaseModel):
    """Request payload for assigning a service, course, or product to a lead."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    service_name: str = Field(..., min_length=1, max_length=120)

    @field_validator("service_name", mode="after")
    @classmethod
    def validate_service_name_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Service or product name cannot be empty or whitespace only.")
        return v.strip()


class LeadServiceItemResponse(BaseModel):
    """Public representation of a service, course, or product owned by a lead."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    service_name: str
    added_by_id: Optional[uuid.UUID] = None
    added_by_name: Optional[str] = None
    created_at: datetime


class LeadServiceListResponse(BaseModel):
    """List representation of all services, courses, and products owned by a lead."""
    items: List[LeadServiceItemResponse]
    total: int


class LeadServiceDeleteResponse(BaseModel):
    """Response payload for removing a service or product from a lead."""
    message: str = "Service or product removed successfully"
    lead_id: uuid.UUID
    service_id: uuid.UUID


class CourseCreateRequest(BaseModel):
    """Request payload for adding a course to the shared system catalogue."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=100)

    @field_validator("name", mode="after")
    @classmethod
    def validate_course_name(cls, v: str) -> str:
        collapsed = " ".join(v.split())
        if not collapsed:
            raise ValueError("Course name cannot be empty or whitespace only.")
        return collapsed


class CourseItemResponse(BaseModel):
    """Public representation of a shared catalogue course."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
