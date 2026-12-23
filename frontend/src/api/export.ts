import { apiDownloadFile, apiRequest } from './client'
import type {
  ExportMetadataParams,
  ExportMetadataResponse,
  LeadExportRequest,
} from '../types/export'

export async function getLeadExportMetadata(
  params: ExportMetadataParams = {},
  signal?: AbortSignal,
): Promise<ExportMetadataResponse> {
  const query = new URLSearchParams()
  if (params.status) {
    query.set('status', params.status)
  }
  if (params.owner_id) {
    query.set('owner_id', params.owner_id)
  }
  if (params.include_archived) {
    query.set('include_archived', 'true')
  }
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return apiRequest<ExportMetadataResponse>(`/leads/export/meta${suffix}`, {
    method: 'GET',
    signal,
  })
}

export async function exportLeadData(payload: LeadExportRequest): Promise<string> {
  const { blob, filename } = await apiDownloadFile('/leads/export', {
    method: 'POST',
    body: payload,
  })
  const fallbackExt = payload.format
  const resolvedName = filename || `trackedge-leads-export.${fallbackExt}`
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
