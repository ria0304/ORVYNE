/**
 * World streaming (extracted from WorldCanvas): continuous-world venue
 * streaming. The nearest destination interior is built in place at its real
 * lot on approach; its colliders/bounds UNION with the street's so the
 * player walks through the aligned door gaps with position/yaw/pitch/camera
 * untouched. Portal travel (Map "Visit") and resume still teleport, because
 * those are explicit fast-travel, not walking. E at a door glides the same
 * centre line (guided move) while input is suspended.
 */
import * as THREE from 'three'
import type { PlayerState } from '../../../lib/player'
import type { WorldLayout, SeatSpot } from '../scene'
import {
  CITY_BOUNDS, DESTINATION_SITES, DOOR_GAP, VENUE_DISPOSE_RADIUS, VENUE_PREFETCH_RADIUS,
  dynamicSites, isInsideVenueRoom, localToWorld, siteForDestination, siteNearEntrance,
  unionBounds, venuePlacement, venueWorldBounds, yawFacing,
  type DestinationSite,
} from '../destinations'
import { buildVenueScene, getVenueBlueprint, venueEntryYaw, type VenueBuild } from '../../../lib/venues3d'
import { buildFacade, destroyFacadeGroup } from '../district'
import { createCityBuildingLayer, type CityBuildingLayer } from '../cityBuildingLayer'
import { CityBuildingMeshLayer } from '../cityBuildingMeshes'

/** Shared lit-glass material for dynamic facades (mirrors neighbourhood's). */
const DYNAMIC_LIT_WINDOW_MAT = new THREE.MeshStandardMaterial({
  color: 0xffd79b, emissive: 0xffb45e, emissiveIntensity: 0.12, roughness: 0.4,
})

import {
  VenueLifeLayer, hydrateVenueAgents, snapshotVenueAgents, type VenueAgentSnapshot, type VenueNpcNear,
} from '../venueLife'
import { savedVenueStates, venueInteractionRequest, type VenueObjectRequest, type VenueObjectRow } from '../venueObjects'
import { clockState } from '../laneClock'
import { backdropVisible, facadeVisible, lodRanges } from '../lod'
import {
  captureWorldSnapshot, compareWorldSnapshots, totalTransitionMs, transitionTiming,
  type WorldSnapshot,
} from '../../../lib/worldTransition'
import type { EffectiveTier } from '../quality'
import type { PlaceInfo, VenueNearInfo } from '../worldTypes'
import type { ResumePlace } from '../../settings'
import type { VehicleSnapshot } from './VehicleController'
import { acceptRemoteObjectUpdate, type RemoteObjectUpdate } from './remoteObjectOrdering'

/** Region-based streaming constants. */
const REGION_SIZE = 48.0  // metres; matches CITY_GRID_STEP * 2
const REGION_LOAD_RADIUS = 3  // load venues in this many regions around player
const MAX_TOTAL_VENUES = 10  // absolute maximum venues across all regions
const VENUE_MEMORY_BUDGET_BYTES = 100 * 1024 * 1024  // ~100MB budget for all venue geometry

/** Compute a region key from venue entrance coordinates. */
function regionKey(site: DestinationSite): string {
  const rx = Math.floor(site.entrance.x / REGION_SIZE)
  const rz = Math.floor(site.entrance.z / REGION_SIZE)
  return `region:${rx},${rz}`
}

/** Compute a region key from world coordinates. */
function regionKeyFromCoords(x: number, z: number): string {
  const rx = Math.floor(x / REGION_SIZE)
  const rz = Math.floor(z / REGION_SIZE)
  return `region:${rx},${rz}`
}

/** Get all venue site IDs within a radius of regions around the player. */
function venuesInRegionRadius(playerX: number, playerZ: number, sites: DestinationSite[]): DestinationSite[] {
  const playerRegion = regionKeyFromCoords(playerX, playerZ)
  const [, , px, pz] = playerRegion.split(':').map(Number)
  const results: DestinationSite[] = []
  for (const site of sites) {
    const siteRegion = regionKey(site)
    const [, , sx, sz] = siteRegion.split(':').map(Number)
    // Check if regions are within load radius
    const dx = Math.abs(px - sx)
    const dz = Math.abs(pz - sz)
    if (dx <= REGION_LOAD_RADIUS && dz <= REGION_LOAD_RADIUS) {
      results.push(site)
    }
  }
  // Also add dynamic sites
  for (const site of dynamicSites()) {
    const siteRegion = regionKey(site)
    const [, , sx, sz] = siteRegion.split(':').map(Number)
    const dx = Math.abs(px - sx)
    const dz = Math.abs(pz - sz)
    if (dx <= REGION_LOAD_RADIUS && dz <= REGION_LOAD_RADIUS) {
      results.push(site)
    }
  }
  return results
}

/** Estimate venue memory footprint in bytes. */
function estimateVenueMemory(site: DestinationSite): number {
  const blueprint = getVenueBlueprint(site.destinationId)
  if (!blueprint) return 0
  // Rough estimate: geometry nodes + materials + NPC agents
  const nodeEstimate = 200  // bytes per geometry node
  const materialEstimate = 5000  // bytes per material
  const npcEstimate = 2000  // bytes per active NPC agent
  const nodeCount = blueprint.size?.width ? Math.ceil(blueprint.size.width / 2) * Math.ceil(blueprint.size.depth / 2) : 20
  return (nodeCount * nodeEstimate) + materialEstimate + npcEstimate
}

/** Gateway persistence for venue interactives (injected; defaults to net/worldObjectsApi in the canvas). */
export interface WorldObjectPort {
  list(destinationId: string): Promise<VenueObjectRow[]>
  interact(request: VenueObjectRequest): Promise<VenueObjectRow>
}

export interface ActiveVenueState {
  site: DestinationSite
  build: VenueBuild
  size: { width: number; depth: number; height: number }
  colliders: ReturnType<typeof buildVenueScene>['colliders']
  seats: SeatSpot[]
  life: VenueLifeLayer
  returnSpot: { x: number; z: number; yaw: number }
}

interface GuidedMove {
  points: { x: number; z: number }[]
  segment: number
  t: number
}

export interface StreamingDeps {
  scene: THREE.Scene
  layout: WorldLayout
  player: PlayerState
  worldObjects: WorldObjectPort
  onPlace(info: PlaceInfo | null): void
  onNotice(message: string): void
  onVenueInteract(info: VenueNearInfo): void
  onVenueObjectChange(objectKey: string, kind: string, state: Record<string, string | number | boolean | null>, version?: number): void
  onVenueNearCleared(): void
  onPortalFade(fade: boolean): void
  isDriving(): boolean
  parkCarIfDriving(): void
  sitOnSeat(seat: SeatSpot): void
  standUpIfSeated(): void
  clearSeat(): void
  snapFollowers(): void
  getElapsed(): number
  getCameraMode(): 'follow' | 'first' | 'photo'
  getVehicleSnapshot(): VehicleSnapshot
  getCompanionPositions(): { luna: { x: number; z: number }; pet: { x: number; z: number } }
  getSeated(): { x: number; z: number } | null
  /** Persist venue NPC snapshots server-side (throttled by the canvas). */
  onVenueNpcSnapshot?: (snapshot: Record<string, VenueAgentSnapshot>) => void
}

/** Built venues kept resident (hidden) so re-entry does not rebuild geometry. */
const MAX_BUILT_VENUES = 3
const VENUE_NPC_SAVE_INTERVAL_S = 8

export class WorldStreaming {
  activeVenue: ActiveVenueState | null = null
  playerInsideVenue = false
  transitioning = false
  colliders: WorldLayout['colliders']
  bounds = CITY_BOUNDS
  vehicleColliders: WorldLayout['colliders']
  private guidedMove: GuidedMove | null = null
  private venueLoadSeq = 0
  private readonly doorVehicleBlockers: WorldLayout['colliders']
  private readonly interactiveState = new Map<string, Record<string, unknown>>()
  private readonly remoteObjectNonce = new Map<string, number>()
  /** Highest shared-row version applied per object key (stale broadcasts lose). */
  private readonly remoteObjectVersion = new Map<string, number>()
  private lodClock = 0
  /** LRU of built venues (insertion order); `activeVenue` points into it. */
  private readonly builtVenues = new Map<string, ActiveVenueState>()
  /** Region tracking for streaming budgeting. */
  private readonly venueRegionMap = new Map<string, string>()  // siteId -> regionKey
  private readonly regionVenueCount = new Map<string, number>()  // regionKey -> count
  private readonly venueMemoryBytes = new Map<string, number>()  // siteId -> estimated bytes
  /** District-built facades for dynamic (creator) lots, keyed by destination id. */
  private readonly dynamicFacades = new Map<string, {
    group: THREE.Group
    portal?: THREE.Mesh
    sign?: THREE.Mesh
    colliders: ActiveVenueState['colliders']
    site: DestinationSite
    region: string
  }>()
  private venueNpcSaveClock = 0
  private pendingResume: ResumePlace | null = null
  private pendingResumeAttempts = 0
  readonly cityBuildings: CityBuildingLayer = createCityBuildingLayer()
  private cityBuildingMeshes: CityBuildingMeshLayer | null = null
  private unsubscribeCityBuildings: (() => void) | null = null

  constructor(private readonly deps: StreamingDeps) {
    const { layout } = deps
    this.colliders = layout.colliders
    // Vehicles may not drive through destination doorways: invisible blockers
    // span each facade gap for the car only (walking is unaffected).
    this.doorVehicleBlockers = DESTINATION_SITES.map(site => {
      const along = Math.abs(site.outward.x) > 0.5 ? { x: 0, z: 1 } : { x: 1, z: 0 }
      const half = DOOR_GAP / 2
      return {
        ax: site.entrance.x - along.x * half, az: site.entrance.z - along.z * half,
        bx: site.entrance.x + along.x * half, bz: site.entrance.z + along.z * half, r: 0.16,
      }
    })
    this.vehicleColliders = layout.colliders
    // Initialize region tracking for streaming budgeting
    for (const site of DESTINATION_SITES) {
      const rk = regionKey(site)
      this.venueRegionMap.set(site.destinationId, rk)
      this.regionVenueCount.set(rk, 0)
      this.venueMemoryBytes.set(site.destinationId, estimateVenueMemory(site))
    }
    for (const site of dynamicSites()) {
      const rk = regionKey(site)
      if (!this.venueRegionMap.has(site.destinationId)) {
        this.venueRegionMap.set(site.destinationId, rk)
        this.regionVenueCount.set(rk, 0)
        this.venueMemoryBytes.set(site.destinationId, estimateVenueMemory(site))
      }
    }
    this.cityBuildingMeshes = new CityBuildingMeshLayer(deps.scene, this.cityBuildings)
    this.unsubscribeCityBuildings = this.cityBuildings.subscribe(() => this.refreshWorldCollision())
  }

  startCityBuildings(): void {
    void this.cityBuildings.refresh()
  }

  handleCityWorldEvent(notice: unknown): boolean {
    return this.cityBuildings.handleWorldEvent(notice)
  }

  get guidedActive(): boolean { return this.guidedMove !== null }

  private refreshWorldCollision(): void {
    const { layout } = this.deps
    // Dynamic facades are permanent street geometry (like catalogue ones):
    // their perimeter colliders always union, active venue or not.
    const facadeColliders = [...this.dynamicFacades.values()]
      .flatMap(facade => facade.colliders)
    const cityColliders = this.cityBuildings.colliders()
    this.colliders = this.activeVenue
      ? [...layout.colliders, ...this.activeVenue.colliders, ...facadeColliders, ...cityColliders]
      : [...layout.colliders, ...facadeColliders, ...cityColliders]
    this.bounds = this.activeVenue
      ? unionBounds(CITY_BOUNDS, venueWorldBounds(this.activeVenue.site, this.activeVenue.size))
      : CITY_BOUNDS
    this.vehicleColliders = [...this.colliders, ...this.doorVehicleBlockers]
  }

  private publishPlace(destinationId: string | null): void {
    // Test/debug hook, like __oryPlayer/__oryScene: published in every
    // build so preview-config e2e can assert venue residency too.
    ;(globalThis as unknown as { __oryPlace?: string | null }).__oryPlace = destinationId
  }

  private captureTransitionState(destinationId: string | null): WorldSnapshot {
    const { player } = this.deps
    const seated = this.deps.getSeated()
    return captureWorldSnapshot({
      destinationId,
      player: { x: player.position.x, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
      cameraMode: this.deps.getCameraMode(),
      vehicle: this.deps.getVehicleSnapshot(),
      companions: this.deps.getCompanionPositions(),
      clockSeconds: this.deps.getElapsed(),
      seatedAt: seated,
    })
  }

  private recordTransition(from: WorldSnapshot, to: WorldSnapshot): void {
    const check = compareWorldSnapshots(from, to)
    const record = { from, to, ...check, at: performance.now() }
    ;(globalThis as unknown as { __oryTransition?: typeof record }).__oryTransition = record
    if (!check.continuous && import.meta.env.DEV) {
      console.warn('[ORVYNE] transition dropped world state:', check.lost.join(', '))
    }
  }

  private setPlayerInside(inside: boolean): void {
    if (!this.activeVenue || this.playerInsideVenue === inside) return
    this.playerInsideVenue = inside
    if (inside) {
      this.publishPlace(this.activeVenue.site.destinationId)
      this.deps.onPlace({
        destinationId: this.activeVenue.site.destinationId,
        name: this.activeVenue.site.name,
        category: this.activeVenue.site.category,
        returnSpot: this.activeVenue.returnSpot,
      })
    } else {
      this.publishPlace(null)
      this.deps.onPlace(null)
    }
  }

  evaluateVenueZone(): void {
    if (!this.activeVenue) return
    this.setPlayerInside(isInsideVenueRoom(this.activeVenue.site, this.activeVenue.size, this.deps.player.position))
  }

  /** Hide the active venue but keep its built geometry/NPCs resident. */
  deactivateBuiltVenue(): void {
    if (!this.activeVenue) return
    this.saveVenueNpcSnapshot()
    this.venueLoadSeq += 1
    const { layout } = this.deps
    const portal = layout.districtPortals.get(this.activeVenue.site.destinationId)
    if (portal) portal.visible = true
    this.activeVenue.build.group.visible = false
    this.activeVenue.life.group.visible = false
    const facade = this.dynamicFacades.get(this.activeVenue.site.destinationId)
    if (facade?.portal) facade.portal.visible = true
    this.activeVenue = null
    this.playerInsideVenue = false
    this.refreshWorldCollision()
  }

  private destroyBuiltVenue(entry: ActiveVenueState): void {
    const { scene, layout } = this.deps
    const portal = layout.districtPortals.get(entry.site.destinationId)
    if (portal) portal.visible = true
    entry.life.dispose(scene)
    entry.build.dispose()
    scene.remove(entry.build.group)
    this.builtVenues.delete(entry.site.destinationId)
    if (this.activeVenue === entry) {
      this.activeVenue = null
      this.playerInsideVenue = false
      this.refreshWorldCollision()
    }
  }

  /** Fully dispose the active venue (back-compat for final teardown/tests). */
  disposeBuiltVenue(): void {
    if (!this.activeVenue) return
    this.saveVenueNpcSnapshot()
    this.venueLoadSeq += 1
    this.destroyBuiltVenue(this.activeVenue)
  }

  /** Hydrate venue NPC agents from the server world-state snapshot. */
  hydrateVenueNpcAgents(raw: unknown): void {
    hydrateVenueAgents(raw)
  }

  private saveVenueNpcSnapshot(): void {
    if (!this.deps.onVenueNpcSnapshot) return
    const snapshot = snapshotVenueAgents()
    if (Object.keys(snapshot).length) this.deps.onVenueNpcSnapshot(snapshot)
  }

  /** Build one venue at its lot (no player move, no place publish). Returns false when no interior exists. */
  buildVenueAtSite(
    site: DestinationSite,
    opts: { returnSpot?: { x: number; z: number; yaw: number } } = {},
  ): boolean {
    const { scene, layout, player } = this.deps
    void player
    const blueprint = getVenueBlueprint(site.destinationId)
    if (!blueprint) {
      this.deps.onNotice(`${site.name} isn't open just yet — that interior hasn't reached this build of the Lane.`)
      return false
    }
    const loadSeq = ++this.venueLoadSeq
    const cached = this.builtVenues.get(site.destinationId)
    if (cached) {
      this.builtVenues.delete(site.destinationId)
      this.builtVenues.set(site.destinationId, cached)
      if (opts.returnSpot) cached.returnSpot = opts.returnSpot
      cached.build.group.visible = true
      cached.life.group.visible = true
      const facade = this.dynamicFacades.get(site.destinationId)
      if (facade?.portal) facade.portal.visible = false
      this.activeVenue = cached
      this.refreshWorldCollision()
      const portalPanel = layout.districtPortals.get(site.destinationId)
      if (portalPanel) portalPanel.visible = false
      this.fetchSavedVenueStates(cached, loadSeq)
      return true
    }
    this.remoteObjectNonce.clear()
    this.remoteObjectVersion.clear()
    const size = blueprint.size
    const placement = venuePlacement(site, size)
    const build = buildVenueScene(blueprint)
    build.group.position.set(placement.x, placement.y, placement.z)
    build.group.rotation.y = placement.yaw
    scene.add(build.group)
    const toWorld = (x: number, z: number) => localToWorld(site, size, { x, z })
    const collidersWorld = build.colliders.map(c => {
      const a = toWorld(c.ax, c.az)
      const b = toWorld(c.bx, c.bz)
      return { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: c.r }
    })
    const venueSeats: SeatSpot[] = build.interactives
      .filter(handle => handle.kind === 'bench' || handle.kind === 'furniture')
      .map(handle => {
        const world = toWorld(handle.object.position.x, handle.object.position.z)
        return {
          id: handle.key,
          label: handle.label,
          x: world.x,
          z: world.z,
          yaw: placement.yaw + yawFacing({ x: -handle.object.position.x, z: -handle.object.position.z }),
          surfaceY: 0.5,
        }
      })
    for (const handle of build.interactives) {
      const saved = this.interactiveState.get(handle.key)
      if (saved) handle.applyState(saved)
    }
    const entry: ActiveVenueState = {
      site,
      size,
      build,
      colliders: collidersWorld,
      seats: venueSeats,
      life: new VenueLifeLayer(scene, site, blueprint, clockState(this.deps.getElapsed()).hour, build.colliders),
      returnSpot: opts.returnSpot ?? site.returnSpot,
    }
    this.builtVenues.set(site.destinationId, entry)
    this.activeVenue = entry
    // Evict least-recently-used hidden venues beyond the resident cap.
    for (const [id, candidate] of this.builtVenues) {
      if (this.builtVenues.size <= MAX_BUILT_VENUES) break
      if (candidate !== entry) this.destroyBuiltVenue(candidate)
      void id
    }
    this.refreshWorldCollision()
    // The dark lobby panel only stands in while no room is built behind it.
    const portalPanel = layout.districtPortals.get(site.destinationId)
    if (portalPanel) portalPanel.visible = false
    const facade = this.dynamicFacades.get(site.destinationId)
    if (facade?.portal) facade.portal.visible = false
    this.fetchSavedVenueStates(entry, loadSeq)
    return true
  }

  private fetchSavedVenueStates(entry: ActiveVenueState, loadSeq: number): void {
    const site = entry.site
    // Gateway is authoritative for saved venue lights/climate/doors; apply
    // after the interior stands without disturbing this session's changes.
    void this.deps.worldObjects.list(site.destinationId)
      .then(rows => {
        if (loadSeq !== this.venueLoadSeq || this.activeVenue !== entry) return
        for (const [key, state] of savedVenueStates(rows, site.destinationId)) {
          if (this.interactiveState.has(key)) continue
          const handle = entry.build.interactives.find(candidate => candidate.key === key)
          if (!handle) continue
          this.interactiveState.set(key, state)
          handle.applyState(state)
        }
      })
      .catch(() => undefined)
  }

  /** Create/destroy district facades for creator lots near the player. */
  private ensureDynamicFacades(): void {
    const { scene, player } = this.deps
    for (const site of dynamicSites()) {
      const dist = Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z)
      const existing = this.dynamicFacades.get(site.destinationId)
      if (dist > 160) {
        if (existing) {
          scene.remove(existing.group)
          destroyFacadeGroup(existing.group, new Set([DYNAMIC_LIT_WINDOW_MAT]))
          this.dynamicFacades.delete(site.destinationId)
          this.refreshWorldCollision()
        }
        continue
      }
      if (existing || dist > 90) continue
      if (!getVenueBlueprint(site.destinationId)) continue
      let seed = 0
      for (let i = 0; i < site.destinationId.length; i++) {
        seed = (seed * 31 + site.destinationId.charCodeAt(i)) >>> 0
      }
      const colliders: ActiveVenueState['colliders'] = []
      const group = buildFacade(site, colliders, DYNAMIC_LIT_WINDOW_MAT, (seed % 900) + 3)
      scene.add(group)
      const portal = group.children.find(child => child.userData.venuePortal === site.destinationId) as THREE.Mesh | undefined
      if (portal && this.activeVenue?.site.destinationId === site.destinationId) portal.visible = false
      const sign = group.getObjectByName('facade-sign') as THREE.Mesh | undefined
      this.dynamicFacades.set(site.destinationId, { group, portal, sign, colliders, site, region: regionKey(site) })
      this.refreshWorldCollision()
    }
  }

  /** Stream the nearest venue in / far one out, with entrance-distance hysteresis. */
  manageVenueStreaming(): void {
    this.ensureDynamicFacades()
    if (this.pendingResume) {
      this.pendingResumeAttempts++
      const site = siteForDestination(this.pendingResume.destinationId)
      if (site) {
        const pending = this.pendingResume
        this.pendingResume = null
        this.pendingResumeAttempts = 0
        this.resumeWithSite(site, pending)
        return
      }
      if (this.pendingResumeAttempts > 900) {
        this.pendingResume = null
        this.pendingResumeAttempts = 0
      }
    }
    if (this.deps.isDriving() || this.guidedMove) return
    const { player, layout } = this.deps
    const distTo = (site: DestinationSite) => Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z)
    // Catalogue streets plus runtime-registered creator venues (walk-up).
    const allSites = [...layout.destinationSites, ...dynamicSites()]
    if (!this.activeVenue) {
      const nearest = siteNearEntrance(player.position.x, player.position.z, VENUE_PREFETCH_RADIUS, allSites)
      if (nearest) this.buildVenueAtSite(nearest)
      return
    }
    if (this.playerInsideVenue) return
    const builtDist = distTo(this.activeVenue.site)
    if (builtDist > VENUE_DISPOSE_RADIUS) {
      this.deactivateBuiltVenue()
      return
    }
    const nearest = siteNearEntrance(player.position.x, player.position.z, VENUE_PREFETCH_RADIUS, allSites)
    if (nearest && nearest.destinationId !== this.activeVenue.site.destinationId && distTo(nearest) < builtDist - 5) {
      this.deactivateBuiltVenue()
      this.buildVenueAtSite(nearest)
    }
  }

  /** E at a door: glide through the centre line at walking pace (no teleport). */
  guidedThroughDoor(site: DestinationSite, outbound: boolean): void {
    const { player } = this.deps
    if (this.transitioning || this.guidedMove || this.deps.isDriving()) return
    const hadActiveSame = this.activeVenue?.site.destinationId === site.destinationId
    if (!hadActiveSame) {
      this.deactivateBuiltVenue()
      if (!this.buildVenueAtSite(site)) return
    }
    const venue = this.activeVenue
    if (!venue) return
    if (!outbound && !hadActiveSame) venue.returnSpot = site.returnSpot
    const size = venue.size
    const doorCentre = { x: site.entrance.x, z: site.entrance.z }
    const insidePoint = localToWorld(site, size, { x: 0, z: size.depth / 2 - 2.4 })
    const points = outbound
      ? [doorCentre, { x: venue.returnSpot.x, z: venue.returnSpot.z }]
      : [doorCentre, insidePoint]
    this.deps.standUpIfSeated()
    this.guidedMove = {
      points: [{ x: player.position.x, z: player.position.z }, ...points],
      segment: 0,
      t: 0,
    }
    this.transitioning = true
  }

  stepGuidedMove(dt: number): void {
    if (!this.guidedMove || !(dt > 0)) return
    const { player } = this.deps
    let remaining = dt
    while (remaining > 0) {
      const move = this.guidedMove
      if (!move) return
      const from = move.points[move.segment]
      const to = move.points[move.segment + 1]
      if (!from || !to) {
        this.finishGuidedMove()
        return
      }
      const segLen = Math.max(0.2, Math.hypot(to.x - from.x, to.z - from.z))
      const duration = Math.max(0.22, segLen / 4.5)
      move.t += remaining / duration
      const t = Math.min(1, move.t)
      const eased = t * t * (3 - 2 * t)
      player.position.x = from.x + (to.x - from.x) * eased
      player.position.z = from.z + (to.z - from.z) * eased
      player.position.y = 0
      player.velocityY = 0
      player.onGround = true
      if (t < 1) return
      remaining = (move.t - 1) * duration
      move.segment += 1
      move.t = 0
      if (move.segment >= move.points.length - 1) {
        this.finishGuidedMove()
        return
      }
    }
  }

  /** Complete an E-door glide, publishing the zone change as a recorded transition. */
  private finishGuidedMove(): void {
    const venue = this.activeVenue
    const beforeId = this.playerInsideVenue ? (venue?.site.destinationId ?? null) : null
    const before = venue ? this.captureTransitionState(beforeId) : null
    this.guidedMove = null
    this.transitioning = false
    this.evaluateVenueZone()
    if (before && venue) {
      const afterId = this.playerInsideVenue ? venue.site.destinationId : null
      if (afterId !== before.destinationId) {
        this.deps.snapFollowers()
        this.recordTransition(before, this.captureTransitionState(afterId))
      }
    }
  }

  /** Fast-travel/teleport back to the street: drop the built room, publish street. */
  backToStreet(spot: { x: number; z: number; yaw: number }): void {
    const { player } = this.deps
    const before = this.activeVenue ? this.captureTransitionState(this.activeVenue.site.destinationId) : null
    const previousPitch = player.pitch
    const wasInside = this.playerInsideVenue
    this.deactivateBuiltVenue()
    this.deps.clearSeat()
    player.position.set(spot.x, 0, spot.z)
    player.yaw = spot.yaw
    player.pitch = previousPitch
    this.deps.snapFollowers()
    this.deps.onVenueNearCleared()
    if (wasInside) {
      this.publishPlace(null)
      this.deps.onPlace(null)
    }
    if (before) this.recordTransition(before, this.captureTransitionState(null))
  }

  /** Travel/resume only: build the room in place, then place the player. */
  enterDestination(
    site: DestinationSite,
    opts: {
      approachYaw?: number | null
      target?: { x: number; z: number; yaw: number; pitch?: number | null }
      returnSpot?: { x: number; z: number; yaw: number }
    } = {},
  ): void {
    const { player } = this.deps
    const before = this.captureTransitionState(this.playerInsideVenue ? (this.activeVenue?.site.destinationId ?? null) : null)
    const previousPitch = player.pitch
    if (this.deps.isDriving()) this.deps.parkCarIfDriving()
    const blueprint = getVenueBlueprint(site.destinationId)
    if (!blueprint) {
      this.deps.onNotice(`${site.name} isn't open just yet — that interior hasn't reached this build of the Lane.`)
      return
    }
    const size = blueprint.size
    const keepReturn = this.playerInsideVenue ? this.activeVenue?.returnSpot : undefined
    const returnSpot = opts.returnSpot ?? keepReturn ?? site.returnSpot
    this.deactivateBuiltVenue()
    this.deps.standUpIfSeated()
    if (!this.buildVenueAtSite(site, { returnSpot })) return
    if (opts.target) {
      player.position.set(opts.target.x, 0, opts.target.z)
      player.yaw = opts.target.yaw
      if (typeof opts.target.pitch === 'number' && Number.isFinite(opts.target.pitch)) player.pitch = opts.target.pitch
    } else {
      const spawn = localToWorld(site, size, blueprint.spawn)
      player.position.set(spawn.x, 0, spawn.z)
      player.yaw = venueEntryYaw(blueprint, opts.approachYaw ?? null)
      player.pitch = previousPitch
    }
    player.velocityY = 0
    this.deps.snapFollowers()
    this.deps.onVenueNearCleared()
    this.setPlayerInside(true)
    this.recordTransition(before, this.captureTransitionState(site.destinationId))
  }

  portalTo(fn: () => void): void {
    if (this.transitioning) return
    const reduce = typeof globalThis.matchMedia === 'function'
      && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches
    const timing = transitionTiming(reduce)
    if (totalTransitionMs(timing) === 0) { fn(); return }
    this.transitioning = true
    this.deps.onPortalFade(true)
    globalThis.setTimeout(() => {
      fn()
      globalThis.setTimeout(() => {
        this.deps.onPortalFade(false)
        this.transitioning = false
      }, timing.holdMs)
    }, timing.fadeOutMs)
  }

  travelTo(destinationId: string): void {
    const site = siteForDestination(destinationId)
    if (site) this.portalTo(() => this.enterDestination(site, {}))
  }

  /** Priority 1 resume: back inside the streamed destination at the exact saved spot. */
  resumeFromSave(resumePlace: ResumePlace): void {
    const { player } = this.deps
    if (![resumePlace.x, resumePlace.z, resumePlace.yaw].every(Number.isFinite)) return
    const site = siteForDestination(resumePlace.destinationId)
    if (!site) {
      // Dynamic (creator) venues register asynchronously after boot; retry
      // from the streaming loop until the site appears (bounded).
      this.pendingResume = resumePlace
      this.pendingResumeAttempts = 0
      return
    }
    this.resumeWithSite(site, resumePlace)
    void player
  }

  private resumeWithSite(site: DestinationSite, resumePlace: ResumePlace): void {
    const spot = resumePlace.returnSpot
      && [resumePlace.returnSpot.x, resumePlace.returnSpot.z, resumePlace.returnSpot.yaw].every(Number.isFinite)
      ? resumePlace.returnSpot
      : site.returnSpot
    const blueprint = getVenueBlueprint(site.destinationId)
    const bounds = blueprint ? venueWorldBounds(site, blueprint.size) : null
    const inside = !!bounds
      && resumePlace.x >= bounds.minX && resumePlace.x <= bounds.maxX
      && resumePlace.z >= bounds.minZ && resumePlace.z <= bounds.maxZ
    this.enterDestination(site, {
      returnSpot: spot,
      target: inside
        ? { x: resumePlace.x, z: resumePlace.z, yaw: resumePlace.yaw, pitch: resumePlace.pitch }
        : undefined,
    })
  }

  useVenueInteractive(info: VenueNearInfo): void {
    if (info.kind === 'enter') {
      const site = siteForDestination(info.destinationId)
      if (site) this.guidedThroughDoor(site, false)
      return
    }
    if (!this.activeVenue) return
    if (info.key === 'exit' || (info.kind === 'door' && info.key.includes('entrance'))) {
      this.guidedThroughDoor(this.activeVenue.site, true)
      return
    }
    if (info.kind === 'service' || info.kind === 'activity') {
      this.deps.onVenueInteract(info)
      return
    }
    if (info.kind === 'bench' || info.kind === 'furniture') {
      const seat = this.activeVenue.seats.find(candidate => candidate.id === info.key)
      if (seat) this.deps.sitOnSeat(seat)
      this.deps.onVenueInteract(info)
      return
    }
    const handle = this.activeVenue.build.interactives.find(candidate => candidate.key === info.key)
    const prev = this.interactiveState.get(info.key) ?? {}
    let next: Record<string, unknown> = { ...prev }
    if (info.kind === 'streetlight') next = { on: prev.on === false ? true : false }
    else if (info.kind === 'environmental_control') {
      const presets = ['day', 'evening', 'night', 'rain', 'clear']
      const current = presets.indexOf(String(prev.preset ?? 'day'))
      next = { preset: presets[(current + 1) % presets.length] }
    } else if (info.kind === 'door') next = { open: prev.open !== true }
    this.interactiveState.set(info.key, next)
    handle?.applyState(next)
    this.deps.onVenueInteract(info)
    // Persist server-side; the gateway's returned state wins once it arrives.
    const request = venueInteractionRequest(this.activeVenue.site.destinationId, info.key, info.kind, prev)
    if (request) {
      const shared = next as Record<string, string | number | boolean | null>
      this.deps.onVenueObjectChange(info.key, info.kind, shared)
      const siteId = this.activeVenue.site.destinationId
      void this.deps.worldObjects.interact(request)
        .then(row => {
          if (!this.activeVenue || this.activeVenue.site.destinationId !== siteId) return
          const target = this.activeVenue.build.interactives.find(candidate => candidate.key === info.key)
          this.interactiveState.set(info.key, { ...row.state })
          target?.applyState(row.state)
          this.deps.onVenueObjectChange(
            info.key,
            info.kind,
            row.state as Record<string, string | number | boolean | null>,
            row.version ?? row.interaction_count,
          )
        })
        .catch(() => undefined)
    }
  }

  /** Apply each peer's shared-object change exactly once, in version order. */
  applyRemoteObjects(remoteObjects: Record<string, RemoteObjectUpdate>): void {
    for (const [key, update] of Object.entries(remoteObjects)) {
      const decision = acceptRemoteObjectUpdate({
        nonce: this.remoteObjectNonce.get(key) ?? 0,
        version: this.remoteObjectVersion.get(key) ?? -1,
      }, update)
      this.remoteObjectNonce.set(key, decision.nonce)
      if (!decision.accept) continue
      if (!this.activeVenue) continue
      const handle = this.activeVenue.build.interactives.find(candidate => candidate.key === key)
      if (!handle) continue
      this.remoteObjectVersion.set(key, decision.version)
      this.interactiveState.set(key, { ...update.state })
      handle.applyState(update.state)
    }
  }

  updateLife(dt: number, elapsed: number, playerPosition: THREE.Vector3): void {
    if (this.activeVenue) this.activeVenue.life.update(dt, elapsed, playerPosition)
    // Resident-but-hidden venues keep living at quarter rate so inhabitants
    // are elsewhere when the player returns, without paying full simulation.
    for (const entry of this.builtVenues.values()) {
      if (entry !== this.activeVenue) entry.life.update(dt * 0.25, elapsed, playerPosition)
    }
    this.venueNpcSaveClock += dt
    if (this.venueNpcSaveClock >= VENUE_NPC_SAVE_INTERVAL_S) {
      this.venueNpcSaveClock = 0
      this.saveVenueNpcSnapshot()
    }
  }

  /** Record a bounded venue memory for an inhabitant (survives stream-out/in). */
  rememberVenueNpc(npcId: string, text: string): void {
    this.activeVenue?.life.remember(npcId, text)
    this.saveVenueNpcSnapshot()
  }

  /** Nearest talkable venue inhabitant (staff, guide or visitor). */
  nearestVenueNpc(x: number, z: number, maxDistance: number): VenueNpcNear | null {
    if (!this.activeVenue) return null
    return this.activeVenue.life.nearest(x, z, maxDistance)
  }

  /** Facade/sign/backdrop LOD + mirror-glass gating, on a 0.3 s clock. */
  updateLod(dt: number, playerPosition: THREE.Vector3, tier: EffectiveTier): void {
    this.lodClock += dt
    if (this.lodClock <= 0.3) return
    this.lodClock = 0
    const { layout } = this.deps
    const signDetailDist = lodRanges(tier).full
    for (const site of layout.destinationSites) {
      const facadeGroup = layout.districtSiteGroups.get(site.destinationId)
      if (!facadeGroup) continue
      const d = Math.hypot(playerPosition.x - site.entrance.x, playerPosition.z - site.entrance.z)
      facadeGroup.visible = facadeVisible(d, tier)
      const sign = layout.districtSigns.get(site.destinationId)
      if (sign) {
        const wanted = d <= signDetailDist ? sign.userData.texturedMat : sign.userData.plainMat
        if (wanted && sign.material !== wanted) sign.material = wanted
      }
    }
    for (const cull of layout.districtBackdropCulls) {
      const d = Math.hypot(playerPosition.x - cull.x, playerPosition.z - cull.z)
      cull.group.visible = backdropVisible(d, tier)
    }
    // Dynamic (creator) facades ride the same LOD: cull by distance and swap
    // the district sign texture in only within the detail range.
    for (const facade of this.dynamicFacades.values()) {
      const d = Math.hypot(playerPosition.x - facade.site.entrance.x, playerPosition.z - facade.site.entrance.z)
      facade.group.visible = facadeVisible(d, tier)
      const sign = facade.sign
      if (sign) {
        const wanted = d <= signDetailDist ? sign.userData.texturedMat : sign.userData.plainMat
        if (wanted && sign.material !== wanted) sign.material = wanted
      }
    }
    this.cityBuildingMeshes?.updateVisibility(playerPosition.x, playerPosition.z)
    layout.mirrorGlass.visible = Math.hypot(playerPosition.x - layout.mirror.x, playerPosition.z - layout.mirror.z) < 3.2
  }

  dispose(): void {
    this.saveVenueNpcSnapshot()
    this.venueLoadSeq += 1
    for (const entry of [...this.builtVenues.values()]) {
      this.destroyBuiltVenue(entry)
    }
    for (const facade of this.dynamicFacades.values()) {
      this.deps.scene.remove(facade.group)
      destroyFacadeGroup(facade.group, new Set([DYNAMIC_LIT_WINDOW_MAT]))
    }
    this.dynamicFacades.clear()
    this.unsubscribeCityBuildings?.()
    this.unsubscribeCityBuildings = null
    this.cityBuildingMeshes?.dispose()
    this.cityBuildingMeshes = null
    this.cityBuildings.dispose()
    this.activeVenue = null
    this.playerInsideVenue = false
    this.refreshWorldCollision()
  }
}
