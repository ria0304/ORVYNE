import { MALL_STORES } from './mall'

/**
 * Mall retail model: stock, prices, a cart and checkout for every Galleria shop.
 *
 * Honest scope: this is a deterministic in-world catalogue. Prices are in Orvyne credits (in-world currency, not
 * money) and checkout moves credits and stock inside the pure state below. Nothing here talks to a payment service.
 * Station shops (TryOn, WYA, VELARIS) sell nothing; they stay wired to their real stations.
 */

export interface MallProduct { id: string; storeId: string; name: string; price: number; stock: number }
export interface CartLine { productId: string; qty: number }
export interface MallState { credits: number; stock: Record<string, number>; cart: CartLine[]; owned: Record<string, number> }
export type CheckoutResult =
  | { ok: true; state: MallState; total: number }
  | { ok: false; state: MallState; reason: 'empty' | 'unknown-product' | 'out-of-stock' | 'insufficient-credits' }

const ITEMS: Record<string, Array<[string, number, number]>> = {
  'mall-denim': [['Indigo straight jeans', 60, 8], ['Selvedge jacket', 95, 4], ['Thread tee', 25, 12]],
  'mall-cafe': [['Flat white', 4, 30], ['Almond croissant', 5, 20]],
  'mall-sneak': [['Stride runner', 85, 6], ['Court classic', 70, 7]],
  'mall-flora': [['Fern in pot', 18, 10], ['Seasonal bouquet', 28, 5]],
  'mall-tech': [['Wireless earbuds', 75, 5], ['Desk lamp', 40, 9]],
  'mall-couture': [['Evening gown', 320, 2], ['Tailored blazer', 180, 3]],
  'mall-active': [['Run tights', 45, 10], ['Training top', 35, 12]],
  'mall-bags': [['Leather tote', 140, 4], ['Card holder', 30, 15]],
  'mall-eyes': [['Round frames', 90, 6], ['Sun frames', 80, 8]],
  'mall-kids': [['Kids parka', 55, 5], ['Kids sneakers', 38, 8]],
  'mall-home': [['Linen throw', 48, 7], ['Ceramic vase', 36, 6]],
  'mall-books': [['Fashion history', 32, 9], ['Sketchbook', 14, 20]],
  'mall-games': [['Arcade token pack', 10, 50]],
  'mall-gifts': [['Gift box', 22, 14], ['Scented candle', 16, 18]],
  'mall-spa': [['Facial voucher', 70, 10], ['Massage voucher', 95, 6]],
}

export const MALL_PRODUCTS: MallProduct[] = Object.entries(ITEMS).flatMap(([storeId, rows]) =>
  rows.map(([name, price, stock], i) => ({ id: `${storeId}-${i}`, storeId, name, price, stock })))

const BY_ID = new Map(MALL_PRODUCTS.map(p => [p.id, p]))
export const productsFor = (storeId: string) => MALL_PRODUCTS.filter(p => p.storeId === storeId)
export const sellsGoods = (storeId: string) => MALL_STORES.some(s => s.id === storeId && s.kind === 'scenery') && productsFor(storeId).length > 0

export function initialMallState(credits = 500): MallState {
  return { credits, stock: Object.fromEntries(MALL_PRODUCTS.map(p => [p.id, p.stock])), cart: [], owned: {} }
}

export function addToCart(state: MallState, productId: string, qty = 1): MallState {
  if (!BY_ID.has(productId) || !Number.isInteger(qty) || qty < 1) return state
  const line = state.cart.find(l => l.productId === productId)
  const wanted = (line?.qty ?? 0) + qty
  if (wanted > (state.stock[productId] ?? 0)) return state
  const cart = line ? state.cart.map(l => l.productId === productId ? { ...l, qty: wanted } : l) : [...state.cart, { productId, qty }]
  return { ...state, cart }
}

export const removeFromCart = (state: MallState, productId: string): MallState =>
  ({ ...state, cart: state.cart.filter(l => l.productId !== productId) })

export function cartTotal(state: MallState): number {
  return state.cart.reduce((sum, l) => sum + (BY_ID.get(l.productId)?.price ?? 0) * l.qty, 0)
}

/** All-or-nothing: any failure leaves the state unchanged and the cart intact. */
export function checkout(state: MallState): CheckoutResult {
  if (!state.cart.length) return { ok: false, state, reason: 'empty' }
  for (const l of state.cart) {
    if (!BY_ID.has(l.productId)) return { ok: false, state, reason: 'unknown-product' }
    if (l.qty > (state.stock[l.productId] ?? 0)) return { ok: false, state, reason: 'out-of-stock' }
  }
  const total = cartTotal(state)
  if (total > state.credits) return { ok: false, state, reason: 'insufficient-credits' }
  const stock = { ...state.stock }, owned = { ...state.owned }
  for (const l of state.cart) {
    stock[l.productId] -= l.qty
    owned[l.productId] = (owned[l.productId] ?? 0) + l.qty
  }
  return { ok: true, total, state: { credits: state.credits - total, stock, cart: [], owned } }
}
