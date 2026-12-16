import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { LOBBY_DEPTH, localToWorld, venuePlacement, worldToLocal, type DestinationSite } from './destinations'
import { venueLocalColliders, type VenueBlueprint } from '../../lib/venues3d'
import { NavigationGrid } from '../../lib/navGrid'
import type { WallCollider } from '../../lib/collision'
import { venueNpcPlan, type VenueNpcPlanEntry } from '../../lib/venueNpcs'
import { LANE_NPCS } from './npcSchedule'
import { npcsInside, npcIsInside } from './npcHandoff'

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
  /** Grid detour points toward `routeTarget` waypoint index, when navigating. */
  route: { x: number; z: number }[] | null
  routeTarget: number
}

interface PersistedAgentState {
  x: number
  z: number
  target: number
  /** Current waypoint coordinates (survives waypoint-list changes across builds). */
  targetPoint?: { x: number; z: number }
  greeted: boolean
  memories: string[]
}

export interface VenueAgentSnapshot {
  x: number
  z: number
  target: [number, number] | null
  greeted: boolean
  memories: string[]
}

/** Server-bound snapshot of every persisted venue agent (bounded). */
export function snapshotVenueAgents(): Record<string, VenueAgentSnapshot> {
  const out: Record<string, VenueAgentSnapshot> = {}
  for (const [key, state] of PERSISTED_AGENTS) {
    out[key] = {
      x: state.x, z: state.z,
      target: state.targetPoint ? [state.targetPoint.x, state.targetPoint.z] : null,
      greeted: state.greeted,
      memories: [...state.memories].slice(-6),
    }
  }
  return out
}

/** Merge a server snapshot (GET /api/world/state venue_npc_state) into the map. */
export function hydrateVenueAgents(raw: unknown): void {
  if (!raw || typeof raw !== 'object') return
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!value || typeof value !== 'object') continue
    const row = value as Record<string, unknown>
    const num = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? v : null
    const x = num(row.x), z = num(row.z)
    if (x === null || z === null || !key.trim() || key.length > 120) continue
    const targetRaw = row.target
    const targetPoint = Array.isArray(targetRaw) && targetRaw.length === 2
      && num(targetRaw[0]) !== null && num(targetRaw[1]) !== null
      ? { x: num(targetRaw[0]) as number, z: num(targetRaw[1]) as number }
      : undefined
    const memories = Array.isArray(row.memories)
      ? row.memories.filter(m => typeof m === 'string').map(m => (m as string).slice(0, 160)).slice(-6)
      : []
    PERSISTED_AGENTS.set(key, {
      x, z, target: 0, targetPoint,
      greeted: row.greeted === true,
      memories,
    })
  }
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

  private readonly colliders: WallCollider[]

  constructor(
    scene: THREE.Scene,
    private readonly site: DestinationSite,
    blueprint: VenueBlueprint,
    worldHour = 12,
    colliders?: WallCollider[],
  ) {
    this.colliders = colliders ?? venueLocalColliders(blueprint)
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
      let initialTarget = (startIndex + 1) % waypoints.length
      if (persisted) {
        if (persisted.targetPoint) {
          let best = 0, bestDist = Infinity
          waypoints.forEach((wp, idx) => {
            const d = Math.hypot(wp.x - persisted.targetPoint!.x, wp.z - persisted.targetPoint!.z)
            if (d < bestDist) { bestDist = d; best = idx }
          })
          initialTarget = best
        } else {
          initialTarget = Math.max(0, Math.min(waypoints.length - 1, persisted.target))
        }
      }
      this.walkers.push({
        presence,
        plan: entry,
        local: new THREE.Vector3(start.x, 0, start.z),
        waypoints,
        target: initialTarget,
        pauseUntil: 0,
        greeted: persisted?.greeted ?? false,
        waveUntil: -1,
        streetIndex,
        route: null,
        routeTarget: -1,
      })
    })
    scene.add(this.group)
  }

  /**
   * Phase 2: add a Lane neighbour who just walked through this venue's door
   * as an inhabitant. They patrol the room like other visitors and exit
   * back to the street when their schedule flips to a street place.
   */
  addStreetNPC(npcId: string, localPos: { x: number; z: number }): void {
    if (this.walkers.some(w => w.plan.npcId === npcId)) return
    const npc = LANE_NPCS.find(n => n.id === npcId)
    if (!npc) return
    const hour = Math.floor(this.placement.yaw * 0) // placeholder; hour is set per-frame by update
    const activity = `visiting ${this.site.name}`
    const entry: VenueNpcPlanEntry = {
      npcId: npc.id,
      name: npc.name,
      role: 'visitor',
      catalogueRole: npc.role,
      color: npc.primary,
      traits: [],
      interests: [],
      activity,
      stationed: false,
      staffedNow: true,
      lines: Object.values(npc.lines),
      relationships: {},
    }
    const presence = createAvatar(
      { type: npc.avatarType, primary: npc.primary, secondary: npc.secondary },
      npc.outfit.map(item => ({
        kind: item.kind as any,
        slot: item.slot as any,
        color: item.color,
        name: item.name,
      })),
    )
    presence.mesh.position.set(localPos.x, 0, localPos.z)
    presence.mesh.rotation.y = this.placement.yaw
    this.group.add(presence.mesh)
    const parts: THREE.Mesh[] = []
    presence.mesh.traverse(obj => { if ((obj as THREE.Mesh).isMesh) parts.push(obj as THREE.Mesh) })
    const faceParts = parts.filter(part =>
      /eye|brow|nose|mouth|blush/.test(part.name))
    const walker: Walker = {
      presence,
      plan: entry,
      local: new THREE.Vector3(localPos.x, 0, localPos.z),
      waypoints: [{ x: localPos.x, z: localPos.z }, { x: 0, z: 0 }],
      target: 1,
      pauseUntil: 0,
      greeted: false,
      waveUntil: -1,
      streetIndex: -1,
      route: null,
      routeTarget: -1,
    }
    this.walkers.push(walker)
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

  /** Distance from point to segment (venue-local metres). */
  private static pointSegmentDistance(
    px: number, pz: number, ax: number, az: number, bx: number, bz: number,
  ): number {
    const dx = bx - ax, dz = bz - az
    const lenSq = dx * dx + dz * dz
    const t = lenSq > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / lenSq)) : 0
    return Math.hypot(px - (ax + dx * t), pz - (az + dz * t))
  }

  /** Minimum distance between two segments (0 when they intersect). */
  private static segmentSegmentDistance(
    ax: number, az: number, bx: number, bz: number,
    cx: number, cz: number, dx: number, dz: number,
  ): number {
    const orient = (px: number, pz: number, qx: number, qz: number, rx: number, rz: number) =>
      (qx - px) * (rz - pz) - (qz - pz) * (rx - px)
    const d1 = orient(cx, cz, dx, dz, ax, az)
    const d2 = orient(cx, cz, dx, dz, bx, bz)
    const d3 = orient(ax, az, bx, bz, cx, cz)
    const d4 = orient(ax, az, bx, bz, dx, dz)
    if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return 0
    return Math.min(
      VenueLifeLayer.pointSegmentDistance(ax, az, cx, cz, dx, dz),
      VenueLifeLayer.pointSegmentDistance(bx, bz, cx, cz, dx, dz),
      VenueLifeLayer.pointSegmentDistance(cx, cz, ax, az, bx, bz),
      VenueLifeLayer.pointSegmentDistance(dx, dz, ax, az, bx, bz),
    )
  }

  private segmentBlocked(ax: number, az: number, bx: number, bz: number): boolean {
    for (const c of this.colliders) {
      if (VenueLifeLayer.segmentSegmentDistance(ax, az, bx, bz, c.ax, c.az, c.bx, c.bz) <= c.r + 0.35) return true
    }
    return false
  }

  private venueNavGrid: NavigationGrid | null = null

  /**
   * Shared-grid A* detour (lib/navGrid) bounded to the venue rect, so
   * detours never escape through the door gap mid-loop; the street leg of
   * the walking loop keeps its straight-line door crossing.
   */
  private findGridRoute(from: { x: number; z: number }, to: { x: number; z: number }): { x: number; z: number }[] | null {
    if (!this.venueNavGrid) {
      this.venueNavGrid = new NavigationGrid(this.colliders, {
        minX: -this.size.width / 2,
        maxX: this.size.width / 2,
        minZ: -this.size.depth / 2,
        maxZ: this.size.depth / 2,
      }, { cell: 1, clearance: 0.35 })
    }
    return this.venueNavGrid.findPath(from, to)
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
        // Navigate: follow a grid detour when the straight line to the next
        // waypoint is blocked and both ends are inside the venue rect.
        let moveTarget = target
        if (walker.route && walker.routeTarget === walker.target) {
          moveTarget = walker.route[0] ?? target
          if (Math.hypot(moveTarget.x - walker.local.x, moveTarget.z - walker.local.z) < 0.3) {
            walker.route.shift()
            moveTarget = walker.route[0] ?? target
            if (!walker.route.length) { walker.route = null; walker.routeTarget = -1 }
          }
        } else if (distance > 0.2) {
          const hw = this.size.width / 2, hd = this.size.depth / 2
          const inside = (p: { x: number; z: number }) => Math.abs(p.x) <= hw - 0.4 && Math.abs(p.z) <= hd - 0.4
          if (inside(walker.local) && inside(target)
            && this.segmentBlocked(walker.local.x, walker.local.z, target.x, target.z)) {
            const route = this.findGridRoute(walker.local, target)
            if (route && route.length) {
              walker.route = route
              walker.routeTarget = walker.target
              moveTarget = route[0]
            }
          }
        }
        const mdx = moveTarget.x - walker.local.x
        const mdz = moveTarget.z - walker.local.z
        const moveDist = Math.hypot(mdx, mdz)
        if (distance > 0.2 && moveDist > 0.01) {
          const move = Math.min(moveDist, 0.95 * step)
          walker.local.x += (mdx / moveDist) * move
          walker.local.z += (mdz / moveDist) * move
          walker.presence.mesh.rotation.y = this.placement.yaw + Math.atan2(mdx, mdz)
          moving = true
        } else if (distance > 0.2) {
          const move = Math.min(distance, 0.95 * step)
          walker.local.x += (dx / distance) * move
          walker.local.z += (dz / distance) * move
          walker.presence.mesh.rotation.y = this.placement.yaw + Math.atan2(dx, dz)
          moving = true
        } else {
          // Arrived: on the pavement the shopper lingers a little longer,
          // looking up and down the street, then walks back in.
          const isStreetPoint = walker.target === walker.streetIndex && walker.streetIndex >= 0
          walker.route = null
          walker.routeTarget = -1
          walker.target = (walker.target + 1) % walker.waypoints.length
          walker.pauseUntil = elapsed + (isStreetPoint ? 3.2 : 1.6)
        }
      }
      const world = localToWorld(this.site, this.size, walker.local)
      walker.presence.mesh.position.set(world.x, 0, world.z)
      PERSISTED_AGENTS.set(`${this.site.destinationId}:${walker.plan.npcId}`, {
        x: walker.local.x, z: walker.local.z, target: walker.target,
        targetPoint: (() => { const wp = walker.waypoints[walker.target]; return wp ? { x: wp.x, z: wp.z } : undefined })(),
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
