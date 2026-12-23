"""Pydantic schemas for per-user in-app notifications and preferences."""
import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class NotificationItemResponse(BaseModel):
    """Single user notification entry returned in the notification log."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    title: str
    message: str
    lead_id: Optional[uuid.UUID] = None
    lead_code: Optional[str] = None
    actor_id: Optional[uuid.UUID] = None
    actor_name: Optional[str] = None
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated notification log and unread count for the authenticated user."""

    items: List[NotificationItemResponse]
    total: int
    unread_count: int
    sound_muted: bool


class NotificationReadResponse(BaseModel):
    """Updated notification item and refreshed unread badge count."""

    notification: NotificationItemResponse
    unread_count: int


class NotificationReadAllResponse(BaseModel):
    """Result summary after marking all notifications for the current user as read."""

    marked_count: int
    unread_count: int


class NotificationPreferencesUpdateRequest(BaseModel):
    """Update notification preferences for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    sound_muted: bool


class NotificationPreferencesResponse(BaseModel):
    """Current notification preferences for the authenticated user."""

    sound_muted: bool
