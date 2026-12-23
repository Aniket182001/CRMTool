export interface LeadTotals {
  total_active: number
  by_status: Record<string, number>
  status_breakdown: Record<string, number>
  created_last_7_days: number
  created_last_30_days: number
}

export interface FollowUpMetrics {
  upcoming: number
  overdue: number
  unscheduled: number
  upcoming_follow_ups: number
  overdue_follow_ups: number
  unscheduled_follow_ups: number
}

export interface OwnerLeadMetric {
  user_id: string
  name: string
  email: string
  lead_count: number
  user_name: string
  user_email: string
}

export interface DashboardMetricsResponse {
  lead_totals: LeadTotals
  follow_up_metrics: FollowUpMetrics
  user_owned_leads: number
  owner_breakdown: OwnerLeadMetric[] | null
}

export type DateRangePreset =
  | 'today'
  | 'yesterday'
  | 'last_7_days'
  | 'last_30_days'
  | 'this_week'
  | 'last_week'
  | 'this_month'
  | 'last_month'
  | 'this_quarter'
  | 'this_year'
  | 'all_time'
  | 'custom'

export type TrendGranularity = 'daily' | 'weekly' | 'monthly' | 'yearly'

export type FollowUpFilterOption =
  | 'overdue'
  | 'due_today'
  | 'due_next_7_days'
  | 'upcoming'
  | 'unscheduled'

export interface DashboardFilterState {
  datePreset: DateRangePreset
  customStartDate: string
  customEndDate: string
  granularity: TrendGranularity
  statuses: string[]
  ownerIds: string[]
  sources: string[]
  serviceTypes: string[]
  courses: string[]
  corporateServices: string[]
  followUpStatuses: FollowUpFilterOption[]
  cities: string[]
  states: string[]
  paymentStatuses: string[]
}

export const DEFAULT_DASHBOARD_FILTER_STATE: DashboardFilterState = {
  datePreset: 'last_30_days',
  customStartDate: '',
  customEndDate: '',
  granularity: 'daily',
  statuses: [],
  ownerIds: [],
  sources: [],
  serviceTypes: [],
  courses: [],
  corporateServices: [],
  followUpStatuses: [],
  cities: [],
  states: [],
  paymentStatuses: [],
}

export const DATE_PRESET_OPTIONS: ReadonlyArray<{ value: DateRangePreset; label: string }> = [
  { value: 'today', label: 'Today' },
  { value: 'yesterday', label: 'Yesterday' },
  { value: 'last_7_days', label: 'Last 7 days' },
  { value: 'last_30_days', label: 'Last 30 days' },
  { value: 'this_week', label: 'This week' },
  { value: 'last_week', label: 'Last week' },
  { value: 'this_month', label: 'This month' },
  { value: 'last_month', label: 'Last month' },
  { value: 'this_quarter', label: 'This quarter' },
  { value: 'this_year', label: 'This year' },
  { value: 'all_time', label: 'All time' },
  { value: 'custom', label: 'Custom range' },
]

export interface AnalyticsPeriodComparison {
  comparison_available: boolean
  reason: string | null
  current_label: string | null
  previous_label: string | null
  leads_created_current: number | null
  leads_created_previous: number | null
  leads_created_delta_pct: number | null
  enrolled_cohort_current: number | null
  enrolled_cohort_previous: number | null
  enrolled_cohort_delta_pct: number | null
}

export interface AnalyticsOverviewKpis {
  total_leads: number
  new_leads: number
  interested_leads: number
  prospects_leads: number
  enrolled_leads: number
  enrolment_rate: number | null
  overdue_follow_ups: number
  due_today_follow_ups: number
  due_today_overdue_overlap: number
  leads_created_in_period: number
  unscheduled_follow_ups: number
  upcoming_follow_ups: number
  due_next_7_days_follow_ups: number
  period_comparison: AnalyticsPeriodComparison
}

export interface GrowthTrendPoint {
  bucket_key: string
  label: string
  leads_created: number
  recorded_enrolments: number | null
}

export interface GrowthTrendSection {
  granularity: TrendGranularity
  date_basis: string
  series: GrowthTrendPoint[]
  enrolment_series_available: boolean
  enrolment_series_note: string
}

export interface AnalyticsBreakdownItem {
  key: string
  label: string
  total_leads: number
  enrolled_leads: number
  enrolment_rate: number | null
  pct_of_leads: number | null
}

export interface CourseAndServiceAnalytics {
  service_types: AnalyticsBreakdownItem[]
  most_enquired_courses: AnalyticsBreakdownItem[]
  most_enrolled_courses: AnalyticsBreakdownItem[]
  corporate_services: AnalyticsBreakdownItem[]
  multi_course_total_exceeds_leads: boolean
  multi_course_lead_count: number
  disclosure: string
}

export interface MutuallyExclusiveFollowUpBucket {
  key: 'overdue' | 'remaining_today' | 'future_upcoming' | 'unscheduled'
  label: string
  count: number
  pct_of_leads: number | null
}

export interface AttentionLeadItem {
  id: string
  lead_code: string
  full_name: string
  status: string
  owner_name: string
  phone_1: string
  next_follow_up: string
  bucket: 'overdue' | 'due_today'
  current_user_permission: 'ADMIN' | 'OWNER' | 'EDIT' | 'VIEW'
}

export interface FollowUpAnalyticsSection {
  mutually_exclusive_buckets: MutuallyExclusiveFollowUpBucket[]
  overdue_count: number
  due_today_count: number
  due_today_overdue_overlap: number
  due_next_7_days_count: number
  upcoming_count: number
  unscheduled_count: number
  attention_leads: AttentionLeadItem[]
}

export interface LeadAgeingBucket {
  key: string
  label: string
  count: number
  pct_of_open_leads: number | null
}

export interface LeadAgeingSection {
  open_leads_count: number
  closed_excluded_count: number
  note: string
  buckets: LeadAgeingBucket[]
}

export interface GeographicalBreakdownSection {
  top_cities: AnalyticsBreakdownItem[]
  top_states: AnalyticsBreakdownItem[]
  countries: AnalyticsBreakdownItem[]
}

export interface DataQualitySection {
  missing_source_count: number
  unscheduled_followup_count: number
  missing_service_or_course_count: number
  open_stale_14d_count: number | null
  comments_count_in_period: number
  status_changes_count_in_period: number
  activity_date_basis_note: string
}

export interface FinancialAnalyticsSection {
  total_recorded_fees: number
  payments_received: number
  outstanding_payments: number
  collection_rate: number | null
  fully_paid_leads: number
  partially_paid_leads: number
  unrecorded_payment_leads: number
  explanation: string
}

export interface TeamMemberPerformanceRow {
  user_id: string
  name: string
  email: string
  is_active: boolean
  total_owned_leads: number
  new_leads: number
  interested: number
  prospects: number
  enrolled: number
  enrolment_rate: number | null
  overdue_follow_ups: number
  upcoming_follow_ups: number
  unscheduled_follow_ups: number
  payments_received: number
  outstanding_payments: number
}

export interface FilterOptionValue {
  value: string
  label: string
  count: number
}

export interface OwnerFilterOptionValue {
  user_id: string
  name: string
  email: string
  is_active: boolean
  owned_count: number
}

export interface DashboardFilterOptions {
  statuses: FilterOptionValue[]
  owners: OwnerFilterOptionValue[]
  sources: FilterOptionValue[]
  service_types: FilterOptionValue[]
  courses: FilterOptionValue[]
  corporate_services: FilterOptionValue[]
  cities: FilterOptionValue[]
  states: FilterOptionValue[]
  payment_statuses?: FilterOptionValue[] | null
}

export interface DashboardAnalyticsResponse {
  generated_at: string
  timezone: string
  is_admin: boolean
  scope_label: string
  date_preset: DateRangePreset
  resolved_start_date: string | null
  resolved_end_date: string | null
  date_basis: string
  applied_filters: string[]
  filter_options: DashboardFilterOptions
  kpis: AnalyticsOverviewKpis
  growth_trend: GrowthTrendSection
  status_distribution: AnalyticsBreakdownItem[]
  source_analytics: AnalyticsBreakdownItem[]
  course_and_service_analytics: CourseAndServiceAnalytics
  follow_up_analytics: FollowUpAnalyticsSection
  lead_ageing: LeadAgeingSection
  geographical: GeographicalBreakdownSection
  data_quality: DataQualitySection
  financial_analytics?: FinancialAnalyticsSection | null
  team_performance?: TeamMemberPerformanceRow[] | null
}

export type ManagementReportType =
  | 'complete'
  | 'executive'
  | 'lead_analytics'
  | 'lead_source'
  | 'course_service'
  | 'follow_up'
  | 'team_performance'
  | 'financial'
  | 'custom'

export type ManagementReportSectionKey =
  | 'executive_summary'
  | 'kpi_overview'
  | 'lead_growth'
  | 'status_distribution'
  | 'lead_source'
  | 'course_service'
  | 'follow_up'
  | 'team_performance'
  | 'financial_overview'
  | 'geographical'
  | 'data_quality'
  | 'detailed_leads'

export interface ManagementReportPdfRequest {
  report_type: ManagementReportType
  sections: ManagementReportSectionKey[]
  filters: {
    date_preset: DateRangePreset
    start_date: string | null
    end_date: string | null
    timezone: string
    granularity: TrendGranularity
    statuses: string[]
    owner_ids: string[]
    sources: string[]
    service_types: string[]
    courses: string[]
    corporate_services: string[]
    follow_up_statuses: FollowUpFilterOption[]
    cities: string[]
    states: string[]
    payment_statuses: string[]
  }
}
