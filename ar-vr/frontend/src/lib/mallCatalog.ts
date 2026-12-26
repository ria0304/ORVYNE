import catalog from '../../../shared/mall_products.json'
import { MALL_STORES } from './mall'

/**
 * Mall retail model: catalogue, cart and a read-only view of server stock/ownership.
 *
 * Prices are in Orvyne credits (in-world currency, not money). The gateway owns the balance, stock and purchases;
 * this module only holds the client cart and the last server snapshot. Station shops (TryOn, WYA, VELARIS) sell nothing.
 */

export interface MallProduct {
  id: string; storeId: string; name: string; price: number; stock: number
  description?: string; category?: string; subcategory?: string
  sizes?: string[]; colors?: string[]; image?: string
  previewType?: string; destination?: string
  variants?: Array<{ id: string; color: string; sizes: string[] }>
}
export interface CartLine { productId: string; qty: number }
export interface MallState { credits: number; stock: Record<string, number>; cart: CartLine[]; owned: Record<string, number> }
export const MALL_PRODUCTS: MallProduct[] = catalog as MallProduct[]

const BY_ID = new Map(MALL_PRODUCTS.map(p => [p.id, p]))
export const productsFor = (storeId: string) => MALL_PRODUCTS.filter(p => p.storeId === storeId)
export const sellsGoods = (storeId: string) => MALL_STORES.some(s => s.id === storeId && s.kind === 'shop') && productsFor(storeId).length > 0

export function initialMallState(credits = 0): MallState {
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
