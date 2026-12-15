import { apiRequest } from './client'
import type {
  MessageTemplate,
  MessageTemplateCreate,
  MessageTemplateDeleteResponse,
  MessageTemplateListResponse,
  MessageTemplateUpdate,
  TemplateChannel,
} from '../types/template'

export async function listTemplates(
  channel?: TemplateChannel,
  signal?: AbortSignal,
): Promise<MessageTemplateListResponse> {
  const qs = new URLSearchParams()
  if (channel) {
    qs.set('channel', channel)
  }
  const encoded = qs.toString()
  const query = encoded ? `?${encoded}` : ''
  return apiRequest<MessageTemplateListResponse>(`/templates${query}`, {
    method: 'GET',
    signal,
  })
}

export async function createTemplate(payload: MessageTemplateCreate): Promise<MessageTemplate> {
  return apiRequest<MessageTemplate>('/templates', {
    method: 'POST',
    body: {
      ...payload,
      subject: payload.channel === 'email' ? (payload.subject ?? null) : null,
    },
  })
}

export async function updateTemplate(
  id: string,
  payload: MessageTemplateUpdate,
): Promise<MessageTemplate> {
  return apiRequest<MessageTemplate>(`/templates/${id}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteTemplate(id: string): Promise<MessageTemplateDeleteResponse> {
  return apiRequest<MessageTemplateDeleteResponse>(`/templates/${id}`, {
    method: 'DELETE',
  })
}
