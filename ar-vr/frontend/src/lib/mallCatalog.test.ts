import { describe, expect, it } from 'vitest'
import { MALL_STORES } from './mall'
import { MALL_PRODUCTS, addToCart, cartTotal, initialMallState, productsFor, removeFromCart, sellsGoods } from './mallCatalog'

describe('mall catalogue', () => {
  it('stocks every goods shop and no station shop', () => {
    for (const s of MALL_STORES) expect(sellsGoods(s.id)).toBe(s.kind === 'shop')
    expect(new Set(MALL_PRODUCTS.map(p => p.id)).size).toBe(MALL_PRODUCTS.length)
    expect(MALL_PRODUCTS.every(p => p.price > 0 && p.stock > 0)).toBe(true)
    expect(MALL_PRODUCTS.every(p => typeof p.name === 'string' && typeof p.description === 'string' && typeof p.image === 'string')).toBe(true)
    const storeIds = new Set(MALL_STORES.filter(s=>s.kind==='shop').map(s=>s.id))
    expect(MALL_PRODUCTS.every(p => storeIds.has(p.storeId))).toBe(true)
  })
  it('fails closed at zero credits until the server wallet arrives', () => {
    expect(initialMallState().credits).toBe(0)
    expect(initialMallState().cart).toEqual([])
  })
  it('adds goods to the cart and totals them', () => {
    const p = productsFor('mall-bags')[0]
    const s = addToCart(initialMallState(), p.id, 2)
    expect(cartTotal(s)).toBe(p.price * 2)
    expect(s.cart).toEqual([{ productId: p.id, qty: 2 }])
  })
  it('refuses over-stock, unknown items and bad quantities when adding', () => {
    const p = productsFor('mall-couture')[0]
    const s = initialMallState()
    expect(addToCart(s, p.id, p.stock + 1)).toBe(s)
    expect(addToCart(s, 'nope')).toBe(s)
    expect(addToCart(s, p.id, 0)).toBe(s)
    expect(addToCart(addToCart(s, p.id, p.stock), p.id, 1).cart[0].qty).toBe(p.stock)
  })
  it('removes lines from the cart', () => {
    const p = productsFor('mall-books')[0]
    expect(removeFromCart(addToCart(initialMallState(), p.id), p.id).cart).toEqual([])
  })
})
