import type { LeadPermission } from './lead'

export interface BulkLeadParsedRow {
  row_number: number
  first_name: string | null
  last_name: string | null
  phone_1: string | null
  phone_2: string | null
  email: string | null
  occupation: string | null
  degree_field: string | null
  company_institute: string | null
  role: string | null
  service_type: string | null
  course: string | null
  service_name: string | null
  source_project: string | null
  status: string
  next_follow_up: string | null
  city: string | null
  state: string | null
  country: string | null
  address: string | null
  postal_code: string | null
  notes: string | null
  suggested_owner_id: string | null
  suggested_owner_email: string | null
  is_valid: boolean
  errors: string[]
}

export interface BulkImportPreviewResponse {
  filename: string
  total_rows: number
  valid_count: number
  error_count: number
  can_import: boolean
  policy_note: string
  rows: BulkLeadParsedRow[]
}

export interface BulkLeadShareGrantInput {
  user_id: string
  permission: LeadPermission
}

export interface BulkLeadCommitItemRequest {
  row_number: number
  first_name: string
  last_name: string | null
  phone_1: string
  phone_2: string | null
  email: string | null
  occupation: string | null
  degree_field: string | null
  company_institute: string | null
  role: string | null
  service_type: string | null
  course: string | null
  service_name: string | null
  source_project: string | null
  status: string
  next_follow_up: string | null
  city: string | null
  state: string | null
  country: string | null
  address: string | null
  postal_code: string | null
  notes: string | null
  owner_id: string
  shared_access: BulkLeadShareGrantInput[]
}

export interface BulkImportedLeadSummary {
  id: string
  lead_code: string | null
  full_name: string
  owner_id: string
  owner_name: string
  shared_count: number
}

export interface BulkImportCommitResponse {
  imported_count: number
  leads: BulkImportedLeadSummary[]
}

export interface BulkActiveUserOption {
  user_id: string
  name: string
  email: string
  role: 'ADMIN' | 'MEMBER'
}
