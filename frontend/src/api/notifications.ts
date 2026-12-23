import { apiRequest } from './client'
import type {
  NotificationListResponse,
  NotificationPreferencesResponse,
  NotificationReadAllResponse,
  NotificationReadResponse,
} from '../types/notification'

export interface ListNotificationsParams {
  unread_only?: boolean
  limit?: number
  offset?: number
}

export async function listNotifications(
  params: ListNotificationsParams = {},
  signal?: AbortSignal,
): Promise<NotificationListResponse> {
  const qs = new URLSearchParams()
  if (params.unread_only !== undefined) qs.set('unread_only', String(params.unread_only))
  if (params.limit !== undefined) qs.set('limit', String(params.limit))
  if (params.offset !== undefined) qs.set('offset', String(params.offset))
  const query = qs.toString()
  return apiRequest<NotificationListResponse>(
    `/notifications${query ? `?${query}` : ''}`,
    {
      method: 'GET',
      signal,
    },
  )
}

export async function markNotificationRead(
  notificationId: string,
): Promise<NotificationReadResponse> {
  return apiRequest<NotificationReadResponse>(`/notifications/${notificationId}/read`, {
    method: 'POST',
  })
}

export async function markAllNotificationsRead(): Promise<NotificationReadAllResponse> {
  return apiRequest<NotificationReadAllResponse>('/notifications/read-all', {
    method: 'POST',
  })
}

export async function updateNotificationPreferences(
  soundMuted: boolean,
): Promise<NotificationPreferencesResponse> {
  return apiRequest<NotificationPreferencesResponse>('/notifications/preferences', {
    method: 'PATCH',
    body: { sound_muted: soundMuted },
  })
}
