import { api } from '../../lib/api'
import type { HomeFurnitureItem } from '../state/types'

/**
 * Creator + marketplace client (Priority 6): the Studio drawer speaks to
 * the same gateway creation/marketplace services the web Studio uses —
 * create, publish (pending moderation), discover, buy with ORV, and then
 * place what you own into your actual game home. Ownership is server-side
 * (MarketplacePurchases), so an imported piece stays yours permanently.
 */

export interface CreationRow {
  creation_id: string
  creator_id?: string
  kind: string
  title: string
  description?: string
  visibility?: string
  moderation_status?: string
  role?: string | null
  current_version?: number
  listing_ids?: string[]
  [key: string]: unknown
}

export interface CreationDetail extends CreationRow {
  data?: CreationSceneData
}

/** A publicly discoverable destination plus its creator and social stats. */
export interface DiscoveryRow extends CreationRow {
  creator_name?: string
  moderation_status?: string
  listing_count?: number
  active_listing_count?: number
  purchase_count?: number
  rating?: number | null
  review_count?: number
}

export interface CreationSceneObject {
  /** Stable per-object id (live co-editing + merges anchor on it). */
  id?: string
  asset_id?: string
  position?: { x?: number; y?: number; z?: number }
  rotation?: { x?: number; y?: number; z?: number }
  scale?: { x?: number; y?: number; z?: number }
  color?: string
  label?: string
  [key: string]: unknown
}

export interface CreationSceneData {
  objects?: CreationSceneObject[]
  theme?: string
  [key: string]: unknown
}

export interface ListingRow {
  listing_id: string
  creation_id: string
  seller_id?: string
  category: string
  title: string
  description?: string
  price_credits: number
  status: string
  rating?: number | null
  review_count?: number
  purchased?: boolean
  wishlisted?: boolean
  mine?: boolean
  [key: string]: unknown
}

export interface OwnedRow {
  purchase_id: string
  listing_id: string
  creation_id: string
  price_credits: number
  created_at?: string | null
  [key: string]: unknown
}

export interface RefundRow {
  refund_id: string
  purchase_id: string
  listing_id: string
  creation_id: string
  amount: number
  reason?: string
  status: string
  resolution_reason?: string
  created_at?: string | null
  resolved_at?: string | null
  [key: string]: unknown
}

export const CREATION_KINDS = [
  'home-design', 'environment', 'building', 'object',
  'fashion-collection', 'jewellery', 'artwork', 'experience',
] as const

export const MARKETPLACE_CATEGORY_OPTIONS = [
  'interior-design', 'home-designs', 'furniture', 'decorations',
  'fashion', 'jewellery', 'public-environments', 'artwork',
  'event-experiences', 'photography', 'accessories',
] as const

export async function listCreations(includePublic = false): Promise<CreationRow[]> {
  const response = await api<{ creations: CreationRow[] }>(
    `/api/creations?include_public=${includePublic ? 'true' : 'false'}`,
  )
  return response.creations ?? []
}

export async function createCreation(input: {
  kind: string
  title: string
  description?: string
}): Promise<CreationRow> {
  return api<CreationRow>('/api/creations', {
    method: 'POST',
    body: JSON.stringify({
      kind: input.kind,
      title: input.title,
      description: input.description ?? '',
      data: { objects: [] },
      visibility: 'private',
    }),
  })
}

export async function getCreation(creationId: string): Promise<CreationDetail> {
  return api<CreationDetail>(`/api/creations/${encodeURIComponent(creationId)}`)
}

/** Save a scene edit as a new immutable version (optimistic concurrency). */
export async function updateCreation(
  creationId: string,
  data: CreationSceneData,
  baseVersion?: number | null,
): Promise<CreationDetail> {
  return api<CreationDetail>(`/api/creations/${encodeURIComponent(creationId)}`, {
    method: 'PUT',
    body: JSON.stringify({
      data,
      ...(typeof baseVersion === 'number' ? { base_version: baseVersion } : {}),
      note: 'Saved from live co-editing',
    }),
  })
}

/** Three-way merge of scene documents (base/local/remote), object by object. */
export async function mergeCreationScene(
  creationId: string,
  base: CreationSceneData,
  local: CreationSceneData,
  remote: CreationSceneData,
): Promise<{ data: CreationSceneData; conflicts: string[] }> {
  return api<{ data: CreationSceneData; conflicts: string[] }>(`/api/creations/${encodeURIComponent(creationId)}/merge`, {
    method: 'POST',
    body: JSON.stringify({ base, local, remote }),
  })
}

export async function publishCreation(input: {
  creationId: string
  category: string
  priceCredits: number
}): Promise<ListingRow> {
  return api<ListingRow>('/api/marketplace/listings', {
    method: 'POST',
    body: JSON.stringify({
      creation_id: input.creationId,
      category: input.category,
      title: '',
      description: '',
      price_credits: input.priceCredits,
    }),
  })
}

export async function searchListings(query = '', category?: string): Promise<ListingRow[]> {
  const params = new URLSearchParams({ limit: '12', sort: 'newest' })
  if (query.trim()) params.set('q', query.trim())
  if (category) params.set('category', category)
  const response = await api<{ listings: ListingRow[] }>(`/api/marketplace/listings?${params.toString()}`)
  return response.listings ?? []
}

export async function purchaseListing(listingId: string): Promise<unknown> {
  return api(`/api/marketplace/listings/${encodeURIComponent(listingId)}/purchase`, {
    method: 'POST',
    body: '{}',
  })
}

export async function listOwned(): Promise<OwnedRow[]> {
  const response = await api<{ owned: OwnedRow[] }>('/api/marketplace/owned')
  return response.owned ?? []
}

/** Every listing I sell, in every moderation state. */
export async function listMyListings(): Promise<ListingRow[]> {
  const response = await api<{ listings: ListingRow[] }>('/api/marketplace/my-listings')
  return response.listings ?? []
}

/** Edit the terms of one of my listings. */
export async function updateListing(
  listingId: string,
  patch: { priceCredits?: number; title?: string; description?: string; category?: string },
): Promise<ListingRow> {
  const body: Record<string, unknown> = {}
  if (patch.priceCredits !== undefined) body.price_credits = patch.priceCredits
  if (patch.title !== undefined) body.title = patch.title
  if (patch.description !== undefined) body.description = patch.description
  if (patch.category !== undefined) body.category = patch.category
  return api<ListingRow>(`/api/marketplace/listings/${encodeURIComponent(listingId)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

/** Take one of my active listings off the market. */
export async function delistListing(listingId: string): Promise<ListingRow> {
  return api<ListingRow>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/delist`, {
    method: 'POST',
    body: '{}',
  })
}

/** Open a refund request for one of my marketplace purchases (admin resolves it). */
export async function requestRefund(purchaseId: string, reason = ''): Promise<RefundRow> {
  return api<RefundRow>(`/api/marketplace/purchases/${encodeURIComponent(purchaseId)}/refund`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

/** My marketplace refund requests and their dispute status. */
export async function listRefunds(): Promise<RefundRow[]> {
  const response = await api<{ refunds: RefundRow[] }>('/api/marketplace/refunds')
  return response.refunds ?? []
}

/**
 * Map a creation scene document onto game-home furniture (Priority 6:
 * marketplace ownership reaches the actual world). Scene objects whose
 * asset id names a known furniture kind become placed pieces at their
 * authored x/z (clamped into the 10×8 plan), with their colour and yaw.
 * Unrecognised assets are skipped honestly — the caller reports how many
 * pieces landed rather than pretending every asset exists in the home.
 */
const ASSET_KIND_ALIASES: [RegExp, string][] = [
  [/sofa|couch/i, 'sofa'],
  [/desk/i, 'desk'],
  [/table/i, 'table'],
  [/chair|stool/i, 'chair'],
  [/lamp|light/i, 'lamp'],
  [/plant|tree|flower/i, 'plant'],
  [/frame|picture|art/i, 'frame'],
  [/shelf|bookcase/i, 'shelf'],
  [/rug|carpet/i, 'rug'],
  [/wardrobe|closet|cabinet/i, 'wardrobe'],
]

const DEFAULT_COLORS: Record<string, string> = {
  sofa: '#8d3f3a', table: '#8f6448', chair: '#8f6448', lamp: '#d8b98a',
  plant: '#3f6b56', frame: '#5b4c63', desk: '#6b4a33', shelf: '#8f6448',
  rug: '#6e3c34', wardrobe: '#5a4133',
}

export function creationSceneToFurniture(
  data: CreationSceneData | undefined | null,
  creationId: string,
): HomeFurnitureItem[] {
  const objects = Array.isArray(data?.objects) ? data.objects : []
  const items: HomeFurnitureItem[] = []
  objects.forEach((object, index) => {
    const assetId = String(object.asset_id ?? '')
    const alias = ASSET_KIND_ALIASES.find(([pattern]) => pattern.test(assetId))
    if (!alias) return
    const kind = alias[1]
    const px = Number(object.position?.x)
    const pz = Number(object.position?.z)
    const x = Number.isFinite(px) ? Math.min(9.7, Math.max(0.3, px)) : 1 + (index % 5)
    const z = Number.isFinite(pz) ? Math.min(7.7, Math.max(0.3, pz)) : 1 + (index % 4)
    const yaw = Number(object.rotation?.y)
    const sceneScale = (Number(object.scale?.x) || 1) + (Number(object.scale?.z) || 1)
    items.push({
      id: `creation-${creationId.slice(-6)}-${kind}-${index}`,
      kind,
      room_id: 'living',
      x: Math.round(x * 100) / 100,
      z: Math.round(z * 100) / 100,
      scale: Math.max(0.5, Math.min(2, Math.round((sceneScale / 2) * 100) / 100)),
      rotation: Number.isFinite(yaw) ? Math.round(((yaw * 180) / Math.PI) % 360) : 0,
      color: typeof object.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(object.color)
        ? object.color
        : DEFAULT_COLORS[kind] ?? '#8f6448',
    })
  })
  return items.slice(0, 40)
}

/** Explore catalogue: approved public destinations with search and sorting. */
export async function discoverCreations(
  query = '',
  kind?: string,
  sort: 'recent' | 'featured' | 'popular' = 'recent',
  limit = 12,
): Promise<{ creations: DiscoveryRow[]; total: number }> {
  const params = new URLSearchParams({ sort, limit: String(limit) })
  if (query.trim()) params.set('q', query.trim())
  if (kind) params.set('kind', kind)
  const response = await api<{ creations: DiscoveryRow[]; total: number }>(
    `/api/creations/discover?${params.toString()}`,
  )
  return { creations: response.creations ?? [], total: response.total ?? 0 }
}

/** Validate a creation and submit it to moderation for public discovery. */
export async function submitCreationForPublication(creationId: string): Promise<CreationRow> {
  return api<CreationRow>(`/api/creations/${encodeURIComponent(creationId)}/publish`, {
    method: 'POST',
  })
}

export async function reportCreation(
  creationId: string,
  category = 'inappropriate',
  reason = '',
): Promise<{ success: boolean; report_id: string; status: string }> {
  return api(`/api/creations/${encodeURIComponent(creationId)}/report`, {
    method: 'POST',
    body: JSON.stringify({ category, reason }),
  })
}

/** Admin-only moderation decision for a submitted creation. */
export async function moderateCreation(
  creationId: string,
  decision: 'approve' | 'reject',
  reason = '',
): Promise<CreationRow> {
  return api<CreationRow>(`/api/creations/${encodeURIComponent(creationId)}/moderate`, {
    method: 'POST',
    body: JSON.stringify({ decision, reason }),
  })
}
