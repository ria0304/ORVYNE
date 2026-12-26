/**
 * Pure helpers for the home-build panel (Pack 6): dominant-colour extraction
 * from mood-board images (local-only, in-browser) and plan geometry.
 * Pixels are processed locally — images are never uploaded for colour
 * extraction; only the resulting hex palette goes to the gateway proposal.
 */

export interface Rgb { r: number; g: number; b: number }

let buildIdCounter = 0
/** Unique ids for draft rooms/furniture, even when several are created in one tick. */
export function nextBuildId(prefix: string, stamp = Date.now()): string {
  buildIdCounter += 1
  return `${prefix}-${stamp.toString(36)}-${buildIdCounter}`
}

const toHex = ({ r, g, b }: Rgb): string =>
  `#${[r, g, b].map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')}`

/**
 * Bucket-averaged dominant colours from raw RGBA pixels.
 * Returns up to `count` hex colours, most populous buckets first.
 */
export function dominantColoursFromPixels(
  data: ArrayLike<number>,
  count = 5,
): string[] {
  if (!data || data.length < 4) return []
  const buckets = new Map<string, { total: Rgb; n: number }>()
  for (let i = 0; i + 3 < data.length; i += 4) {
    const r = data[i]; const g = data[i + 1]; const b = data[i + 2]
    const a = data[i + 3]
    if (a < 128) continue
    const key = `${r >> 5},${g >> 5},${b >> 5}`
    const bucket = buckets.get(key) ?? { total: { r: 0, g: 0, b: 0 }, n: 0 }
    bucket.total.r += r; bucket.total.g += g; bucket.total.b += b; bucket.n++
    buckets.set(key, bucket)
  }
  return [...buckets.values()]
    .sort((a, b) => b.n - a.n)
    .slice(0, count)
    .map(bucket => toHex({
      r: bucket.total.r / bucket.n,
      g: bucket.total.g / bucket.n,
      b: bucket.total.b / bucket.n,
    }))
}

/** Extract dominant colours from an image file via canvas (local-only). */
export async function extractImageColours(file: File, count = 5): Promise<string[]> {
  if (typeof document === 'undefined') return []
  const url = URL.createObjectURL(file)
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => reject(new Error('That image could not be read.'))
      img.src = url
    })
    const canvas = document.createElement('canvas')
    canvas.width = 24
    canvas.height = 24
    const ctx = canvas.getContext('2d')
    if (!ctx) return []
    ctx.drawImage(image, 0, 0, 24, 24)
    const pixels = ctx.getImageData(0, 0, 24, 24).data
    return dominantColoursFromPixels(pixels, count)
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Which plan room (if any) contains a plan point. */
export function roomAtPoint(
  rooms: { id: string; x: number; z: number; w: number; d: number }[],
  px: number, pz: number,
): string | null {
  const room = rooms.find(r => px >= r.x && px < r.x + r.w && pz >= r.z && pz < r.z + r.d)
  return room?.id ?? null
}

/** Furniture catalogue defaults (kind → colour) shared by panel + world. */
export const FURNITURE_CATALOGUE: { kind: string; label: string; color: string }[] = [
  { kind: 'sofa', label: 'Sofa', color: '#a67a5a' },
  { kind: 'table', label: 'Table', color: '#8f6448' },
  { kind: 'chair', label: 'Chair', color: '#c59b72' },
  { kind: 'lamp', label: 'Lamp', color: '#ffd79b' },
  { kind: 'plant', label: 'Plant', color: '#4f8a68' },
  { kind: 'frame', label: 'Frame', color: '#d8b98a' },
  { kind: 'desk', label: 'Desk', color: '#6e4e66' },
  { kind: 'shelf', label: 'Shelf', color: '#5a4133' },
  { kind: 'rug', label: 'Rug', color: '#6e3c34' },
  { kind: 'wardrobe', label: 'Wardrobe', color: '#5a4133' },
  { kind: 'workbench', label: 'Crafting Workbench', color: '#8b5a2b' },
  { kind: 'decorative workshop', label: 'Decorative Workshop', color: '#6d7f65' },
]

export const ZONE_LABELS: Record<string, string> = {
  living: 'Living room',
  bedroom: 'Bedroom',
  kitchen: 'Kitchen',
  bath: 'Bathroom',
}

export const PAINT_SWATCHES = ['#5b4c63', '#4a4157', '#33524f', '#7fb4a8', '#7a1f2b', '#d8b98a', '#e9dcc6', '#2e4057']

/**
 * Structural plan editing (Priority 2 / BATISSE): rooms can be added, removed,
 * moved and resized directly on the plan, not only replaced by a fresh upload.
 * The plan is a 10×8 metre rectangle; every edit is clamped inside it and
 * rooms may touch but never overlap (shared walls are fine, double-booked
 * floor is not).
 */
export interface PlanRoom {
  id: string
  label: string
  x: number
  z: number
  w: number
  d: number
  function: string
  wallColor: string
  /** Storey this room sits on (multi-floor homes; absent = ground floor). */
  floor_id?: string
}

/** Wall snapping grid (metres): room edges land on quarter-metre lines so
 *  neighbouring rooms share clean walls instead of near-miss seams. */
export const PLAN_SNAP = 0.25
export const snapToGrid = (value: number): number => Math.round(value / PLAN_SNAP) * PLAN_SNAP

export const PLAN_WIDTH = 10
export const PLAN_DEPTH = 8
export const MIN_ROOM_SIZE = 1.2

const finite = (value: unknown, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? n : fallback
}

const round2 = (value: number): number => Math.round(value * 100) / 100

/** True when the two rooms share floor area (touching edges do not count).
 *  Rooms on different floors never overlap — they stack. */
export function roomsOverlap(a: PlanRoom, b: PlanRoom): boolean {
  if (a.floor_id && b.floor_id && a.floor_id !== b.floor_id) return false
  return a.x < b.x + b.w - 1e-6 && b.x < a.x + a.w - 1e-6
    && a.z < b.z + b.d - 1e-6 && b.z < a.z + a.d - 1e-6
}

/** Clamp a room inside the plan with a minimum usable size, snapped to the
 *  quarter-metre wall grid (snapping first, then re-clamping into bounds). */
export function clampRoom(room: PlanRoom): PlanRoom {
  const w = Math.min(PLAN_WIDTH, Math.max(MIN_ROOM_SIZE, snapToGrid(finite(room.w, MIN_ROOM_SIZE))))
  const d = Math.min(PLAN_DEPTH, Math.max(MIN_ROOM_SIZE, snapToGrid(finite(room.d, MIN_ROOM_SIZE))))
  return {
    ...room,
    x: round2(Math.max(0, Math.min(PLAN_WIDTH - w, snapToGrid(finite(room.x, 0))))),
    z: round2(Math.max(0, Math.min(PLAN_DEPTH - d, snapToGrid(finite(room.z, 0))))),
    w: round2(w),
    d: round2(d),
  }
}

/** Grow/shrink a room, clamped to the plan. Shrinking never goes below the minimum. */
export function resizeRoom(room: PlanRoom, deltaW: number, deltaD: number): PlanRoom {
  return clampRoom({ ...room, w: room.w + finite(deltaW, 0), d: room.d + finite(deltaD, 0) })
}

/** Move a room by a plan delta, clamped so it stays fully on the plan. */
export function moveRoom(room: PlanRoom, deltaX: number, deltaZ: number): PlanRoom {
  return clampRoom({ ...room, x: room.x + finite(deltaX, 0), z: room.z + finite(deltaZ, 0) })
}

/**
 * Add a room. Returns the same array unchanged when the id already exists or
 * the clamped room would overlap existing floor — the caller can surface that
 * honestly instead of silently stacking rooms.
 */
export function addRoom(rooms: readonly PlanRoom[], room: PlanRoom): PlanRoom[] {
  if (!room.id || rooms.some(existing => existing.id === room.id)) return [...rooms]
  const next = clampRoom(room)
  if (rooms.some(existing => roomsOverlap(existing, next))) return [...rooms]
  return [...rooms, next]
}

export interface RoomConnection {
  a: string
  b: string
  /** 'x' = shared vertical wall, 'z' = shared horizontal wall. */
  axis: 'x' | 'z'
  /** Length of the shared wall in metres. */
  shared: number
}

/**
 * Rooms that connect: their edges touch (within tolerance) along a positive
 * span, i.e. they share a wall. Overlapping rooms are not "connected" here.
 */
export function roomConnections(rooms: readonly PlanRoom[], tolerance = 0.06): RoomConnection[] {
  const out: RoomConnection[] = []
  const overlap1D = (a0: number, a1: number, b0: number, b1: number) => Math.min(a1, b1) - Math.max(a0, b0)
  for (let i = 0; i < rooms.length; i++) {
    for (let j = i + 1; j < rooms.length; j++) {
      const a = rooms[i]
      const b = rooms[j]
      if (a.floor_id && b.floor_id && a.floor_id !== b.floor_id) continue
      const zOverlap = overlap1D(a.z, a.z + a.d, b.z, b.z + b.d)
      if (zOverlap > tolerance
        && (Math.abs(a.x + a.w - b.x) <= tolerance || Math.abs(b.x + b.w - a.x) <= tolerance)) {
        out.push({ a: a.id, b: b.id, axis: 'x', shared: Math.round(zOverlap * 100) / 100 })
      }
      const xOverlap = overlap1D(a.x, a.x + a.w, b.x, b.x + b.w)
      if (xOverlap > tolerance
        && (Math.abs(a.z + a.d - b.z) <= tolerance || Math.abs(b.z + b.d - a.z) <= tolerance)) {
        out.push({ a: a.id, b: b.id, axis: 'z', shared: Math.round(xOverlap * 100) / 100 })
      }
    }
  }
  return out
}

export interface RemovableFurniture {
  room_id: string
  x: number
  z: number
}

/**
 * Remove a room. Furniture that stood in it is reassigned to the room that now
 * contains its point, else the first remaining room — pieces are never dropped
 * or left pointing at a deleted room. The last room cannot be removed.
 */
export function removeRoom<T extends RemovableFurniture>(
  rooms: readonly PlanRoom[],
  furniture: readonly T[],
  roomId: string,
): { rooms: PlanRoom[]; furniture: T[] } {
  const remaining = rooms.filter(room => room.id !== roomId)
  if (remaining.length === rooms.length || remaining.length === 0) {
    return { rooms: [...rooms], furniture: [...furniture] }
  }
  const nextFurniture = furniture.map(item => {
    if (item.room_id !== roomId) return item
    const host = roomAtPoint(remaining, item.x, item.z) ?? remaining[0].id
    return { ...item, room_id: host }
  })
  return { rooms: remaining, furniture: nextFurniture }
}
