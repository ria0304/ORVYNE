import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MALL_PRODUCTS, initialMallState } from './mallCatalog'
import { fetchMallWallet, purchaseMallItems, walletFromServer } from './mallApi'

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
      wallet: { credits: 500, stock: { [product.id]: product.stock }, owned: {} },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const wallet = await fetchMallWallet()
    expect(wallet.credits).toBe(500)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/mall/wallet')
  })

  it('posts only product ids and quantities, then applies the returned wallet', async () => {
    const product = MALL_PRODUCTS.find(p => p.storeId === 'mall-bags')!
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      success: true,
      total: product.price * 2,
      wallet: { credits: 500 - product.price * 2, stock: { [product.id]: product.stock - 2 }, owned: { [product.id]: 2 } },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await purchaseMallItems('mall-bags', [{ productId: product.id, qty: 2 }])
    expect(result).toMatchObject({ ok: true, total: product.price * 2, state: { credits: 500 - product.price * 2 } })
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(JSON.parse(String(init.body))).toEqual({
      store_id: 'mall-bags',
      items: [{ product_id: product.id, qty: 2 }],
    })
  })

  it('surfaces the server error message when checkout is refused', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      detail: { message: 'Not enough Orvyne credits. Nothing was charged.', reason: 'insufficient-credits' },
    }, 409, 'Conflict')))
    const result = await purchaseMallItems('mall-couture', [{ productId: 'mall-couture-0', qty: 2 }])
    expect(result).toEqual({ ok: false, message: 'Not enough Orvyne credits. Nothing was charged.' })
  })

  it('keeps local checkout helpers independent from the authoritative wallet', () => {
    const local = initialMallState()
    expect(local.credits).toBe(500)
    expect(local.cart).toEqual([])
  })
})
