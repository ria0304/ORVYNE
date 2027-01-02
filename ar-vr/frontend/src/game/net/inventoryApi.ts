import { api } from '../../lib/api'

export type OwnedItemKind = 'garment' | 'jewellery' | 'accessory' | 'decoration' | 'item'

/** One durable ownership record from the gateway's unified inventory. */
export interface OwnedItem {
  id: number
  item_id: string
  kind: OwnedItemKind
  source: string
  name: string
  quantity: number
  appearance: Record<string, unknown>
  details: Record<string, unknown>
  transaction_id: string
  acquired_at: string | null
}

/** Load the signed-in user's authoritative owned items (optionally by kind). */
export async function loadOwnedItems(kind?: OwnedItemKind): Promise<OwnedItem[]> {
  const query = kind ? `?kind=${encodeURIComponent(kind)}` : ''
  const response = await api<{ items?: OwnedItem[]; count?: number }>(`/api/inventory${query}`)
  return Array.isArray(response.items) ? response.items : []
}
