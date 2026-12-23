export type SystemRole = 'ADMIN' | 'MEMBER'
export type MembershipStatus = 'ACTIVE' | 'SUSPENDED'

export interface UserMeResponse {
  id: string
  name: string
  email: string
  phone: string | null
  avatar_url: string | null
  role: SystemRole | null
  system_icon_url: string | null
  is_active: boolean
  created_at: string
}

export interface UpdateMyProfilePayload {
  name?: string
  phone?: string | null
  avatar_url?: string | null
}

export interface SystemIconResponse {
  icon_url: string | null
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

export interface SystemMemberItem {
  user_id: string
  name: string
}

export interface SystemAdminUserItem {
  user_id: string
  name: string
  email: string
  phone?: string | null
  role: SystemRole
  membership_status: MembershipStatus
  is_active: boolean
  owned_leads_count: number
  created_at: string
}

export interface CreateSystemUserPayload {
  name: string
  email: string
  phone?: string | null
  password: string
  role: SystemRole
}

export interface UpdateSystemUserPayload {
  name?: string
  email?: string
  phone?: string | null
  password?: string
  role?: SystemRole
  membership_status?: MembershipStatus
  is_active?: boolean
}

export interface DeleteSystemUserResponse {
  deleted_user_id: string
  action: 'deleted_user'
  reassigned_leads_count: number
}
