export const LEAD_OCCUPATIONS = [
  'Student',
  'Working Professional',
  'Self-Employed',
  'Housewife',
  'Unemployed',
] as const

export type LeadOccupation = (typeof LEAD_OCCUPATIONS)[number]

export const LEAD_SERVICE_TYPES = ['Training', 'Corporate'] as const
export type LeadServiceType = (typeof LEAD_SERVICE_TYPES)[number]

export const LEAD_SOURCE_SUGGESTIONS = [
  'Website Enquiry',
  'Google Ads',
  'Meta Ads',
  'Organic Google Search',
  'Email marketing & cold email campaigns',
  'Outbound calls / cold calling',
  'WhatsApp',
  'LinkedIn & Social Media',
  'Referral',
  'Events & Webinars',
] as const

export const LEAD_STATUSES = [
  'New Leads',
  'Call Back',
  'Interested',
  'Prospects',
  'Enrolled',
  'Not Interested',
  'Wrong Number',
] as const

export type LeadStatus = (typeof LEAD_STATUSES)[number]

export const FOLLOW_UP_STATUSES = ['all', 'upcoming', 'overdue'] as const
export type FollowUpStatus = (typeof FOLLOW_UP_STATUSES)[number]

export const LEAD_PERMISSIONS = ['VIEW', 'EDIT'] as const
export type LeadPermission = (typeof LEAD_PERMISSIONS)[number]

export const LEAD_PAYMENT_STATUSES = ['FULL', 'PARTIAL'] as const
export type LeadPaymentStatus = (typeof LEAD_PAYMENT_STATUSES)[number]

export const CURRENT_USER_PERMISSIONS = ['ADMIN', 'OWNER', 'EDIT', 'VIEW'] as const
export type CurrentUserPermission = (typeof CURRENT_USER_PERMISSIONS)[number]

export const LEAD_SORT_FIELDS = [
  'created_at',
  'updated_at',
  'first_name',
  'last_name',
  'next_follow_up',
  'status',
  'archived_at',
] as const
export type LeadSortField = (typeof LEAD_SORT_FIELDS)[number]

export type SortOrder = 'asc' | 'desc'
export type TimelineEntryType = 'all' | 'comment' | 'activity'
export type UniversalSearchField = 'phone' | 'email' | 'lead_id'

export interface UniversalLeadSearchItem {
  id: string
  lead_code: string | null
  full_name: string
  owner_name: string | null
  matched_field: UniversalSearchField
  matched_value: string | null
  is_archived: boolean
  has_access: boolean
}

export interface UniversalLeadSearchResponse {
  items: UniversalLeadSearchItem[]
  query_type: UniversalSearchField | null
  too_broad: boolean
}

export interface LeadServiceItem {
  id: string
  lead_id: string
  service_name: string
  added_by_id: string | null
  added_by_name: string | null
  created_at: string
}

export interface LeadServiceListResponse {
  items: LeadServiceItem[]
  total: number
}

export interface LeadServiceCreate {
  service_name: string
}

export interface LeadServiceDeleteResponse {
  message: string
  lead_id: string
  service_id: string
}

export interface CourseItemResponse {
  id: string
  name: string
  created_at: string
}

export interface Lead {
  id: string
  lead_code: string | null
  organization_id: string
  owner_id: string
  created_by_id: string | null
  updated_by_id: string | null

  first_name: string
  last_name: string | null
  phone_1: string
  phone_2: string | null
  email: string | null

  occupation: LeadOccupation | null
  company_institute: string | null
  course: string | null
  specialization: string | null
  degree_field: string | null
  role: string | null
  service_type: string | null
  service_name: string | null
  source_project: string | null

  country: string | null
  state: string | null
  city: string | null
  postal_code: string | null
  address: string | null

  status: LeadStatus
  notes: string | null
  next_follow_up: string | null
  archived_at: string | null

  payment_status: LeadPaymentStatus | null
  payment_paid_amount: number | null
  payment_remaining_amount: number | null
  payment_total_amount: number | null
  payment_updated_at: string | null

  created_at: string
  updated_at: string
  current_user_permission: CurrentUserPermission | null
}

export interface LeadCreate {
  owner_id?: string | null
  first_name: string
  last_name?: string | null
  phone_1: string
  phone_2?: string | null
  email?: string | null
  occupation?: LeadOccupation | null
  company_institute?: string | null
  course?: string | null
  specialization?: string | null
  degree_field?: string | null
  role?: string | null
  service_type?: string | null
  service_name?: string | null
  source_project?: string | null
  country?: string | null
  state?: string | null
  city?: string | null
  postal_code?: string | null
  address?: string | null
  status?: LeadStatus
  notes?: string | null
  next_follow_up?: string | null
  payment_status?: LeadPaymentStatus | null
  payment_paid_amount?: number | null
  payment_remaining_amount?: number | null
}

export interface LeadUpdate {
  first_name?: string
  last_name?: string | null
  phone_1?: string
  phone_2?: string | null
  email?: string | null
  occupation?: LeadOccupation | null
  company_institute?: string | null
  course?: string | null
  specialization?: string | null
  degree_field?: string | null
  role?: string | null
  service_type?: string | null
  service_name?: string | null
  source_project?: string | null
  country?: string | null
  state?: string | null
  city?: string | null
  postal_code?: string | null
  address?: string | null
  status?: LeadStatus
  notes?: string | null
  next_follow_up?: string | null
  payment_status?: LeadPaymentStatus | null
  payment_paid_amount?: number | null
  payment_remaining_amount?: number | null
}

export interface LeadListResponse {
  items: Lead[]
  total: number
  page: number
  page_size: number
}

export interface LeadAccessItem {
  id: string
  lead_id: string
  user_id: string
  name: string
  email: string
  permission: LeadPermission
  granted_at: string
  granted_by_id: string | null
}

export interface LeadAccessGrantRequest {
  permission: LeadPermission
}

export interface LeadAccessRevokeResponse {
  message: string
  lead_id: string
  user_id: string
}

export interface LeadOwnerTransferRequest {
  new_owner_id: string
}

export interface LeadCommentCreate {
  content: string
}

export interface LeadTimelineItem {
  id: string
  kind: 'comment' | 'activity'
  lead_id: string
  actor_id: string | null
  actor_name: string | null
  content: string
  activity_type: string | null
  activity_metadata: Record<string, unknown> | null
  created_at: string
  updated_at: string | null
}

export interface LeadTimelineResponse {
  items: LeadTimelineItem[]
  total: number
  page: number
  page_size: number
}
