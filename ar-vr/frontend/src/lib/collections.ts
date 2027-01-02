import type { Weather } from './environment'
import type { FurnitureItem, FurnitureType } from './furniture'
import type { RoomAssignments } from './roomFunctions'
import type { InventorySlot } from './inventory'

export interface SavedFurnitureRecord {
  furniture_id: string
  furniture_type: FurnitureType
  room_id: string
  position_x: number
  position_y: number
  position_z: number
  rotation_y: number
}

export interface CollectionPayload {
  slots: Array<InventorySlot | null>
  storage: Array<InventorySlot | null>
  furniture: SavedFurnitureRecord[]
  room_assignments: RoomAssignments
  visited_rooms: string[]
  weather: Weather
  saved_at?: string
}

export interface CollectionSummary {
  collection_id: string
  name: string
  kind: string
  updated_at: string | null
  item_count: number
  room_count: number
}

export interface PendingCollectionAction {
  collection_id: string
  action: 'restore' | 'delete'
}

const WEATHERS: Weather[] = ['clear', 'cloudy', 'rain']
const asObject = (value: unknown): Record<string, unknown> => (
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
)
const asString = (value: unknown, fallback = '') => (
  typeof value === 'string' && value.trim() ? value.trim().slice(0, 120) : fallback
)
const asFinite = (value: unknown, fallback = 0) => (
  typeof value === 'number' && Number.isFinite(value) ? value : fallback
)

export function snapshotCollection({ furniture, slots, storage, roomAssignments, visitedRooms, weather, savedAt }: {
  furniture: readonly FurnitureItem[]
  slots: readonly (InventorySlot | null)[]
  storage: readonly (InventorySlot | null)[]
  roomAssignments: RoomAssignments
  visitedRooms: readonly string[]
  weather: Weather
  savedAt?: string
}): CollectionPayload {
  return {
    slots: slots.slice(0, 9),
    storage: storage.slice(0, 24),
    furniture: furniture.filter(item => item.id.startsWith('user-')).slice(0, 100).map(item => ({
      furniture_id: item.id,
      furniture_type: item.type,
      room_id: item.roomId || 'free',
      position_x: item.mesh.position.x,
      position_y: item.mesh.position.y,
      position_z: item.mesh.position.z,
      rotation_y: item.mesh.rotation.y,
    })),
    room_assignments: { ...roomAssignments },
    visited_rooms: visitedRooms.slice(0, 200).filter(id => typeof id === 'string' && id.trim()),
    weather,
    saved_at: savedAt ?? new Date().toISOString(),
  }
}

export function normalizeCollectionSummary(raw: unknown): CollectionSummary | null {
  const item = asObject(raw)
  const collectionId = asString(item.collection_id)
  if (!collectionId) return null
  return {
    collection_id: collectionId,
    name: asString(item.name, 'Untitled space'),
    kind: asString(item.kind, 'room-layout'),
    updated_at: typeof item.updated_at === 'string' ? item.updated_at : null,
    item_count: Math.max(0, Math.floor(asFinite(item.item_count))),
    room_count: Math.max(0, Math.floor(asFinite(item.room_count))),
  }
}

export function normalizeCollectionPayload(raw: unknown): CollectionPayload | null {
  const item = asObject(raw)
  const furniture = Array.isArray(item.furniture) ? item.furniture.slice(0, 100) : []
  const assignments = asObject(item.room_assignments)
  const roomAssignments: RoomAssignments = {}
  Object.entries(assignments).forEach(([roomId, fn]) => {
    const clean = roomId.trim()
    if (clean && typeof fn === 'string') roomAssignments[clean] = fn
  })
  const weather = WEATHERS.find(value => value === item.weather) ?? 'clear'
  return {
    slots: Array.isArray(item.slots) ? item.slots.slice(0, 9) as Array<InventorySlot | null> : [],
    storage: Array.isArray(item.storage) ? item.storage.slice(0, 24) as Array<InventorySlot | null> : [],
    furniture: furniture.map((entry): SavedFurnitureRecord | null => {
      const saved = asObject(entry)
      const furnitureId = asString(saved.furniture_id)
      const furnitureType = asString(saved.furniture_type)
      if (!furnitureId || !furnitureType) return null
      return {
        furniture_id: furnitureId,
        furniture_type: furnitureType as FurnitureType,
        room_id: asString(saved.room_id, 'free'),
        position_x: asFinite(saved.position_x),
        position_y: asFinite(saved.position_y),
        position_z: asFinite(saved.position_z),
        rotation_y: asFinite(saved.rotation_y),
      }
    }).filter((entry): entry is SavedFurnitureRecord => entry !== null),
    room_assignments: roomAssignments,
    visited_rooms: Array.isArray(item.visited_rooms)
      ? item.visited_rooms.filter((id): id is string => typeof id === 'string' && !!id.trim()).slice(0, 200)
      : [],
    weather,
    saved_at: typeof item.saved_at === 'string' ? item.saved_at : undefined,
  }
}

export const collectionSummaryText = (summary: CollectionSummary) => (
  `${summary.item_count} object${summary.item_count === 1 ? '' : 's'} · ${summary.room_count} assigned room${summary.room_count === 1 ? '' : 's'}`
)
