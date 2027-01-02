/**
 * Shared world-canvas types (R2 A3 split from WorldCanvas.tsx).
 * WorldCanvas re-exports these so existing imports stay valid.
 */

export type NearTarget = 'mirror' | 'studio' | 'seat' | 'boutique' | 'trial' | 'cafe' | 'car' | 'wardrobe' | 'secret' | 'rooftop-secret' | 'destination' | 'resource' | 'station' | 'activity' | 'arcade' | 'botanical-gardens' | null

/** Nearest crafting resource node or station to the player (E prompt + HUD label). */
export interface StationNearInfo {
  target: 'resource' | 'station'
  /** Resource node_id for 'resource'; crafting station_id for 'station'. */
  id: string
  label: string
  /** Crafting station kind ('workbench' | 'decorative workshop') for 'station'. */
  station?: string
  distance: number
  /** Player position when this prompt was computed (same frame as the prompt). */
  x: number
  z: number
}

/** A destination door or venue interactive the player can use with E. */

export interface VenueNearInfo {
  destinationId: string
  /** Interactive key (venues3d spec), or 'enter' for a street destination door. */
  key: string
  kind: string
  label: string
  service?: string
}


export interface PlaceInfo {
  destinationId: string
  name: string
  category: string
  returnSpot: { x: number; z: number; yaw: number }
}


export interface NpcNear {
  id: string
  name: string
  line: string
  activity?: string
  x: number
  z: number
  /** Which simulation produced this prompt: scheduled Lane neighbour or venue inhabitant. */
  source?: 'lane' | 'venue'
}


export interface LaneTimeInfo {
  hour: number
  label: string
  weather: string
  isNight: boolean
  dayIndex: number
  /** Raw seconds on the Lane clock (for resume/continuity). */
  elapsed: number
}

