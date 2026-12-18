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
  /** Priority 2: optional 3D garment asset, fitted onto the avatar. */
  asset_url?: string | null
  representation?: { model_url?: string | null; fidelity?: string | null }
  source?: string
  price?: number
  description?: string
  /** VELARIS catalogue metadata on purchased jewellery projections. */
  slot?: string
  metal?: string
  gemstone?: string
  carat?: number
  shape?: string
  collection?: string
  mall_product_id?: string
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
  /** Authored VELARIS metadata (present on jewellery pieces only). */
  slot?: string
  metal?: string
  gemstone?: string
  carat?: number
  shape?: string
  collection?: string
}

export interface VelarisPiece extends MallProduct {
  slot: string
  owned_qty: number
  owned: boolean
  available_stock: number
  currency: string
}

export interface VelarisCatalogue {
  success: boolean
  source: string
  currency: string
  credits: number
  count: number
  pieces: VelarisPiece[]
}

/** The authored, priced VELARIS catalogue (not trends). */
export async function loadVelarisCatalogue(slot?: string): Promise<VelarisCatalogue> {
  const query = slot && slot !== 'all' ? `?slot=${encodeURIComponent(slot)}` : ''
  return api<VelarisCatalogue>(`/api/velaris/catalogue${query}`)
}

/** Buy one catalogue piece; idempotent replay via the wallet key. */
export async function buyVelarisPiece(pieceId: string, idempotencyKey?: string): Promise<{ replayed?: boolean }> {
  const key = idempotencyKey || (typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `velaris-${Date.now()}-${Math.random().toString(36).slice(2)}`)
  return api<{ replayed?: boolean }>(`/api/velaris/catalogue/${encodeURIComponent(pieceId)}/purchase`, {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
  })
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

export async function buyClothing(product: MallProduct, idempotencyKey?: string): Promise<{ replayed?: boolean; item?: { item_id?: string } }> {
  // VELARIS catalogue pieces buy through the jewellery checkout (wallet +
  // wardrobe projection); clothing buys through WYA-first clothing checkout.
  if (product.category === 'jewellery' || product.destination === 'velaris') {
    return buyVelarisPiece(product.id, idempotencyKey)
  }
  const key = idempotencyKey || (typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `buy-${Date.now()}-${Math.random().toString(36).slice(2)}`)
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

/** Correct a WYA wardrobe item's classification fields. */
export async function updateWardrobeItem(itemId: string, fields: {
  name?: string; category?: string; color?: string; fabric?: string; brand?: string
}): Promise<void> {
  await api(`/api/wardrobe/items/${encodeURIComponent(itemId)}`, {
    method: 'PUT',
    body: JSON.stringify(fields),
  })
}

/** Remove a garment from the WYA wardrobe (owned purchases are refused server-side). */
export async function deleteWardrobeItem(itemId: string): Promise<void> {
  await api(`/api/wardrobe/items/${encodeURIComponent(itemId)}`, { method: 'DELETE' })
}

/** Record a wear in WYA (the gateway wear log is kept separately and summed). */
export async function recordWardrobeWear(itemId: string): Promise<void> {
  await api(`/api/wardrobe/items/${encodeURIComponent(itemId)}/wear`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
}

export interface FitReport {
  success: boolean
  source: string
  physically_accurate_fit: boolean
  category: string
  size: string
  ease_preference: string
  body_cm: Record<string, number>
  garment_cm: Record<string, number>
  ease_cm: Record<string, number>
  ease_metres: number
  verdict: string
  suggested_size: string
  warnings: string[]
  fabric: { fabric: string; label: string; bendingStiffness: number; anisotropy: number; damping: number }
  cloth: { bendingStiffness: number; anisotropy: number; damping: number; quality: string }
  sizes: string[]
  note: string
}

/** Parametric fit report for a garment on the shared avatar (Priority 3). */
export async function loadFitReport(input: {
  garment: { category: string; fabric?: string; size?: string; name?: string }
  avatar?: { build?: number; build_scale?: number }
  size?: string
  easePreference?: string
}): Promise<FitReport> {
  return api<FitReport>('/api/tryon/fit', {
    method: 'POST',
    body: JSON.stringify({
      garment: input.garment,
      avatar: input.avatar ?? {},
      size: input.size,
      ease_preference: input.easePreference,
    }),
  })
}



export interface ScanAddResult {
  success: boolean
  source: string
  item: WardrobeItem & { item_id: string }
  classification: Record<string, unknown>
  /** True when the classifier's category/colour/fabric need a one-tap fix. */
  needs_review?: boolean
  normalised_category?: string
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
  /** Persistent signed GLB reference the shared avatar can wear and reload. */
  mesh_asset_url?: string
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

/** One of the signed-in user's saved workshop designs (parameters, newest first). */
export interface SavedJewelleryDesign {
  design_id: string
  jewelry_type: string | null
  gemstone: string | null
  metal: string | null
  carat: number | null
  shape: string | null
  generated_at: string | null
  times_generated: number
}

/** The user's saved workshop designs — regenerating the mesh for one is how it is worn. */
export async function listSavedJewelleryDesigns(): Promise<SavedJewelleryDesign[]> {
  const response = await api<{ designs?: SavedJewelleryDesign[] }>('/api/jewellery/saved-designs')
  return Array.isArray(response?.designs) ? response.designs : []
}
