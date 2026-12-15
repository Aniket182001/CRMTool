"""Pydantic schemas for CRM Dashboard Metrics."""
import uuid
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict


class LeadTotals(BaseModel):
    """Aggregate totals for active leads visible to the user."""
    model_config = ConfigDict(from_attributes=True)

    total_active: int
    by_status: Dict[str, int]
    status_breakdown: Dict[str, int]
    created_last_7_days: int
    created_last_30_days: int


class FollowUpMetrics(BaseModel):
    """Aggregate metrics for lead follow-up scheduling."""
    model_config = ConfigDict(from_attributes=True)

    upcoming: int
    overdue: int
    unscheduled: int
    upcoming_follow_ups: int
    overdue_follow_ups: int
    unscheduled_follow_ups: int


class OwnerLeadMetric(BaseModel):
    """Lead count for an active organization member."""
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    name: str
    email: str
    lead_count: int
    user_name: str
    user_email: str


class DashboardMetricsResponse(BaseModel):
    """Organization dashboard metrics response payload."""
    model_config = ConfigDict(from_attributes=True)

    organization_id: uuid.UUID
    lead_totals: LeadTotals
    follow_up_metrics: FollowUpMetrics
    user_owned_leads: int
    owner_breakdown: Optional[List[OwnerLeadMetric]] = None
