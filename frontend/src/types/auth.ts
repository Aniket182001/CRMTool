export type OrgRole = 'ADMIN' | 'MEMBER'
export type MembershipStatus = 'ACTIVE' | 'SUSPENDED'

export interface UserMembershipItem {
  organization_id: string
  organization_name: string
  role: OrgRole
  is_active: boolean
}

export interface UserMeResponse {
  id: string
  name: string
  email: string
  is_active: boolean
  created_at: string
  memberships: UserMembershipItem[]
}

export interface CsrfTokenResponse {
  csrf_token: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface LoginResponse {
  authenticated: boolean
  csrf_token: string
  user: UserMeResponse
}

export interface LogoutResponse {
  message: string
}

export interface OrganizationMemberItem {
  user_id: string
  name: string
}

export interface OrganizationAdminUserItem {
  user_id: string
  name: string
  email: string
  role: OrgRole
  membership_status: MembershipStatus
  is_active: boolean
  owned_leads_count: number
  has_other_organizations: boolean
  created_at: string
}

export interface CreateOrgUserPayload {
  name: string
  email: string
  password: string
  role: OrgRole
}

export interface UpdateOrgUserPayload {
  name?: string
  email?: string
  password?: string
  role?: OrgRole
  membership_status?: MembershipStatus
  is_active?: boolean
}

export interface DeleteOrgUserResponse {
  deleted_user_id: string
  action: 'deleted_user' | 'removed_from_organization'
  reassigned_leads_count: number
}
