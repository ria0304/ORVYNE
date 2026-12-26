import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MALL_PRODUCTS, initialMallState } from './mallCatalog'
import {
  checkoutKeyFor, fetchMallHistory, fetchMallWallet, historyFromServer,
  purchaseMallItems, walletFromServer,
} from './mallApi'

const storage = new Map<string, string>()
const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

describe('mall wallet gateway', () => {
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

  it('maps server stock and owned items onto the live catalogue', () => {
    const product = MALL_PRODUCTS[0]
    const wallet = walletFromServer({
      credits: 321,
      stock: { [product.id]: 2, 'not-a-product': 99 },
      owned: { [product.id]: 1, 'not-a-product': 4 },
    })
    expect(wallet.credits).toBe(321)
    expect(wallet.stock[product.id]).toBe(2)
    expect(wallet.stock['not-a-product']).toBeUndefined()
    expect(wallet.owned).toEqual({ [product.id]: 1 })
    expect(wallet.cart).toEqual([])
  })

  it('fails closed when the server wallet is malformed', () => {
    expect(() => walletFromServer(null)).toThrow('invalid')
    const wallet = walletFromServer({ credits: -1, stock: null, owned: null })
    expect(wallet.credits).toBe(0)
    expect(Object.values(wallet.stock).every(v => v === 0)).toBe(true)
    expect(wallet.owned).toEqual({})
  })

  it('fetches the signed-in wallet from the gateway', async () => {
    const product = MALL_PRODUCTS[0]
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true,
      wallet: { credits: 10000, stock: { [product.id]: product.stock }, owned: {} },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const wallet = await fetchMallWallet()
    expect(wallet.credits).toBe(10000)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/mall/wallet')
  })

  it('posts product ids, quantities and the idempotency key, then applies the returned wallet', async () => {
    const product = MALL_PRODUCTS.find(p => p.storeId === 'mall-bags')!
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true,
      total: product.price * 2,
      order_id: 'order-123',
      replayed: false,
      wallet: { credits: 10000 - product.price * 2, stock: { [product.id]: product.stock - 2 }, owned: { [product.id]: 2 } },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await purchaseMallItems('mall-bags', [{ productId: product.id, qty: 2 }], 'retry-key-123')
    expect(result).toMatchObject({
      ok: true, total: product.price * 2, orderId: 'order-123', replayed: false,
      state: { credits: 10000 - product.price * 2 },
    })
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(JSON.parse(String(init.body))).toEqual({
      store_id: 'mall-bags',
      items: [{ product_id: product.id, qty: 2 }],
      idempotency_key: 'retry-key-123',
    })
  })

  it('keeps the same key while the cart is unchanged and rotates it after edits', () => {
    const same = checkoutKeyFor('key-1', 'mall-bags-0:2', 'mall-bags-0:2')
    expect(same).toBe('key-1')
    const changed = checkoutKeyFor('key-1', 'mall-bags-0:2', 'mall-bags-0:3')
    expect(changed).not.toBe('key-1')
    expect(changed.length).toBeGreaterThan(8)
  })

  it('loads purchase history and the credit ledger from the gateway', async () => {
    const product = MALL_PRODUCTS.find(p => p.storeId === 'mall-bags')!
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (String(url).includes('/api/mall/transactions')) {
        return Promise.resolve(jsonResponse({
          success: true,
          transactions: [
            { transaction_id: 2, type: 'purchase', amount: -product.price, balance_after: 10000 - product.price, currency: 'ORV', order_id: 'order-123', description: 'Purchase at mall-bags', created_at: '2026-01-02T00:00:00Z' },
            { transaction_id: 1, type: 'initial_allocation', amount: 10000, balance_after: 10000, currency: 'ORV', order_id: null, description: 'Initial', created_at: '2026-01-01T00:00:00Z' },
          ],
          pagination: { total: 2 },
        }))
      }
      return Promise.resolve(jsonResponse({
        success: true,
        purchases: [{
          order_id: 'order-123', store_id: 'mall-bags', total: product.price, currency: 'ORV',
          status: 'completed', created_at: '2026-01-02T00:00:00Z',
          lines: [{ product_id: product.id, name: product.name, unit_price: product.price, qty: 1, line_total: product.price }],
        }],
        pagination: { total: 1 },
      }))
    })
    vi.stubGlobal('fetch', fetchMock)
    const history = await fetchMallHistory(5)
    expect(history.totalTransactions).toBe(2)
    expect(history.totalPurchases).toBe(1)
    expect(history.transactions[0]).toMatchObject({ type: 'purchase', amount: -product.price, orderId: 'order-123' })
    expect(history.purchases[0].lines).toEqual([{
      productId: product.id, name: product.name, unitPrice: product.price, qty: 1, lineTotal: product.price,
    }])
    expect(fetchMock.mock.calls.map(call => String(call[0]))).toEqual([
      expect.stringContaining('/api/mall/transactions?limit=5'),
      expect.stringContaining('/api/mall/purchases?limit=5'),
    ])
  })

  it('drops malformed history rows rather than inventing balances', () => {
    const history = historyFromServer(
      [{ type: 'purchase', amount: -10, balance_after: 90 }, { type: '', amount: 5, balance_after: 95 }],
      [{ order_id: 'ok', total: 10, lines: [{ product_id: 'p', qty: 1 }] }, { order_id: '', total: 99 }],
    )
    expect(history.transactions).toHaveLength(1)
    expect(history.transactions[0].balanceAfter).toBe(90)
    expect(history.purchases).toHaveLength(1)
    expect(history.purchases[0].lines[0]).toMatchObject({ productId: 'p', name: 'p', qty: 1 })
  })

  it('surfaces the server error message when checkout is refused', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      detail: { message: 'Not enough Orvyne credits. Nothing was charged.', reason: 'insufficient-credits' },
    }, 409, 'Conflict')))
    const result = await purchaseMallItems('mall-couture', [{ productId: 'mall-couture-0', qty: 2 }])
    expect(result).toEqual({ ok: false, message: 'Not enough Orvyne credits. Nothing was charged.' })
  })

  it('starts the client view from zero credits until the gateway responds', () => {
    const local = initialMallState()
    expect(local.credits).toBe(0)
    expect(local.cart).toEqual([])
  })
})
