"""Pydantic schemas for Organization directory and Admin user management endpoints."""
import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class OrganizationMemberItemResponse(BaseModel):
    """Minimal active member directory item for UI pickers.

    Deliberately exposes only user_id and display name (no email or role).
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    name: str


class OrganizationUserAdminResponse(BaseModel):
    """Organization-scoped user record exposed exclusively to organization ADMINs."""

    user_id: uuid.UUID
    name: str
    email: str
    role: Literal["ADMIN", "MEMBER"]
    membership_status: Literal["ACTIVE", "SUSPENDED"]
    is_active: bool
    owned_leads_count: int
    has_other_organizations: bool
    created_at: datetime


class OrganizationUserCreateRequest(BaseModel):
    """Payload for an organization ADMIN to add a user to the organization."""

    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["ADMIN", "MEMBER"] = "MEMBER"

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned


class OrganizationUserUpdateRequest(BaseModel):
    """Payload for an organization ADMIN to update a user's details, role, status, or password."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    role: Optional[Literal["ADMIN", "MEMBER"]] = None
    membership_status: Optional[Literal["ACTIVE", "SUSPENDED"]] = None
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned


class OrganizationUserDeleteResponse(BaseModel):
    """Result summary after deleting or removing a user from an organization."""

    deleted_user_id: uuid.UUID
    action: Literal["deleted_user", "removed_from_organization"]
    reassigned_leads_count: int = 0
