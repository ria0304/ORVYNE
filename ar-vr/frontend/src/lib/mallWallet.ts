import { MALL_PRODUCTS, initialMallState, type MallState } from './mallCatalog'

/**
 * Per-user persistence for the Galleria goods shops.
 *
 * Honest scope: state is stored in this browser's localStorage under the signed-in ORVYNE user id, so it survives
 * reloads and logout/login on this device and is never shared between users on it. It is not synced across devices
 * and is not a server record. Credits are an in-world currency; no payment service is involved.
 *
 * Stored data is untrusted (it can be edited or come from an older catalogue), so `loadMall` rebuilds a valid
 * state from the live catalogue rather than trusting it. The cart is deliberately not persisted.
 */
const KEY_PREFIX = 'orvyne.mall.v1.'
const MAX_CREDITS = 1_000_000

type Store = Pick<Storage, 'getItem' | 'setItem'>

export const mallStorageKey = (userId: string) => `${KEY_PREFIX}${userId}`

function safeStorage(): Storage | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage } catch { return null }
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

/** Turn arbitrary parsed JSON into a state that is valid for the current catalogue. */
export function sanitiseMallState(raw: unknown, fresh: MallState = initialMallState()): MallState {
  if (!isRecord(raw)) return fresh
  const credits = typeof raw.credits === 'number' && Number.isFinite(raw.credits) && raw.credits >= 0
    ? Math.min(Math.floor(raw.credits), MAX_CREDITS) : fresh.credits
  const stock = { ...fresh.stock }
  const owned: Record<string, number> = {}
  const storedStock = isRecord(raw.stock) ? raw.stock : {}
  const storedOwned = isRecord(raw.owned) ? raw.owned : {}
  for (const p of MALL_PRODUCTS) {
    const s = storedStock[p.id]
    if (typeof s === 'number' && Number.isInteger(s) && s >= 0 && s <= p.stock) stock[p.id] = s
    const o = storedOwned[p.id]
    if (typeof o === 'number' && Number.isInteger(o) && o > 0 && o <= p.stock) owned[p.id] = o
  }
  return { credits, stock, cart: [], owned }
}

export function loadMall(userId: string, storage: Pick<Storage, 'getItem'> | null = safeStorage()): MallState {
  if (!userId || !storage) return initialMallState()
  try {
    const text = storage.getItem(mallStorageKey(userId))
    return text ? sanitiseMallState(JSON.parse(text)) : initialMallState()
  } catch { return initialMallState() }
}

/** Returns false when nothing could be stored, so the UI can say progress will not survive a reload. */
export function saveMall(userId: string, state: MallState, storage: Store | null = safeStorage()): boolean {
  if (!userId || !storage) return false
  try {
    storage.setItem(mallStorageKey(userId), JSON.stringify({ credits: state.credits, stock: state.stock, owned: state.owned }))
    return true
  } catch { return false }
}
