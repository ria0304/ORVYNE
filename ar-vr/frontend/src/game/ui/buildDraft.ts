/**
 * Home-build draft shape + local edit recovery (Priority 2).
 *
 * The plan drawer keeps unsaved edits in memory only, so closing it lost
 * everything since the last save. The draft is now mirrored to localStorage
 * (bounded by a TTL) and offered back the next time the drawer opens.
 *
 * Deliberately local-only: this recovers edits on the same device/browser,
 * not across devices. Cross-device recovery would need server-side draft
 * saving (a later improvement) and is not implied by this module. Saved homes
 * themselves are server-persisted, so a *saved* layout is consistent across
 * devices; only unsaved drafts are local.
 */
import type { HomeBuildStateData, HomeFurnitureItem } from '../state/types'

export interface Draft {
  rooms: HomeBuildStateData['rooms']
  /** Multi-floor storeys being edited (undefined = legacy single floor). */
  floors?: HomeBuildStateData['floors']
  /** Stair/elevator links between floors. */
  verticalLinks?: HomeBuildStateData['verticalLinks']
  furniture: HomeFurnitureItem[]
  wallColors: Record<string, string>
  floorStyle: string
  lighting: string
  roomFunctions: Record<string, string>
  roomLighting: Record<string, string>
  palette: string[]
}

export const toDraft = (build: HomeBuildStateData): Draft => ({
  rooms: build.rooms,
  floors: build.floors ? build.floors.map(floor => ({ ...floor })) : undefined,
  verticalLinks: build.verticalLinks ? build.verticalLinks.map(link => ({ ...link })) : undefined,
  furniture: build.furniture,
  wallColors: { ...build.wallColors },
  floorStyle: build.floorStyle,
  lighting: build.lighting,
  roomFunctions: { ...build.roomFunctions },
  roomLighting: { ...(build.roomLighting ?? {}) },
  palette: [...(build.palette ?? [])],
})

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const isStringMap = (value: unknown): value is Record<string, string> =>
  isRecord(value) && Object.values(value).every(entry => typeof entry === 'string')

const isRoom = (value: unknown): boolean => {
  if (!isRecord(value)) return false
  return typeof value.id === 'string' && typeof value.label === 'string'
    && typeof value.x === 'number' && typeof value.z === 'number'
    && typeof value.w === 'number' && typeof value.d === 'number'
    && typeof value.function === 'string' && typeof value.wallColor === 'string'
}

const isFurniture = (value: unknown): boolean => {
  if (!isRecord(value)) return false
  return typeof value.id === 'string' && typeof value.kind === 'string'
    && typeof value.room_id === 'string' && typeof value.x === 'number'
    && typeof value.z === 'number' && typeof value.rotation === 'number'
    && typeof value.color === 'string'
    && (value.scale === undefined || typeof value.scale === 'number')
}

const isFloor = (value: unknown): boolean => {
  if (!isRecord(value)) return false
  return typeof value.id === 'string' && typeof value.label === 'string'
    && typeof value.elevation === 'number' && typeof value.height === 'number'
}

const isVerticalLink = (value: unknown): boolean => {
  if (!isRecord(value)) return false
  return typeof value.id === 'string' && (value.kind === 'stairs' || value.kind === 'elevator')
    && typeof value.from_floor === 'string' && typeof value.to_floor === 'string'
    && typeof value.x === 'number' && typeof value.z === 'number'
}

/** Structural guard for a recovered draft; anything malformed is discarded. */
export function isDraft(value: unknown): value is Draft {
  if (!isRecord(value)) return false
  return Array.isArray(value.rooms) && value.rooms.every(isRoom)
    && (value.floors === undefined || (Array.isArray(value.floors) && value.floors.every(isFloor)))
    && (value.verticalLinks === undefined || (Array.isArray(value.verticalLinks) && value.verticalLinks.every(isVerticalLink)))
    && Array.isArray(value.furniture) && value.furniture.every(isFurniture)
    && isStringMap(value.wallColors)
    && typeof value.floorStyle === 'string'
    && typeof value.lighting === 'string'
    && isStringMap(value.roomFunctions)
    && (value.roomLighting === undefined || isStringMap(value.roomLighting))
    && Array.isArray(value.palette) && value.palette.every(entry => typeof entry === 'string')
}

export const BUILD_DRAFT_STORAGE_KEY = 'ory-build-draft-v1'
export const BUILD_DRAFT_TTL_MS = 24 * 60 * 60 * 1000

export interface DraftStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/**
 * Drafts are scoped to an account/home owner. The old global key was shared
 * by every signed-in account on the same browser (and leaked into visited
 * homes), so scoped recovery never reads or writes it.
 */
export function buildDraftStorageKey(ownerScope: string): string | null {
  const scope = ownerScope.trim()
  return scope ? `${BUILD_DRAFT_STORAGE_KEY}:${encodeURIComponent(scope)}` : null
}

const defaultStorage = (): DraftStorage | null => {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

export function saveBuildDraft(
  draft: Draft,
  ownerScope: string,
  now = Date.now(),
  storage: DraftStorage | null = defaultStorage(),
): void {
  const key = buildDraftStorageKey(ownerScope)
  if (!storage || !key) return
  try {
    storage.setItem(key, JSON.stringify({ version: 1, savedAt: now, draft }))
  } catch { /* quota or private mode: recovery is best-effort */ }
}

export function loadBuildDraft(
  ownerScope: string,
  now = Date.now(),
  ttlMs = BUILD_DRAFT_TTL_MS,
  storage: DraftStorage | null = defaultStorage(),
): Draft | null {
  const key = buildDraftStorageKey(ownerScope)
  if (!storage || !key) return null
  try {
    const raw = storage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { version?: unknown; savedAt?: unknown; draft?: unknown }
    if (parsed.version !== 1 || typeof parsed.savedAt !== 'number' || now - parsed.savedAt > ttlMs) {
      storage.removeItem(key)
      return null
    }
    // Older drafts predate per-room lighting; recover them with an empty map.
    return isDraft(parsed.draft) ? { ...parsed.draft, roomLighting: parsed.draft.roomLighting ?? {} } : null
  } catch {
    return null
  }
}

export function clearBuildDraft(
  ownerScope: string,
  storage: DraftStorage | null = defaultStorage(),
): void {
  const key = buildDraftStorageKey(ownerScope)
  if (!key) return
  try {
    storage?.removeItem(key)
  } catch { /* ignore */ }
}
