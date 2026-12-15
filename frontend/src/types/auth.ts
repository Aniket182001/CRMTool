export type OrgRole = 'ADMIN' | 'MEMBER'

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
