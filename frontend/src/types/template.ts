export type TemplateChannel = 'whatsapp' | 'email'

export interface MessageTemplate {
  id: string
  user_id: string
  channel: TemplateChannel
  name: string
  subject: string | null
  body: string
  created_at: string
  updated_at: string
}

export interface MessageTemplateListResponse {
  items: MessageTemplate[]
  total: number
}

export interface MessageTemplateCreate {
  channel: TemplateChannel
  name: string
  subject?: string | null
  body: string
}

export interface MessageTemplateUpdate {
  name?: string
  subject?: string | null
  body?: string
}

export interface MessageTemplateDeleteResponse {
  message: string
  template_id?: string
}
