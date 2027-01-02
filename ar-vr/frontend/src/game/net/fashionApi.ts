import type { LookItem } from '../state/types'
import { api } from '../../lib/api'

export interface WardrobeItemMeta {
  item_id?: string
  favorite: boolean
  archived: boolean
  tags: string[]
  occasions: string[]
  seasons: string[]
  notes: string
  customization: Record<string, unknown>
  updated_at?: string | null
}

export interface WardrobeItem {
  item_id: string
  name?: string
  category?: string
  color?: string
  fabric?: string
  brand?: string
  image_url?: string | null
  /** Gateway-side organisation overlay (WYA stays the garment source of truth). */
  meta?: WardrobeItemMeta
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

export interface WardrobeMetaPatch {
  favorite?: boolean
  archived?: boolean
  tags?: string[]
  occasions?: string[]
  seasons?: string[]
  notes?: string
  customization?: Record<string, unknown>
}

/** Organise/customise one wardrobe item (favourite, tags, design overlay). */
export async function updateWardrobeMeta(itemId: string, patch: WardrobeMetaPatch): Promise<WardrobeItemMeta> {
  const response = await api<{ meta: WardrobeItemMeta }>(`/api/wardrobe/items/${encodeURIComponent(itemId)}/meta`, {
    method: 'PUT',
    body: JSON.stringify(patch),
  })
  return response.meta
}

export async function resetWardrobeMeta(itemId: string): Promise<{ removed: boolean }> {
  return api<{ removed: boolean }>(`/api/wardrobe/items/${encodeURIComponent(itemId)}/meta`, { method: 'DELETE' })
}

export interface WearHistoryEntry {
  item_id: string
  count: number
  last_worn_at: string
}

export async function loadWearHistory(limit = 40): Promise<WearHistoryEntry[]> {
  const response = await api<{ items?: WearHistoryEntry[] }>(`/api/wardrobe/wear-history?limit=${limit}`)
  return Array.isArray(response.items) ? response.items : []
}

export interface FashionBrand {
  brand_id: string
  owner_id: string
  name: string
  slug: string
  tagline: string
  description: string
  aesthetic: string
  price_tier: string
  palette: string[]
  logo: Record<string, unknown>
  visibility: string
  reputation: number
  followers: number
  following: boolean
  status: string
  my_role: string | null
  members: Array<{ user_id: string; role: string }>
  collection_count: number
}

export interface FashionCollection {
  collection_id: string
  brand_id: string
  title: string
  season: string
  year: number
  theme: string
  description: string
  status: string
  looks: Array<Record<string, unknown>>
  tags: string[]
  published_at: string | null
}

export async function listFashionBrands(query = '', mine = false): Promise<FashionBrand[]> {
  const params = new URLSearchParams({ q: query, mine: String(mine) })
  const response = await api<{ brands?: FashionBrand[] }>(`/api/fashion/brands?${params.toString()}`)
  return Array.isArray(response.brands) ? response.brands : []
}

export async function createFashionBrand(input: {
  name: string
  tagline?: string
  description?: string
  aesthetic?: string
  price_tier?: string
  palette?: string[]
  visibility?: string
}): Promise<FashionBrand> {
  const response = await api<{ brand: FashionBrand }>('/api/fashion/brands', {
    method: 'POST',
    body: JSON.stringify(input),
  })
  return response.brand
}

export async function followFashionBrand(brandId: string, follow: boolean): Promise<FashionBrand> {
  const response = await api<{ brand: FashionBrand }>(`/api/fashion/brands/${encodeURIComponent(brandId)}/follow`, {
    method: follow ? 'POST' : 'DELETE',
  })
  return response.brand
}

export async function listBrandCollections(brandId: string, includeDrafts = false): Promise<FashionCollection[]> {
  const response = await api<{ collections?: FashionCollection[] }>(
    `/api/fashion/brands/${encodeURIComponent(brandId)}/collections?include_drafts=${includeDrafts}`,
  )
  return Array.isArray(response.collections) ? response.collections : []
}

export async function createFashionCollection(brandId: string, input: {
  title: string
  season?: string
  year?: number
  theme?: string
  description?: string
  looks?: Array<Record<string, unknown>>
  tags?: string[]
}): Promise<FashionCollection> {
  const response = await api<{ collection: FashionCollection }>(
    `/api/fashion/brands/${encodeURIComponent(brandId)}/collections`,
    { method: 'POST', body: JSON.stringify(input) },
  )
  return response.collection
}

export async function setFashionCollectionStatus(collectionId: string, status: string): Promise<FashionCollection> {
  const response = await api<{ collection: FashionCollection }>(
    `/api/fashion/collections/${encodeURIComponent(collectionId)}/status`,
    { method: 'POST', body: JSON.stringify({ status }) },
  )
  return response.collection
}

export interface RunwayEntry {
  user_id: string
  look: Record<string, unknown>
  score: Record<string, unknown>
  votes: number
}

export interface RunwayShow {
  show_id: string
  host_user_id: string
  brand_id: string | null
  title: string
  theme: string
  venue_id: string
  status: 'open' | 'judging' | 'closed'
  max_entries: number
  can_manage: boolean
  my_entry: string | null
  my_vote: string | null
  votes: number
  judging: Record<string, unknown>
  closed_at: string | null
  entries: RunwayEntry[]
}

export async function listRunwayShows(mine = false): Promise<RunwayShow[]> {
  const response = await api<{ shows?: RunwayShow[] }>(`/api/runway/shows?mine=${mine}`)
  return Array.isArray(response.shows) ? response.shows : []
}

export async function createRunwayShow(input: { title: string; theme?: string; venue_id?: string; brand_id?: string; max_entries?: number }): Promise<RunwayShow> {
  const response = await api<{ show: RunwayShow }>('/api/runway/shows', { method: 'POST', body: JSON.stringify(input) })
  return response.show
}

export async function submitRunwayLook(showId: string, items: LookItem[], note = ''): Promise<RunwayShow> {
  const response = await api<{ show: RunwayShow }>(`/api/runway/shows/${encodeURIComponent(showId)}/entries`, {
    method: 'POST',
    body: JSON.stringify({ items, note }),
  })
  return response.show
}

export async function voteRunwayShow(showId: string, entryUserId: string): Promise<RunwayShow> {
  const response = await api<{ show: RunwayShow }>(`/api/runway/shows/${encodeURIComponent(showId)}/votes`, {
    method: 'POST',
    body: JSON.stringify({ entry_user_id: entryUserId }),
  })
  return response.show
}

export async function closeRunwayShow(showId: string): Promise<RunwayShow> {
  const response = await api<{ show: RunwayShow }>(`/api/runway/shows/${encodeURIComponent(showId)}/close`, { method: 'POST' })
  return response.show
}

export interface RecommendedOutfit {
  style?: string
  name?: string
  items?: Array<Record<string, unknown>>
  [key: string]: unknown
}

/** WYA outfit suggestions from the pieces the player already owns. */
export async function loadOutfitRecommendations(): Promise<RecommendedOutfit[]> {
  const response = await api<{ recommendations?: RecommendedOutfit[] }>('/api/wardrobe/outfit-recommendations', {
    method: 'POST',
    body: JSON.stringify({}),
  })
  return Array.isArray(response.recommendations) ? response.recommendations : []
}

export interface LookMetaPatch {
  name?: string
  rating?: number
  tags?: string[]
  occasions?: string[]
  seasons?: string[]
  favorite?: boolean
  notes?: string
}

export async function updateLookMeta(lookId: string, patch: LookMetaPatch): Promise<{ look_id: string; meta: Record<string, unknown> }> {
  return api(`/api/integrate/looks/${encodeURIComponent(lookId)}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  })
}

export async function duplicateLook(lookId: string): Promise<{ look_id: string; source_look_id: string }> {
  return api(`/api/integrate/looks/${encodeURIComponent(lookId)}/duplicate`, { method: 'POST' })
}

export async function shareLook(lookId: string, targetUserId: string, note = ''): Promise<{ look_id: string; shared_with: string; replayed: boolean }> {
  return api(`/api/integrate/looks/${encodeURIComponent(lookId)}/share`, {
    method: 'POST',
    body: JSON.stringify({ target_user_id: targetUserId, note }),
  })
}

export interface BodyProfile {
  proportions: Record<string, number>
  measurements_cm: Record<string, number>
  shape: string
  avatar_type: string
  preset: string
  version: number
  updated_at?: string | null
}

export interface BodyPreset {
  name: string
  proportions: Record<string, number>
}

/** The shared body profile used by fitting, styling and measurements. */
export async function loadBodyProfile(): Promise<BodyProfile> {
  const response = await api<{ body: BodyProfile }>('/api/fashion/body')
  return response.body
}

export async function updateBodyProfile(input: {
  proportions?: Record<string, number>
  measurements_cm?: Record<string, number>
  avatar_type?: string
  preset?: string
}): Promise<BodyProfile> {
  const response = await api<{ body: BodyProfile }>('/api/fashion/body', {
    method: 'PUT',
    body: JSON.stringify(input),
  })
  return response.body
}

export async function loadBodyPresets(): Promise<BodyPreset[]> {
  const response = await api<{ presets?: BodyPreset[] }>('/api/fashion/body/presets')
  return Array.isArray(response.presets) ? response.presets : []
}

export interface BoutiquePartner {
  user_id: string
  share_percent: number
  added_at?: string
}

/** One player-owned boutique as returned by the business APIs. */
export interface BoutiqueStaff {
  employee_id: string
  name: string
  role: string
  salary: number
  hired_at?: string
}

export interface BoutiqueStockEntry {
  item_id: string
  name: string
  price: number
  qty: number
  supplier_id?: string
  unit_cost?: number
}

export interface PlayerBoutique {
  boutique_id: string
  owner_id: string
  name: string
  kind?: string
  destination_id?: string
  status: string
  stock?: BoutiqueStockEntry[]
  stock_units: number
  revenue: number
  reputation: number
  partners: BoutiquePartner[]
  role: 'owner' | 'partner'
  share_percent: number
  price_multiplier?: number
  hours?: Record<string, number>
  employees?: BoutiqueStaff[]
  rent_due?: number
  payroll_daily?: number
}

export interface BoutiqueSaleResult {
  boutique: PlayerBoutique
  paid: number
  quantity: number
  payouts: { user_id: string; amount: number }[]
  replayed?: boolean
}

export interface SupplyCatalogueEntry {
  sku: string
  item_id: string
  name: string
  category: string
  supplier_id: string
  unit_cost: number
  suggested_price: number
  min_tier?: string
  appearance?: Record<string, unknown>
}

export interface SupplyOrder {
  order_id: string
  boutique_id: string
  owner_id: string
  supplier_id: string
  item_id: string
  name: string
  sku: string
  qty: number
  unit_cost: number
  total_cost: number
  status: string
  created_at?: string
}

export interface SupplyOrderResult {
  order: SupplyOrder
  boutique: PlayerBoutique
  paid: number
  list_cost: number
  discount_percent: number
  reputation_tier: string
}

/** Wholesale catalogue for player boutiques (tier-gated SKUs are marked). */
/** Update a boutique's price multiplier and opening hours (owner/partner). */
export async function setBoutiquePricing(
  boutiqueId: string,
  multiplier: number,
  hours?: { open: number; close: number },
): Promise<PlayerBoutique> {
  const response = await api<{ boutique: PlayerBoutique }>(
    `/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/pricing`,
    { method: 'PATCH', body: JSON.stringify({ multiplier, hours }) },
  )
  return response.boutique
}

/** Hire one staff member for a boutique (owner/partner). */
export async function hireBoutiqueStaff(
  boutiqueId: string,
  input: { name: string; role?: string; salary?: number },
): Promise<{ boutique: PlayerBoutique; employee: BoutiqueStaff }> {
  return api<{ boutique: PlayerBoutique; employee: BoutiqueStaff }>(
    `/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/staff`,
    { method: 'POST', body: JSON.stringify(input) },
  )
}

export async function loadSupplyCatalogue(): Promise<SupplyCatalogueEntry[]> {
  const response = await api<{ catalogue?: SupplyCatalogueEntry[] }>('/api/fashion/supply-catalogue')
  return Array.isArray(response.catalogue) ? response.catalogue : []
}

export async function placeSupplyOrder(boutiqueId: string, sku: string, qty: number): Promise<SupplyOrderResult> {
  return api<SupplyOrderResult>(`/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/supply-orders`, {
    method: 'POST',
    body: JSON.stringify({ sku, qty }),
  })
}

export async function loadSupplyOrders(boutiqueId: string): Promise<SupplyOrder[]> {
  const response = await api<{ orders?: SupplyOrder[] }>(`/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/supply-orders`)
  return Array.isArray(response.orders) ? response.orders : []
}

export interface MyBoutiques {
  user_id: string
  owned: PlayerBoutique[]
  partnered: PlayerBoutique[]
  total: number
  reputation: {
    score: number
    tier: string
    tier_name: string
    perks: {
      wholesale_discount_percent: number
      premium_supply_access: boolean
      export_market_access: boolean
    }
  }
}

/** Boutiques you own or partner in, with your effective revenue share. */
export async function loadMyBoutiques(): Promise<MyBoutiques> {
  const response = await api<MyBoutiques & { success?: boolean }>('/api/fashion/boutiques/mine')
  return response
}

/** Add or update one partner's revenue share (owner only). */
export async function addBoutiquePartner(boutiqueId: string, userId: string, sharePercent: number): Promise<PlayerBoutique> {
  const response = await api<{ boutique: PlayerBoutique }>(
    `/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/partners`,
    { method: 'POST', body: JSON.stringify({ user_id: userId, share_percent: sharePercent }) },
  )
  return response.boutique
}

export interface FashionStudioState {
  studio_id: string
  user_id: string
  level: number
  capacity: number
  materials: Record<string, number>
  employees: { name: string; role: string; salary: number }[]
}

export interface ProductionOrder {
  order_id: string
  design_id?: string
  collection_id?: string | null
  item_name: string
  category: string
  quantity: number
  quality?: number
  cost?: number
  progress: number
  status: string
  due_day?: number
  started_day?: number
  failures?: number
  materials?: Record<string, number>
  created_at?: string
  days_required?: number
  days_elapsed?: number
}

export async function loadFashionStudio(): Promise<FashionStudioState> {
  const res = await api<{ studio: FashionStudioState }>('/api/fashion/studio')
  return res.studio
}

export async function upgradeFashionStudio(): Promise<FashionStudioState> {
  const res = await api<{ studio: FashionStudioState }>('/api/fashion/studio/upgrade', { method: 'POST', body: '{}' })
  return res.studio
}

export async function buyStudioMaterial(material: string, quantity = 5): Promise<unknown> {
  return api('/api/fashion/studio/materials', {
    method: 'POST',
    body: JSON.stringify({ material, quantity }),
  })
}

export async function listProductionOrders(): Promise<ProductionOrder[]> {
  const res = await api<{ orders?: ProductionOrder[] }>('/api/fashion/studio/production')
  return Array.isArray(res.orders) ? res.orders : []
}

export async function startProduction(input: {
  item_name: string
  category?: string
  quantity?: number
}): Promise<ProductionOrder> {
  const res = await api<{ order: ProductionOrder }>('/api/fashion/studio/production', {
    method: 'POST',
    body: JSON.stringify(input),
  })
  return res.order
}

export async function advanceProduction(orderId: string, days = 1): Promise<ProductionOrder> {
  const res = await api<{ order: ProductionOrder }>(`/api/fashion/studio/production/${encodeURIComponent(orderId)}/advance`, {
    method: 'POST',
    body: JSON.stringify({ days }),
  })
  return res.order
}

export async function cancelProduction(orderId: string): Promise<ProductionOrder> {
  const res = await api<{ order: ProductionOrder }>(`/api/fashion/studio/production/${encodeURIComponent(orderId)}`, {
    method: 'DELETE',
  })
  return res.order
}

/** Remove a partner from a boutique (owner only). */
export async function removeBoutiquePartner(boutiqueId: string, partnerId: string): Promise<PlayerBoutique> {
  const response = await api<{ boutique: PlayerBoutique }>(
    `/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/partners/${encodeURIComponent(partnerId)}`,
    { method: 'DELETE' },
  )
  return response.boutique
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
  avatar?: {
    build?: number
    build_scale?: number
    body?: { height_m: number; build: number; shoulder_width: number; head_scale: number; leg_length: number }
  }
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

/** Every open boutique in the world, newest reputation first (customer view). */
export async function loadBoutiques(limit = 20): Promise<PlayerBoutique[]> {
  const response = await api<{ boutiques?: PlayerBoutique[] }>(`/api/fashion/boutiques?limit=${limit}`)
  return Array.isArray(response?.boutiques) ? response.boutiques : []
}

/** Buy a stocked piece from a player boutique. The key makes retries safe. */
export async function buyFromBoutique(
  boutiqueId: string,
  itemId: string,
  qty = 1,
  idempotencyKey?: string,
): Promise<BoutiqueSaleResult> {
  return api<BoutiqueSaleResult>(`/api/fashion/boutiques/${encodeURIComponent(boutiqueId)}/sales`, {
    method: 'POST',
    body: JSON.stringify({ item_id: itemId, qty, idempotency_key: idempotencyKey }),
  })
}

export interface FashionOutfitPreset {
  outfit_id: string
  name: string
  items: Array<{ item_id: string; name?: string; category?: string; slot?: string; color?: string; fabric?: string }>
  tags: string[]
  wear_count?: number
  updated_at?: string
}

/** Saved outfit presets (jewellery sets are presets tagged `jewellery-set`). */
export async function listFashionOutfits(params: { tag?: string; limit?: number } = {}): Promise<FashionOutfitPreset[]> {
  const query = new URLSearchParams()
  if (params.tag) query.set('tag', params.tag)
  if (params.limit) query.set('limit', String(params.limit))
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const response = await api<{ outfits?: FashionOutfitPreset[] }>(`/api/fashion/outfits${suffix}`)
  return Array.isArray(response.outfits) ? response.outfits : []
}

export async function saveFashionOutfit(input: {
  name: string
  items: Array<Record<string, unknown>>
  tags?: string[]
}): Promise<FashionOutfitPreset> {
  const response = await api<{ outfit?: FashionOutfitPreset }>('/api/fashion/outfits', {
    method: 'POST',
    body: JSON.stringify(input),
  })
  if (!response.outfit) throw new Error('The outfit was not saved.')
  return response.outfit
}

export async function deleteFashionOutfit(outfitId: string): Promise<void> {
  await api(`/api/fashion/outfits/${encodeURIComponent(outfitId)}`, { method: 'DELETE' })
}
