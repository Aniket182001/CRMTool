import { apiRequest } from './client'
import type { DashboardMetricsResponse } from '../types/dashboard'

export async function getDashboardMetrics(
  organizationId: string,
  signal?: AbortSignal,
): Promise<DashboardMetricsResponse> {
  return apiRequest<DashboardMetricsResponse>(`/organizations/${organizationId}/dashboard/metrics`, {
    method: 'GET',
    signal,
  })
}
