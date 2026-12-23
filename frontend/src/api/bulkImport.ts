import { apiDownloadBlob, apiRequest, apiUpload } from './client'
import type {
  BulkActiveUserOption,
  BulkImportCommitResponse,
  BulkImportPreviewResponse,
  BulkLeadCommitItemRequest,
} from '../types/bulkImport'

export async function downloadBulkLeadsTemplate(): Promise<string> {
  const { blob, filename } = await apiDownloadBlob('/leads/bulk-import/template')
  const resolvedName = filename || 'trackedge-bulk-add-leads-template.xlsx'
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

export async function listBulkImportActiveUsers(
  signal?: AbortSignal,
): Promise<BulkActiveUserOption[]> {
  return apiRequest<BulkActiveUserOption[]>('/leads/bulk-import/users', {
    method: 'GET',
    signal,
  })
}

export async function previewBulkLeadsWorkbook(
  file: File,
): Promise<BulkImportPreviewResponse> {
  const formData = new FormData()
  formData.append('file', file)
  return apiUpload<BulkImportPreviewResponse>('/leads/bulk-import/preview', formData)
}

export async function commitBulkLeads(
  rows: BulkLeadCommitItemRequest[],
): Promise<BulkImportCommitResponse> {
  return apiRequest<BulkImportCommitResponse>('/leads/bulk-import/commit', {
    method: 'POST',
    body: { rows },
  })
}
