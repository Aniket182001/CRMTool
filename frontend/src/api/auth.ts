import {
  apiRequest,
  clearCsrfState,
  ensureCsrfToken,
  setCachedCsrfToken,
} from './client'
import type {
  CreateSystemUserPayload,
  DeleteSystemUserResponse,
  LoginRequest,
  LoginResponse,
  LogoutResponse,
  SystemAdminUserItem,
  SystemIconResponse,
  SystemMemberItem,
  UpdateMyProfilePayload,
  UpdateSystemUserPayload,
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

export async function updateMyProfile(
  payload: UpdateMyProfilePayload,
): Promise<UserMeResponse> {
  return apiRequest<UserMeResponse>('/auth/me', {
    method: 'PATCH',
    body: payload,
  })
}

export async function updateSystemIcon(
  iconUrl: string | null,
): Promise<SystemIconResponse> {
  return apiRequest<SystemIconResponse>('/system/icon', {
    method: 'PATCH',
    body: { icon_url: iconUrl },
  })
}

export async function listSystemMembers(
  signal?: AbortSignal,
): Promise<SystemMemberItem[]> {
  return apiRequest<SystemMemberItem[]>('/system/members', {
    method: 'GET',
    signal,
  })
}

export async function listSystemUsersAdmin(
  signal?: AbortSignal,
): Promise<SystemAdminUserItem[]> {
  return apiRequest<SystemAdminUserItem[]>('/users', {
    method: 'GET',
    signal,
  })
}

export async function createSystemUser(
  payload: CreateSystemUserPayload,
): Promise<SystemAdminUserItem> {
  return apiRequest<SystemAdminUserItem>('/users', {
    method: 'POST',
    body: payload,
  })
}

export async function updateSystemUser(
  userId: string,
  payload: UpdateSystemUserPayload,
): Promise<SystemAdminUserItem> {
  return apiRequest<SystemAdminUserItem>(`/users/${userId}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteSystemUser(
  userId: string,
  transferToUserId?: string,
): Promise<DeleteSystemUserResponse> {
  const query = transferToUserId
    ? `?transfer_to_user_id=${encodeURIComponent(transferToUserId)}`
    : ''
  return apiRequest<DeleteSystemUserResponse>(`/users/${userId}${query}`, {
    method: 'DELETE',
  })
}
