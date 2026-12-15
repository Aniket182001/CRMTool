import { apiRequest } from './client'
import type {
  FollowUpStatus,
  Lead,
  LeadAccessGrantRequest,
  LeadAccessItem,
  LeadAccessRevokeResponse,
  LeadCommentCreate,
  LeadCreate,
  LeadListResponse,
  LeadOwnerTransferRequest,
  LeadServiceCreate,
  LeadServiceDeleteResponse,
  LeadServiceItem,
  LeadServiceListResponse,
  LeadSortField,
  LeadStatus,
  LeadTimelineItem,
  LeadTimelineResponse,
  LeadUpdate,
  SortOrder,
  TimelineEntryType,
  UniversalLeadSearchResponse,
} from '../types/lead'

export interface ListLeadsParams {
  page?: number
  page_size?: number
  follow_up_status?: FollowUpStatus
  start_date?: string
  end_date?: string
  search?: string
  status?: LeadStatus
  owner_id?: string
  source?: string
  course?: string
  company?: string
  sort_by?: LeadSortField
  sort_order?: SortOrder
  archived?: boolean
}

function buildLeadQueryString(params: ListLeadsParams, includeArchived: boolean): string {
  const qs = new URLSearchParams()
  if (params.page !== undefined) qs.set('page', String(params.page))
  if (params.page_size !== undefined) qs.set('page_size', String(params.page_size))
  if (params.follow_up_status && params.follow_up_status !== 'all') {
    qs.set('follow_up_status', params.follow_up_status)
  }
  if (params.start_date) qs.set('start_date', params.start_date)
  if (params.end_date) qs.set('end_date', params.end_date)
  if (params.search && params.search.trim()) qs.set('search', params.search.trim())
  if (params.status) qs.set('status', params.status)
  if (params.owner_id) qs.set('owner_id', params.owner_id)
  if (params.source && params.source.trim()) qs.set('source', params.source.trim())
  if (params.course && params.course.trim()) qs.set('course', params.course.trim())
  if (params.company && params.company.trim()) qs.set('company', params.company.trim())
  if (params.sort_by) qs.set('sort_by', params.sort_by)
  if (params.sort_order) qs.set('sort_order', params.sort_order)
  if (includeArchived && params.archived !== undefined) {
    qs.set('archived', String(params.archived))
  }
  const encoded = qs.toString()
  return encoded ? `?${encoded}` : ''
}

export async function listLeads(
  organizationId: string,
  params: ListLeadsParams = {},
  signal?: AbortSignal,
): Promise<LeadListResponse> {
  const query = buildLeadQueryString(params, true)
  return apiRequest<LeadListResponse>(`/organizations/${organizationId}/leads${query}`, {
    method: 'GET',
    signal,
  })
}

export async function listArchivedLeads(
  organizationId: string,
  params: Omit<ListLeadsParams, 'archived'> = {},
  signal?: AbortSignal,
): Promise<LeadListResponse> {
  const query = buildLeadQueryString(params, false)
  return apiRequest<LeadListResponse>(`/organizations/${organizationId}/leads/archived${query}`, {
    method: 'GET',
    signal,
  })
}

export async function getLead(
  organizationId: string,
  leadId: string,
  signal?: AbortSignal,
): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads/${leadId}`, {
    method: 'GET',
    signal,
  })
}

export async function createLead(organizationId: string, payload: LeadCreate): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads`, {
    method: 'POST',
    body: payload,
  })
}

export async function listLeadServiceTypes(
  organizationId: string,
  signal?: AbortSignal,
): Promise<string[]> {
  return apiRequest<string[]>(`/organizations/${organizationId}/leads/service-types`, {
    method: 'GET',
    signal,
  })
}

export async function universalSearchLeads(
  organizationId: string,
  query: string,
  signal?: AbortSignal,
): Promise<UniversalLeadSearchResponse> {
  const qs = new URLSearchParams({ q: query })
  return apiRequest<UniversalLeadSearchResponse>(
    `/organizations/${organizationId}/leads/universal-search?${qs.toString()}`,
    {
      method: 'GET',
      signal,
    },
  )
}

export async function listLeadServices(
  organizationId: string,
  leadId: string,
  signal?: AbortSignal,
): Promise<LeadServiceListResponse> {
  return apiRequest<LeadServiceListResponse>(
    `/organizations/${organizationId}/leads/${leadId}/services`,
    {
      method: 'GET',
      signal,
    },
  )
}

export async function addLeadService(
  organizationId: string,
  leadId: string,
  payload: LeadServiceCreate,
): Promise<LeadServiceItem> {
  return apiRequest<LeadServiceItem>(
    `/organizations/${organizationId}/leads/${leadId}/services`,
    {
      method: 'POST',
      body: payload,
    },
  )
}

export async function deleteLeadService(
  organizationId: string,
  leadId: string,
  serviceId: string,
): Promise<LeadServiceDeleteResponse> {
  return apiRequest<LeadServiceDeleteResponse>(
    `/organizations/${organizationId}/leads/${leadId}/services/${serviceId}`,
    {
      method: 'DELETE',
    },
  )
}

export async function updateLead(
  organizationId: string,
  leadId: string,
  payload: LeadUpdate,
): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads/${leadId}`, {
    method: 'PATCH',
    body: payload,
  })
}

export interface ListActivitiesParams {
  page?: number
  page_size?: number
  entry_type?: TimelineEntryType
  sort_order?: SortOrder
}

export async function listLeadActivities(
  organizationId: string,
  leadId: string,
  params: ListActivitiesParams = {},
  signal?: AbortSignal,
): Promise<LeadTimelineResponse> {
  const qs = new URLSearchParams()
  if (params.page !== undefined) qs.set('page', String(params.page))
  if (params.page_size !== undefined) qs.set('page_size', String(params.page_size))
  if (params.entry_type) qs.set('entry_type', params.entry_type)
  if (params.sort_order) qs.set('sort_order', params.sort_order)
  const encoded = qs.toString()
  const query = encoded ? `?${encoded}` : ''
  return apiRequest<LeadTimelineResponse>(
    `/organizations/${organizationId}/leads/${leadId}/activities${query}`,
    {
      method: 'GET',
      signal,
    },
  )
}

export async function createLeadComment(
  organizationId: string,
  leadId: string,
  payload: LeadCommentCreate,
): Promise<LeadTimelineItem> {
  return apiRequest<LeadTimelineItem>(
    `/organizations/${organizationId}/leads/${leadId}/comments`,
    {
      method: 'POST',
      body: payload,
    },
  )
}

export async function listLeadAccess(
  organizationId: string,
  leadId: string,
  signal?: AbortSignal,
): Promise<LeadAccessItem[]> {
  return apiRequest<LeadAccessItem[]>(
    `/organizations/${organizationId}/leads/${leadId}/access`,
    {
      method: 'GET',
      signal,
    },
  )
}

export async function grantLeadAccess(
  organizationId: string,
  leadId: string,
  userId: string,
  payload: LeadAccessGrantRequest,
): Promise<LeadAccessItem> {
  return apiRequest<LeadAccessItem>(
    `/organizations/${organizationId}/leads/${leadId}/access/${userId}`,
    {
      method: 'PUT',
      body: payload,
    },
  )
}

export async function revokeLeadAccess(
  organizationId: string,
  leadId: string,
  userId: string,
): Promise<LeadAccessRevokeResponse> {
  return apiRequest<LeadAccessRevokeResponse>(
    `/organizations/${organizationId}/leads/${leadId}/access/${userId}`,
    {
      method: 'DELETE',
    },
  )
}

export async function transferLeadOwner(
  organizationId: string,
  leadId: string,
  payload: LeadOwnerTransferRequest,
): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads/${leadId}/owner`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function archiveLead(organizationId: string, leadId: string): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads/${leadId}/archive`, {
    method: 'POST',
  })
}

export async function restoreLead(organizationId: string, leadId: string): Promise<Lead> {
  return apiRequest<Lead>(`/organizations/${organizationId}/leads/${leadId}/restore`, {
    method: 'POST',
  })
}
