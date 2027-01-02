/**
 * ORVYNE city street network.
 *
 * A continuous physical street grid that ties the personal home, the
 * district plaza, the city centre and the mall to every catalogue
 * destination. The network is data-first: the plan (nodes, streets,
 * segments, crosswalks and destination entrances) is built and tested
 * without a renderer, then `createCityNetworkScene` turns it into
 * road slabs, sidewalks and crosswalk markings.
 *
 * Ordinary city navigation no longer depends on the Travel panel:
 * destinations are reached by walking to their entrance pads, and
 * `findCityDestinationAt` / `planCityPath` give the world the same
 * reachability the Travel panel had.
 */

import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import { DESTINATIONS, type DestinationCategory } from './worldDestinations'

export const CITY_GRID_STEP = 24
export const CITY_GRID_LIMIT = 96
export const CITY_ROAD_WIDTH = 10
export const CITY_SIDEWALK_WIDTH = 1.2
// Half the diagonal of a 24 m grid cell is ~17 m, so this reaches any point in the city.
export const CITY_SNAP_DISTANCE = 20
export const CITY_ENTRANCE_RADIUS = 5
/** Approach radius at which the destination's layout is prefetched (streamed in before the doorway). */
export const CITY_PREFETCH_RADIUS = 30

export type CityNodeKind = 'home' | 'plaza' | 'city' | 'mall' | 'junction' | 'destination'

/**
 * Each destination category clusters around a landmark, so the city reads as a
 * set of real neighbourhoods rather than entrances dropped in catalogue order:
 * homes near the personal home, shops by the mall, culture by the civic centre
 * and leisure by the plaza.
 */
export const CITY_CATEGORY_ANCHORS: Record<DestinationCategory, CityPoint> = {
  residential: { x: 0, z: 0 },
  commercial: { x: 48, z: 48 },
  cultural: { x: 0, z: 48 },
  recreational: { x: 0, z: -48 },
}

export interface CityPoint { x: number; z: number }
export interface CityNode extends CityPoint { id: string; kind: CityNodeKind; destinationId?: string }
export interface CitySegment { id: string; a: CityNode; b: CityNode; length: number }
export interface CityStreet { id: string; nodeIds: string[] }
export interface CityCrosswalk { id: string; x: number; z: number }
export interface CityEntrance { destinationId: string; nodeId: string; position: CityPoint }
export interface CityNetworkPlan {
  nodes: CityNode[]
  streets: CityStreet[]
  segments: CitySegment[]
  crosswalks: CityCrosswalk[]
  entrances: CityEntrance[]
  nodeById: Map<string, CityNode>
  adjacency: Map<string, string[]>
}

export interface BuildCityNetworkOptions {
  limit?: number
  destinationIds?: readonly string[]
  /**
   * Exact physical entrance per destination (active Lane sites). The grid
   * node nearest that point becomes the entrance node, but `position` keeps
   * the exact point so routes end at the real door, not the junction.
   */
  entrancePositions?: Readonly<Record<string, CityPoint>>
}

const nodeId = (x: number, z: number) => `grid:${x},${z}`

function gridValues(limit: number): number[] {
  const values: number[] = []
  for (let v = -limit; v <= limit; v += CITY_GRID_STEP) values.push(v)
  return values
}

function pointDistance(a: CityPoint, b: CityPoint): number {
  return Math.hypot(a.x - b.x, a.z - b.z)
}

export function buildCityNetwork(options: BuildCityNetworkOptions = {}): CityNetworkPlan {
  const limit = options.limit ?? CITY_GRID_LIMIT
  const values = gridValues(limit)
  const nodes: CityNode[] = []
  for (const x of values) for (const z of values) nodes.push({ id: nodeId(x, z), x, z, kind: 'junction' })
  const nodeById = new Map(nodes.map(node => [node.id, node]))
  const setKind = (id: string, kind: CityNodeKind) => {
    const node = nodeById.get(id)
    if (node) node.kind = kind
  }
  setKind(nodeId(0, 0), 'home')
  setKind(nodeId(0, -48), 'plaza')
  setKind(nodeId(0, 48), 'city')
  setKind(nodeId(48, 48), 'mall')

  const streets: CityStreet[] = []
  for (const x of values) {
    for (let i = 0; i < values.length - 1; i++) {
      const a = nodeById.get(nodeId(x, values[i]))!
      const b = nodeById.get(nodeId(x, values[i + 1]))!
      const id = `street:vert:${x}:${values[i]}:${values[i + 1]}`
      streets.push({ id, nodeIds: [a.id, b.id] })
    }
  }
  for (const z of values) {
    for (let i = 0; i < values.length - 1; i++) {
      const a = nodeById.get(nodeId(values[i], z))!
      const b = nodeById.get(nodeId(values[i + 1], z))!
      const id = `street:horz:${values[i]}:${values[i + 1]}:${z}`
      streets.push({ id, nodeIds: [a.id, b.id] })
    }
  }

  const segments: CitySegment[] = []
  for (const street of streets) {
    for (let i = 1; i < street.nodeIds.length; i++) {
      const a = nodeById.get(street.nodeIds[i - 1])!
      const b = nodeById.get(street.nodeIds[i])!
      segments.push({ id: `seg:${street.id}:${i}`, a, b, length: pointDistance(a, b) })
    }
  }

  // Destination entrances sit on distinct street nodes, clustered by category
  // around their landmark so neighbourhoods are spatially meaningful.
  const requestedIds = options.destinationIds ?? DESTINATIONS.map(destination => destination.id)
  const categoryById = new Map(DESTINATIONS.map(destination => [destination.id, destination.category]))
  const usedNodes = new Set<string>()
  const entrances: CityEntrance[] = []
  for (const destinationId of requestedIds) {
    const anchor = options.entrancePositions?.[destinationId]
      ?? CITY_CATEGORY_ANCHORS[categoryById.get(destinationId) ?? 'recreational']
    const best = nodes
      .filter(node => node.kind === 'junction' && !usedNodes.has(node.id))
      .sort((a, b) => {
        const da = Math.hypot(a.x - anchor.x, a.z - anchor.z)
        const db = Math.hypot(b.x - anchor.x, b.z - anchor.z)
        return (da - db) || (a.id < b.id ? -1 : 1)
      })[0]
    if (!best) throw new Error(`City network limit too small for destination ${destinationId}`)
    usedNodes.add(best.id)
    const exact = options.entrancePositions?.[destinationId]
    entrances.push({ destinationId, nodeId: best.id, position: exact ? { x: exact.x, z: exact.z } : { x: best.x, z: best.z } })
    best.kind = 'destination'
    best.destinationId = destinationId
  }

  const crosswalks: CityCrosswalk[] = []
  for (const node of nodes) {
    crosswalks.push({ id: `crosswalk:${node.id}`, x: node.x, z: node.z })
  }

  const adjacency = new Map<string, string[]>()
  for (const node of nodes) adjacency.set(node.id, [])
  for (const segment of segments) {
    adjacency.get(segment.a.id)?.push(segment.b.id)
    adjacency.get(segment.b.id)?.push(segment.a.id)
  }

  return { nodes, streets, segments, crosswalks, entrances, nodeById, adjacency }
}

/** Shortest distance from a point to a street segment. */
export function pointSegmentDistance(point: CityPoint, a: CityPoint, b: CityPoint): number {
  const dx = b.x - a.x
  const dz = b.z - a.z
  const lengthSquared = dx * dx + dz * dz
  const t = lengthSquared ? Math.max(0, Math.min(1, ((point.x - a.x) * dx + (point.z - a.z) * dz) / lengthSquared)) : 0
  return Math.hypot(point.x - a.x - dx * t, point.z - a.z - dz * t)
}

/**
 * A* over the street grid. The start snaps to nearby nodes and to the nearest
 * street segment, so a player standing mid-block (up to `snapDistance` from a
 * road) still gets a route instead of only working exactly on a junction.
 */
export function planCityPath(
  start: CityPoint,
  destinationId: string,
  plan: CityNetworkPlan,
  options: { snapDistance?: number } = {},
): THREE.Vector3[] {
  const entrance = plan.entrances.find(item => item.destinationId === destinationId)
  if (!entrance) return []
  const goalId = entrance.nodeId
  const snapDistance = options.snapDistance ?? CITY_SNAP_DISTANCE
  const sources = new Map<string, number>()
  for (const node of plan.nodes) {
    const distance = pointDistance(node, start)
    if (distance <= snapDistance && distance < (sources.get(node.id) ?? Infinity)) sources.set(node.id, distance)
  }
  let nearestStreet: { a: CityNode; b: CityNode; distance: number } | null = null
  for (const segment of plan.segments) {
    const distance = pointSegmentDistance(start, segment.a, segment.b)
    if (distance <= snapDistance && (!nearestStreet || distance < nearestStreet.distance)) {
      nearestStreet = { a: segment.a, b: segment.b, distance }
    }
  }
  if (nearestStreet) {
    for (const endpoint of [nearestStreet.a, nearestStreet.b]) {
      const distance = pointDistance(endpoint, start)
      if (distance < (sources.get(endpoint.id) ?? Infinity)) sources.set(endpoint.id, distance)
    }
  }
  if (!sources.size) return []
  const costs = new Map<string, number>()
  const previous = new Map<string, string>()
  const open = new Set<string>()
  for (const [id, cost] of sources) {
    costs.set(id, cost)
    open.add(id)
  }
  for (;;) {
    let current: string | null = null
    let currentCost = Infinity
    for (const id of open) {
      const cost = costs.get(id)!
      if (cost < currentCost) { current = id; currentCost = cost }
    }
    if (current === null) break
    if (current === goalId) break
    open.delete(current)
    for (const next of plan.adjacency.get(current) ?? []) {
      const candidate = currentCost + Math.hypot(
        plan.nodeById.get(next)!.x - plan.nodeById.get(current)!.x,
        plan.nodeById.get(next)!.z - plan.nodeById.get(current)!.z,
      )
      if (candidate < (costs.get(next) ?? Infinity)) {
        costs.set(next, candidate)
        previous.set(next, current)
        open.add(next)
      }
    }
  }
  if (!costs.has(goalId)) return []
  const chain: string[] = []
  for (let at = goalId; ; at = previous.get(at) ?? at) {
    chain.push(at)
    if (sources.has(at)) break
    if (chain.length > plan.nodes.length) return []
  }
  chain.reverse()
  const path: THREE.Vector3[] = [new THREE.Vector3(start.x, 0, start.z)]
  for (const id of chain) {
    const node = plan.nodeById.get(id)!
    if (path[path.length - 1].distanceTo(new THREE.Vector3(node.x, 0, node.z)) > 0.01) {
      path.push(new THREE.Vector3(node.x, 0, node.z))
    }
  }
  const goal = plan.nodeById.get(goalId)!
  if (path[path.length - 1].distanceTo(new THREE.Vector3(goal.x, 0, goal.z)) > 0.01) {
    path.push(new THREE.Vector3(goal.x, 0, goal.z))
  }
  // Exact door point when the entrance was pinned to a physical site.
  if (Math.hypot(entrance.position.x - goal.x, entrance.position.z - goal.z) > 0.01) {
    path.push(new THREE.Vector3(entrance.position.x, 0, entrance.position.z))
  }
  return path
}

export interface CityRoute {
  guide: CityRouteGuide
  path: CityPoint[]
}

export interface CityRouteGuide {
  destinationId: string
  /** Next street point the player should walk toward. */
  next: CityPoint
  distanceToNext: number
  /** Approximate distance left to the destination entrance along the streets. */
  remaining: number
}

/**
 * Route guidance for a walking player: returns the next waypoint toward a
 * destination's entrance. Recomputes from the player's live position, so it
 * works from anywhere in the city rather than only on a grid node.
 */
export function nextCityWaypoint(
  position: CityPoint,
  destinationId: string,
  plan: CityNetworkPlan,
  ahead = 2.5,
): CityRouteGuide | null {
  const path = planCityPath(position, destinationId, plan)
  if (path.length === 0) return null
  if (path.length === 1) {
    const only = path[0]
    return {
      destinationId,
      next: { x: only.x, z: only.z },
      distanceToNext: 0,
      remaining: pointDistance(position, only),
    }
  }
  let index = 1
  while (index < path.length - 1 && pointDistance(position, path[index]) < ahead) index += 1
  const next = path[index]
  let remaining = pointDistance(position, next)
  for (let i = index + 1; i < path.length; i++) {
    remaining += pointDistance(path[i - 1], path[i])
  }
  return {
    destinationId,
    next: { x: next.x, z: next.z },
    distanceToNext: pointDistance(position, next),
    remaining,
  }
}

/** Nearest destination entrance within `maxDistance`, or null. */
export function findCityDestinationAt(
  position: CityPoint,
  maxDistance: number,
  plan: CityNetworkPlan,
): { destinationId: string; distance: number; position: CityPoint } | null {
  let best: { destinationId: string; distance: number; position: CityPoint } | null = null
  for (const entrance of plan.entrances) {
    const distance = pointDistance(position, entrance.position)
    if (distance <= maxDistance && (!best || distance < best.distance)) {
      best = { destinationId: entrance.destinationId, distance, position: entrance.position }
    }
  }
  return best
}

export interface CityParkingSpot {
  destinationId: string
  x: number
  z: number
  /** Heading (radians, 0 = +z) of the street the cruiser parks along. */
  yaw: number
}

/** Kerbside parking beside a destination's entrance, clear of the roadway. */
export function parkingSpotFor(destinationId: string, plan: CityNetworkPlan): CityParkingSpot | null {
  const entrance = plan.entrances.find(item => item.destinationId === destinationId)
  if (!entrance) return null
  const node = plan.nodeById.get(entrance.nodeId)
  if (!node) return null
  const neighbourId = (plan.adjacency.get(node.id) ?? [])[0]
  const neighbour = neighbourId ? plan.nodeById.get(neighbourId) : undefined
  if (!neighbour) return { destinationId, x: node.x, z: node.z, yaw: 0 }
  const dx = neighbour.x - node.x
  const dz = neighbour.z - node.z
  const length = Math.hypot(dx, dz) || 1
  const offset = CITY_ROAD_WIDTH / 2 + 1.4
  return {
    destinationId,
    x: node.x - (dz / length) * offset,
    z: node.z + (dx / length) * offset,
    yaw: Math.atan2(dx, dz),
  }
}

/** The cruiser may start a little off the roadway, so driving snaps wider. */
export const CITY_DRIVE_SNAP_DISTANCE = 12

/** Street route to a destination's kerbside parking, for driving the cruiser. */
export function planCityDriveRoute(start: CityPoint, destinationId: string, plan: CityNetworkPlan): THREE.Vector3[] {
  const parking = parkingSpotFor(destinationId, plan)
  if (!parking) return []
  const route = planCityPath(start, destinationId, plan, { snapDistance: CITY_DRIVE_SNAP_DISTANCE })
  if (!route.length) return []
  route.push(new THREE.Vector3(parking.x, 0, parking.z))
  return route
}

function orientedBox(
  geometry: THREE.BufferGeometry,
  position: THREE.Vector3,
  dx = 1,
  dz = 0,
): THREE.BufferGeometry {
  const direction = new THREE.Vector3(dx, 0, dz).normalize()
  const quaternion = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(1, 0, 0), direction)
  geometry.applyMatrix4(new THREE.Matrix4().compose(position, quaternion, new THREE.Vector3(1, 1, 1)))
  return geometry
}

function mergedMesh(group: THREE.Group, parts: THREE.BufferGeometry[], material: THREE.Material, name: string) {
  if (!parts.length) return
  const merged = mergeGeometries(parts, false)
  parts.forEach(part => part.dispose())
  if (!merged) return
  const mesh = new THREE.Mesh(merged, material)
  mesh.name = name
  group.add(mesh)
}

/** Turn a city network plan into merged road slabs, sidewalks and crosswalk markings. */
export function createCityNetworkScene(plan: CityNetworkPlan = buildCityNetwork()): { group: THREE.Group } {
  const group = new THREE.Group()
  group.name = 'orvyne-city-network'
  const roadMat = new THREE.MeshStandardMaterial({ color: 0x1e2430, roughness: 0.9 })
  const sidewalkMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 })
  const crosswalkMat = new THREE.MeshBasicMaterial({ color: 0xf8fafc })
  const roads: THREE.BufferGeometry[] = []
  const sidewalks: THREE.BufferGeometry[] = []
  const crosswalks: THREE.BufferGeometry[] = []
  const entrancePads: THREE.BufferGeometry[] = []

  for (const segment of plan.segments) {
    const dx = segment.b.x - segment.a.x
    const dz = segment.b.z - segment.a.z
    const length = Math.hypot(dx, dz) || 1
    const midpoint = new THREE.Vector3((segment.a.x + segment.b.x) / 2, 0.06, (segment.a.z + segment.b.z) / 2)
    roads.push(orientedBox(new THREE.BoxGeometry(length, 0.12, CITY_ROAD_WIDTH), midpoint, dx, dz))
    // Two sidewalks flank every street segment.
    const perp = new THREE.Vector3(-dz / length, 0, dx / length)
    const offset = CITY_ROAD_WIDTH / 2 + CITY_SIDEWALK_WIDTH / 2 + 0.04
    for (const side of [-1, 1]) {
      const sidewalkPosition = new THREE.Vector3(midpoint.x + perp.x * offset * side, 0.04, midpoint.z + perp.z * offset * side)
      sidewalks.push(orientedBox(new THREE.BoxGeometry(length, 0.08, CITY_SIDEWALK_WIDTH), sidewalkPosition, dx, dz))
    }
  }

  for (const crosswalk of plan.crosswalks) {
    const position = new THREE.Vector3(crosswalk.x, 0.02, crosswalk.z)
    crosswalks.push(orientedBox(new THREE.BoxGeometry(3.6, 0.02, 0.4), position, 1, 0))
    crosswalks.push(orientedBox(new THREE.BoxGeometry(0.4, 0.02, 3.6), position, 0, 1))
  }

  const doorFrames: THREE.BufferGeometry[] = []
  for (const entrance of plan.entrances) {
    const geometry = new THREE.BoxGeometry(2.4, 0.12, 1.4)
    geometry.translate(entrance.position.x, 0.06, entrance.position.z)
    entrancePads.push(geometry)
    // A physical doorway on the pad: two posts and a lintel you walk between.
    // The proximity trigger fires before you reach it, so the frame reads as
    // the threshold you were heading for rather than an obstacle.
    for (const side of [-1, 1]) {
      const post = new THREE.BoxGeometry(0.18, 2.6, 0.18)
      post.translate(entrance.position.x + side * 1.05, 1.3, entrance.position.z)
      doorFrames.push(post)
    }
    const lintel = new THREE.BoxGeometry(2.3, 0.35, 0.22)
    lintel.translate(entrance.position.x, 2.72, entrance.position.z)
    doorFrames.push(lintel)
  }

  mergedMesh(group, roads, roadMat, 'city-roads')
  mergedMesh(group, sidewalks, sidewalkMat, 'city-sidewalks')
  mergedMesh(group, crosswalks, crosswalkMat, 'city-crosswalks')
  mergedMesh(group, entrancePads, sidewalkMat, 'city-entrance-pads')
  mergedMesh(group, doorFrames, new THREE.MeshStandardMaterial({ color: 0xc9a96a, roughness: 0.45, metalness: 0.35 }), 'city-entrance-doors')
  return { group }
}
