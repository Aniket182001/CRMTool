import {
  apiRequest,
  clearCsrfState,
  ensureCsrfToken,
  setCachedCsrfToken,
} from './client'
import type {
  CreateOrgUserPayload,
  DeleteOrgUserResponse,
  LoginRequest,
  LoginResponse,
  LogoutResponse,
  OrganizationAdminUserItem,
  OrganizationMemberItem,
  UpdateOrgUserPayload,
  UserMeResponse,
} from '../types/auth'

export async function bootstrapCsrf(): Promise<string> {
  return ensureCsrfToken(false)
}

export async function login(credentials: LoginRequest): Promise<LoginResponse> {
  await ensureCsrfToken(false)
  const response = await apiRequest<LoginResponse>('/auth/login', {
    method: 'POST',
    body: credentials,
    skipUnauthorizedHandler: true,
  })
  if (response.csrf_token) {
    setCachedCsrfToken(response.csrf_token)
  }
  return response
}

export async function logout(): Promise<LogoutResponse | undefined> {
  try {
    return await apiRequest<LogoutResponse>('/auth/logout', {
      method: 'POST',
      skipUnauthorizedHandler: true,
    })
  } finally {
    clearCsrfState()
  }
}

export async function getMe(options?: {
  signal?: AbortSignal
  skipUnauthorizedHandler?: boolean
}): Promise<UserMeResponse> {
  return apiRequest<UserMeResponse>('/auth/me', {
    method: 'GET',
    signal: options?.signal,
    skipUnauthorizedHandler: options?.skipUnauthorizedHandler,
  })
}

export async function listOrganizationMembers(
  organizationId: string,
  signal?: AbortSignal,
): Promise<OrganizationMemberItem[]> {
  return apiRequest<OrganizationMemberItem[]>(`/organizations/${organizationId}/members`, {
    method: 'GET',
    signal,
  })
}

export async function listOrganizationUsersAdmin(
  organizationId: string,
  signal?: AbortSignal,
): Promise<OrganizationAdminUserItem[]> {
  return apiRequest<OrganizationAdminUserItem[]>(`/organizations/${organizationId}/users`, {
    method: 'GET',
    signal,
  })
}

export async function createOrganizationUser(
  organizationId: string,
  payload: CreateOrgUserPayload,
): Promise<OrganizationAdminUserItem> {
  return apiRequest<OrganizationAdminUserItem>(`/organizations/${organizationId}/users`, {
    method: 'POST',
    body: payload,
  })
}

export async function updateOrganizationUser(
  organizationId: string,
  userId: string,
  payload: UpdateOrgUserPayload,
): Promise<OrganizationAdminUserItem> {
  return apiRequest<OrganizationAdminUserItem>(
    `/organizations/${organizationId}/users/${userId}`,
    {
      method: 'PATCH',
      body: payload,
    },
  )
}

export async function deleteOrganizationUser(
  organizationId: string,
  userId: string,
  transferToUserId?: string,
): Promise<DeleteOrgUserResponse> {
  const query = transferToUserId
    ? `?transfer_to_user_id=${encodeURIComponent(transferToUserId)}`
    : ''
  return apiRequest<DeleteOrgUserResponse>(
    `/organizations/${organizationId}/users/${userId}${query}`,
    {
      method: 'DELETE',
    },
  )
}
