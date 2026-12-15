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
  organization_id: string
  lead_totals: LeadTotals
  follow_up_metrics: FollowUpMetrics
  user_owned_leads: number
  owner_breakdown: OwnerLeadMetric[] | null
}
