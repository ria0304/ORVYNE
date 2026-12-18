export const BASE_URL: string = import.meta.env?.VITE_API_URL || 'http://127.0.0.1:8001'

const TOKEN_KEY = 'orvyne_token'
const CSRF_HEADER = 'X-ORVYNE-CSRF'
const SESSION_HEADER = 'X-ORVYNE-SESSION'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export const SIGNED_OUT_EVENT = 'orvyne:signed-out'

export function setToken(token: string): void {
  try {
    globalThis.localStorage?.setItem(TOKEN_KEY, token)
  } catch {
    /* storage unavailable: the session lasts until reload */
  }
}

export function clearToken(): void {
  try {
    globalThis.localStorage?.removeItem(TOKEN_KEY)
  } catch {
    /* ignore */
  }
}

export function getToken(): string | null {
  try {
    return globalThis.localStorage?.getItem(TOKEN_KEY) ?? null
  } catch {
    return null
  }
}

async function errorMessage(res: Response): Promise<string> {
  const fallback = `${res.status} ${res.statusText}`.trim()
  try {
    const body = JSON.parse(await res.text())
    const detail = body?.detail ?? body?.message
    if (typeof detail === 'string') return `${fallback}: ${detail}`
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.message === 'string') {
      return `${fallback}: ${detail.message}`
    }
    if (Array.isArray(detail) && detail.length) {
      return `${fallback}: ${detail.map((d: any) => d?.msg ?? String(d)).join('; ')}`
    }
  } catch {
    /* body was not JSON */
  }
  return fallback
}

function parseSuccess<T>(text: string, status: number, statusText: string): T {
  if (!text) return undefined as T
  try {
    return JSON.parse(text) as T
  } catch {
    throw new ApiError(status, `${status} ${statusText}: Invalid JSON response`.trim())
  }
}

/**
 * Thin fetch wrapper for the ORVYNE gateway.
 * - sends auth + user headers
 * - lets the browser set Content-Type for FormData bodies
 * - throws ApiError with the server's detail message on non-2xx
 * - tolerates empty (204) responses
 */
export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  if (!headers.has(SESSION_HEADER)) headers.set(SESSION_HEADER, 'cookie')
  const token = getToken()
  if (token && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`)
  const method = (init.method ?? 'GET').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !headers.has(CSRF_HEADER)) {
    headers.set(CSRF_HEADER, '1')
  }
  const isForm = typeof FormData !== 'undefined' && init.body instanceof FormData
  if (init.body != null && !isForm && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let res: Response
  try {
    res = await fetch(`${BASE_URL}${path}`, { credentials: 'include', ...init, headers })
  } catch (e) {
    throw new ApiError(0, e instanceof Error ? `Network error: ${e.message}` : 'Network error')
  }
  if (!res.ok) {
    // The ORVYNE session is gone (expired/forged token or cookie): sign out everywhere.
    // Sign-in attempts themselves return 401 for bad credentials and must not trigger this.
    if (res.status === 401 && !path.startsWith('/api/auth/login') && !path.startsWith('/api/auth/register')) {
      clearToken()
      globalThis.dispatchEvent?.(new Event(SIGNED_OUT_EVENT))
    }
    throw new ApiError(res.status, await errorMessage(res))
  }
  if (res.status === 204) return undefined as T
  return parseSuccess<T>(await res.text(), res.status, res.statusText)
}

export async function apiBlob(path: string): Promise<Blob> {
  const headers = new Headers({ Accept: 'image/png' })
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let res: Response
  try {
    res = await fetch(`${BASE_URL}${path}`, { headers, credentials: 'include' })
  } catch (e) {
    throw new ApiError(0, e instanceof Error ? `Network error: ${e.message}` : 'Network error')
  }
  if (!res.ok) {
    if (res.status === 401) {
      clearToken()
      globalThis.dispatchEvent?.(new Event(SIGNED_OUT_EVENT))
    }
    throw new ApiError(res.status, await errorMessage(res))
  }
  return res.blob()
}

export const qs = (params: Record<string, string | number | undefined | null>): string => {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null) sp.set(k, String(v))
  }
  const s = sp.toString()
  return s ? `?${s}` : ''
}
