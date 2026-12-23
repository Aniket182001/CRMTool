const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') || '/api/v1'

const CSRF_COOKIE_NAME = 'trackedge_csrf_token'
const CSRF_HEADER_NAME = 'X-CSRF-Token'
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export interface ValidationIssue {
  loc?: Array<string | number>
  msg?: string
}

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

let cachedCsrfToken: string | null = null
let pendingCsrfPromise: Promise<string> | null = null
let unauthorizedHandler: ((message: string) => void) | null = null

export function setUnauthorizedHandler(handler: ((message: string) => void) | null): void {
  unauthorizedHandler = handler
}

export function setCachedCsrfToken(token: string | null): void {
  cachedCsrfToken = token
}

export function clearCsrfState(): void {
  cachedCsrfToken = null
  pendingCsrfPromise = null
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined' || !document.cookie) {
    return null
  }
  const prefix = `${encodeURIComponent(name)}=`
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) {
      try {
        return decodeURIComponent(trimmed.slice(prefix.length))
      } catch {
        return trimmed.slice(prefix.length)
      }
    }
  }
  return null
}

function extractErrorMessage(status: number, payload: unknown): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail
    if (typeof detail === 'string' && detail.trim()) {
      return detail.trim()
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const messages = detail
        .map((item) => {
          if (!item || typeof item !== 'object') return null
          const issue = item as ValidationIssue
          const field = Array.isArray(issue.loc)
            ? issue.loc.filter((seg) => seg !== 'body').join('.')
            : ''
          if (issue.msg && field) return `${field}: ${issue.msg}`
          return issue.msg || null
        })
        .filter((msg): msg is string => Boolean(msg))
      if (messages.length > 0) {
        return messages.join('; ')
      }
    }
  }

  switch (status) {
    case 400:
      return 'The request could not be processed.'
    case 401:
      return 'Authentication required. Please sign in.'
    case 403:
      return 'You do not have permission to perform this action.'
    case 404:
      return 'Requested resource was not found.'
    case 409:
      return 'A concurrent update conflict occurred. Please refresh and try again.'
    case 422:
      return 'Please check the submitted input values.'
    case 503:
      return 'Service temporarily unavailable. Please try again shortly.'
    default:
      return `Request failed with status ${status}.`
  }
}

export async function ensureCsrfToken(forceRefresh = false): Promise<string> {
  if (!forceRefresh) {
    const fromCookie = readCookie(CSRF_COOKIE_NAME)
    if (fromCookie) {
      cachedCsrfToken = fromCookie
      return fromCookie
    }
    if (cachedCsrfToken) {
      return cachedCsrfToken
    }
  }

  if (pendingCsrfPromise) {
    return pendingCsrfPromise
  }

  pendingCsrfPromise = (async () => {
    const response = await fetch(`${API_BASE}/auth/csrf`, {
      method: 'GET',
      credentials: 'include',
    })

    let data: unknown = null
    try {
      data = await response.json()
    } catch {
      data = null
    }

    if (!response.ok) {
      throw new ApiError(response.status, extractErrorMessage(response.status, data), data)
    }

    const token =
      data && typeof data === 'object' && 'csrf_token' in data
        ? String((data as { csrf_token: unknown }).csrf_token || '')
        : ''

    if (!token) {
      throw new ApiError(500, 'Security token bootstrap returned an empty CSRF token.')
    }

    cachedCsrfToken = token
    return token
  })().finally(() => {
    pendingCsrfPromise = null
  })

  return pendingCsrfPromise
}

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  skipUnauthorizedHandler?: boolean
  _retriedCsrf?: boolean
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers: Record<string, string> = {}

  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  if (UNSAFE_METHODS.has(method)) {
    const csrf = await ensureCsrfToken(Boolean(options._retriedCsrf))
    headers[CSRF_HEADER_NAME] = csrf
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: 'include',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiError(503, 'Unable to reach the server. Check your network connection.')
  }

  let payload: unknown = null
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const message = extractErrorMessage(response.status, payload)

    if (
      response.status === 403 &&
      UNSAFE_METHODS.has(method) &&
      !options._retriedCsrf &&
      message.toLowerCase().includes('csrf')
    ) {
      clearCsrfState()
      return apiRequest<T>(path, { ...options, _retriedCsrf: true })
    }

    if (response.status === 401 && !options.skipUnauthorizedHandler && path !== '/auth/login') {
      clearCsrfState()
      unauthorizedHandler?.('Your session expired or was signed out. Please sign in again.')
    }

    throw new ApiError(response.status, message, payload)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return payload as T
}

export async function apiUpload<T>(
  path: string,
  formData: FormData,
  _retriedCsrf = false,
): Promise<T> {
  const csrf = await ensureCsrfToken(_retriedCsrf)
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        [CSRF_HEADER_NAME]: csrf,
      },
      body: formData,
    })
  } catch {
    throw new ApiError(503, 'Unable to reach the server. Check your network connection.')
  }

  let payload: unknown = null
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const message = extractErrorMessage(response.status, payload)
    if (
      response.status === 403 &&
      !_retriedCsrf &&
      message.toLowerCase().includes('csrf')
    ) {
      clearCsrfState()
      return apiUpload<T>(path, formData, true)
    }
    if (response.status === 401) {
      clearCsrfState()
      unauthorizedHandler?.('Your session expired or was signed out. Please sign in again.')
    }
    throw new ApiError(response.status, message, payload)
  }

  return payload as T
}

export interface ApiDownloadOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  signal?: AbortSignal
  _retriedCsrf?: boolean
}

export async function apiDownloadFile(
  path: string,
  options: ApiDownloadOptions = {},
): Promise<{ blob: Blob; filename: string | null }> {
  const method = (options.method ?? 'GET').toUpperCase() as 'GET' | 'POST'
  const headers: Record<string, string> = {}

  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  if (UNSAFE_METHODS.has(method)) {
    const csrf = await ensureCsrfToken(Boolean(options._retriedCsrf))
    headers[CSRF_HEADER_NAME] = csrf
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: 'include',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiError(503, 'Unable to reach the server. Check your network connection.')
  }

  if (!response.ok) {
    let payload: unknown = null
    const contentType = response.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      try {
        payload = await response.json()
      } catch {
        payload = null
      }
    }
    const message = extractErrorMessage(response.status, payload)
    if (
      response.status === 403 &&
      UNSAFE_METHODS.has(method) &&
      !options._retriedCsrf &&
      message.toLowerCase().includes('csrf')
    ) {
      clearCsrfState()
      return apiDownloadFile(path, { ...options, _retriedCsrf: true })
    }
    if (response.status === 401) {
      clearCsrfState()
      unauthorizedHandler?.('Your session expired or was signed out. Please sign in again.')
    }
    throw new ApiError(response.status, message, payload)
  }

  const disposition = response.headers.get('content-disposition') || ''
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const headerFilename = response.headers.get('x-export-filename')
  const blob = await response.blob()
  return { blob, filename: match?.[1] ?? headerFilename ?? null }
}

export async function apiDownloadBlob(
  path: string,
): Promise<{ blob: Blob; filename: string | null }> {
  return apiDownloadFile(path, { method: 'GET' })
}
