export type NotificationEventType =
  | 'lead_assigned'
  | 'lead_shared'
  | 'lead_access_updated'
  | 'lead_commented'
  | 'lead_status_changed'
  | 'followup_due_soon'
  | 'followup_overdue'
  | (string & {})

export interface NotificationItem {
  id: string
  event_type: NotificationEventType
  title: string
  message: string
  lead_id: string | null
  lead_code: string | null
  actor_id: string | null
  actor_name: string | null
  is_read: boolean
  read_at: string | null
  created_at: string
}

export interface NotificationListResponse {
  items: NotificationItem[]
  total: number
  unread_count: number
  sound_muted: boolean
}

export interface NotificationReadResponse {
  notification: NotificationItem
  unread_count: number
}

export interface NotificationReadAllResponse {
  marked_count: number
  unread_count: number
}

export interface NotificationPreferencesResponse {
  sound_muted: boolean
}
