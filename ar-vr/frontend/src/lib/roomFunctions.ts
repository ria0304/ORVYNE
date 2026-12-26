import type { SpatialRoom } from './portal'

export interface RoomFunctionOption {
  id: string
  label: string
  icon: string
  description: string
}

export const ROOM_FUNCTIONS: RoomFunctionOption[] = [
  { id: 'bedroom', label: 'Bedroom', icon: '🛏️', description: 'A quiet room for rest and sleep.' },
  { id: 'living', label: 'Living room', icon: '🛋️', description: 'A shared social and relaxation space.' },
  { id: 'kitchen', label: 'Kitchen', icon: '🍳', description: 'Food preparation and storage.' },
  { id: 'dining', label: 'Dining room', icon: '🍽️', description: 'Meals and gatherings.' },
  { id: 'bathroom', label: 'Bathroom', icon: '🚿', description: 'Personal care and hygiene.' },
  { id: 'wardrobe', label: 'Wardrobe', icon: '👗', description: 'Clothing storage and outfit selection.' },
  { id: 'fitting-room', label: 'Fitting room', icon: '🪞', description: 'TryOn previews and outfit checks.' },
  { id: 'jewellery studio', label: 'Jewellery studio', icon: '💍', description: 'VELARIS design and display.' },
  { id: 'studio', label: 'Studio', icon: '🎨', description: 'Creative work and design.' },
  { id: 'office', label: 'Office', icon: '💻', description: 'Focused work and planning.' },
  { id: 'hallway', label: 'Hallway', icon: '🚪', description: 'Movement between rooms.' },
  { id: 'storage', label: 'Storage', icon: '📦', description: 'Items, materials and supplies.' },
]

export type RoomAssignments = Record<string, string>

export function normalizeRoomFunction(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const clean = value.trim().toLowerCase()
  if (!clean) return null
  const alias: Record<string, string> = {
    fitting_room: 'fitting-room',
    jewelery_studio: 'jewellery studio',
    jewellery_studio: 'jewellery studio',
    living_room: 'living',
  }
  return alias[clean] ?? clean
}

export function functionLabel(value: string | null | undefined): string {
  const normalized = normalizeRoomFunction(value)
  if (!normalized) return 'Unassigned'
  return ROOM_FUNCTIONS.find(option => option.id === normalized)?.label
    ?? normalized.replace(/(^|[\s-])\w/g, char => char.toUpperCase())
}

export function functionIcon(value: string | null | undefined): string {
  const normalized = normalizeRoomFunction(value)
  return ROOM_FUNCTIONS.find(option => option.id === normalized)?.icon ?? '▢'
}

export function applyRoomAssignments(rooms: readonly SpatialRoom[], assignments: RoomAssignments): SpatialRoom[] {
  return rooms.map(room => {
    const assigned = normalizeRoomFunction(assignments[room.room_id])
    if (!assigned || room.room_function === assigned) return room
    return { ...room, room_function: assigned }
  })
}
