"""Pydantic schemas and validation for per-user saved Email Lists."""
import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _require_non_blank_name(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("Email list name cannot be empty or whitespace only.")
    return value.strip()


def _deduplicate_emails(emails: List[EmailStr]) -> List[str]:
    """Normalize emails to lowercase/trimmed and deduplicate while preserving order."""
    seen: set[str] = set()
    result: List[str] = []
    for raw in emails:
        normalized = str(raw).strip().lower()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    if not result:
        raise ValueError("At least one valid email address is required.")
    return result


class EmailListCreate(BaseModel):
    """Request payload for creating a saved email recipient list."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    emails: List[EmailStr] = Field(..., min_length=1)

    @field_validator("name", mode="after")
    @classmethod
    def validate_name_not_blank(cls, v: str) -> str:
        return _require_non_blank_name(v)

    @field_validator("emails", mode="after")
    @classmethod
    def normalize_and_deduplicate_emails(cls, v: List[EmailStr]) -> List[str]:
        return _deduplicate_emails(v)


class EmailListUpdate(BaseModel):
    """Request payload for updating a saved email recipient list."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(None, min_length=1, max_length=120)
    emails: Optional[List[EmailStr]] = Field(None, min_length=1)

    @field_validator("name", mode="after")
    @classmethod
    def validate_name_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("Email list name cannot be null.")
        return _require_non_blank_name(v)

    @field_validator("emails", mode="after")
    @classmethod
    def normalize_and_deduplicate_emails(
        cls, v: Optional[List[EmailStr]]
    ) -> Optional[List[str]]:
        if v is None:
            raise ValueError("Emails list cannot be null.")
        return _deduplicate_emails(v)


class EmailListResponse(BaseModel):
    """Public representation of a user's saved email list."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    emails: List[str]
    created_at: datetime
    updated_at: datetime


class EmailListCollectionResponse(BaseModel):
    """Collection response for a user's saved email lists."""
    items: List[EmailListResponse]
    total: int


class EmailListDeleteResponse(BaseModel):
    """Response payload for deleting a saved email list."""
    message: str = "Email list deleted successfully"
    email_list_id: uuid.UUID
