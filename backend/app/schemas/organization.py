"""Pydantic schemas for single-system user directory, admin user management, and system icon endpoints."""
import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_image_data_url
from app.schemas.lead import validate_phone_number


class OrganizationMemberItemResponse(BaseModel):
    """Minimal active system user directory item for UI pickers.

    Deliberately exposes only user_id and display name (no email or role).
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    name: str


class OrganizationUserAdminResponse(BaseModel):
    """System user record exposed exclusively to admins of the system."""

    user_id: uuid.UUID
    name: str
    email: str
    phone: Optional[str] = None
    role: Literal["ADMIN", "MEMBER"]
    membership_status: Literal["ACTIVE", "SUSPENDED"]
    is_active: bool
    owned_leads_count: int
    created_at: datetime


class OrganizationUserCreateRequest(BaseModel):
    """Payload for a system admin to add a user."""

    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=30)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["ADMIN", "MEMBER"] = "MEMBER"

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return validate_phone_number(value)


class OrganizationUserUpdateRequest(BaseModel):
    """Payload for a system admin to update a user's details, role, status, or password."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=30)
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

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        return validate_phone_number(value)


class OrganizationUserDeleteResponse(BaseModel):
    """Result summary after deleting a user from the system."""

    deleted_user_id: uuid.UUID
    action: Literal["deleted_user"]
    reassigned_leads_count: int = 0


class OrganizationIconUpdateRequest(BaseModel):
    """System-admin-only payload to set or clear the default system profile icon."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    icon_url: Optional[str] = Field(default=None, max_length=750000)

    @field_validator("icon_url", mode="after")
    @classmethod
    def validate_icon(cls, value: Optional[str]) -> Optional[str]:
        return validate_image_data_url(value)


class OrganizationIconResponse(BaseModel):
    """Response after updating the default system profile icon."""

    icon_url: Optional[str] = None
