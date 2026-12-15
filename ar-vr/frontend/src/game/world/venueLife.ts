import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { LOBBY_DEPTH, localToWorld, venuePlacement, worldToLocal, type DestinationSite } from './destinations'
import type { VenueBlueprint } from '../../lib/venues3d'
import { venueNpcPlan, type VenueNpcPlanEntry } from '../../lib/venueNpcs'

/**
 * Ambient life inside a streamed destination (Priority 1 + 4): the venue is
 * staffed from the persistent inhabitant plan (`venueNpcPlan`) — the same
 * Juno/Sora identities the gateway remembers — so a shopkeeper holds her post
 * during opening hours and only strolls once the shutters are down. Built
 * when the cell streams in and disposed when it unloads — venue interiors
 * never carry permanent NPC geometry.
 */

interface Walker {
  presence: AvatarPresence
  plan: VenueNpcPlanEntry
  /** Venue-local position (metres). */
  local: THREE.Vector3
  waypoints: { x: number; z: number }[]
  target: number
  pauseUntil: number
  greeted: boolean
  waveUntil: number
  /** Local street-waypoint index, or -1 when this inhabitant never leaves. */
  streetIndex: number
}

interface PersistedAgentState {
  x: number
  z: number
  target: number
  greeted: boolean
  memories: string[]
}

/**
 * Cross-transition presence: venue inhabitants keep their local position and
 * what they remember when a cell is disposed and streamed back in. This is
 * the venue half of the shared street/venue agent model; identities, posts and
 * local coordinates all survive the door.
 */
const PERSISTED_AGENTS = new Map<string, PersistedAgentState>()

/** Test/debug hook: clear persisted venue inhabitant state. */
export function resetVenueAgentState(): void {
  PERSISTED_AGENTS.clear()
}

/** One stable doorway anchor for the current venue shell. */
export function venueDoorway(blueprint: VenueBlueprint): { x: number; z: number } {
  const door = blueprint.interactives.find(handle => handle.kind === 'door')
  if (!door) return { x: 0, z: blueprint.size.depth / 2 - 1 }
  return {
    x: Math.max(-blueprint.size.width / 2 + 1, Math.min(blueprint.size.width / 2 - 1, door.position.x)),
    z: Math.max(-blueprint.size.depth / 2 + 1, Math.min(blueprint.size.depth / 2 - 1, door.position.z)),
  }
}

function hashString(value: string): number {
  let hash = 0
  for (let i = 0; i < value.length; i++) hash = (hash * 31 + value.charCodeAt(i)) >>> 0
  return hash
}

export interface VenueNpcNear {
  npcId: string
  name: string
  role: string
  activity: string
  line: string
  x: number
  z: number
  distance: number
}

export class VenueLifeLayer {
  readonly group = new THREE.Group()
  /** The inhabitant plan this layer is performing (staff posts included). */
  readonly plan: VenueNpcPlanEntry[]
  private walkers: Walker[] = []
  private disposed = false

  private readonly size: { width: number; depth: number }
  private readonly placement: ReturnType<typeof venuePlacement>

  constructor(
    scene: THREE.Scene,
    private readonly site: DestinationSite,
    blueprint: VenueBlueprint,
    worldHour = 12,
  ) {
    this.group.name = `venue-life:${site.destinationId}`
    this.size = blueprint.size
    this.placement = venuePlacement(site, blueprint.size)
    this.plan = venueNpcPlan(site.category, worldHour, site.name, site.destinationId)
    const { width, depth } = blueprint.size
    const rx = Math.max(2, width / 4 - 1)
    const rz = Math.max(2, depth / 4 - 1)
    const loop = [
      { x: -rx, z: -rz }, { x: rx, z: -rz }, { x: rx, z: rz * 0.4 }, { x: 0, z: rz }, { x: -rx, z: rz * 0.4 },
    ]
    const posts = [
      { x: -rx, z: rz * 0.4 },
      { x: rx, z: rz * 0.4 },
      { x: 0, z: -rz },
    ]
    const doorwayRaw = venueDoorway(blueprint)
    // Keep the approach inside the door-gap corridor (facade gap ±1.2 m).
    const doorway = { x: Math.max(-1, Math.min(1, doorwayRaw.x)), z: doorwayRaw.z }
    // Physical street crossing: doorway → lobby centre → pavement point, all
    // on the entrance centre line (x=0 local), so the walker passes through
    // both real door gaps instead of vanishing at the threshold.
    const lobbyMid = { x: 0, z: depth / 2 + LOBBY_DEPTH / 2 }
    const streetPoint = worldToLocal(site, blueprint.size, {
      x: site.entrance.x + site.outward.x * 3.4,
      z: site.entrance.z + site.outward.z * 3.4,
    })
    const walkingLoop = [...loop.slice(0, 3), doorway, lobbyMid, streetPoint, ...loop.slice(3)]
    const seed = hashString(site.destinationId)
    this.plan.forEach((entry, i) => {
      const colour = `#${entry.color.toString(16).padStart(6, '0')}`
      const presence = createAvatar(
        { type: 'human', primary: entry.color, secondary: 0xe9dcc6 },
        [
          { kind: 'outer' as const, slot: 'outer' as const, color: colour, name: `${entry.name} outfit` },
          { kind: 'bottom' as const, slot: 'bottom' as const, color: '#3A2D4A', name: `${entry.name} outfit` },
        ],
      )
      const waypoints = entry.stationed ? [posts[i % posts.length]] : walkingLoop
      const startIndex = entry.stationed ? 0 : (seed + i * 2) % waypoints.length
      const persisted = PERSISTED_AGENTS.get(`${site.destinationId}:${entry.npcId}`)
      const start = persisted ? { x: persisted.x, z: persisted.z } : waypoints[startIndex]
      const streetIndex = entry.stationed ? -1 : waypoints.indexOf(streetPoint)
      const world = localToWorld(site, this.size, start)
      presence.mesh.position.set(world.x, 0, world.z)
      presence.mesh.rotation.y = this.placement.yaw
      this.group.add(presence.mesh)
      this.walkers.push({
        presence,
        plan: entry,
        local: new THREE.Vector3(start.x, 0, start.z),
        waypoints,
        target: persisted ? Math.max(0, Math.min(waypoints.length - 1, persisted.target)) : (startIndex + 1) % waypoints.length,
        pauseUntil: 0,
        greeted: persisted?.greeted ?? false,
        waveUntil: -1,
        streetIndex,
      })
    })
    scene.add(this.group)
  }

  /** Current world positions of the inhabitants, for tests/HUD/debug. */
  inhabitantPositions(): { npcId: string; role: string; x: number; z: number; stationed: boolean; outside: boolean }[] {
    return this.walkers.map(walker => ({
      npcId: walker.plan.npcId,
      role: walker.plan.role,
      x: walker.local.x,
      z: walker.local.z,
      stationed: walker.plan.stationed,
      outside: Math.abs(walker.local.x) > this.size.width / 2
        || Math.abs(walker.local.z) > this.size.depth / 2,
    }))
  }

  /**
   * Nearest talkable inhabitant in world space, or null. Venue staff and
   * visitors share the Lane's conversation path, so familiarity, outfits and
   * world-event memories continue across the door.
   */
  nearest(x: number, z: number, maxDistance: number): VenueNpcNear | null {
    let best: VenueNpcNear | null = null
    for (const walker of this.walkers) {
      if (!walker.presence.mesh.visible) continue
      const world = localToWorld(this.site, this.size, walker.local)
      const distance = Math.hypot(world.x - x, world.z - z)
      if (distance > maxDistance) continue
      if (best && distance >= best.distance) continue
      const memory = this.memoryFor(walker.plan.npcId)[0]
      best = {
        npcId: walker.plan.npcId,
        name: walker.plan.name,
        role: walker.plan.role,
        activity: walker.plan.activity,
        line: memory
          ? `${memory} — and I remember it. ${walker.plan.lines[0] ?? ''}`.trim()
          : (walker.plan.lines[0] ?? `I am ${walker.plan.activity}.`),
        x: world.x,
        z: world.z,
        distance,
      }
    }
    return best
  }

  /** What this inhabitant remembers about the player in this venue. */
  memoryFor(npcId: string): string[] {
    return [...(PERSISTED_AGENTS.get(`${this.site.destinationId}:${npcId}`)?.memories ?? [])]
  }

  /** Record one bounded, de-duplicated venue memory for an inhabitant. */
  remember(npcId: string, text: string): void {
    const key = `${this.site.destinationId}:${npcId}`
    const walker = this.walkers.find(candidate => candidate.plan.npcId === npcId)
    const state = PERSISTED_AGENTS.get(key) ?? {
      x: walker?.local.x ?? 0, z: walker?.local.z ?? 0, target: walker?.target ?? 0,
      greeted: false, memories: [],
    }
    const clean = text.trim().slice(0, 160)
    if (!clean) return
    state.memories = [...state.memories.filter(entry => entry !== clean), clean].slice(-6)
    PERSISTED_AGENTS.set(key, state)
  }

  update(dt: number, elapsed: number, playerWorld: { x: number; z: number }) {
    if (this.disposed) return
    const step = Math.max(0, Math.min(dt, 0.1))
    const playerLocal = worldToLocal(this.site, this.size, playerWorld)
    for (const walker of this.walkers) {
      const target = walker.waypoints[walker.target]
      const dx = target.x - walker.local.x
      const dz = target.z - walker.local.z
      const distance = Math.hypot(dx, dz)
      let moving = false
      const playerDistance = Math.hypot(playerLocal.x - walker.local.x, playerLocal.z - walker.local.z)
      if (playerDistance < 2.2 && !walker.greeted) walker.greeted = true
      if (playerDistance < 2.2) {
        // Greet: face the player and wave once per approach.
        if (elapsed > walker.waveUntil && walker.waveUntil < 0) walker.waveUntil = elapsed + 1.4
        walker.presence.mesh.rotation.y = this.placement.yaw
          + Math.atan2(playerLocal.x - walker.local.x, playerLocal.z - walker.local.z)
      } else if (elapsed >= walker.pauseUntil) {
        walker.greeted = false
        walker.waveUntil = -1
        if (distance > 0.2) {
          const move = Math.min(distance, 0.95 * step)
          walker.local.x += (dx / distance) * move
          walker.local.z += (dz / distance) * move
          walker.presence.mesh.rotation.y = this.placement.yaw + Math.atan2(dx, dz)
          moving = true
        } else {
          // Arrived: on the pavement the shopper lingers a little longer,
          // looking up and down the street, then walks back in.
          const isStreetPoint = walker.target === walker.streetIndex && walker.streetIndex >= 0
          walker.target = (walker.target + 1) % walker.waypoints.length
          walker.pauseUntil = elapsed + (isStreetPoint ? 3.2 : 1.6)
        }
      }
      const world = localToWorld(this.site, this.size, walker.local)
      walker.presence.mesh.position.set(world.x, 0, world.z)
      PERSISTED_AGENTS.set(`${this.site.destinationId}:${walker.plan.npcId}`, {
        x: walker.local.x, z: walker.local.z, target: walker.target,
        greeted: walker.greeted, memories: this.memoryFor(walker.plan.npcId),
      })
      walker.presence.animate(step, {
        moving,
        speed: 0.95,
        onGround: true,
        emote: elapsed < walker.waveUntil ? 'wave' : 'none',
        // Background inhabitants skip the per-vertex cloth solver (as Lane
        // neighbours and remote visitors do); only the player rig pays it.
        cloth: false,
      })
    }
  }

  dispose(scene: THREE.Scene) {
    this.disposed = true
    for (const walker of this.walkers) walker.presence.dispose()
    this.walkers = []
    scene.remove(this.group)
  }
}
