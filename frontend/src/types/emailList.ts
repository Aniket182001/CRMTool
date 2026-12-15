export interface EmailList {
  id: string
  user_id: string
  name: string
  emails: string[]
  created_at: string
  updated_at: string
}

export interface EmailListCollectionResponse {
  items: EmailList[]
  total: number
}

export interface EmailListCreate {
  name: string
  emails: string[]
}

export interface EmailListUpdate {
  name?: string
  emails?: string[]
}

export interface EmailListDeleteResponse {
  message: string
  email_list_id: string
}
