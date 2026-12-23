import type { LeadStatus } from './lead'

export type ExportFormat = 'csv' | 'xlsx' | 'json' | 'pdf'
export type ExportMode = 'all' | 'custom'

export interface ExportFieldDescriptor {
  key: string
  label: string
  category_key: string
  is_related: boolean
  description: string | null
}

export interface ExportCategoryDescriptor {
  key: string
  label: string
  description: string
  fields: ExportFieldDescriptor[]
}

export interface ExportOwnerOption {
  user_id: string
  name: string
  email: string
  is_active: boolean
}

export interface ExportMetadataResponse {
  matching_count: number
  active_filters: string[]
  formats: ExportFormat[]
  owners: ExportOwnerOption[]
  categories: ExportCategoryDescriptor[]
}

export interface ExportMetadataParams {
  status?: LeadStatus | null
  owner_id?: string | null
  include_archived?: boolean
}

export interface LeadExportRequest {
  format: ExportFormat
  mode: ExportMode
  fields: string[]
  status?: LeadStatus | null
  owner_id?: string | null
  include_archived: boolean
}
