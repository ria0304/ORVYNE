/**
 * Pure city-building geometry layer.
 *
 * The gateway persists every completed construction project as a
 * `CityBuilding` row whose `metadata` carries a deterministic lot
 * (x/z/rotation/footprint/asset). This module turns those DTOs into the
 * render/collision contract the 3D shell consumes:
 *
 *   * {@link PlacedCityBuilding}  — one positioned, sized building,
 *   * {@link BuildingWallCollider} — four rotated perimeter segments that
 *     drop straight into the existing segment-based collision resolver,
 *   * {@link BuildingRenderDescriptor} — position/size/height for a mesh.
 *
 * It is deliberately THREE-free and framework-free: no scene graph, no React.
 * A small {@link createCityBuildingLayer} store owns the snapshot, coalesces
 * refetches and maps the relay's `city.building_completed` *notice* to a
 * refetch (the relay forwards only the event name, never its payload).
 */
import type { WallCollider } from '../../lib/collision'
import {
  listCityBuildings,
  type CityBuildingDTO,
  type CityBuildingQuery,
} from '../net/cityBuildingsApi'

export const CITY_BUILDING_EVENT = 'city.building_completed'

/** Every relay notice that should make the city layer refetch its snapshot. */
export const CITY_BUILDING_EVENTS: ReadonlySet<string> = new Set([
  CITY_BUILDING_EVENT,
  'city.building_upgraded',
  'city.building_demolished',
  'city.building_rebuilt',
])

/** Half-thickness (m) of the generated perimeter wall colliders. */
export const BUILDING_WALL_HALF_THICKNESS = 0.25

/** Lots farther than this from the origin are treated as corrupt. */
const GEOMETRY_LIMIT = 200

const TWO_PI = Math.PI * 2

/** Statuses whose building no longer exists in the world (dropped entirely). */
const GONE_STATUSES = new Set([
  'demolished',
  'removed',
  'planned',
  'under_construction',
])

/** Statuses that still render but must not block movement (ruined / closed). */
const NON_SOLID_STATUSES = new Set([
  'closed',
  'damaged',
])

const DEFAULT_FOOTPRINT = { width: 12, depth: 10, floors: 1, height: 3.4 }

export interface BuildingFootprint {
  width: number
  depth: number
  floors: number
  height: number
  /** Broad-phase bounding radius (half the rectangle diagonal + setback). */
  collisionRadius: number
}

export interface PlacedCityBuilding {
  id: string
  districtId: string
  destinationId: string
  name: string
  kind: string
  level: number
  status: string
  solid: boolean
  x: number
  z: number
  /** Rotation about Y in radians, normalised to [0, 2π). */
  rotation: number
  footprint: BuildingFootprint
  assetKey: string
  geometryRevision: number
  completedDay: number | null
  /** Architectural identity assigned by the backend (empty on older rows). */
  style: string
  facade: string
  roof: string
}

export interface BuildingWallCollider extends WallCollider {
  buildingId: string
}

export interface BuildingRenderDescriptor {
  id: string
  kind: string
  assetKey: string
  position: { x: number; y: number; z: number }
  rotationY: number
  width: number
  depth: number
  height: number
  floors: number
  /** Stable 32-bit tint seed derived from the building id. */
  tintSeed: number
  style: string
  facade: string
  roof: string
}

export interface BuildingDiff {
  added: string[]
  updated: string[]
  removed: string[]
  unchanged: string[]
}

export interface ApplyResult extends BuildingDiff {
  /** Rows skipped because they carried no usable geometry (e.g. seed venues). */
  skipped: number
  total: number
}

function finiteNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function positiveNumber(value: unknown, fallback: number): number {
  const n = finiteNumber(value)
  return n !== null && n > 0 ? n : fallback
}

function normaliseRotation(value: unknown): number {
  const r = finiteNumber(value)
  if (r === null) return 0
  return ((r % TWO_PI) + TWO_PI) % TWO_PI
}

/** Stable 32-bit string hash (FNV-1a) for deterministic tints/seeds. */
export function hashBuildingId(id: string): number {
  let hash = 0x811c9dc5
  for (let i = 0; i < id.length; i++) {
    hash ^= id.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193)
  }
  return hash >>> 0
}

export function normalizeFootprint(raw: unknown): BuildingFootprint {
  const source = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
  const width = positiveNumber(source.width, DEFAULT_FOOTPRINT.width)
  const depth = positiveNumber(source.depth, DEFAULT_FOOTPRINT.depth)
  const floors = Math.max(1, Math.round(positiveNumber(source.floors, DEFAULT_FOOTPRINT.floors)))
  const height = positiveNumber(source.height, DEFAULT_FOOTPRINT.height)
  const providedRadius = finiteNumber(source.collision_radius)
  const collisionRadius = providedRadius !== null && providedRadius > 0
    ? providedRadius
    : 0.5 * Math.hypot(width, depth)
  return { width, depth, floors, height, collisionRadius }
}

/**
 * Validate and normalise one gateway building row.
 * Returns `null` for rows without a real lot — including the seed venue
 * buildings, which are already represented by the hand-authored scene and
 * must not be duplicated as generic blocks.
 */
export function normalizeCityBuilding(dto: CityBuildingDTO | null | undefined): PlacedCityBuilding | null {
  if (!dto || typeof dto.building_id !== 'string' || dto.building_id === '') return null
  const metadata = (dto.metadata && typeof dto.metadata === 'object'
    ? dto.metadata
    : {}) as Record<string, unknown>

  const x = finiteNumber(metadata.x)
  const z = finiteNumber(metadata.z)
  if (x === null || z === null) return null
  if (Math.abs(x) > GEOMETRY_LIMIT || Math.abs(z) > GEOMETRY_LIMIT) return null

  const kind = typeof dto.building_type === 'string' && dto.building_type ? dto.building_type : 'civic'
  const footprint = normalizeFootprint(metadata.footprint)
  const rotation = normaliseRotation(metadata.rotation)
  const status = typeof dto.status === 'string' && dto.status ? dto.status : 'operational'
  if (GONE_STATUSES.has(status)) return null
  const revision = finiteNumber(metadata.geometry_revision)

  return {
    id: dto.building_id,
    districtId: typeof dto.district_id === 'string' ? dto.district_id : '',
    destinationId: typeof dto.destination_id === 'string' ? dto.destination_id : '',
    name: typeof dto.name === 'string' ? dto.name : dto.building_id,
    kind,
    level: Math.max(1, Math.round(finiteNumber(dto.level) ?? 1)),
    status,
    solid: !NON_SOLID_STATUSES.has(status),
    x,
    z,
    rotation,
    footprint,
    assetKey: typeof metadata.asset_key === 'string' && metadata.asset_key
      ? metadata.asset_key
      : `${kind}-${footprint.floors}f`,
    style: typeof metadata.style === 'string' ? metadata.style : '',
    facade: typeof metadata.facade === 'string' ? metadata.facade : '',
    roof: typeof metadata.roof === 'string' ? metadata.roof : '',
    geometryRevision: revision !== null ? Math.max(1, Math.round(revision)) : 1,
    completedDay: finiteNumber(dto.completed_day) !== null
      ? Math.round(finiteNumber(dto.completed_day) as number)
      : null,
  }
}

export function normalizeCityBuildings(dtos: readonly CityBuildingDTO[] | null | undefined): PlacedCityBuilding[] {
  if (!Array.isArray(dtos)) return []
  const placed: PlacedCityBuilding[] = []
  for (const dto of dtos) {
    const building = normalizeCityBuilding(dto)
    if (building) placed.push(building)
  }
  return placed.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
}

/** World-space rectangle corners (x,z), rotated about the building centre. */
export function buildingCorners(building: PlacedCityBuilding): Array<{ x: number; z: number }> {
  const halfWidth = building.footprint.width / 2
  const halfDepth = building.footprint.depth / 2
  const cos = Math.cos(building.rotation)
  const sin = Math.sin(building.rotation)
  const local: Array<[number, number]> = [
    [-halfWidth, -halfDepth],
    [halfWidth, -halfDepth],
    [halfWidth, halfDepth],
    [-halfWidth, halfDepth],
  ]
  // Three.js rotation about +Y maps local (lx, lz) to
  // x' = lx*cos + lz*sin, z' = -lx*sin + lz*cos.
  return local.map(([lx, lz]) => ({
    x: building.x + lx * cos + lz * sin,
    z: building.z - lx * sin + lz * cos,
  }))
}

/**
 * Four perimeter wall segments for one building. The closed ring keeps the
 * player outside a non-enterable shell using the existing segment collider
 * resolver. Non-solid (damaged/ruined) buildings emit no colliders.
 */
export function buildingWallColliders(building: PlacedCityBuilding): BuildingWallCollider[] {
  if (!building.solid) return []
  const corners = buildingCorners(building)
  const colliders: BuildingWallCollider[] = []
  for (let i = 0; i < corners.length; i++) {
    const a = corners[i]
    const b = corners[(i + 1) % corners.length]
    colliders.push({
      ax: a.x,
      az: a.z,
      bx: b.x,
      bz: b.z,
      r: BUILDING_WALL_HALF_THICKNESS,
      buildingId: building.id,
    })
  }
  return colliders
}

export function buildingsColliders(buildings: readonly PlacedCityBuilding[]): BuildingWallCollider[] {
  return buildings.flatMap(buildingWallColliders)
}

/** Broad-phase circle (centre + bounding radius) for culling/LOD. */
export function buildingBoundingCircle(building: PlacedCityBuilding): { x: number; z: number; radius: number } {
  return { x: building.x, z: building.z, radius: building.footprint.collisionRadius }
}

/** Render-ready box descriptor; the scene maps this to a mesh/instanced box. */
export function buildingRenderDescriptor(building: PlacedCityBuilding): BuildingRenderDescriptor {
  return {
    id: building.id,
    kind: building.kind,
    assetKey: building.assetKey,
    position: { x: building.x, y: 0, z: building.z },
    rotationY: building.rotation,
    width: building.footprint.width,
    depth: building.footprint.depth,
    height: building.footprint.height,
    floors: building.footprint.floors,
    tintSeed: hashBuildingId(building.id),
    style: building.style,
    facade: building.facade,
    roof: building.roof,
  }
}

function signature(building: PlacedCityBuilding): string {
  const round = (n: number) => Math.round(n * 1000) / 1000
  return [
    building.geometryRevision,
    round(building.x),
    round(building.z),
    round(building.rotation),
    round(building.footprint.width),
    round(building.footprint.depth),
    round(building.footprint.height),
    building.footprint.floors,
    building.status,
    building.level,
  ].join('|')
}

function isBuildingArray(
  value: ReadonlyMap<string, PlacedCityBuilding> | readonly PlacedCityBuilding[],
): value is readonly PlacedCityBuilding[] {
  return Array.isArray(value)
}

/** Compare a previous set (map or array) against the next ordered list. */
export function diffBuildings(
  previous: ReadonlyMap<string, PlacedCityBuilding> | readonly PlacedCityBuilding[],
  next: readonly PlacedCityBuilding[],
): BuildingDiff {
  const prevMap = new Map<string, PlacedCityBuilding>()
  if (isBuildingArray(previous)) {
    for (const building of previous) prevMap.set(building.id, building)
  } else {
    for (const [id, building] of previous) prevMap.set(id, building)
  }
  const nextIds = new Set(next.map(building => building.id))
  const diff: BuildingDiff = { added: [], updated: [], removed: [], unchanged: [] }

  for (const building of next) {
    const old = prevMap.get(building.id)
    if (!old) diff.added.push(building.id)
    else if (signature(old) !== signature(building)) diff.updated.push(building.id)
    else diff.unchanged.push(building.id)
  }
  for (const id of prevMap.keys()) {
    if (!nextIds.has(id)) diff.removed.push(id)
  }
  const sort = (values: string[]) => values.sort()
  sort(diff.added); sort(diff.updated); sort(diff.removed); sort(diff.unchanged)
  return diff
}

/** Extract the domain event name from a relay/socket notice or raw event. */
export function worldEventType(notice: unknown): string | null {
  if (typeof notice === 'string') return notice
  if (!notice || typeof notice !== 'object') return null
  const record = notice as Record<string, unknown>
  if (typeof record.event === 'string' && record.event) return record.event
  if (typeof record.event_type === 'string' && record.event_type) return record.event_type
  if (record.type === 'world_event' && typeof record.event === 'string') return record.event
  return null
}

export interface CityBuildingLayer {
  readonly size: number
  readonly revision: number
  readonly loading: boolean
  readonly error: Error | null
  list(): PlacedCityBuilding[]
  get(id: string): PlacedCityBuilding | undefined
  colliders(): BuildingWallCollider[]
  renderDescriptors(): BuildingRenderDescriptor[]
  /** Full reconcile against an unfiltered snapshot (removes absent ids). */
  applySnapshot(dtos: readonly CityBuildingDTO[]): ApplyResult
  /** Upsert only — safe for filtered/paginated fetches and live patches. */
  upsertMany(dtos: readonly CityBuildingDTO[]): ApplyResult
  upsert(building: PlacedCityBuilding): 'added' | 'updated' | 'unchanged'
  remove(id: string): boolean
  /** Fetch + full reconcile; coalesces concurrent calls; never rejects. */
  refresh(query?: CityBuildingQuery): Promise<PlacedCityBuilding[]>
  /** Map a relay `world_event` notice to a coalesced refetch. Returns matched. */
  handleWorldEvent(notice: unknown): boolean
  subscribe(listener: () => void): () => void
  dispose(): void
}

export interface CreateCityBuildingLayerOptions {
  fetchBuildings?: (query?: CityBuildingQuery) => Promise<CityBuildingDTO[]>
}

export function createCityBuildingLayer(
  options: CreateCityBuildingLayerOptions = {},
): CityBuildingLayer {
  const fetchBuildings = options.fetchBuildings ?? listCityBuildings
  const buildings = new Map<string, PlacedCityBuilding>()
  const listeners = new Set<() => void>()

  let revision = 0
  let loading = false
  let error: Error | null = null
  let disposed = false
  let inFlight: Promise<PlacedCityBuilding[]> | null = null
  let dirty = false
  let lastQuery: CityBuildingQuery | undefined

  let cachedRevision = -1
  let cachedList: PlacedCityBuilding[] = []
  let cachedColliders: BuildingWallCollider[] = []
  let cachedDescriptors: BuildingRenderDescriptor[] = []

  function notify(): void {
    for (const listener of [...listeners]) {
      try {
        listener()
      } catch {
        // A broken subscriber must not stop store updates or other listeners.
      }
    }
  }

  function invalidate(): void {
    revision += 1
    cachedRevision = -1
    notify()
  }

  function ensureCache(): void {
    if (cachedRevision === revision) return
    cachedList = [...buildings.values()].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
    cachedColliders = buildingsColliders(cachedList)
    cachedDescriptors = cachedList.map(buildingRenderDescriptor)
    cachedRevision = revision
  }

  function applyNormalized(next: PlacedCityBuilding[], removeMissing: boolean): ApplyResult {
    const diff = diffBuildings(buildings, next)
    const nextIds = new Set(next.map(building => building.id))

    if (removeMissing) {
      for (const id of [...buildings.keys()]) {
        if (!nextIds.has(id)) buildings.delete(id)
      }
    }
    for (const building of next) buildings.set(building.id, building)

    const changed = diff.added.length + diff.updated.length + (removeMissing ? diff.removed.length : 0)
    if (changed > 0) invalidate()

    return {
      ...diff,
      removed: removeMissing ? diff.removed : [],
      skipped: 0,
      total: next.length,
    }
  }

  function applySnapshot(dtos: readonly CityBuildingDTO[]): ApplyResult {
    const rows = Array.isArray(dtos) ? dtos : []
    const normalized = normalizeCityBuildings(rows)
    const result = applyNormalized(normalized, true)
    result.skipped = rows.length - normalized.length
    result.total = rows.length
    return result
  }

  function upsertMany(dtos: readonly CityBuildingDTO[]): ApplyResult {
    const rows = Array.isArray(dtos) ? dtos : []
    const normalized = normalizeCityBuildings(rows)
    const result = applyNormalized(normalized, false)
    result.skipped = rows.length - normalized.length
    result.total = rows.length
    return result
  }

  function upsert(building: PlacedCityBuilding): 'added' | 'updated' | 'unchanged' {
    const existing = buildings.get(building.id)
    if (!existing) {
      buildings.set(building.id, building)
      invalidate()
      return 'added'
    }
    if (signature(existing) === signature(building)) return 'unchanged'
    buildings.set(building.id, building)
    invalidate()
    return 'updated'
  }

  function remove(id: string): boolean {
    if (!buildings.delete(id)) return false
    invalidate()
    return true
  }

  async function refresh(query?: CityBuildingQuery): Promise<PlacedCityBuilding[]> {
    // Concurrent callers share the one in-flight fetch instead of issuing
    // duplicate requests. A world event arriving mid-fetch sets `dirty` so the
    // snapshot is refreshed once more after the current fetch settles.
    if (inFlight) return inFlight
    lastQuery = query
    loading = true
    error = null
    notify()

    const run = async (): Promise<PlacedCityBuilding[]> => {
      try {
        const dtos = await fetchBuildings(query)
        if (!disposed) applySnapshot(dtos)
      } catch (caught) {
        if (!disposed) {
          error = caught instanceof Error ? caught : new Error(String(caught))
          notify()
        }
      } finally {
        loading = false
        inFlight = null
        if (!disposed) notify()
        if (dirty && !disposed) {
          dirty = false
          void refresh(lastQuery)
        }
      }
      ensureCache()
      return cachedList
    }

    const promise = run()
    inFlight = promise
    return promise
  }

  function handleWorldEvent(notice: unknown): boolean {
    const type = worldEventType(notice)
    if (!type || !CITY_BUILDING_EVENTS.has(type)) return false
    if (inFlight) dirty = true
    else void refresh()
    return true
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  function dispose(): void {
    disposed = true
    listeners.clear()
  }

  return {
    get size() {
      return buildings.size
    },
    get revision() {
      return revision
    },
    get loading() {
      return loading
    },
    get error() {
      return error
    },
    list() {
      ensureCache()
      return cachedList
    },
    get(id) {
      return buildings.get(id)
    },
    colliders() {
      ensureCache()
      return cachedColliders
    },
    renderDescriptors() {
      ensureCache()
      return cachedDescriptors
    },
    applySnapshot,
    upsertMany,
    upsert,
    remove,
    refresh,
    handleWorldEvent,
    subscribe,
    dispose,
  }
}
