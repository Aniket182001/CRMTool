"""Pydantic schemas for admin-only TrackEdge ERP lead data export."""
import uuid
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.lead import LeadStatus

ExportFormat = Literal["csv", "xlsx", "json", "pdf"]
ExportMode = Literal["all", "custom"]


class ExportFieldDescriptor(BaseModel):
    """Metadata describing one exportable scalar field or related record set."""

    key: str
    label: str
    category_key: str
    is_related: bool = False
    description: Optional[str] = None


class ExportCategoryDescriptor(BaseModel):
    """Logical grouping of exportable fields and related records."""

    key: str
    label: str
    description: str
    fields: List[ExportFieldDescriptor]


class ExportOwnerOption(BaseModel):
    """System user option for filtering exports by lead owner."""

    user_id: uuid.UUID
    name: str
    email: str
    is_active: bool


class ExportMetadataResponse(BaseModel):
    """Live export filter match count, active filters, owners, and available field catalog."""

    matching_count: int
    active_filters: List[str]
    formats: List[ExportFormat]
    owners: List[ExportOwnerOption]
    categories: List[ExportCategoryDescriptor]


class LeadExportRequest(BaseModel):
    """Admin export request specifying format, server-side filters, and field scope."""

    model_config = ConfigDict(extra="forbid")

    format: ExportFormat
    mode: ExportMode = "all"
    fields: List[str] = Field(default_factory=list)
    status: Optional[LeadStatus] = None
    owner_id: Optional[uuid.UUID] = None
    include_archived: bool = False

    @model_validator(mode="after")
    def validate_custom_fields(self) -> "LeadExportRequest":
        if self.mode == "custom" and len(self.fields) == 0:
            raise ValueError("Select at least one field or category when using custom field export.")
        return self
