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
import { DESTINATIONS } from './worldDestinations'

export const CITY_GRID_STEP = 24
export const CITY_GRID_LIMIT = 96
export const CITY_ROAD_WIDTH = 10
export const CITY_SIDEWALK_WIDTH = 1.2
export const CITY_SNAP_DISTANCE = 2.5
export const CITY_ENTRANCE_RADIUS = 5

export type CityNodeKind = 'home' | 'plaza' | 'city' | 'mall' | 'junction' | 'destination'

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

  // Destination entrances sit on distinct street nodes, spread around the grid.
  const requestedIds = options.destinationIds ?? DESTINATIONS.map(destination => destination.id)
  const usedNodes = new Set<string>()
  const available = nodes.filter(node => node.kind === 'junction').sort((a, b) => (a.z - b.z) || (a.x - b.x))
  const entrances: CityEntrance[] = []
  for (const destinationId of requestedIds) {
    const best = available.find(node => !usedNodes.has(node.id))
    if (!best) throw new Error(`City network limit too small for destination ${destinationId}`)
    usedNodes.add(best.id)
    entrances.push({ destinationId, nodeId: best.id, position: { x: best.x, z: best.z } })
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

/** A* over the street grid; snaps the start to the nearest node. */
export function planCityPath(
  start: CityPoint,
  destinationId: string,
  plan: CityNetworkPlan,
): THREE.Vector3[] {
  const entrance = plan.entrances.find(item => item.destinationId === destinationId)
  if (!entrance) return []
  const goalId = entrance.nodeId
  const startNode = plan.nodes
    .filter(node => pointDistance(node, start) <= CITY_SNAP_DISTANCE)
    .sort((a, b) => pointDistance(a, start) - pointDistance(b, start))[0]
  if (!startNode) return []
  const costs = new Map<string, number>()
  const previous = new Map<string, string>()
  const open = new Set<string>([startNode.id])
  costs.set(startNode.id, 0)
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
  for (let at = goalId; at !== startNode.id; at = previous.get(at) ?? at) {
    chain.push(at)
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
  return path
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

function addBox(
  group: THREE.Group,
  geometry: THREE.BufferGeometry,
  material: THREE.Material,
  position: THREE.Vector3,
  name: string,
): THREE.Mesh {
  const mesh = new THREE.Mesh(geometry, material)
  mesh.name = name
  mesh.position.copy(position)
  group.add(mesh)
  return mesh
}

function orientAlongX(mesh: THREE.Mesh, dx: number, dz: number) {
  const direction = new THREE.Vector3(dx, 0, dz).normalize()
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(1, 0, 0), direction)
}

/** Turn a city network plan into road slabs, sidewalks and crosswalk markings. */
export function createCityNetworkScene(plan: CityNetworkPlan = buildCityNetwork()): { group: THREE.Group } {
  const group = new THREE.Group()
  group.name = 'orvyne-city-network'
  const roadMat = new THREE.MeshStandardMaterial({ color: 0x1e2430, roughness: 0.9 })
  const sidewalkMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 })
  const crosswalkMat = new THREE.MeshBasicMaterial({ color: 0xf8fafc })

  for (const segment of plan.segments) {
    const dx = segment.b.x - segment.a.x
    const dz = segment.b.z - segment.a.z
    const length = Math.hypot(dx, dz) || 1
    const midpoint = new THREE.Vector3((segment.a.x + segment.b.x) / 2, 0, (segment.a.z + segment.b.z) / 2)
    const road = addBox(group, new THREE.BoxGeometry(length, 0.12, CITY_ROAD_WIDTH), roadMat, new THREE.Vector3(midpoint.x, 0.06, midpoint.z), `road:${segment.id}`)
    orientAlongX(road, dx, dz)
    // Two sidewalks flank every street segment.
    const perp = new THREE.Vector3(-dz / length, 0, dx / length)
    const offset = CITY_ROAD_WIDTH / 2 + CITY_SIDEWALK_WIDTH / 2 + 0.04
    for (const side of [-1, 1]) {
      const sidewalkPosition = new THREE.Vector3(midpoint.x + perp.x * offset * side, 0.04, midpoint.z + perp.z * offset * side)
      const sidewalk = addBox(group, new THREE.BoxGeometry(length, 0.08, CITY_SIDEWALK_WIDTH), sidewalkMat, sidewalkPosition, `sidewalk:${segment.id}:${side > 0 ? 'left' : 'right'}`)
      orientAlongX(sidewalk, dx, dz)
    }
  }

  for (const crosswalk of plan.crosswalks) {
    const position = new THREE.Vector3(crosswalk.x, 0.02, crosswalk.z)
    const alongX = addBox(group, new THREE.BoxGeometry(3.6, 0.02, 0.4), crosswalkMat, position, `crosswalk:${crosswalk.id}:x`)
    const alongZ = addBox(group, new THREE.BoxGeometry(0.4, 0.02, 3.6), crosswalkMat, position, `crosswalk:${crosswalk.id}:z`)
    orientAlongX(alongX, 1, 0)
    orientAlongX(alongZ, 0, 1)
  }

  for (const entrance of plan.entrances) {
    const position = new THREE.Vector3(entrance.position.x, 0.06, entrance.position.z)
    addBox(group, new THREE.BoxGeometry(2.4, 0.12, 1.4), sidewalkMat, position, `entrance:${entrance.destinationId}`)
  }

  return { group }
}
