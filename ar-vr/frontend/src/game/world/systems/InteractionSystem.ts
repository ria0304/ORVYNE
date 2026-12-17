/**
 * Interaction system (extracted from WorldCanvas): per-frame proximity —
 * nearest venue interactive, street-door proximity, seat/car prompts, the
 * priority-ordered `NearTarget`, and the nearest NPC to talk to. Pure helpers
 * (`computeNearTarget`, `resolveInteract`, `nearestVenueInteractiveInfo`) are
 * unit-tested; the class only dedupes + reports through shell callbacks.
 */
import * as THREE from 'three'
import { localToWorld, siteNearEntrance, type DestinationSite } from '../destinations'
import { lineAt, segmentAt } from '../npcSchedule'
import type { NearestNpc } from '../laneNpcs'
import { trendForDay } from '../trend'
import type { LaneClockState } from '../laneClock'
import type { SeatSpot } from '../scene'
import type { NearTarget, NpcNear, StationNearInfo, VenueNearInfo } from '../worldTypes'
import {
  nearestCraftingStation, nearestResourceNode, resourceLabel,
  type CraftingStation, type ResourceNode,
} from '../../../lib/crafting'
import { STATION_DEFINITIONS } from '../../../lib/furniture'

/**
 * Nearest interactable crafting target (resource node vs station by
 * distance), or null. Pure: unit-tested with plain position objects.
 */
export function craftingNearFor(
  position: { x: number; z: number },
  nodes: readonly ResourceNode[],
  stations: readonly CraftingStation[],
): StationNearInfo | null {
  const point = new THREE.Vector3(position.x, 0, position.z)
  const resource = nearestResourceNode(point, [...nodes])
  const station = nearestCraftingStation(point, [...stations])
  const resourceInfo: StationNearInfo | null = resource
    ? {
      target: 'resource',
      id: resource.node_id,
      label: `Collect ${resourceLabel(resource.resource_id)}`,
      distance: Math.hypot(resource.position.x - position.x, resource.position.z - position.z),
      x: position.x,
      z: position.z,
    }
    : null
  const stationInfo: StationNearInfo | null = station
    ? {
      target: 'station',
      id: station.station.station_id,
      label: STATION_DEFINITIONS[station.station.station]?.label ?? station.station.station,
      station: station.station.station,
      distance: station.distance,
      x: position.x,
      z: position.z,
    }
    : null
  if (resourceInfo && stationInfo) return resourceInfo.distance <= stationInfo.distance ? resourceInfo : stationInfo
  return resourceInfo ?? stationInfo
}

export interface NearTargetContext {
  sitting: boolean
  driving: boolean
  mirrorDistance: number
  studioDistance: number
  trialDistance: number
  boutiqueDistance: number
  cafeDistance: number
  wardrobeDistance: number
  rooftopSecretDistance: number
  secretDistance: number
  streetSiteNear: boolean
  venueNearKind: string | null
  carDistance: number
  seatNear: SeatSpot | null
  /** Nearest crafting resource/station (already distance-gated by craftingNearFor). */
  craftingNear?: StationNearInfo | null
}

/** Priority chain for the HUD interact pill (mirrors the original WorldCanvas order). */
export function computeNearTarget(ctx: NearTargetContext): NearTarget {
  if (ctx.sitting) return 'seat'
  if (ctx.driving) return 'car'
  if (ctx.mirrorDistance < 2.6) return 'mirror'
  if (ctx.studioDistance < 5.8) return 'studio'
  if (ctx.trialDistance < 2.6) return 'trial'
  if (ctx.boutiqueDistance < 2.6) return 'boutique'
  if (ctx.cafeDistance < 2.6) return 'cafe'
  if (ctx.wardrobeDistance < 2.4) return 'wardrobe'
  if (ctx.craftingNear) return ctx.craftingNear.target
  if (ctx.rooftopSecretDistance < 2.8) return 'rooftop-secret'
  if (ctx.secretDistance < 2.8) return 'secret'
  if (ctx.streetSiteNear || ctx.venueNearKind === 'door') return 'destination'
  if (ctx.carDistance < 3.2) return 'car'
  if (ctx.seatNear) return 'seat'
  return null
}

/**
 * Talking to a nearby NPC is an explicit intent, so it outranks passive
 * prop/vehicle prompts (a parked cruiser or an empty chair) that would
 * otherwise make conversation depend on where the car happens to be parked.
 * Driving (park) and sitting (stand up) keep their own prompts; every other
 * special target (mirror, venue, station, door, …) still wins over NPCs.
 */
export function prioritizeNpcOverProps(
  near: NearTarget,
  hasNpc: boolean,
  ctx: { sitting: boolean; driving: boolean },
): NearTarget {
  if (!hasNpc) return near
  if (near === 'car' && !ctx.driving) return null
  if (near === 'seat' && !ctx.sitting) return null
  return near
}

export function seatPromptFor(ctx: {
  driving: boolean
  sitting: boolean
  next: NearTarget
  seatNear: SeatSpot | null
}): string | null {
  if (ctx.driving) return 'Park the car'
  if (ctx.sitting) return 'Stand up'
  if (ctx.next === 'car') return 'Drive the car'
  if (ctx.seatNear && ctx.next === 'seat') return `Sit · ${ctx.seatNear.label}`
  return null
}

export type InteractAction =
  | { type: 'venue' }
  | { type: 'enter-site'; site: DestinationSite }
  | { type: 'target'; target: NearTarget }
  | { type: 'npc'; npcId: string }
  | { type: 'none' }

/** What E should do right now, in the original priority order. */
export function resolveInteract(ctx: {
  isPhoto: boolean
  venueNear: VenueNearInfo | null
  streetSiteNear: DestinationSite | null
  playerInsideVenue: boolean
  driving: boolean
  near: NearTarget
  npcNearId: string | null
}): InteractAction {
  if (ctx.isPhoto) return { type: 'none' }
  if (ctx.venueNear) return { type: 'venue' }
  if (ctx.streetSiteNear && !ctx.playerInsideVenue && !ctx.driving) {
    return { type: 'enter-site', site: ctx.streetSiteNear }
  }
  if (ctx.near) return { type: 'target', target: ctx.near }
  if (ctx.npcNearId) return { type: 'npc', npcId: ctx.npcNearId }
  return { type: 'none' }
}

interface InteractiveLike {
  key: string
  kind: string
  label: string
  service?: string
  object: { position: { x: number; z: number } }
}

/** Nearest venue interactive within `radius` metres of the player, or null. */
export function nearestVenueInteractiveInfo(
  site: DestinationSite,
  size: { width: number; depth: number },
  interactives: readonly InteractiveLike[],
  player: { x: number; z: number },
  radius = 2.3,
): VenueNearInfo | null {
  let best: VenueNearInfo | null = null
  let bestD = radius
  for (const handle of interactives) {
    const world = localToWorld(site, size, { x: handle.object.position.x, z: handle.object.position.z })
    const d = Math.hypot(player.x - world.x, player.z - world.z)
    if (d < bestD) {
      bestD = d
      best = {
        destinationId: site.destinationId,
        key: handle.key,
        kind: handle.kind,
        label: handle.label,
        service: handle.service,
      }
    }
  }
  return best
}

/** Build the talk-to prompt payload for the nearest neighbour. */
export function npcNearInfo(
  near: NearestNpc,
  clock: LaneClockState,
  lunaAccessory: string | null | undefined,
  heardBond: string | null,
): NpcNear {
  return {
    id: near.npc.id,
    name: near.npc.name,
    line: `${lineAt(near.npc, clock.hour)} (${trendForDay(clock.dayIndex).label.toLowerCase()} is everywhere this week.)${lunaAccessory && lunaAccessory !== 'none' ? ` (Luna's ${lunaAccessory} caught their eye.)` : ''}${heardBond ? ` ${heardBond}` : ''}`,
    activity: segmentAt(near.npc, clock.hour, clock.dayIndex).activity,
    x: near.x,
    z: near.z,
    source: 'lane',
  }
}

export interface InteractionCallbacks {
  onNear(target: NearTarget): void
  onVenueNear(info: VenueNearInfo | null): void
  onSeatPrompt(prompt: string | null): void
  onNpcNear(info: NpcNear | null): void
  onStationNear?(info: StationNearInfo | null): void
}

export interface InteractionFrameContext {
  paused: boolean
  isPlayMode: boolean
  transitioning: boolean
  isPhoto: boolean
  driving: boolean
  playerInsideVenue: boolean
  player: { x: number; z: number; y: number }
  destinationSites: readonly DestinationSite[]
  carDistance: number
  sitting: SeatSpot | null
  seatNear: SeatSpot | null
  distances: {
    mirror: number; studio: number; trial: number; boutique: number
    cafe: number; wardrobe: number; secret: number; rooftopSecret: number
  }
  /** Inside-venue branch data (null on the streets). */
  insideVenue: {
    site: DestinationSite
    size: { width: number; depth: number }
    interactives: readonly InteractiveLike[]
    atExitGap: boolean
  } | null
  npcNear: NearestNpc | null
  /** Nearest crafting resource/station for this frame (ground level only). */
  craftingNear?: StationNearInfo | null
  /** Venue interior inhabitant (staff/guide/visitor), already formatted. */
  venueNpcNear?: NpcNear | null
  clock: LaneClockState
  lunaAccessory: string | null | undefined
  heardBond: ((npcId: string) => string | null) | null
}

export class InteractionSystem {
  venueNearInfo: VenueNearInfo | null = null
  streetSiteNear: DestinationSite | null = null
  near: NearTarget = null
  npcNearId: string | null = null
  npcNearSource: 'lane' | 'venue' | null = null
  npcNearInfo: NpcNear | null = null
  craftingNear: StationNearInfo | null = null
  private lastVenueNearKey: string | null = null
  private lastSeatPrompt: string | null = null
  private lastStationNearKey: string | null = null

  constructor(private readonly callbacks: InteractionCallbacks) {}

  reportVenueNear(info: VenueNearInfo | null): void {
    this.venueNearInfo = info
    const key = info ? `${info.destinationId}:${info.key}` : null
    if (key !== this.lastVenueNearKey) {
      this.lastVenueNearKey = key
      this.callbacks.onVenueNear(info)
    }
  }

  /** Per-frame proximity update (call after streaming manage/evaluate). */
  update(ctx: InteractionFrameContext): void {
    if (!ctx.paused && ctx.isPlayMode && !ctx.transitioning && !ctx.isPhoto) {
      if (!ctx.playerInsideVenue) {
        this.streetSiteNear = ctx.driving
          ? null
          : siteNearEntrance(ctx.player.x, ctx.player.z, 2.8, ctx.destinationSites)
        this.reportVenueNear(!ctx.driving && this.streetSiteNear
          ? { destinationId: this.streetSiteNear.destinationId, key: 'enter', kind: 'enter', label: `Enter ${this.streetSiteNear.name}` }
          : null)
      } else if (ctx.insideVenue) {
        this.streetSiteNear = null
        const best = nearestVenueInteractiveInfo(ctx.insideVenue.site, ctx.insideVenue.size, ctx.insideVenue.interactives, ctx.player)
        this.reportVenueNear(ctx.insideVenue.atExitGap
          ? { destinationId: ctx.insideVenue.site.destinationId, key: 'exit', kind: 'door', label: `Exit · ${ctx.insideVenue.site.name}` }
          : best)
      } else {
        this.streetSiteNear = null
      }
    } else {
      this.streetSiteNear = null
      this.reportVenueNear(null)
    }

    // Crafting prompts are ground-level only (no talks from ledges/roofs).
    const craftingNear = !ctx.paused && ctx.isPlayMode && !ctx.isPhoto && !ctx.driving
      && !ctx.sitting && ctx.player.y < 1.5
      ? (ctx.craftingNear ?? null)
      : null
    this.craftingNear = craftingNear
    const stationKey = craftingNear ? `${craftingNear.target}:${craftingNear.id}` : null
    if (stationKey !== this.lastStationNearKey) {
      this.lastStationNearKey = stationKey
      this.callbacks.onStationNear?.(craftingNear)
    }

    // No ground-level talks from ledges/roof (nearest is XZ-only).
    const laneNpcId = ctx.player.y < 1.5 ? (ctx.npcNear?.npc.id ?? null) : null
    const venueNpc = ctx.player.y < 1.5 ? (ctx.venueNpcNear ?? null) : null
    const npcId = venueNpc?.id ?? laneNpcId
    const npcSource: 'lane' | 'venue' | null = venueNpc ? 'venue' : npcId ? 'lane' : null

    const rawNear = computeNearTarget({
      sitting: Boolean(ctx.sitting),
      driving: ctx.driving,
      craftingNear,
      mirrorDistance: ctx.distances.mirror,
      studioDistance: ctx.distances.studio,
      trialDistance: ctx.distances.trial,
      boutiqueDistance: ctx.distances.boutique,
      cafeDistance: ctx.distances.cafe,
      wardrobeDistance: ctx.distances.wardrobe,
      rooftopSecretDistance: ctx.distances.rooftopSecret,
      secretDistance: ctx.distances.secret,
      streetSiteNear: Boolean(this.streetSiteNear),
      venueNearKind: this.venueNearInfo?.kind ?? null,
      carDistance: ctx.carDistance,
      seatNear: ctx.seatNear,
    })
    const next = prioritizeNpcOverProps(rawNear, npcId !== null, {
      sitting: Boolean(ctx.sitting),
      driving: ctx.driving,
    })
    if (next !== this.near) {
      this.near = next
      this.callbacks.onNear(next)
    }
    const prompt = seatPromptFor({ driving: ctx.driving, sitting: Boolean(ctx.sitting), next, seatNear: ctx.seatNear })
    if (prompt !== this.lastSeatPrompt) {
      this.lastSeatPrompt = prompt
      this.callbacks.onSeatPrompt(prompt)
    }

    if (npcId !== this.npcNearId || npcSource !== this.npcNearSource) {
      this.npcNearId = npcId
      this.npcNearSource = npcSource
      const info: NpcNear | null = npcId && venueNpc
        ? venueNpc
        : npcId && ctx.npcNear?.npc
          ? npcNearInfo(ctx.npcNear, ctx.clock, ctx.lunaAccessory, ctx.heardBond?.(ctx.npcNear.npc.id) ?? null)
          : null
      this.npcNearInfo = info
      this.callbacks.onNpcNear(info)
    }
  }

  clear(): void {
    this.streetSiteNear = null
    this.reportVenueNear(null)
    this.craftingNear = null
    if (this.lastStationNearKey !== null) {
      this.lastStationNearKey = null
      this.callbacks.onStationNear?.(null)
    }
  }
}
