/**
 * ORVYNE world streaming helpers.
 *
 * Large worlds must not load everything at once. These pure functions decide
 * what is visible, which level of detail to use, and what to keep in a bounded
 * LRU cache. They are intentionally renderer-agnostic so the Three.js scene and
 * unit tests share exactly the same policy.
 */

export interface Point3 { x: number; y: number; z: number }

export interface StreamBounds {
  center: Point3
  radius: number
}

export interface StreamableItem {
  id: string
  bounds: StreamBounds
  /** Distance thresholds (ascending) at which the next LOD becomes acceptable. */
  lodDistances: readonly number[]
  /** Relative asset priority; higher stays loaded longer. */
  priority?: number
}

export interface LodLevels { lod: number; maxDistance: number }

export function distance(a: Point3, b: Point3): number {
  return Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z)
}

/** Choose the coarsest LOD that still covers the camera distance. */
export function selectLod(item: StreamableItem, camera: Point3): number {
  const d = Math.max(0, distance(item.bounds.center, camera) - item.bounds.radius)
  for (let index = 0; index < item.lodDistances.length; index += 1) {
    if (d <= item.lodDistances[index]) return index
  }
  return Math.max(0, item.lodDistances.length - 1)
}

export interface CameraLike {
  position: Point3
  forward: Point3
  fov: number
  aspect?: number
  near?: number
  far?: number
}

function normalise(v: Point3): Point3 {
  const length = Math.hypot(v.x, v.y, v.z) || 1
  return { x: v.x / length, y: v.y / length, z: v.z / length }
}

/**
 * Conservative bounding-sphere frustum test. It culls only items clearly
 * outside the view cone, so it never pops something that would be visible.
 */
export function isInFrustum(bounds: StreamBounds, camera: CameraLike): boolean {
  const forward = normalise(camera.forward)
  const toItem = {
    x: bounds.center.x - camera.position.x,
    y: bounds.center.y - camera.position.y,
    z: bounds.center.z - camera.position.z,
  }
  const along = toItem.x * forward.x + toItem.y * forward.y + toItem.z * forward.z
  const far = camera.far ?? 200
  const near = camera.near ?? 0.1
  if (along + bounds.radius < near || along - bounds.radius > far) return false
  const distanceToCenter = Math.hypot(toItem.x, toItem.y, toItem.z)
  // Fully behind the camera.
  if (along < -bounds.radius && distanceToCenter > bounds.radius) return false
  const halfAngle = (Math.max(1, Math.min(179, camera.fov)) * Math.PI) / 360
  if (along <= 0) return distanceToCenter <= bounds.radius
  const angle = Math.atan2(Math.sqrt(Math.max(0, distanceToCenter ** 2 - along ** 2)), along)
  const margin = Math.atan2(bounds.radius, Math.max(0.001, along))
  return angle - margin <= halfAngle
}

export interface VisibleItem { id: string; lod: number; distance: number }

export function visibleItems(items: readonly StreamableItem[], camera: CameraLike, maxDistance = 200): VisibleItem[] {
  return items
    .filter(item => isInFrustum(item.bounds, camera))
    .map(item => ({ id: item.id, lod: selectLod(item, camera.position), distance: distance(item.bounds.center, camera.position) }))
    .filter(item => item.distance - (items.find(entry => entry.id === item.id)?.bounds.radius ?? 0) <= maxDistance)
    .sort((a, b) => a.distance - b.distance)
}

export interface Chunk extends StreamBounds { id: string; priority?: number }

/** Prefetch the nearest chunks first; ties fall back to id for determinism. */
export function chunkPriority(chunks: readonly Chunk[], player: Point3, limit = 6): Chunk[] {
  return [...chunks]
    .map(chunk => ({ chunk, score: distance(chunk.center, player) - (chunk.priority ?? 0) * 10 }))
    .sort((a, b) => a.score - b.score || a.chunk.id.localeCompare(b.chunk.id))
    .slice(0, Math.max(0, limit))
    .map(entry => entry.chunk)
}

/** Bounded least-recently-used cache for decoders, textures and chunk data. */
export class LruAssetCache<T> {
  private readonly entries = new Map<string, { value: T; bytes: number }>()
  private usedBytes = 0

  constructor(private readonly maxBytes: number) {}

  get size(): number { return this.entries.size }
  get bytes(): number { return this.usedBytes }

  get(key: string): T | undefined {
    const entry = this.entries.get(key)
    if (!entry) return undefined
    this.entries.delete(key)
    this.entries.set(key, entry)
    return entry.value
  }

  set(key: string, value: T, bytes: number): void {
    if (bytes > this.maxBytes) return
    if (this.entries.has(key)) {
      this.usedBytes -= this.entries.get(key)!.bytes
      this.entries.delete(key)
    }
    while (this.usedBytes + bytes > this.maxBytes && this.entries.size) {
      const oldest = this.entries.keys().next().value as string
      this.usedBytes -= this.entries.get(oldest)!.bytes
      this.entries.delete(oldest)
    }
    this.entries.set(key, { value, bytes })
    this.usedBytes += bytes
  }

  delete(key: string): boolean {
    const entry = this.entries.get(key)
    if (!entry) return false
    this.usedBytes -= entry.bytes
    return this.entries.delete(key)
  }

  clear(): void {
    this.entries.clear()
    this.usedBytes = 0
  }
}

/** A stable cache key for one asset at one LOD. */
export function assetKey(assetId: string, lod: number): string {
  return `${assetId}:lod${Math.max(0, Math.floor(lod))}`
}
