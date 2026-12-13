import type { LookItem } from '../state/types'
import { api } from '../../lib/api'

export interface WardrobeItem {
  item_id: string
  name?: string
  category?: string
  color?: string
  fabric?: string
  brand?: string
  image_url?: string | null
  source?: string
  price?: number
  description?: string
}

export interface MallProduct {
  id: string
  storeId: string
  name: string
  price: number
  stock: number
  description: string
  category: string
  subcategory: string
  image: string
  destination: string
  previewType: string
  colors: string[]
  sizes: string[]
}

export async function loadWardrobe(): Promise<WardrobeItem[]> {
  const response = await api<{ items?: WardrobeItem[] }>('/api/wardrobe')
  return Array.isArray(response.items) ? response.items : []
}

export async function loadMallCatalog(): Promise<MallProduct[]> {
  const response = await api<{ items?: MallProduct[] }>('/api/mall/catalog')
  return Array.isArray(response.items) ? response.items : []
}

export async function loadOwnedMall(): Promise<Record<string, number>> {
  const response = await api<{ items?: MallProduct[] }>('/api/mall/owned')
  const owned: Record<string, number> = {}
  for (const item of response.items ?? []) {
    if (item.id) owned[item.id] = 1
  }
  return owned
}

export async function buyClothing(product: MallProduct): Promise<{ replayed?: boolean; item?: { item_id?: string } }> {
  const key = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `buy-${Date.now()}-${Math.random().toString(36).slice(2)}`
  return api('/api/mall/clothing/purchase', {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
    body: JSON.stringify({
      store_id: product.storeId,
      items: [{ product_id: product.id, qty: 1 }],
      idempotency_key: key,
    }),
  })
}



export interface ScanAddResult {
  success: boolean
  source: string
  item: WardrobeItem & { item_id: string }
  classification: Record<string, unknown>
}

/** Classify a garment photo (local file → data URL) and add it to WYA. */
export async function scanAddGarment(imageDataUrl: string): Promise<ScanAddResult> {
  return api<ScanAddResult>('/api/game/wardrobe/scan-add', {
    method: 'POST',
    body: JSON.stringify({ image: imageDataUrl }),
  })
}

export interface ScorePreviewResult {
  success: boolean
  rating: import('../state/types').Rating
}

/** Smart Mirror score check — preview only, grants nothing. */
export async function scorePreview(items: LookItem[], theme: string): Promise<ScorePreviewResult> {
  return api<ScorePreviewResult>('/api/game/score-preview', {
    method: 'POST',
    body: JSON.stringify({ items, theme }),
  })
}

export interface JewelleryMeshResult {
  mesh_url?: string
  format?: string
  [key: string]: unknown
}

/** Generate a parametric 3D jewellery mesh via VELARIS (display only). */
export async function generateJewelleryMesh(design: {
  jewelry_type: string
  gemstone: string
  metal: string
  carat: number
  shape: string
}): Promise<JewelleryMeshResult> {
  return api<JewelleryMeshResult>('/api/velaris/mesh', {
    method: 'POST',
    body: JSON.stringify(design),
  })
}

/** VELARIS trend designs for the workshop gallery (trends, not a priced catalogue). */
export async function listJewelleryDesigns(): Promise<unknown> {
  return api<unknown>('/api/jewellery/designs')
}
