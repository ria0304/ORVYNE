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

export interface MallTransaction {
  transactionId: number | null
  type: string
  amount: number
  balanceAfter: number
  currency: string
  orderId: string | null
  description: string
  createdAt: string | null
}

export interface MallPurchaseLine {
  productId: string
  name: string
  unitPrice: number
  qty: number
  lineTotal: number
}

export interface MallPurchase {
  orderId: string
  storeId: string
  total: number
  currency: string
  status: string
  createdAt: string | null
  lines: MallPurchaseLine[]
}

export interface MallHistory {
  transactions: MallTransaction[]
  purchases: MallPurchase[]
  totalTransactions: number
  totalPurchases: number
}

const finiteInt = (value: unknown, fallback = 0): number =>
  typeof value === 'number' && Number.isFinite(value) ? Math.trunc(value) : fallback
const optionalString = (value: unknown): string | null => typeof value === 'string' && value ? value : null

/** Keep history rendering defensive: malformed rows are skipped, not invented. */
export function historyFromServer(transactionsRaw: unknown, purchasesRaw: unknown): MallHistory {
  const transactions = Array.isArray(transactionsRaw) ? transactionsRaw.flatMap((raw): MallTransaction[] => {
    if (!isRecord(raw) || typeof raw.type !== 'string' || !raw.type) return []
    const amount = finiteInt(raw.amount)
    const balanceAfter = finiteInt(raw.balance_after, -1)
    if (!Number.isInteger(amount) || balanceAfter < 0) return []
    return [{
      transactionId: typeof raw.transaction_id === 'number' ? Math.trunc(raw.transaction_id) : null,
      type: raw.type,
      amount,
      balanceAfter,
      currency: typeof raw.currency === 'string' && raw.currency ? raw.currency : 'ORV',
      orderId: optionalString(raw.order_id),
      description: typeof raw.description === 'string' ? raw.description : '',
      createdAt: optionalString(raw.created_at),
    }]
  }) : []
  const purchases = Array.isArray(purchasesRaw) ? purchasesRaw.flatMap((raw): MallPurchase[] => {
    if (!isRecord(raw) || typeof raw.order_id !== 'string' || !raw.order_id) return []
    const lines = Array.isArray(raw.lines) ? raw.lines.flatMap((line): MallPurchaseLine[] => {
      if (!isRecord(line) || typeof line.product_id !== 'string' || !line.product_id) return []
      const qty = finiteInt(line.qty)
      if (qty < 1) return []
      return [{
        productId: line.product_id,
        name: typeof line.name === 'string' && line.name ? line.name : line.product_id,
        unitPrice: finiteInt(line.unit_price),
        qty,
        lineTotal: finiteInt(line.line_total),
      }]
    }) : []
    return [{
      orderId: raw.order_id,
      storeId: typeof raw.store_id === 'string' ? raw.store_id : '',
      total: finiteInt(raw.total),
      currency: typeof raw.currency === 'string' && raw.currency ? raw.currency : 'ORV',
      status: typeof raw.status === 'string' && raw.status ? raw.status : 'completed',
      createdAt: optionalString(raw.created_at),
      lines,
    }]
  }) : []
  return { transactions, purchases, totalTransactions: transactions.length, totalPurchases: purchases.length }
}

export async function fetchMallHistory(limit = 10): Promise<MallHistory> {
  const bounded = Math.max(1, Math.min(50, Math.trunc(limit)))
  const [ledger, orders] = await Promise.all([
    api<{ transactions?: unknown; pagination?: { total?: unknown } }>(`/api/mall/transactions?limit=${bounded}`),
    api<{ purchases?: unknown; pagination?: { total?: unknown } }>(`/api/mall/purchases?limit=${bounded}`),
  ])
  const history = historyFromServer(ledger?.transactions, orders?.purchases)
  const totalTransactions = typeof ledger?.pagination?.total === 'number' ? ledger.pagination.total : history.transactions.length
  const totalPurchases = typeof orders?.pagination?.total === 'number' ? orders.pagination.total : history.purchases.length
  return { ...history, totalTransactions, totalPurchases }
}

export interface MallOwnedItem {
  id: string
  storeId: string
  name: string
  price: number
  owned_qty: number
  description?: string
  category?: string
  subcategory?: string
  image?: string
  destination?: string
  previewType?: string
  colors?: string[]
  sizes?: string[]
}

export async function fetchMallOwned(destination?: string): Promise<MallOwnedItem[]> {
  const q = destination ? `?destination=${encodeURIComponent(destination)}` : ''
  const response = await api<{ items?: unknown[] }>(`/api/mall/owned${q}`)
  const rows = Array.isArray(response?.items) ? response.items : []
  return rows.flatMap((raw): MallOwnedItem[] => {
    if (!isRecord(raw) || typeof raw.id !== 'string' || typeof raw.name !== 'string') return []
    return [{
      id: raw.id,
      storeId: typeof raw.storeId === 'string' ? raw.storeId : '',
      name: raw.name,
      price: finiteInt(raw.price),
      owned_qty: Math.max(0, finiteInt(raw.owned_qty)),
      description: optionalString(raw.description) ?? undefined,
      category: optionalString(raw.category) ?? undefined,
      subcategory: optionalString(raw.subcategory) ?? undefined,
      image: optionalString(raw.image) ?? undefined,
      destination: optionalString(raw.destination) ?? undefined,
      previewType: optionalString(raw.previewType) ?? undefined,
      colors: Array.isArray(raw.colors) ? raw.colors.filter((c): c is string => typeof c === 'string') : undefined,
      sizes: Array.isArray(raw.sizes) ? raw.sizes.filter((s): s is string => typeof s === 'string') : undefined,
    }]
  })
}

export type MallPurchaseResult =
  | { ok: true; total: number; state: MallState; orderId: string | null; replayed: boolean }
  | { ok: false; message: string }

export function newIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') return cryptoApi.randomUUID()
  return `mall-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

/** Reuse a key only while the cart is unchanged, so a failed retry stays idempotent. */
export function checkoutKeyFor(previousKey: string | null, previousSignature: string, signature: string): string {
  return previousKey && previousSignature === signature ? previousKey : newIdempotencyKey()
}

export async function purchaseMallItems(
  storeId: string,
  lines: CartLine[],
  idempotencyKey: string = newIdempotencyKey(),
): Promise<MallPurchaseResult> {
  try {
    const response = await api<{ total?: unknown; wallet?: unknown; order_id?: unknown; replayed?: unknown }>('/api/mall/purchase', {
      method: 'POST',
      body: JSON.stringify({
        store_id: storeId,
        items: lines.map(line => ({ product_id: line.productId, qty: line.qty })),
        idempotency_key: idempotencyKey,
      }),
    })
    const total = typeof response?.total === 'number' && Number.isFinite(response.total) ? response.total : 0
    return {
      ok: true,
      total,
      state: walletFromServer(response?.wallet),
      orderId: typeof response?.order_id === 'string' ? response.order_id : null,
      replayed: response?.replayed === true,
    }
  } catch (error) {
    const message = error instanceof ApiError
      ? error.message.replace(/^\d+\s+[^:]+:\s*/, '')
      : 'Could not reach the mall wallet.'
    return { ok: false, message }
  }
}
