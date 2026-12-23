import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { dailyClaim, inviteHomeVisit, weeklyClaim } from './socialApi'

const storage = new Map<string, string>()
const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

describe('economy daily/weekly claim clients', () => {
  beforeEach(() => {
    storage.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
      removeItem: (key: string) => void storage.delete(key),
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('dailyClaim posts to the daily claim endpoint with an empty body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true, amount: 25, date: '2026-12-16', replayed: false,
      transaction_id: 7, wallet: { credits: 500 },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await dailyClaim()
    expect(fetchMock.mock.calls[0][0]).toContain('/api/economy/daily-claim')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({})
    expect(result).toMatchObject({ amount: 25, date: '2026-12-16', replayed: false, transaction_id: 7 })
    expect(result.wallet?.credits).toBe(500)
  })

  it('weeklyClaim posts to the weekly claim endpoint and carries the week label', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true, amount: 100, week: '2026-W50', replayed: false,
      transaction_id: 9, wallet: { credits: 900 },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await weeklyClaim()
    expect(fetchMock.mock.calls[0][0]).toContain('/api/economy/weekly-claim')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({})
    expect(result).toMatchObject({ amount: 100, week: '2026-W50', replayed: false })
    expect(result.wallet?.credits).toBe(900)
  })

  it('reports a replay without inventing a new reward', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true, amount: 25, date: '2026-12-16', replayed: true,
      transaction_id: 3, wallet: { credits: 500 },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await dailyClaim()
    expect(result.replayed).toBe(true)
    expect(result.transaction_id).toBe(3)
    expect(result.amount).toBe(25)
  })
})

describe('home visit invitation client', () => {
  beforeEach(() => {
    storage.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
      removeItem: (key: string) => void storage.delete(key),
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('inviteHomeVisit sends the requested role', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ success: true, invite_id: 'inv-1', role: 'collaborator' }))
    vi.stubGlobal('fetch', fetchMock)
    await inviteHomeVisit('friend-1', 'collaborator')
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toContain('/api/social/home-invites')
    expect((init as RequestInit).method).toBe('POST')
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ invitee_user_id: 'friend-1', role: 'collaborator' })
  })

  it('defaults to the visitor role', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ success: true }))
    vi.stubGlobal('fetch', fetchMock)
    await inviteHomeVisit('friend-2')
    expect(JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body))).toEqual({ invitee_user_id: 'friend-2', role: 'visitor' })
  })
})
