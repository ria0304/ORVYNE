import { api, BASE_URL, ApiError } from '../../lib/api'
import type { HomeBuildStateData, HomeFurnitureItem } from '../state/types'

export interface HomeBuildResponse extends HomeBuildStateData {
  success: boolean
}

export async function loadHomeBuild(): Promise<HomeBuildResponse> {
  return api<HomeBuildResponse>('/api/game/home/build')
}

/** The signed-in user's persistent residential lot assignment. */
export async function loadHouseAssignment(): Promise<{ address?: string; source?: string; lot_index?: number }> {
  return api('/api/home/assignment')
}

/**
 * Load a visited host's saved home (Priority 4): their rooms, furniture,
 * wall paint, floor style and lighting exactly as they saved them. The
 * gateway admits only active-session/policy-permitted visitors and flags
 * the payload read_only; a 403 here means the visit was revoked or never
 * permitted, and callers must not fall back to showing their own home as
 * the host's.
 */
export async function loadVisitedHomeBuild(hostUserId: string): Promise<HomeBuildResponse> {
  return api<HomeBuildResponse>(`/api/game/home/build?host_user_id=${encodeURIComponent(hostUserId)}`)
}

export async function saveHomeBuild(patch: {
  rooms?: HomeBuildStateData['rooms']
  floors?: HomeBuildStateData['floors']
  verticalLinks?: HomeBuildStateData['verticalLinks']
  furniture?: HomeFurnitureItem[]
  wallColors?: Record<string, string>
  floorStyle?: string
  lighting?: string
  roomFunctions?: Record<string, string>
  roomLighting?: Record<string, string>
  /** Revision the editor started from: a stale value is refused with a 409. */
  revision?: number
  palette?: string[]
}, hostUserId?: string): Promise<HomeBuildResponse> {
  // Send the gateway's canonical snake_case keys (the backend also accepts
  // the camelCase aliases, but one spelling keeps the contract obvious).
  // Collaborator saves target the host via ?host_user_id= (gateway-gated).
  const target = hostUserId ? `/api/game/home/build?host_user_id=${encodeURIComponent(hostUserId)}` : '/api/game/home/build'
  return api<HomeBuildResponse>(target, {
    method: 'PUT',
    body: JSON.stringify({
      rooms: patch.rooms,
      floors: patch.floors,
      vertical_links: patch.verticalLinks,
      furniture: patch.furniture,
      wall_colors: patch.wallColors,
      floor_style: patch.floorStyle,
      lighting: patch.lighting,
      room_functions: patch.roomFunctions,
      room_lighting: patch.roomLighting,
      base_revision: patch.revision,
      palette: patch.palette,
    }),
  })
}

export interface MoodboardProposal {
  palette: string[]
  layout: { room_id: string; function: string; wallColor: string; furniture: string[] }[]
  summary: string
}

export async function proposeMoodboard(colours: string[]): Promise<{ success: boolean; proposal: MoodboardProposal }> {
  return api('/api/game/home/moodboard', {
    method: 'POST',
    body: JSON.stringify({ colours }),
  })
}

export interface HousewarmingResult {
  success: boolean
  guests: { npc_id: string; name: string; kind: string; line: string; level?: number }[]
  harmony: { score: number; aspects: Record<string, number>; suggestions: string[] }
  xp_awarded: number
  replayed: boolean
}

export async function hostHousewarming(dayIndex: number): Promise<HousewarmingResult> {
  return api<HousewarmingResult>('/api/game/home/housewarming', {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
}

/**
 * Upload a floor-plan image to BATISSE through the gateway and extract room
 * rectangles (normalised to the 10x8 plan) from whatever geometry comes back.
 * Throws ApiError with the gateway's honest message when BATISSE is down or
 * returns no usable rooms — the caller offers the starter plan instead.
 */
export async function uploadFloorPlan(file: File): Promise<HomeBuildStateData['rooms']> {
  const form = new FormData()
  form.append('file', file)
  let res: Response
  try {
    res = await fetch(`${BASE_URL}/api/batisse/upload`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'X-ORVYNE-CSRF': '1',
      },
      body: form,
    })
  } catch (err) {
    throw new ApiError(0, err instanceof Error ? `Network error: ${err.message}` : 'Network error')
  }
  const text = await res.text()
  let payload: unknown = null
  try { payload = JSON.parse(text) } catch { /* handled below */ }
  if (!res.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail
    throw new ApiError(res.status, typeof detail === 'string' ? detail : 'BATISSE could not process that plan right now.')
  }
  const rooms = extractRooms(payload)
  if (!rooms.length) {
    throw new ApiError(422, 'BATISSE processed the plan but returned no rooms the game can build from yet — you can apply the starter plan instead.')
  }
  return rooms
}

interface RawRoom { id?: unknown; label?: unknown; name?: unknown; x?: unknown; z?: unknown; w?: unknown; d?: unknown; width?: unknown; depth?: unknown; points?: unknown; polygon?: unknown; function?: unknown }

function findRoomList(value: unknown, depth = 0): RawRoom[] | null {
  if (depth > 4 || value === null || typeof value !== 'object') return null
  if (Array.isArray(value)) {
    const looksLikeRooms = value.length > 0 && value.every(item =>
      item !== null && typeof item === 'object' && ('points' in item || 'polygon' in item || 'width' in item || 'w' in item))
    return looksLikeRooms ? (value as RawRoom[]) : null
  }
  const record = value as Record<string, unknown>
  // BATISSE FloorPlanGeometry nests rooms under floors[].rooms.
  const floors = record.floors
  if (Array.isArray(floors)) {
    for (const floor of floors) {
      if (floor && typeof floor === 'object') {
        const found = findRoomList((floor as Record<string, unknown>).rooms, depth + 1)
        if (found) return found
      }
    }
  }
  for (const key of ['rooms', 'geometry', 'project', 'data', 'result']) {
    const found = findRoomList(record[key], depth + 1)
    if (found) return found
  }
  return null
}

function pointsOf(raw: RawRoom): { x: number; z: number }[] {
  const source = raw.points ?? raw.polygon
  if (!Array.isArray(source)) return []
  const pts: { x: number; z: number }[] = []
  for (const entry of source) {
    if (Array.isArray(entry) && entry.length >= 2) pts.push({ x: Number(entry[0]), z: Number(entry[1]) })
    else if (entry && typeof entry === 'object') {
      const point = entry as Record<string, unknown>
      pts.push({ x: Number(point.x ?? point[0]), z: Number(point.z ?? point.y ?? point[1]) })
    }
  }
  return pts.filter(p => Number.isFinite(p.x) && Number.isFinite(p.z))
}

export function extractRooms(payload: unknown): HomeBuildStateData['rooms'] {
  const rawRooms = findRoomList(payload)
  if (!rawRooms) return []
  const boxes: { id: string; label: string; minX: number; maxX: number; minZ: number; maxZ: number }[] = []
  rawRooms.forEach((raw, index) => {
    let minX = Number(raw.x)
    let minZ = Number(raw.z)
    let w = Number(raw.w ?? raw.width)
    let d = Number(raw.d ?? raw.depth)
    // BATISSE rooms carry a polygon + width/depth but no x/z origin:
    // derive the origin from the polygon whenever it (or the size) is
    // missing, instead of dropping the room on a NaN origin.
    if (!Number.isFinite(minX) || !Number.isFinite(minZ) || !(w > 0) || !(d > 0)) {
      const pts = pointsOf(raw)
      if (!pts.length) return
      const ptsMinX = Math.min(...pts.map(p => p.x)); const ptsMinZ = Math.min(...pts.map(p => p.z))
      if (!Number.isFinite(minX)) minX = ptsMinX
      if (!Number.isFinite(minZ)) minZ = ptsMinZ
      if (!(w > 0)) w = Math.max(...pts.map(p => p.x)) - ptsMinX
      if (!(d > 0)) d = Math.max(...pts.map(p => p.z)) - ptsMinZ
    }
    if (!Number.isFinite(minX) || !Number.isFinite(minZ) || !(w > 0) || !(d > 0)) return
    boxes.push({
      id: `room-${index + 1}`,
      label: String(raw.label ?? raw.name ?? `Room ${index + 1}`).slice(0, 60),
      minX, maxX: minX + w, minZ, maxZ: minZ + d,
    })
  })
  if (!boxes.length) return []
  const allMinX = Math.min(...boxes.map(b => b.minX))
  const allMaxX = Math.max(...boxes.map(b => b.maxX))
  const allMinZ = Math.min(...boxes.map(b => b.minZ))
  const allMaxZ = Math.max(...boxes.map(b => b.maxZ))
  const spanX = Math.max(0.001, allMaxX - allMinX)
  const spanZ = Math.max(0.001, allMaxZ - allMinZ)
  return boxes.map(box => ({
    id: box.id,
    label: box.label,
    x: Math.round(((box.minX - allMinX) / spanX) * 10 * 100) / 100,
    z: Math.round(((box.minZ - allMinZ) / spanZ) * 8 * 100) / 100,
    w: Math.max(0.5, Math.round(((box.maxX - box.minX) / spanX) * 10 * 100) / 100),
    d: Math.max(0.5, Math.round(((box.maxZ - box.minZ) / spanZ) * 8 * 100) / 100),
    function: 'lounge',
    wallColor: '#5b4c63',
  })).slice(0, 12)
}

export interface HomeBuildHistoryRow {
  revision: number
  editor_user_id: string
  summary: string
  created_at?: string | null
}

export interface HomeTemplateRow {
  template_id: string
  name: string
  description: string
  creator_user_id: string
  is_public: boolean
  builtin?: boolean
  floors: HomeBuildStateData['floors']
  rooms: HomeBuildStateData['rooms']
  vertical_links: HomeBuildStateData['verticalLinks']
  wall_colors: Record<string, string>
  floor_style: string
  lighting: string
}

export async function loadBuildHistory(hostUserId?: string): Promise<{ owner_user_id: string; history: HomeBuildHistoryRow[] }> {
  const q = hostUserId ? `?host_user_id=${encodeURIComponent(hostUserId)}` : ''
  return api(`/api/game/home/build/history${q}`)
}

export async function restoreBuildRevision(revision: number, hostUserId?: string): Promise<HomeBuildResponse> {
  const q = hostUserId ? `?host_user_id=${encodeURIComponent(hostUserId)}` : ''
  return api(`/api/game/home/build/restore/${revision}${q}`, { method: 'POST' })
}

export async function listHomeTemplates(): Promise<{ templates: HomeTemplateRow[] }> {
  return api('/api/game/home/templates')
}

export async function saveHomeTemplate(input: {
  name: string
  description?: string
  is_public?: boolean
}): Promise<{ template: HomeTemplateRow }> {
  return api('/api/game/home/templates', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export async function applyHomeTemplate(templateId: string): Promise<HomeBuildResponse> {
  return api(`/api/game/home/templates/${encodeURIComponent(templateId)}/apply`, {
    method: 'POST',
  })
}
