import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, SIGNED_OUT_EVENT, api, clearToken, setToken } from './api'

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

  it('clears the token and dispatches signed-out on authenticated 401', async () => {
    setToken('expired-token')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Token expired' }, 401, 'Unauthorized')))
    await expect(api('/api/protected')).rejects.toMatchObject({ status: 401 })
    expect(storage.has('orvyne_token')).toBe(false)
    expect(dispatch).toHaveBeenCalledTimes(1)
    expect(dispatch.mock.calls[0]?.[0]?.type).toBe(SIGNED_OUT_EVENT)
  })

  it('does not sign out on a failed login', async () => {
    setToken('existing-token')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Bad credentials' }, 401, 'Unauthorized')))
    await expect(api('/api/auth/login', { method: 'POST' })).rejects.toMatchObject({ status: 401 })
    expect(storage.get('orvyne_token')).toBe('existing-token')
    expect(dispatch).not.toHaveBeenCalled()
  })
})
