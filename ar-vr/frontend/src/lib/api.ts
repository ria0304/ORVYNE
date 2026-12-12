export const BASE_URL: string = import.meta.env?.VITE_API_URL || 'http://127.0.0.1:8001'

const TOKEN_KEY = 'orvyne_token'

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
  const fallback = res.status + ' ' + res.statusText
  try {
    const body = await res.text()
    const detail = body?.detail
    if (detail !== undefined && typeof detail === 'string') return fallback + ': ' + detail
    if (detail && typeof detail === 'object' && detail.message !== undefined) return fallback + ': ' + detail.message
    if (Array.isArray(detail) && detail.length) {
      return fallback + ': ' + detail.map((d: any) => d?.msg ?? String(d)).join('; ')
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

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  const token = getToken()
  if (token && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`)
  const isForm = typeof FormData !== 'undefined' && init.body instanceof FormData
  if (init.body != null && !isForm && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let res: Response
  try {
    res = await fetch(`${BASE_URL}${path}`, { ...init, headers })
  } catch (e) {
    throw new ApiError(0, e instanceof Error ? `Network error: ${e.message}` : 'Network error')
  }
  if (!res.ok) {
    if (res.status === 401 && getToken() && !path.startsWith('/api/auth/login') && !path.startsWith('/api/auth/register')) {
      clearToken()
      globalThis.dispatchEvent?.(new Event('orvyne:signed-out'))
    }
    throw new ApiError(res.status, errorMessage(res))
  }
  if (res.status === 204) return undefined as T
  return parseSuccess<T>(await res.text(), res.status, res.statusText)
}

export async function fetchMasteryProgress(userId: string): Promise<{
  global_xp: number
  global_level: number
  active_title: string
  unlocked_titles: string[]
  pillar_xp: Record<string, number>
  pillar_levels: Record<string, number>
  unlocked_cosmetics: string[]
}> {
  const res = await api('/api/user/progression?user_id=' + userId)
  if (!res) throw new Error('Failed to fetch progression')
  return res
}

export async function awardXP(userId: string, pillar: string, xp: number, sourceKind: string, detail?: any, dedupeKey?: string): Promise<{
  awarded: number
  replayed: boolean
  new_titles: string[]
  new_cosmetics: string[]
}> {
  const res = await api('/api/progression/award', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ user_id: userId, pillar, xp, source_kind: sourceKind, detail, dedupe_key: dedupeKey }),
  })
  if (!res) throw new Error('Failed to award XP')
  return await res
}
