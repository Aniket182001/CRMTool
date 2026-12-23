"""Pydantic schemas for ERP Dashboard Metrics and Interactive Analytics."""
import uuid
from datetime import date
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    """Lead count for an active system user."""
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    name: str
    email: str
    lead_count: int
    user_name: str
    user_email: str


class DashboardMetricsResponse(BaseModel):
    """Single-system dashboard metrics response payload."""
    model_config = ConfigDict(from_attributes=True)

    lead_totals: LeadTotals
    follow_up_metrics: FollowUpMetrics
    user_owned_leads: int
    owner_breakdown: Optional[List[OwnerLeadMetric]] = None


# ---------------------------------------------------------------------------
# Phase 3 & 4 Interactive Analytics Schemas
# ---------------------------------------------------------------------------

DateRangePreset = Literal[
    "today",
    "yesterday",
    "last_7_days",
    "last_30_days",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "this_quarter",
    "this_year",
    "all_time",
    "custom",
]

TrendGranularity = Literal["daily", "weekly", "monthly", "yearly"]

FollowUpFilterOption = Literal["overdue", "due_today", "due_next_7_days", "upcoming", "unscheduled"]


class AnalyticsPeriodComparison(BaseModel):
    """Previous equivalent bounded-period cohort comparisons where historically valid."""
    comparison_available: bool
    reason: Optional[str] = None
    current_label: Optional[str] = None
    previous_label: Optional[str] = None
    leads_created_current: Optional[int] = None
    leads_created_previous: Optional[int] = None
    leads_created_delta_pct: Optional[float] = None
    enrolled_cohort_current: Optional[int] = None
    enrolled_cohort_previous: Optional[int] = None
    enrolled_cohort_delta_pct: Optional[float] = None


class AnalyticsOverviewKpis(BaseModel):
    """Core KPI values calculated strictly from permitted matching leads."""
    total_leads: int
    new_leads: int
    interested_leads: int
    prospects_leads: int
    enrolled_leads: int
    enrolment_rate: Optional[float] = None
    overdue_follow_ups: int
    due_today_follow_ups: int
    due_today_overdue_overlap: int
    leads_created_in_period: int
    unscheduled_follow_ups: int
    upcoming_follow_ups: int
    due_next_7_days_follow_ups: int
    period_comparison: AnalyticsPeriodComparison


class GrowthTrendPoint(BaseModel):
    """Time-series data point for Lead Growth & Recorded Enrolment Transitions."""
    bucket_key: str
    label: str
    leads_created: int
    recorded_enrolments: Optional[int] = None


class GrowthTrendSection(BaseModel):
    granularity: TrendGranularity
    date_basis: str
    series: List[GrowthTrendPoint]
    enrolment_series_available: bool
    enrolment_series_note: str


class AnalyticsBreakdownItem(BaseModel):
    """Unified breakdown row for status, source, course, and service analytics."""
    key: str
    label: str
    total_leads: int
    enrolled_leads: int
    enrolment_rate: Optional[float] = None
    pct_of_leads: Optional[float] = None


class CourseAndServiceAnalytics(BaseModel):
    service_types: List[AnalyticsBreakdownItem]
    most_enquired_courses: List[AnalyticsBreakdownItem]
    most_enrolled_courses: List[AnalyticsBreakdownItem]
    corporate_services: List[AnalyticsBreakdownItem]
    multi_course_total_exceeds_leads: bool
    multi_course_lead_count: int
    disclosure: str


class MutuallyExclusiveFollowUpBucket(BaseModel):
    key: Literal["overdue", "remaining_today", "future_upcoming", "unscheduled"]
    label: str
    count: int
    pct_of_leads: Optional[float] = None


class AttentionLeadItem(BaseModel):
    id: uuid.UUID
    lead_code: str
    full_name: str
    status: str
    owner_name: str
    phone_1: str
    next_follow_up: str
    bucket: Literal["overdue", "due_today"]
    current_user_permission: Literal["ADMIN", "OWNER", "EDIT", "VIEW"]


class FollowUpAnalyticsSection(BaseModel):
    mutually_exclusive_buckets: List[MutuallyExclusiveFollowUpBucket]
    overdue_count: int
    due_today_count: int
    due_today_overdue_overlap: int
    due_next_7_days_count: int
    upcoming_count: int
    unscheduled_count: int
    attention_leads: List[AttentionLeadItem]


class LeadAgeingBucket(BaseModel):
    key: str
    label: str
    count: int
    pct_of_open_leads: Optional[float] = None


class LeadAgeingSection(BaseModel):
    open_leads_count: int
    closed_excluded_count: int
    note: str
    buckets: List[LeadAgeingBucket]


class GeographicalBreakdownSection(BaseModel):
    top_cities: List[AnalyticsBreakdownItem]
    top_states: List[AnalyticsBreakdownItem]
    countries: List[AnalyticsBreakdownItem]


class DataQualitySection(BaseModel):
    missing_source_count: int
    unscheduled_followup_count: int
    missing_service_or_course_count: int
    open_stale_14d_count: Optional[int] = None
    comments_count_in_period: int
    status_changes_count_in_period: int
    activity_date_basis_note: str


class FinancialAnalyticsSection(BaseModel):
    """Administrator-only financial overview computed with exact Decimal precision."""
    total_recorded_fees: float
    payments_received: float
    outstanding_payments: float
    collection_rate: Optional[float] = None
    fully_paid_leads: int
    partially_paid_leads: int
    unrecorded_payment_leads: int
    explanation: str


class TeamMemberPerformanceRow(BaseModel):
    """Administrator-only per-owner analytics strictly attributed by lead.owner_id."""
    user_id: uuid.UUID
    name: str
    email: str
    is_active: bool
    total_owned_leads: int
    new_leads: int
    interested: int
    prospects: int
    enrolled: int
    enrolment_rate: Optional[float] = None
    overdue_follow_ups: int
    upcoming_follow_ups: int
    unscheduled_follow_ups: int
    payments_received: float
    outstanding_payments: float


class FilterOptionValue(BaseModel):
    value: str
    label: str
    count: int


class OwnerFilterOptionValue(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    is_active: bool
    owned_count: int


class DashboardFilterOptions(BaseModel):
    """Filter dropdown options derived strictly from data permitted to the caller."""
    statuses: List[FilterOptionValue]
    owners: List[OwnerFilterOptionValue]
    sources: List[FilterOptionValue]
    service_types: List[FilterOptionValue]
    courses: List[FilterOptionValue]
    corporate_services: List[FilterOptionValue]
    cities: List[FilterOptionValue]
    states: List[FilterOptionValue]
    payment_statuses: Optional[List[FilterOptionValue]] = None


class DashboardAnalyticsFilterQuery(BaseModel):
    """Normalized analytics filter specification shared between Dashboard and PDF Report."""
    date_preset: DateRangePreset = "last_30_days"
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    granularity: TrendGranularity = "daily"
    statuses: List[str] = Field(default_factory=list)
    owner_ids: List[uuid.UUID] = Field(default_factory=list)
    sources: List[str] = Field(default_factory=list)
    service_types: List[str] = Field(default_factory=list)
    courses: List[str] = Field(default_factory=list)
    corporate_services: List[str] = Field(default_factory=list)
    follow_up_statuses: List[FollowUpFilterOption] = Field(default_factory=list)
    cities: List[str] = Field(default_factory=list)
    states: List[str] = Field(default_factory=list)
    payment_statuses: List[str] = Field(default_factory=list)


class DashboardAnalyticsResponse(BaseModel):
    """Unified analytics payload for Dashboard and PDF Management Reports."""
    generated_at: str
    timezone: str
    is_admin: bool
    scope_label: str
    date_preset: DateRangePreset
    resolved_start_date: Optional[str] = None
    resolved_end_date: Optional[str] = None
    date_basis: str
    applied_filters: List[str]
    filter_options: DashboardFilterOptions
    kpis: AnalyticsOverviewKpis
    growth_trend: GrowthTrendSection
    status_distribution: List[AnalyticsBreakdownItem]
    source_analytics: List[AnalyticsBreakdownItem]
    course_and_service_analytics: CourseAndServiceAnalytics
    follow_up_analytics: FollowUpAnalyticsSection
    lead_ageing: LeadAgeingSection
    geographical: GeographicalBreakdownSection
    data_quality: DataQualitySection
    financial_analytics: Optional[FinancialAnalyticsSection] = None
    team_performance: Optional[List[TeamMemberPerformanceRow]] = None


ManagementReportType = Literal[
    "complete",
    "executive",
    "lead_analytics",
    "lead_source",
    "course_service",
    "follow_up",
    "team_performance",
    "financial",
    "custom",
]

ManagementReportSectionKey = Literal[
    "executive_summary",
    "kpi_overview",
    "lead_growth",
    "status_distribution",
    "lead_source",
    "course_service",
    "follow_up",
    "team_performance",
    "financial_overview",
    "geographical",
    "data_quality",
    "detailed_leads",
]


class ManagementReportPdfRequest(BaseModel):
    """Admin-only PDF Management Report generation request."""
    model_config = ConfigDict(extra="forbid")

    report_type: ManagementReportType = "complete"
    sections: List[ManagementReportSectionKey] = Field(
        default_factory=lambda: [
            "executive_summary",
            "kpi_overview",
            "lead_growth",
            "status_distribution",
            "lead_source",
            "course_service",
            "follow_up",
            "team_performance",
            "financial_overview",
            "geographical",
            "data_quality",
        ]
    )
    filters: DashboardAnalyticsFilterQuery = Field(
        default_factory=DashboardAnalyticsFilterQuery
    )

    @model_validator(mode="after")
    def validate_sections_non_empty(self) -> "ManagementReportPdfRequest":
        if not self.sections:
            raise ValueError("Select at least one report section to generate the PDF.")
        return self
