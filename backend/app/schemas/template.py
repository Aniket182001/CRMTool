"""Pydantic schemas and validation for per-user WhatsApp and Email message templates."""
import enum
import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TemplateChannel(str, enum.Enum):
    """Supported messaging channels for per-user templates."""
    WHATSAPP = "whatsapp"
    EMAIL = "email"


def _require_non_blank(value: str, field_label: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{field_label} cannot be empty or whitespace only.")
    return value.strip()


def _normalize_optional_subject(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class MessageTemplateCreate(BaseModel):
    """Request payload for creating a per-user message template."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: TemplateChannel
    name: str = Field(..., min_length=1, max_length=120)
    subject: Optional[str] = Field(None, max_length=255)
    body: str = Field(..., min_length=1, max_length=20000)

    @field_validator("name", mode="after")
    @classmethod
    def validate_name_not_blank(cls, v: str) -> str:
        return _require_non_blank(v, "Template name")

    @field_validator("body", mode="after")
    @classmethod
    def validate_body_not_blank(cls, v: str) -> str:
        return _require_non_blank(v, "Template body")

    @field_validator("subject", mode="after")
    @classmethod
    def normalize_subject(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_optional_subject(v)

    @model_validator(mode="after")
    def clear_subject_for_whatsapp(self) -> "MessageTemplateCreate":
        if self.channel == TemplateChannel.WHATSAPP:
            self.subject = None
        return self


class MessageTemplateUpdate(BaseModel):
    """Request payload for updating an existing per-user message template."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: Optional[TemplateChannel] = None
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, min_length=1, max_length=20000)

    @field_validator("channel", mode="after")
    @classmethod
    def validate_channel_not_null(cls, v: Optional[TemplateChannel]) -> Optional[TemplateChannel]:
        if v is None:
            raise ValueError("Template channel cannot be null.")
        return v

    @field_validator("name", mode="after")
    @classmethod
    def validate_name_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("Template name cannot be null.")
        return _require_non_blank(v, "Template name")

    @field_validator("body", mode="after")
    @classmethod
    def validate_body_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            raise ValueError("Template body cannot be null.")
        return _require_non_blank(v, "Template body")

    @field_validator("subject", mode="after")
    @classmethod
    def normalize_subject(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_optional_subject(v)

    @model_validator(mode="after")
    def clear_subject_for_whatsapp(self) -> "MessageTemplateUpdate":
        if self.channel == TemplateChannel.WHATSAPP:
            self.subject = None
        return self


class MessageTemplateResponse(BaseModel):
    """Public representation of a per-user message template."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    channel: TemplateChannel
    name: str
    subject: Optional[str] = None
    body: str
    created_at: datetime
    updated_at: datetime


class MessageTemplateListResponse(BaseModel):
    """List representation of a user's message templates."""
    items: List[MessageTemplateResponse]
    total: int


class MessageTemplateDeleteResponse(BaseModel):
    """Response payload for deleting a message template."""
    message: str = "Template deleted successfully"
    id: uuid.UUID
