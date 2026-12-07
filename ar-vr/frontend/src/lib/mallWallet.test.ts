import { describe, expect, it } from 'vitest'
import { addToCart, checkout, initialMallState, productsFor } from './mallCatalog'
import { loadMall, mallStorageKey, sanitiseMallState, saveMall } from './mallWallet'

const memory = () => {
  const data = new Map<string, string>()
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => { data.set(k, v) }, data }
}

const bought = () => {
  const p = productsFor('mall-bags')[0]
  const r = checkout(addToCart(initialMallState(500), p.id, 2))
  if (!r.ok) throw new Error('setup purchase failed')
  return { p, state: r.state }
}

describe('mall wallet persistence', () => {
  it('restores credits, stock and purchases after a reload', () => {
    const store = memory()
    const { p, state } = bought()
    expect(saveMall('u1', state, store)).toBe(true)
    const back = loadMall('u1', store)
    expect(back.credits).toBe(state.credits)
    expect(back.stock[p.id]).toBe(p.stock - 2)
    expect(back.owned[p.id]).toBe(2)
    expect(back.cart).toEqual([])
  })
  it('keeps users apart', () => {
    const store = memory()
    saveMall('u1', bought().state, store)
    expect(loadMall('u2', store)).toEqual(initialMallState())
    expect(mallStorageKey('u1')).not.toBe(mallStorageKey('u2'))
  })
  it('does not persist the cart', () => {
    const store = memory()
    const p = productsFor('mall-books')[0]
    saveMall('u1', addToCart(initialMallState(), p.id), store)
    expect(loadMall('u1', store).cart).toEqual([])
  })
  it('falls back to a fresh state for missing, corrupt or anonymous input', () => {
    const store = memory()
    expect(loadMall('u1', store)).toEqual(initialMallState())
    store.setItem(mallStorageKey('u1'), '{not json')
    expect(loadMall('u1', store)).toEqual(initialMallState())
    expect(loadMall('', store)).toEqual(initialMallState())
    expect(loadMall('u1', null)).toEqual(initialMallState())
    expect(saveMall('', initialMallState(), store)).toBe(false)
    expect(saveMall('u1', initialMallState(), null)).toBe(false)
  })
  it('rejects tampered values instead of trusting them', () => {
    const p = productsFor('mall-couture')[0]
    const s = sanitiseMallState({
      credits: -5, stock: { [p.id]: 9999, ghost: 3 }, owned: { [p.id]: 9999, ghost: 3, [productsFor('mall-books')[0].id]: -1 },
    })
    expect(s.credits).toBe(initialMallState().credits)
    expect(s.stock[p.id]).toBe(p.stock)
    expect(s.owned).toEqual({})
    expect('ghost' in s.stock).toBe(false)
    expect(sanitiseMallState({ credits: 1e12 }).credits).toBe(1_000_000)
    expect(sanitiseMallState(null)).toEqual(initialMallState())
  })
  it('reports a failed write instead of pretending it was saved', () => {
    const full = { getItem: () => null, setItem: () => { throw new Error('quota') } }
    expect(saveMall('u1', initialMallState(), full)).toBe(false)
  })
})
