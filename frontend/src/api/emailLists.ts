import { apiRequest } from './client'
import type {
  EmailList,
  EmailListCollectionResponse,
  EmailListCreate,
  EmailListDeleteResponse,
  EmailListUpdate,
} from '../types/emailList'

export async function listEmailLists(signal?: AbortSignal): Promise<EmailListCollectionResponse> {
  return apiRequest<EmailListCollectionResponse>('/email-lists', {
    method: 'GET',
    signal,
  })
}

export async function createEmailList(payload: EmailListCreate): Promise<EmailList> {
  return apiRequest<EmailList>('/email-lists', {
    method: 'POST',
    body: payload,
  })
}

export async function updateEmailList(
  listId: string,
  payload: EmailListUpdate,
): Promise<EmailList> {
  return apiRequest<EmailList>(`/email-lists/${listId}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteEmailList(listId: string): Promise<EmailListDeleteResponse> {
  return apiRequest<EmailListDeleteResponse>(`/email-lists/${listId}`, {
    method: 'DELETE',
  })
}
