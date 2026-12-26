export interface CaptureSummary {
  capture_id: string
  name: string
  room_id: string | null
  byte_size: number
  viewpoint: Record<string, unknown>
  image_url: string
  created_at: string | null
}

export interface CaptureSaveBody {
  name: string
  room_id: string | null
  data_url: string
  viewpoint: Record<string, unknown>
}

const asObject = (value: unknown): Record<string, unknown> => (
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
)
const asString = (value: unknown, fallback = '') => (
  typeof value === 'string' && value.trim() ? value.trim().slice(0, 120) : fallback
)
const asFinite = (value: unknown, fallback = 0) => (
  typeof value === 'number' && Number.isFinite(value) ? value : fallback
)

export function normalizeCaptureName(value: string, fallback = 'Untitled view'): string {
  return asString(value, fallback).slice(0, 120)
}

export function normalizeCaptureSummary(raw: unknown): CaptureSummary | null {
  const item = asObject(raw)
  const captureId = asString(item.capture_id)
  if (!captureId) return null
  return {
    capture_id: captureId,
    name: asString(item.name, 'Untitled view'),
    room_id: asString(item.room_id) || null,
    byte_size: Math.max(0, Math.floor(asFinite(item.byte_size))),
    viewpoint: asObject(item.viewpoint),
    image_url: asString(item.image_url, `/api/captures/${captureId}/image`),
    created_at: typeof item.created_at === 'string' ? item.created_at : null,
  }
}

export function captureViewpoint({ mode, perspective, roomId, position }: {
  mode: 'orbit' | 'walk'
  perspective: 'first' | 'third'
  roomId: string | null
  position: { x: number; y: number; z: number }
}): Record<string, unknown> {
  return {
    mode,
    perspective,
    room_id: asString(roomId) || null,
    position: {
      x: Math.round(asFinite(position.x) * 1000) / 1000,
      y: Math.round(asFinite(position.y) * 1000) / 1000,
      z: Math.round(asFinite(position.z) * 1000) / 1000,
    },
  }
}
