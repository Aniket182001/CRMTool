"""Pydantic schemas for Organization endpoints."""
import uuid
from pydantic import BaseModel, ConfigDict


class OrganizationMemberItemResponse(BaseModel):
    """Minimal active member directory item for UI pickers.

    Deliberately exposes only user_id and display name (no email or role).
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    name: str
