import { api, ApiError } from './api'
import { MALL_PRODUCTS, type CartLine, type MallState } from './mallCatalog'

const MAX_CREDITS = 1_000_000
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

/**
 * Rebuild the client view from the gateway's wallet. The server is authoritative;
 * malformed or missing values fail closed (zero credits/stock) rather than
 * inventing a balance the user could spend.
 */
export function walletFromServer(raw: unknown): MallState {
  if (!isRecord(raw)) throw new Error('The mall wallet response was invalid.')
  const credits = typeof raw.credits === 'number' && Number.isFinite(raw.credits) && raw.credits >= 0
    ? Math.min(Math.floor(raw.credits), MAX_CREDITS) : 0
  const rawStock = isRecord(raw.stock) ? raw.stock : {}
  const rawOwned = isRecord(raw.owned) ? raw.owned : {}
  const stock: Record<string, number> = {}
  const owned: Record<string, number> = {}
  for (const product of MALL_PRODUCTS) {
    const s = rawStock[product.id]
    stock[product.id] = typeof s === 'number' && Number.isInteger(s) && s >= 0 && s <= product.stock ? s : 0
    const o = rawOwned[product.id]
    if (typeof o === 'number' && Number.isInteger(o) && o > 0 && o <= product.stock) owned[product.id] = o
  }
  return { credits, stock, cart: [], owned }
}

export async function fetchMallWallet(): Promise<MallState> {
  const response = await api<{ wallet?: unknown }>('/api/mall/wallet')
  return walletFromServer(response?.wallet)
}

export type MallPurchaseResult =
  | { ok: true; total: number; state: MallState }
  | { ok: false; message: string }

export async function purchaseMallItems(storeId: string, lines: CartLine[]): Promise<MallPurchaseResult> {
  try {
    const response = await api<{ total?: unknown; wallet?: unknown }>('/api/mall/purchase', {
      method: 'POST',
      body: JSON.stringify({
        store_id: storeId,
        items: lines.map(line => ({ product_id: line.productId, qty: line.qty })),
      }),
    })
    const total = typeof response?.total === 'number' && Number.isFinite(response.total) ? response.total : 0
    return { ok: true, total, state: walletFromServer(response?.wallet) }
  } catch (error) {
    const message = error instanceof ApiError
      ? error.message.replace(/^\d+\s+[^:]+:\s*/, '')
      : 'Could not reach the mall wallet.'
    return { ok: false, message }
  }
}
