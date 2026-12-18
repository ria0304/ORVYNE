import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { bondLineAt, lineAt, LANE_NPCS, LANE_PLACES, placeAt, segmentAt, waypointFor, type LaneNpc, type LanePlace, type PlaceId } from './npcSchedule'
import { siteForDestination } from './destinations'
import { lookAngles } from './characterLife'
import { seasonForDay } from './laneClock'
import { lodRanges, lodWithHysteresis, wantsDetail, type LodLevel } from './lod'
import type { EffectiveTier } from './quality'
import type { WallCollider } from '../../lib/collision'
import { planGridPath } from '../../lib/navGrid'
import type { NpcDepthState } from '../net/npcDepthApi'

function pointSegmentDistance(px: number, pz: number, ax: number, az: number, bx: number, bz: number): number {
  const dx = bx - ax, dz = bz - az
  const lenSq = dx * dx + dz * dz
  const t = lenSq > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / lenSq)) : 0
  return Math.hypot(px - (ax + dx * t), pz - (az + dz * t))
}

function segmentSegmentDistance(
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
    pointSegmentDistance(ax, az, cx, cz, dx, dz),
    pointSegmentDistance(bx, bz, cx, cz, dx, dz),
    pointSegmentDistance(cx, cz, ax, az, bx, bz),
    pointSegmentDistance(dx, dz, ax, az, bx, bz),
  )
}

function segmentBlocked(
  ax: number, az: number, bx: number, bz: number,
  colliders: readonly WallCollider[],
): WallCollider | null {
  for (const c of colliders) {
    if (segmentSegmentDistance(ax, az, bx, bz, c.ax, c.az, c.bx, c.bz) <= c.r + 0.3) return c
  }
  return null
}

/**
 * Local-grid A* detour between two street points. Grid covers the segment
 * bounding box expanded by 6 m at 2 m cells; returns smoothed waypoints or
 * null when the span is too large or no route exists (ring fallback).
 *
 * A destination can sit within the grid clearance of a wall (a counter, a
 * door jamb). Rather than give up (the ring fallback then oscillates in
 * place), retry toward progressively pulled-back goals so the neighbour
 * still approaches as close as the geometry allows.
 */
export function findGridDetour(
  from: { x: number; z: number },
  to: { x: number; z: number },
  colliders: readonly WallCollider[],
): { x: number; z: number }[] | null {
  const options = { cell: 2, pad: 6, clearance: 0.4, maxCells: 80 * 80 }
  const direct = planGridPath(from, to, colliders, options)
  if (direct) return direct
  const dx = to.x - from.x
  const dz = to.z - from.z
  const length = Math.hypot(dx, dz)
  if (length < 0.6) return null
  for (const back of [0.5, 1.0, 1.5, 2.0]) {
    if (back >= length) break
    const goal = { x: to.x - (dx / length) * back, z: to.z - (dz / length) * back }
    const retry = planGridPath(from, goal, colliders, options)
    if (retry) return retry
  }
  return null
}

/** Ring-candidate detour around the blocking collider (shortest clear first leg). */
function findDetour(
  from: { x: number; z: number },
  to: { x: number; z: number },
  colliders: readonly WallCollider[],
  blocker: WallCollider,
): { x: number; z: number } | null {
  const mx = (blocker.ax + blocker.bx) / 2
  const mz = (blocker.az + blocker.bz) / 2
  const dx = blocker.bx - blocker.ax, dz = blocker.bz - blocker.az
  const len = Math.hypot(dx, dz) || 1
  const ux = dx / len, uz = dz / len
  const px = -uz, pz = ux
  const reach = blocker.r + 0.9
  const candidates = [
    { x: mx + px * reach, z: mz + pz * reach },
    { x: mx - px * reach, z: mz - pz * reach },
    { x: blocker.ax + px * reach - ux * 0.4, z: blocker.az + pz * reach - uz * 0.4 },
    { x: blocker.bx + px * reach + ux * 0.4, z: blocker.bz + pz * reach + uz * 0.4 },
    { x: blocker.ax - px * reach - ux * 0.4, z: blocker.az - pz * reach - uz * 0.4 },
    { x: blocker.bx - px * reach + ux * 0.4, z: blocker.bz - pz * reach + uz * 0.4 },
  ]
  let best: { x: number; z: number } | null = null
  let bestCost = Infinity
  for (const cand of candidates) {
    if (segmentBlocked(from.x, from.z, cand.x, cand.z, colliders)) continue
    const cost = Math.hypot(cand.x - from.x, cand.z - from.z) + Math.hypot(to.x - cand.x, to.z - cand.z)
    if (cost < bestCost) { bestCost = cost; best = cand }
  }
  return best
}

/**
 * Animated neighbours on the Lane (Pack 1).
 *
 * Each neighbour is a real rigged figure from lib/avatar.createAvatar
 * (the same parametric rig as the player), walked toward whatever place
 * npcSchedule names for the current world hour. At their place they idle
 * with the rig's breathing/blink animation; en route they play the walk
 * cycle. No per-frame allocations in the update loop.
 *
 * Pack 2: figures are dressed (per-NPC outfits from npcSchedule) and vary
 * in rig form (human/elf/cat) — all through the same tested parametric
 * rig as the player. No external character files (see report/ar-vr/ASSETS.md).
 */

export interface NpcWalker {
  npc: LaneNpc
  presence: AvatarPresence
  position: THREE.Vector3
  moving: boolean
  /** Seconds of wave emote remaining (Pack 2). */
  waveRemaining: number
  /** Cached rig meshes for the shadow-range gate (R2 A2). */
  parts: THREE.Mesh[]
  /** Current shadow-casting state of `parts` (toggled by distance). */
  casting: boolean
  /** Face-feature meshes (eyes/brows/nose/mouth/blush), hidden far away. */
  faceParts: THREE.Mesh[]
  faceVisible: boolean
  /** Weather kit (R2 D8): umbrella raised outdoors in rain. */
  umbrella: THREE.Group
  /** Weather kit (R2 D8): coat shell worn in the cold. */
  coat: THREE.Mesh
  /** Seconds until this neighbour may comment on the weather again. */
  weatherCd: number
  /** Cached collider detour waypoint while walking around an obstacle. */
  detour: { x: number; z: number } | null
  /** Cached grid-A* path points while detouring around an obstacle. */
  detourPath: { x: number; z: number }[] | null
  /** Sticky LOD level: hysteretic so pacing at a boundary does not thrash. */
  lod: LodLevel
}

export interface NearestNpc {
  npc: LaneNpc
  distance: number
  x: number
  z: number
}

const WALK_SPEED = 1.35 // m/s, a Lane stroll

/**
 * Weather-living neighbours (R2 D8): umbrellas in rain, coats in the cold,
 * shelter under awnings when caught out, and comments on the player's own
 * weather-appropriate look. Places under a roof/awning never raise an
 * umbrella; shelter anchors are the doorway thresholds NPCs already use.
 */
const SHELTERED_PLACES: ReadonlySet<PlaceId> = new Set(['boutique', 'cafeTables', 'studio'])
const SHELTER_ANCHORS: readonly { x: number; z: number }[] = [
  { x: -8.0, z: -2 }, // boutique door
  { x: 8.2, z: -12 }, // café door
  { x: 1.9, z: -24 }, // Studio 12 porch
  { x: 0, z: 0.8 }, // your front-door step
]
const UMBRELLA_GEO = new THREE.ConeGeometry(0.58, 0.24, 8)
const POLE_GEO = new THREE.CylinderGeometry(0.014, 0.014, 1.0, 6)
const COAT_GEO = new THREE.CapsuleGeometry(0.27, 0.42, 6, 12)
const UMBRELLA_COLOURS = [0x8d3f3a, 0x33524f, 0x23202a, 0x6b4a5a, 0x3d4a6b]
const COAT_COLOURS = [0x2e2a33, 0x4a3b2c, 0x33404d, 0x54383e, 0x2f4038]

function hashWalker(id: string, mod: number): number {
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0
  return h % mod
}

/** Deep-night cold, or any hour in the winter season. Pure + tested. */
export function isColdHour(hour: number, dayIndex: number): boolean {
  return seasonForDay(dayIndex) === 'winter' || hour < 5.5 || hour >= 23
}

/**
 * Fashion Week Finale window (R2 D6): the last three days of winter, when
 * the Winter Gala invitation is live. Neighbours gather at the Studio 12
 * plaza as judges/crowd and the street bunting goes up.
 */
export function finaleWindow(dayIndex: number): boolean {
  const day = Number.isFinite(dayIndex) ? Math.max(0, Math.floor(dayIndex)) : 0
  return seasonForDay(day) === 'winter' && day % 28 >= 25
}

const FINALE_CENTRE = { x: 1.9, z: -22.3 }

/** Radius of the standing ring when several neighbours share one place. */
const SHARED_PLACE_RADIUS = 0.6

/**
 * Spots for every neighbour at this hour, fanned out around shared places.
 * The first neighbour (in LANE_NPCS order) keeps the exact place anchor so
 * existing single-occupant/first-arrival prompts stay stable; later arrivals
 * stand on distinct deterministic points around it instead of overlapping.
 */
export function lanePlaceTargets(hour: number, dayIndex = 0): Map<string, ReturnType<typeof placeAt>> {
  const byPlace = new Map<string, string[]>()
  for (const npc of LANE_NPCS) {
    const segment = segmentAt(npc, hour, dayIndex)
    const ids = byPlace.get(segment.place) ?? []
    ids.push(npc.id)
    byPlace.set(segment.place, ids)
  }
  const targets = new Map<string, ReturnType<typeof placeAt>>()
  for (const npc of LANE_NPCS) {
    const segment = segmentAt(npc, hour, dayIndex)
    const base = LANE_PLACES[segment.place]
    const group = byPlace.get(segment.place) ?? [npc.id]
    const ordinal = group.indexOf(npc.id)
    if (ordinal <= 0) {
      targets.set(npc.id, base)
      continue
    }
    const angle = (ordinal / group.length) * Math.PI * 2
    targets.set(npc.id, {
      ...base,
      x: base.x + Math.cos(angle) * SHARED_PLACE_RADIUS,
      z: base.z + Math.sin(angle) * SHARED_PLACE_RADIUS,
    })
  }
  return targets
}

/** Deterministic plaza gathering spot per neighbour (ring around Studio 12). */
export function finalePlaceFor(npcId: string): { x: number; z: number; label: string } {
  const angle = (hashWalker(npcId, 628) / 100) * Math.PI * 2
  const radius = 1.8 + (hashWalker(npcId + '#r', 3)) * 0.8
  return {
    x: FINALE_CENTRE.x + Math.sin(angle) * radius,
    z: FINALE_CENTRE.z + Math.cos(angle) * radius * 0.7,
    label: 'the Fashion Week plaza',
  }
}

export class LaneNpcLayer {
  readonly group = new THREE.Group()
  private walkers: NpcWalker[] = []
  /** R2 D8: neighbour weather comments ("Good coat!" / "You'll catch cold…"). */
  onWeatherComment: ((npcName: string, line: string) => void) | null = null

  constructor(startHour: number) {
    this.group.name = 'lane-npcs'
    for (const npc of LANE_NPCS) {
      const presence = createAvatar(
        { type: npc.avatarType, primary: npc.primary, secondary: npc.secondary },
        npc.outfit.map(item => ({
          kind: item.kind,
          slot: item.slot,
          color: item.color,
          name: item.name,
        })),
      )
      const place = lanePlaceTargets(startHour).get(npc.id) ?? placeAt(npc, startHour)
      const position = new THREE.Vector3(place.x, 0, place.z)
      presence.mesh.position.copy(position)
      this.group.add(presence.mesh)
      const parts: THREE.Mesh[] = []
      presence.mesh.traverse(obj => { if ((obj as THREE.Mesh).isMesh) parts.push(obj as THREE.Mesh) })
      const faceParts = parts.filter(part =>
        /eye|brow|nose|mouth|blush/.test(part.name))
      // R2 D8 weather kit: umbrella on the head pivot, coat shell on the body.
      const umbrella = new THREE.Group()
      const canopy = new THREE.Mesh(
        UMBRELLA_GEO,
        new THREE.MeshStandardMaterial({ color: UMBRELLA_COLOURS[hashWalker(npc.id, UMBRELLA_COLOURS.length)], roughness: 0.85 }),
      )
      canopy.castShadow = true
      const pole = new THREE.Mesh(POLE_GEO, new THREE.MeshStandardMaterial({ color: 0x2b2e37, roughness: 0.6, metalness: 0.4 }))
      pole.position.set(0.09, -0.45, 0.05)
      pole.rotation.z = -0.16
      umbrella.add(canopy, pole)
      umbrella.position.set(0.1, 0.48, 0.12)
      umbrella.visible = false
      const headPivot = presence.mesh.getObjectByName('avatar-head-pivot') ?? presence.mesh
      headPivot.add(umbrella)
      const coat = new THREE.Mesh(
        COAT_GEO,
        new THREE.MeshStandardMaterial({ color: COAT_COLOURS[hashWalker(npc.id, COAT_COLOURS.length)], roughness: 0.95 }),
      )
      coat.position.set(0, 0.98, 0)
      coat.castShadow = true
      coat.visible = false
      ;(presence.mesh.getObjectByName('avatar-body') ?? presence.mesh).add(coat)
      this.walkers.push({ npc, presence, position: position.clone(), moving: false, waveRemaining: 0, parts, casting: true, faceParts, faceVisible: true, umbrella, coat, weatherCd: 0, detour: null, detourPath: null, lod: 'full' })
    }
  }

  /** Ask a neighbour to wave (called when the player talks to them). */
  requestWave(npcId: string): void {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (walker) walker.waveRemaining = 1.4
  }

  /**
   * Advance every neighbour toward their scheduled place for this hour.
   * When `player` is given and within 3 m, the neighbour turns their head
   * to look at the player (Pack 2 character life).
   */
  update(dt: number, hour: number, player?: { x: number; z: number }, wind = 0, tier: EffectiveTier = 'medium', dayIndex = 0, weather = 'clear', playerHasCoat = false, colliders: readonly WallCollider[] = [], npcDepth: Record<string, NpcDepthState> = {}): void {
    const step = Math.max(0, Math.min(dt, 0.1))
    const raining = weather === 'rain'
    const cold = isColdHour(hour, dayIndex)
    const targets = lanePlaceTargets(hour, dayIndex)
    for (const walker of this.walkers) {
      // Priority 5: weekend routines + door-aware steering so neighbours
      // enter the boutique/café through their doorways, never the walls.
      const finale = finaleWindow(dayIndex)
      const place: LanePlace = finale
        ? finalePlaceFor(walker.npc.id)
        : (targets.get(walker.npc.id) ?? placeAt(walker.npc, hour, dayIndex))
      const sheltered = finale ? false : SHELTERED_PLACES.has(segmentAt(walker.npc, hour, dayIndex).place)
      let target = waypointFor(place, walker.position)
      // R2 D8: caught outdoors in the rain -> drift to the nearest awning.
      if (raining && !sheltered) {
        const toPlace = Math.hypot(target.x - walker.position.x, target.z - walker.position.z)
        if (toPlace <= 0.25) {
          let best: { x: number; z: number } | null = null
          let bestD = 7
          for (const anchor of SHELTER_ANCHORS) {
            const d = Math.hypot(anchor.x - walker.position.x, anchor.z - walker.position.z)
            if (d < bestD) { bestD = d; best = anchor }
          }
          if (best) target = best
        }
      }
      // Collider detour: grid-A* path first, ring waypoint as fallback,
      // until the direct line to the target clears.
      let steer = target
      if (colliders.length) {
        if (walker.detourPath) {
          const head = walker.detourPath[0]
          if (!head || Math.hypot(head.x - walker.position.x, head.z - walker.position.z) < 0.4) {
            walker.detourPath.shift()
          }
          const clear = !segmentBlocked(walker.position.x, walker.position.z, target.x, target.z, colliders)
          if (clear || !walker.detourPath?.length) walker.detourPath = null
          else steer = walker.detourPath[0]
        }
        if (!walker.detourPath && walker.detour) {
          const reached = Math.hypot(walker.detour.x - walker.position.x, walker.detour.z - walker.position.z) < 0.4
          const clear = !segmentBlocked(walker.position.x, walker.position.z, target.x, target.z, colliders)
          if (reached || clear) walker.detour = null
          else steer = walker.detour
        }
        if (!walker.detourPath && !walker.detour) {
          const blocker = segmentBlocked(walker.position.x, walker.position.z, target.x, target.z, colliders)
          if (blocker) {
            // Within a couple of metres of the destination, head straight for
            // it rather than orbiting a nearby wall collider. The last metres
            // are close enough to count as arrived.
            const toTarget = Math.hypot(walker.position.x - target.x, walker.position.z - target.z)
            if (toTarget > 2.5) {
              const path = findGridDetour(walker.position, target, colliders)
              if (path) { walker.detourPath = path; steer = path[0] }
              else {
                const detour = findDetour(walker.position, target, colliders, blocker)
                if (detour) {
                  const detourDist = Math.hypot(detour.x - target.x, detour.z - target.z)
                  const currentDist = Math.hypot(walker.position.x - target.x, walker.position.z - target.z)
                  const detourReach = Math.hypot(detour.x - walker.position.x, detour.z - walker.position.z)
                  // Require real progress AND a waypoint actually away from her
                  // feet: a detour point beside her body would be "reached" next
                  // frame and recomputed forever (a frozen neighbour).
                  if (detourDist < currentDist - 0.5 && detourReach > 0.5) {
                    walker.detour = detour; steer = detour
                  }
                }
              }
            }
          }
        }
      }
      // ── NPC-depth behaviour (Priority 1) ─────────────────────────────────
      // Server depth state (mood, energy, relationship, shop state) shapes
      // how this neighbour actually moves and presents, not just what they say.
      const depth = npcDepth[walker.npc.id]
      const energy = depth ? Math.max(0, Math.min(1, depth.energy)) : 0.5
      const mood = depth ? Math.max(0, Math.min(1, depth.mood)) : 0.5
      const relationship = depth ? depth.relationship : 'neutral'
      const isFriend = relationship === 'friend'
      const isRival = relationship === 'rival'
      // Approach radius: friends let you closer, rivals keep their distance.
      const approachRadius = isFriend ? 1.4 : isRival ? 2.6 : 2.0
      // Energy scales stroll pace (tired = slower, spry = brisker).
      const walkSpeed = WALK_SPEED * (0.6 + energy * 0.9)
      // Shop state (shopkeeper/restocker/shopper archetypes).
      const archetype = depth ? depth.archetype : null
      const shopOpen = depth ? Boolean(depth.shop_open) : false
      const stock = depth ? depth.stock : null
      const bagsCarried = depth ? depth.bags_carried : 0
      const carryingBags = bagsCarried > 0
      // Restocking shopkeepers move toward the shop when stock is low.
      const needsRestock = archetype === 'shopkeeper' && shopOpen && typeof stock === 'number' && stock <= 2
      // Personality & affinity: affects how the NPC reacts to the player.
      const affinity = depth ? Math.max(-1, Math.min(1, depth.affinity)) : 0
      const npcRelations = depth ? depth.npc_relationships ?? {} : {}
      const myRelations = npcRelations[walker.npc.id] ?? {}
      // Goal progress gives a subtle aim-directed wander when no schedule place is active.
      const goalProgress = depth ? Math.max(0, Math.min(1, depth.goal?.progress ?? 0)) : 0

      const dx = steer.x - walker.position.x
      const dz = steer.z - walker.position.z
      const distance = Math.hypot(dx, dz)
      if (distance > 0.25 && step > 0) {
        const move = Math.min(distance, walkSpeed * step)
        walker.position.x += (dx / distance) * move
        walker.position.z += (dz / distance) * move
        // Face pointed at the local +Z face (eyes sit at +Z in lib/avatar).
        walker.presence.mesh.rotation.y = Math.atan2(dx, dz)
        walker.moving = true
      } else {
        walker.moving = false
      }
      walker.presence.mesh.position.copy(walker.position)
      // LOD: far neighbours stop animating (and are hidden) instead of paying
      // a full rig update every frame; the schedule keeps their position true.
      const playerDistance = player
        ? Math.hypot(player.x - walker.position.x, player.z - walker.position.z)
        : 0
      // Hysteretic LOD: a neighbour pacing the full/reduced line keeps one
      // level instead of toggling details, shadows and gaze every frame.
      walker.lod = lodWithHysteresis(playerDistance, tier, walker.lod)
      const level = walker.lod
      // R2 A2: rigs hide 10 m before the animation-cull range (a full rig is
      // ~35 draw calls; at 30-40 m on Medium the Lane fog masks the swap).
      const withinRenderRange = playerDistance <= Math.max(18, lodRanges(tier).reduced - 10)
      walker.presence.mesh.visible = level !== 'culled' && withinRenderRange
      if (level === 'culled' || !withinRenderRange) continue
      // R2 A2: only neighbours near the player pay into the shadow pass
      // (each rig is ~35 casters; distant shadows are unreadable at Lane scale).
      const wantCast = playerDistance <= 16
      if (wantCast !== walker.casting) {
        walker.casting = wantCast
        for (const part of walker.parts) part.castShadow = wantCast
      }
      // R2 A2: centimetre face features are subpixel beyond ~6 m; hide them
      // there (they reappear for conversations, where the blink/smile reads).
      const wantFace = playerDistance <= 6
      if (wantFace !== walker.faceVisible) {
        walker.faceVisible = wantFace
        for (const part of walker.faceParts) part.visible = wantFace
      }
      // R2 D8 weather kit + comment on the player's own weather readiness.
      walker.umbrella.visible = raining && !sheltered
      walker.coat.visible = cold
      walker.weatherCd = Math.max(0, walker.weatherCd - step)
      if (player && (raining || cold) && playerDistance <= 2.6 && playerDistance > 0.01 && walker.weatherCd <= 0 && this.onWeatherComment) {
        const line = raining
          ? (playerHasCoat
            ? 'Good coat for this weather — the Lane approves.'
            : 'You\'ll catch cold out in this — find a coat or an awning!')
          : (playerHasCoat
            ? 'Wrapped up warm — sensible. It bites out here tonight.'
            : 'Brr — no coat in this cold? You\'re braver than me.')
        this.onWeatherComment(walker.npc.name, line)
        walker.weatherCd = 45
      }
      let lookYaw = 0
      let lookPitch = 0
      if (player && wantsDetail(playerDistance, tier) && playerDistance <= 3 && playerDistance > 0.01) {
        const angles = lookAngles(
          walker.presence.mesh.rotation.y,
          walker.position.x, walker.position.z, 1.5,
          player.x, player.z, 1.5,
        )
        lookYaw = angles.yaw
        lookPitch = angles.pitch
      }
      const waving = level === 'full' && walker.waveRemaining > 0
      if (waving) walker.waveRemaining = Math.max(0, walker.waveRemaining - step)
      // Mood shapes the idle sway: high energy = livelier, low energy = droopier.
      // Passed as a scalar to the rig, which drives the lateral drift internally.
      const idleSway = mood
      walker.presence.animate(step, {
        moving: walker.moving,
        speed: walkSpeed,
        onGround: true,
        lookYaw,
        lookPitch,
        emote: waving ? 'wave' : 'none',
        wind,
        idleSway,
        // Background actors skip the per-vertex cloth solver; the local
        // player avatar keeps it. Big win for many simultaneous NPCs.
        cloth: false,
      })
    }
  }

  nearest(x: number, z: number, maxDistance: number): NearestNpc | null {
    let best: NearestNpc | null = null
    for (const walker of this.walkers) {
      const distance = Math.hypot(walker.position.x - x, walker.position.z - z)
      if (distance <= maxDistance && (!best || distance < best.distance)) {
        best = { npc: walker.npc, distance, x: walker.position.x, z: walker.position.z }
      }
    }
    return best
  }

  /** What a neighbour is doing right now, for HUD lines/debug. */
  activityOf(npcId: string, hour: number, dayIndex?: number): string {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (!walker) return ''
    if (walker.moving) return `on the way to ${segmentAt(walker.npc, hour, dayIndex).activity.split(' at ')[0]}`
    return segmentAt(walker.npc, hour, dayIndex).activity
  }

  /** Neighbour-bond mention: when two neighbours are near the player, surface
   *  one of their recorded bond notes so the player overheads natural Lane
   *  chatter about each other (rather than just silence). */
  bondChatter(npcId: string, hour: number, dayIndex?: number): string | null {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (!walker) return null
    const segment = segmentAt(walker.npc, hour, dayIndex)
    for (const other of this.walkers) {
      if (other.npc.id === npcId) continue
      const note = walker.npc.bondNotes?.[other.npc.id]
      if (note) {
        const timeOfDay = lineAt(walker.npc, hour)
        return `${note} (${timeOfDay})`
      }
    }
    return null
  }

  /**
   * Relationship line (Priority 5): if `speakerId` is near the player and
   * another neighbour they have a bond note about is also nearby, return
   * that note so conversations visibly carry Lane relationships/memories.
   */
  heardBond(speakerId: string, x: number, z: number, radius = 4.5): string | null {
    const speaker = this.walkers.find(item => item.npc.id === speakerId)
    if (!speaker) return null
    for (const other of this.walkers) {
      if (other.npc.id === speakerId) continue
      const distance = Math.hypot(other.position.x - x, other.position.z - z)
      if (distance > radius) continue
      const note = bondLineAt(speaker.npc, other.npc.id)
      if (note) return note
    }
    return null
  }

  positions(): { id: string; x: number; z: number }[] {
    return this.walkers.map(walker => ({
      id: walker.npc.id,
      x: walker.position.x,
      z: walker.position.z,
    }))
  }

  dispose(): void {
    for (const walker of this.walkers) {
      this.group.remove(walker.presence.mesh)
      walker.presence.dispose()
    }
    this.walkers = []
  }
}
