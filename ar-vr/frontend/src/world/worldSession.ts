/**
 * ORVYNE world session state.
 *
 * The player lives in one continuous world: a home, the city streets and the
 * interiors of its destinations. This module owns the part of that continuity
 * that must survive a transition - where the player and their vehicle were,
 * which avatar and companion identity were active, and which destination (if
 * any) is currently being visited.
 *
 * It is deliberately independent of React and Three.js: hosts capture and
 * restore snapshots, the store validates and persists them, and subscribers
 * receive a typed event for every lifecycle change. The destination itself is
 * loaded by `DestinationSession`/`StudioVisits`; this store never loads scenes.
 */

import { DESTINATIONS, findDestination, type Destination, type DestinationCategory } from '../lib/worldDestinations'

export type WorldSessionMode = 'city' | 'destination'

export interface VehicleSessionSnapshot {
  vehicleId: string
  position: [number, number, number]
  yaw: number
  speed: number
  parked: boolean
  riding: boolean
}

export interface PlayerSessionSnapshot {
  position: [number, number, number]
  yaw: number
  /** Camera pitch at capture, so doorway transitions keep the same view tilt. */
  pitch?: number
  vehicle: VehicleSessionSnapshot | null
}

export interface AvatarSessionSnapshot {
  type: string
  primary: number
  secondary: number
}

export interface CompanionSessionSnapshot {
  id?: string
  name?: string
  following: boolean
  battery?: number
}

export interface DestinationSessionSnapshot {
  id: string
  name: string
  category: DestinationCategory
  indoor: boolean
  enteredAt: number
}

/** Where the player stood inside the active destination (venue-local). */
export interface VenuePlayerSnapshot {
  destinationId: string
  position: [number, number, number]
  yaw: number
  pitch?: number
}

export interface WorldSessionSnapshot {
  version: 1
  mode: WorldSessionMode
  destination: DestinationSessionSnapshot | null
  /** Where the player and cruiser were when they left the streets. */
  city: PlayerSessionSnapshot | null
  /** Where the player and cruiser were when they left the home interior. */
  home: PlayerSessionSnapshot | null
  avatar: AvatarSessionSnapshot | null
  companion: CompanionSessionSnapshot | null
  /** Player spot inside the active destination; null outside venues. */
  venue: VenuePlayerSnapshot | null
  updatedAt: number
}

export type WorldSessionEventType =
  | 'city-saved'
  | 'venue-saved'
  | 'identity-saved'
  | 'destination-entered'
  | 'destination-travelled'
  | 'destination-exited'
  | 'restored'
  | 'reset'

export interface WorldSessionEvent {
  type: WorldSessionEventType
  destinationId: string | null
  snapshot: WorldSessionSnapshot
}

export interface SessionStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface WorldSessionOptions {
  now?: () => number
  storage?: SessionStorage | null
  key?: string
}

export const WORLD_SESSION_KEY = 'orvyne:world-session'
export const WORLD_SESSION_VERSION = 1

export class WorldSessionError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'WorldSessionError'
  }
}

const MAX_PLAYER_PITCH = Math.PI / 2 - 0.05
const clampPitch = (value: number): number => Math.max(-MAX_PLAYER_PITCH, Math.min(MAX_PLAYER_PITCH, value))

export function captureCitySnapshot(
  player: { position: { x: number; y: number; z: number }; yaw: number; pitch?: number },
  vehicle: { vehicle_id?: string; position: [number, number, number]; yaw: number; speed: number; parked: boolean } | null,
  riding: boolean,
): PlayerSessionSnapshot {
  return {
    position: [player.position.x, player.position.y, player.position.z],
    yaw: player.yaw,
    ...(typeof player.pitch === 'number' && Number.isFinite(player.pitch) ? { pitch: clampPitch(player.pitch) } : {}),
    vehicle: vehicle
      ? {
          vehicleId: vehicle.vehicle_id ?? 'personal-cruiser',
          position: [...vehicle.position] as [number, number, number],
          yaw: vehicle.yaw,
          speed: vehicle.speed,
          parked: vehicle.parked,
          riding,
        }
      : null,
  }
}

export function restoreCitySnapshot(snapshot: PlayerSessionSnapshot | null): PlayerSessionSnapshot | null {
  return snapshot ? clone(snapshot) : null
}

const CATEGORIES: readonly DestinationCategory[] = ['residential', 'commercial', 'recreational', 'cultural']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function tuple(value: unknown): [number, number, number] | null {
  if (!Array.isArray(value) || value.length !== 3) return null
  const [x, y, z] = value.map(finite)
  return x === null || y === null || z === null ? null : [x, y, z]
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function emptySnapshot(now: number): WorldSessionSnapshot {
  return {
    version: WORLD_SESSION_VERSION,
    mode: 'city',
    destination: null,
    city: null,
    home: null,
    avatar: null,
    companion: null,
    venue: null,
    updatedAt: now,
  }
}

function defaultStorage(): SessionStorage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

function normalizePlayer(raw: unknown): PlayerSessionSnapshot | null {
  if (!isRecord(raw)) return null
  const position = tuple(raw.position)
  const yaw = finite(raw.yaw)
  if (!position || yaw === null) return null
  const vehicleRaw = raw.vehicle
  let vehicle: VehicleSessionSnapshot | null = null
  if (isRecord(vehicleRaw)) {
    const vehiclePosition = tuple(vehicleRaw.position)
    const vehicleYaw = finite(vehicleRaw.yaw)
    if (vehiclePosition && vehicleYaw !== null) {
      vehicle = {
        vehicleId: typeof vehicleRaw.vehicleId === 'string' ? vehicleRaw.vehicleId : 'personal-cruiser',
        position: vehiclePosition,
        yaw: vehicleYaw,
        speed: finite(vehicleRaw.speed) ?? 0,
        parked: vehicleRaw.parked === true,
        riding: vehicleRaw.riding === true,
      }
    }
  }
  const pitch = finite(raw.pitch)
  return { position, yaw, ...(pitch !== null ? { pitch: clampPitch(pitch) } : {}), vehicle }
}

function normalizeAvatar(raw: unknown): AvatarSessionSnapshot | null {
  if (!isRecord(raw) || typeof raw.type !== 'string') return null
  return {
    type: raw.type,
    primary: finite(raw.primary) ?? 0,
    secondary: finite(raw.secondary) ?? 0,
  }
}

function normalizeCompanion(raw: unknown): CompanionSessionSnapshot | null {
  if (!isRecord(raw)) return null
  return {
    ...(typeof raw.id === 'string' ? { id: raw.id } : {}),
    ...(typeof raw.name === 'string' ? { name: raw.name } : {}),
    following: raw.following !== false,
    ...(finite(raw.battery) !== null ? { battery: finite(raw.battery) as number } : {}),
  }
}

function normalizeDestination(raw: unknown): DestinationSessionSnapshot | null {
  if (!isRecord(raw) || typeof raw.id !== 'string') return null
  const destination = findDestination(raw.id)
  if (!destination) return null
  const category = CATEGORIES.includes(raw.category as DestinationCategory)
    ? (raw.category as DestinationCategory)
    : destination.category
  return {
    id: destination.id,
    name: destination.name,
    category,
    indoor: typeof raw.indoor === 'boolean' ? raw.indoor : destination.indoor,
    enteredAt: finite(raw.enteredAt) ?? 0,
  }
}

function normalizeVenue(raw: unknown): VenuePlayerSnapshot | null {
  if (!isRecord(raw) || typeof raw.destinationId !== 'string') return null
  if (!findDestination(raw.destinationId)) return null
  const position = tuple(raw.position)
  const yaw = finite(raw.yaw)
  if (!position || yaw === null) return null
  const pitch = finite(raw.pitch)
  return { destinationId: raw.destinationId, position, yaw, ...(pitch !== null ? { pitch: clampPitch(pitch) } : {}) }
}

function normalizeSnapshot(raw: unknown): WorldSessionSnapshot | null {
  if (!isRecord(raw)) return null
  if (raw.version !== WORLD_SESSION_VERSION) return null
  const destination = normalizeDestination(raw.destination)
  const mode: WorldSessionMode = raw.mode === 'destination' && destination ? 'destination' : 'city'
  return {
    version: WORLD_SESSION_VERSION,
    mode,
    destination: mode === 'destination' ? destination : null,
    city: normalizePlayer(raw.city),
    home: normalizePlayer(raw.home),
    avatar: normalizeAvatar(raw.avatar),
    companion: normalizeCompanion(raw.companion),
    venue: mode === 'destination' ? normalizeVenue(raw.venue) : null,
    updatedAt: finite(raw.updatedAt) ?? 0,
  }
}

export class WorldSessionStore {
  private snapshot: WorldSessionSnapshot
  private readonly listeners = new Set<(event: WorldSessionEvent) => void>()
  private readonly now: () => number
  private readonly storage: SessionStorage | null
  private readonly key: string

  constructor(options: WorldSessionOptions = {}) {
    this.now = options.now ?? (() => Date.now())
    this.storage = options.storage ?? defaultStorage()
    this.key = options.key ?? WORLD_SESSION_KEY
    this.snapshot = emptySnapshot(this.now())
  }

  get state(): WorldSessionSnapshot {
    return clone(this.snapshot)
  }

  get mode(): WorldSessionMode {
    return this.snapshot.mode
  }

  get destinationId(): string | null {
    return this.snapshot.destination?.id ?? null
  }

  /** The catalogue entry for a known destination id, or undefined. */
  destination(id: string): Destination | undefined {
    return findDestination(id)
  }

  saveCity(city: PlayerSessionSnapshot | null): void {
    this.snapshot = { ...this.snapshot, city: city ? clone(city) : null, updatedAt: this.now() }
    this.commit('city-saved')
  }

  saveHome(home: PlayerSessionSnapshot | null): void {
    this.snapshot = { ...this.snapshot, home: home ? clone(home) : null, updatedAt: this.now() }
    this.commit('city-saved')
  }

  saveIdentity(identity: {
    avatar?: AvatarSessionSnapshot | null
    companion?: CompanionSessionSnapshot | null
  }): void {
    this.snapshot = {
      ...this.snapshot,
      avatar: identity.avatar !== undefined ? (identity.avatar ? clone(identity.avatar) : null) : this.snapshot.avatar,
      companion: identity.companion !== undefined
        ? (identity.companion ? clone(identity.companion) : null)
        : this.snapshot.companion,
      updatedAt: this.now(),
    }
    this.commit('identity-saved')
  }

  /** Record where the player is inside the active destination (venue-local). */
  saveVenuePosition(venue: VenuePlayerSnapshot | null): void {
    this.snapshot = {
      ...this.snapshot,
      venue: venue ? clone(venue) : null,
      updatedAt: this.now(),
    }
    this.commit('venue-saved')
  }

  enterDestination(destinationId: string): DestinationSessionSnapshot {
    const destination = this.requireDestination(destinationId)
    if (this.snapshot.mode === 'destination') {
      return this.travelDestination(destinationId)
    }
    const entry = this.toEntry(destination)
    this.snapshot = {
      ...this.snapshot,
      mode: 'destination',
      destination: entry,
      venue: null,
      updatedAt: this.now(),
    }
    this.commit('destination-entered')
    return { ...entry }
  }

  travelDestination(destinationId: string): DestinationSessionSnapshot {
    if (this.snapshot.mode !== 'destination') {
      throw new WorldSessionError('Travel requires an active destination session')
    }
    const entry = this.toEntry(this.requireDestination(destinationId))
    this.snapshot = { ...this.snapshot, destination: entry, venue: null, updatedAt: this.now() }
    this.commit('destination-travelled')
    return { ...entry }
  }

  /** Leave the interior and return the snapshot the streets should restore. */
  exitDestination(): PlayerSessionSnapshot | null {
    if (this.snapshot.mode !== 'destination') return null
    const city = restoreCitySnapshot(this.snapshot.city)
    this.snapshot = { ...this.snapshot, mode: 'city', destination: null, venue: null, updatedAt: this.now() }
    this.commit('destination-exited')
    return city
  }

  subscribe(listener: (event: WorldSessionEvent) => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** Write the current snapshot to storage. Never throws. */
  persist(): boolean {
    if (!this.storage) return false
    try {
      this.storage.setItem(this.key, JSON.stringify(this.snapshot))
      return true
    } catch {
      return false
    }
  }

  /** Restore a persisted snapshot. Returns whether one was applied. */
  restore(): boolean {
    if (!this.storage) return false
    let parsed: unknown
    try {
      const raw = this.storage.getItem(this.key)
      if (!raw) return false
      parsed = JSON.parse(raw)
    } catch {
      return false
    }
    const snapshot = normalizeSnapshot(parsed)
    if (!snapshot) return false
    this.snapshot = snapshot
    this.commit('restored')
    return true
  }

  reset(): void {
    this.snapshot = emptySnapshot(this.now())
    this.commit('reset')
    try { this.storage?.removeItem(this.key) } catch { /* ignore */ }
  }

  private requireDestination(destinationId: string): Destination {
    const destination = this.destination(destinationId)
    if (!destination) throw new WorldSessionError(`Unknown destination: ${destinationId}`)
    return destination
  }

  private toEntry(destination: Destination): DestinationSessionSnapshot {
    return {
      id: destination.id,
      name: destination.name,
      category: destination.category,
      indoor: destination.indoor,
      enteredAt: this.now(),
    }
  }

  private commit(type: WorldSessionEventType): void {
    this.persist()
    const event: WorldSessionEvent = {
      type,
      destinationId: this.snapshot.destination?.id ?? null,
      snapshot: this.state,
    }
    for (const listener of [...this.listeners]) {
      try { listener(event) } catch { /* observers must never break the session */ }
    }
  }
}

/**
 * The destination to re-open after a reload, or null when the player was in
 * the streets/home (or the saved destination no longer exists).
 *
 * A reload is not a transition: the world should come back where the player
 * left it, so the host resumes the interior recorded by the last session.
 */
export function resumeDestination(snapshot: WorldSessionSnapshot): string | null {
  if (snapshot.mode !== 'destination') return null
  const id = snapshot.destination?.id
  return id && findDestination(id) ? id : null
}

/**
 * The in-venue spot to restore for `destinationId`, or null when the saved
 * spot belongs to another venue (or the player was not inside one).
 */
export function resumeVenuePosition(
  snapshot: WorldSessionSnapshot,
  destinationId?: string | null,
): VenuePlayerSnapshot | null {
  const venue = snapshot.venue
  if (!venue) return null
  if (destinationId && venue.destinationId !== destinationId) return null
  if (snapshot.mode === 'destination' && snapshot.destination?.id !== venue.destinationId) return null
  return clone(venue)
}

/** Shared session used by the city host and the venue host. */
export const worldSession = new WorldSessionStore()

export const KNOWN_DESTINATION_IDS: readonly string[] = DESTINATIONS.map(destination => destination.id)
