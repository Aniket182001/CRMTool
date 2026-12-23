import { apiDownloadFile, apiRequest } from './client'
import type {
  DashboardAnalyticsResponse,
  DashboardFilterState,
  DashboardMetricsResponse,
  ManagementReportPdfRequest,
} from '../types/dashboard'

export async function getDashboardMetrics(
  signal?: AbortSignal,
): Promise<DashboardMetricsResponse> {
  return apiRequest<DashboardMetricsResponse>('/dashboard/metrics', {
    method: 'GET',
    signal,
  })
}

export function buildAnalyticsSearchParams(
  filters: DashboardFilterState,
  timeZone: string,
): URLSearchParams {
  const params = new URLSearchParams()
  params.set('date_preset', filters.datePreset)
  params.set('timezone', timeZone)
  params.set('granularity', filters.granularity)

  if (filters.datePreset === 'custom') {
    if (filters.customStartDate) params.set('start_date', filters.customStartDate)
    if (filters.customEndDate) params.set('end_date', filters.customEndDate)
  }

  for (const s of filters.statuses) params.append('status', s)
  for (const o of filters.ownerIds) params.append('owner_id', o)
  for (const src of filters.sources) params.append('source', src)
  for (const st of filters.serviceTypes) params.append('service_type', st)
  for (const c of filters.courses) params.append('course', c)
  for (const cs of filters.corporateServices) params.append('corporate_service', cs)
  for (const fu of filters.followUpStatuses) params.append('follow_up_status', fu)
  for (const city of filters.cities) params.append('city', city)
  for (const state of filters.states) params.append('state', state)
  for (const pay of filters.paymentStatuses) params.append('payment_status', pay)

  return params
}

export async function getDashboardAnalytics(
  filters: DashboardFilterState,
  timeZone: string,
  signal?: AbortSignal,
): Promise<DashboardAnalyticsResponse> {
  const qs = buildAnalyticsSearchParams(filters, timeZone).toString()
  return apiRequest<DashboardAnalyticsResponse>(`/dashboard/analytics?${qs}`, {
    method: 'GET',
    signal,
  })
}

export async function downloadManagementReportPdf(
  payload: ManagementReportPdfRequest,
): Promise<string> {
  const { blob, filename } = await apiDownloadFile('/dashboard/report/pdf', {
    method: 'POST',
    body: payload,
  })
  const resolvedName = filename || 'TrackEdge-Management-Report.pdf'
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = resolvedName
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  return resolvedName
}
