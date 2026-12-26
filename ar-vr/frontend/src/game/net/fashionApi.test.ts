import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { buyFromBoutique, loadBoutiques } from './fashionApi'

const storage = new Map<string, string>()
const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

describe('player boutique shopping clients', () => {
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

  it('loads the public boutique listing with its stock', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true,
      boutiques: [{
        boutique_id: 'b1', owner_id: 'owner', name: 'Rail', status: 'open', stock_units: 2,
        revenue: 0, reputation: 3, partners: [], role: 'owner', share_percent: 100,
        stock: [{ item_id: 'mall:x', name: 'Coat', price: 40, qty: 2 }],
      }],
    }))
    vi.stubGlobal('fetch', fetchMock)
    const rows = await loadBoutiques()
    expect(fetchMock.mock.calls[0][0]).toContain('/api/fashion/boutiques?limit=20')
    expect(rows[0].stock?.[0]).toMatchObject({ item_id: 'mall:x', qty: 2 })
  })

  it('buys with a quantity and an idempotency key', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      boutique: { boutique_id: 'b1' }, paid: 40, quantity: 1, payouts: [],
    }))
    vi.stubGlobal('fetch', fetchMock)
    const sale = await buyFromBoutique('b1', 'mall:x', 1, 'retry-1')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('/api/fashion/boutiques/b1/sales')
    expect((init as RequestInit).method).toBe('POST')
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({
      item_id: 'mall:x', qty: 1, idempotency_key: 'retry-1',
    })
    expect(sale.paid).toBe(40)
  })

  it('surfaces a closed-boutique error instead of pretending the sale happened', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'That boutique is closed.' }, 409, 'Conflict')))
    await expect(buyFromBoutique('b1', 'mall:x')).rejects.toThrow(/closed/i)
  })
})
