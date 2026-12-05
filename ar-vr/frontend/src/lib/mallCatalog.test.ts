import { describe, expect, it } from 'vitest'
import { MALL_STORES } from './mall'
import { MALL_PRODUCTS, addToCart, cartTotal, checkout, initialMallState, productsFor, removeFromCart, sellsGoods } from './mallCatalog'

describe('mall catalogue', () => {
  it('stocks every scenery shop and no station shop', () => {
    for (const s of MALL_STORES) expect(sellsGoods(s.id)).toBe(s.kind === 'scenery')
    expect(new Set(MALL_PRODUCTS.map(p => p.id)).size).toBe(MALL_PRODUCTS.length)
    expect(MALL_PRODUCTS.every(p => p.price > 0 && p.stock > 0)).toBe(true)
  })
  it('buys goods: debits credits, reduces stock, clears the cart', () => {
    const p = productsFor('mall-bags')[0]
    let s = addToCart(initialMallState(500), p.id, 2)
    expect(cartTotal(s)).toBe(p.price * 2)
    const r = checkout(s)
    expect(r.ok).toBe(true)
    if (r.ok) {
      expect(r.state.credits).toBe(500 - p.price * 2)
      expect(r.state.stock[p.id]).toBe(p.stock - 2)
      expect(r.state.owned[p.id]).toBe(2)
      expect(r.state.cart).toEqual([])
    }
  })
  it('refuses over-stock, unknown items and bad quantities when adding', () => {
    const p = productsFor('mall-couture')[0]
    const s = initialMallState()
    expect(addToCart(s, p.id, p.stock + 1)).toBe(s)
    expect(addToCart(s, 'nope')).toBe(s)
    expect(addToCart(s, p.id, 0)).toBe(s)
    expect(addToCart(addToCart(s, p.id, p.stock), p.id, 1).cart[0].qty).toBe(p.stock)
  })
  it('fails atomically on insufficient credits, empty cart and stale stock', () => {
    const p = productsFor('mall-couture')[0]
    const poor = addToCart(initialMallState(10), p.id)
    const r = checkout(poor)
    expect(r).toMatchObject({ ok: false, reason: 'insufficient-credits' })
    expect(r.state).toBe(poor)
    expect(checkout(initialMallState())).toMatchObject({ ok: false, reason: 'empty' })
    const stale = { ...addToCart(initialMallState(), p.id), stock: { ...initialMallState().stock, [p.id]: 0 } }
    expect(checkout(stale)).toMatchObject({ ok: false, reason: 'out-of-stock' })
  })
  it('removes lines from the cart', () => {
    const p = productsFor('mall-books')[0]
    expect(removeFromCart(addToCart(initialMallState(), p.id), p.id).cart).toEqual([])
  })
})
