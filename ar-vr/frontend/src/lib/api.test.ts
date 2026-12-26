import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, SIGNED_OUT_EVENT, api, apiBlob, clearToken } from './api'

const storage = new Map<string, string>()

function jsonResponse(body: unknown, status = 200, statusText = 'OK') {
  return new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })
}

describe('api error paths', () => {
  const dispatch = vi.fn()

  beforeEach(() => {
    storage.clear()
    dispatch.mockClear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
      removeItem: (key: string) => void storage.delete(key),
    })
    vi.stubGlobal('dispatchEvent', dispatch)
    clearToken()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('throws ApiError with a JSON detail message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Nope' }, 403, 'Forbidden')))
    await expect(api('/api/test')).rejects.toMatchObject({ name: 'ApiError', status: 403, message: '403 Forbidden: Nope' })
  })

  it('falls back to status text when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('gateway exploded', { status: 502, statusText: 'Bad Gateway' })))
    await expect(api('/api/test')).rejects.toMatchObject({ name: 'ApiError', status: 502, message: '502 Bad Gateway' })
  })

  it('wraps network failures as ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    await expect(api('/api/test')).rejects.toMatchObject({ name: 'ApiError', status: 0, message: 'Network error: offline' })
  })

  it('throws ApiError for malformed success JSON instead of SyntaxError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response('not json', { status: 200, statusText: 'OK' }))))
    await expect(api('/api/test')).rejects.toBeInstanceOf(ApiError)
    await expect(api('/api/test')).rejects.toThrow('Invalid JSON response')
  })

  it('returns undefined for 204 responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })))
    await expect(api('/api/test')).resolves.toBeUndefined()
  })

  it('clears any legacy token and dispatches signed-out on authenticated 401', async () => {
    storage.set('orvyne_token', 'expired-token')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Token expired' }, 401, 'Unauthorized')))
    await expect(api('/api/protected')).rejects.toMatchObject({ status: 401 })
    expect(storage.has('orvyne_token')).toBe(false)
    expect(dispatch).toHaveBeenCalledTimes(1)
    expect(dispatch.mock.calls[0]?.[0]?.type).toBe(SIGNED_OUT_EVENT)
  })

  it('does not sign out on a failed login', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Bad credentials' }, 401, 'Unauthorized')))
    await expect(api('/api/auth/login', { method: 'POST' })).rejects.toMatchObject({ status: 401 })
    expect(dispatch).not.toHaveBeenCalled()
  })

  it('signs out a cookie session even without a legacy token', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Not authenticated' }, 401, 'Unauthorized')))
    await expect(api('/api/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(storage.has('orvyne_token')).toBe(false)
    expect(dispatch).toHaveBeenCalledTimes(1)
    expect(dispatch.mock.calls[0]?.[0]?.type).toBe(SIGNED_OUT_EVENT)
  })

  it('sends credentialed cookie-session requests with CSRF on unsafe methods', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }))
    vi.stubGlobal('fetch', fetchMock)
    await api('/api/game/state', { method: 'POST', body: '{}' })
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(url).toContain('/api/game/state')
    expect(init.credentials).toBe('include')
    expect(headers.get('X-ORVYNE-CSRF')).toBe('1')
    expect(headers.get('X-ORVYNE-SESSION')).toBe('cookie')
    expect(headers.get('Authorization')).toBeNull()
  })

  it('never sends a legacy localStorage token as a Bearer header', async () => {
    storage.set('orvyne_token', 'legacy-token')
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }))
    vi.stubGlobal('fetch', fetchMock)
    await api('/api/auth/me')
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(new Headers(init.headers).get('Authorization')).toBeNull()
  })

  it('does not send CSRF on safe methods and supports cookie-only GETs', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }))
    vi.stubGlobal('fetch', fetchMock)
    await api('/api/auth/me')
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(init.credentials).toBe('include')
    expect(headers.get('X-ORVYNE-CSRF')).toBeNull()
    expect(headers.get('Authorization')).toBeNull()
  })

  it('apiBlob sends cookies and signs out on 401', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('nope', { status: 401, statusText: 'Unauthorized' }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(apiBlob('/api/captures/1/image')).rejects.toMatchObject({ status: 401 })
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(init.credentials).toBe('include')
    expect(dispatch).toHaveBeenCalledTimes(1)
  })
})
