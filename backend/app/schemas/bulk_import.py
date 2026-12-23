"""Pydantic schemas for admin-only Bulk Add Leads Excel import workflow."""
import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.crm import LeadPermission


class BulkLeadParsedRowResponse(BaseModel):
    """Validated preview representation of a single row from an uploaded Excel workbook."""

    row_number: int
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    phone_1: Optional[str] = None
    phone_2: Optional[str] = None
    email: Optional[str] = None
    occupation: Optional[str] = None
    degree_field: Optional[str] = None
    company_institute: Optional[str] = None
    role: Optional[str] = None
    service_type: Optional[str] = None
    course: Optional[str] = None
    service_name: Optional[str] = None
    source_project: Optional[str] = None
    status: str = "New Leads"
    next_follow_up: Optional[datetime] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    notes: Optional[str] = None
    suggested_owner_id: Optional[uuid.UUID] = None
    suggested_owner_email: Optional[str] = None
    is_valid: bool
    errors: List[str] = Field(default_factory=list)


class BulkImportPreviewResponse(BaseModel):
    """Summary and row-level validation output after inspecting an uploaded .xlsx file."""

    filename: str
    total_rows: int
    valid_count: int
    error_count: int
    can_import: bool
    policy_note: str
    rows: List[BulkLeadParsedRowResponse]


class BulkLeadShareGrantInput(BaseModel):
    """Shared EDIT or VIEW grant requested for a single imported lead."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    permission: LeadPermission


class BulkLeadCommitItemRequest(BaseModel):
    """Single reviewed lead row submitted by an admin for atomic bulk creation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    row_number: int = Field(..., ge=2)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    phone_1: str = Field(..., max_length=30)
    phone_2: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=255)
    occupation: Optional[str] = Field(None, max_length=50)
    degree_field: Optional[str] = Field(None, max_length=200)
    company_institute: Optional[str] = Field(None, max_length=255)
    role: Optional[str] = Field(None, max_length=120)
    service_type: Optional[str] = Field(None, max_length=120)
    course: Optional[str] = Field(None, max_length=100)
    service_name: Optional[str] = Field(None, max_length=120)
    source_project: Optional[str] = Field(None, max_length=100)
    status: str = Field("New Leads", max_length=50)
    next_follow_up: Optional[datetime] = None
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = Field(None, max_length=2000)
    postal_code: Optional[str] = Field(None, max_length=20)
    notes: Optional[str] = Field(None, max_length=5000)
    owner_id: uuid.UUID
    shared_access: List[BulkLeadShareGrantInput] = Field(default_factory=list)


class BulkImportCommitRequest(BaseModel):
    """Atomic bulk commit payload submitted after reviewing uploaded leads."""

    model_config = ConfigDict(extra="forbid")

    rows: List[BulkLeadCommitItemRequest] = Field(..., min_length=1, max_length=500)


class BulkImportedLeadSummary(BaseModel):
    """Summary of an individual lead created during bulk import."""

    id: uuid.UUID
    lead_code: Optional[str] = None
    full_name: str
    owner_id: uuid.UUID
    owner_name: str
    shared_count: int


class BulkImportCommitResponse(BaseModel):
    """Result summary after committing a bulk lead import batch."""

    imported_count: int
    leads: List[BulkImportedLeadSummary]


class BulkActiveUserOption(BaseModel):
    """Active user record returned for admin assignment/sharing inside Bulk Add Leads."""

    user_id: uuid.UUID
    name: str
    email: str
    role: Literal["ADMIN", "MEMBER"]
