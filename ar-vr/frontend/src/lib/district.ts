import * as THREE from 'three'
import { BRAND } from './brand'
import type { WallCollider } from './collision'
import type { StationKind } from './furniture'
import type { WorldObjectKind } from './interactions'
import type { Portal } from './portal'
import { createResidentialLane, type ResidentialLane } from './residential'
import { decorateStorefront } from './storefront'

export type MallVenueId = 'mall-tryon' | 'mall-velaris'
export type StreetShopVenueId = `street-shop-${number}`
export type VenueId = string

/** Half-extents of a venue's walkable interior, in the venue's local frame. */
export interface VenueInteriorBounds { halfWidth: number; halfDepth: number }

export interface DistrictVenue {
  id: VenueId
  label: string
  station: StationKind | WorldObjectKind | null
  position: { x: number; z: number }
  color: number
  accent: number
  /** Floor height of a venue inside a multi-storey building. Omitted for street-level venues. */
  y?: number
  /** Optional walkable-interior bounds. Defaults to the street pavilion footprint. */
  interiorBounds?: VenueInteriorBounds
  /** Rotation about Y (radians) applied to the venue's local interior frame. */
  rotation?: number
}
export interface NavigableDistrictVenue extends DistrictVenue {
  entrance: { x: number; y: number; z: number }
  approach: { x: number; y: number; z: number }
  interior: { x: number; y: number; z: number }
}

export type DistrictNodeKind = 'junction' | 'entry' | 'approach' | 'threshold' | 'interior'
export interface DistrictNavNode { id: string; position: { x: number; y: number; z: number }; kind: DistrictNodeKind; venueId?: VenueId }
export interface DistrictNavEdge { id: string; from: string; to: string; cost: number; waypoints: Array<{ x: number; y: number; z: number }> }
export interface DistrictNavigation { nodes: DistrictNavNode[]; edges: DistrictNavEdge[]; bounds: { minX: number; maxX: number; minZ: number; maxZ: number }; entryId: string; reachableVenues: VenueId[]; obstacles: WallCollider[]; snapDistance: number }

export const DISTRICT_VENUES: DistrictVenue[] = [
  { id: 'velaris-atelier', label: 'VELARIS Atelier', station: 'display case', position: { x: -20, z: -18 }, color: 0x2c2a35, accent: BRAND.velaris },
  { id: 'tryon-studio', label: 'TryOn Fitting Studio', station: 'fitting-room', position: { x: 20, z: -18 }, color: 0x332b38, accent: BRAND.tryon },
  { id: 'artisan-plaza', label: 'Artisan Plaza', station: 'decorative workshop', position: { x: 0, z: -24 }, color: 0x27362e, accent: BRAND.gold },
  { id: 'wya-house', label: 'WYA House', station: 'wardrobe', position: { x: -34, z: -4 }, color: 0x2c2a35, accent: 0xb08d57 },
  { id: 'luna-lounge', label: 'Luna Lounge', station: null, position: { x: 34, z: -4 }, color: 0x1e2430, accent: 0x0f172a },
  { id: 'orvyne-museum', label: 'ORVYNE Museum', station: 'info_display', position: { x: -30, z: -8 }, color: 0x2c2a35, accent: 0xb08d57 },
  { id: 'library', label: 'Libraries & Bookstores', station: 'info_display', position: { x: -25, z: -4 }, color: 0x6b4f32, accent: 0xd8b98a },
  { id: 'tech-lab', label: 'Tech Lab', station: 'workbench', position: { x: -20, z: 4 }, color: 0x5a4a3a, accent: 0x9c6b3f },
  { id: 'art-gallery', label: 'Art Gallery', station: 'info_display', position: { x: -15, z: 9 }, color: 0x8b7d6a, accent: 0xb08d57 },
  { id: 'fitness-center', label: 'Fitness Center', station: 'bench', position: { x: -10, z: 16 }, color: 0x2ecc71, accent: 0x27362e },
  { id: 'concert-hall', label: 'Concert Hall', station: 'bench', position: { x: -5, z: 20 }, color: 0x3498db, accent: 0x2c3e50 },
  { id: 'spa-retreat', label: 'Spa Retreat', station: 'bench', position: { x: 0, z: 24 }, color: 0x9b59b6, accent: 0x8e44ad },
  { id: 'food-court', label: 'Food Court', station: 'bench', position: { x: 5, z: 20 }, color: 0xe67e22, accent: 0xc0392b },
  { id: 'children-park', label: "Children's Park", station: 'bench', position: { x: 10, z: 16 }, color: 0x1abc9c, accent: 0x16a085 },
  { id: 'flower-market', label: 'Flower Market', station: 'info_display', position: { x: 15, z: 12 }, color: 0xf1c40f, accent: 0xd4a017 },
  { id: 'post-office', label: 'Post Office', station: 'info_display', position: { x: -33, z: 15 }, color: 0x3b6e8f, accent: 0x9ad1f0 },
  { id: 'bank', label: 'Bank', station: 'info_display', position: { x: -33, z: 24 }, color: 0x35506b, accent: 0xd4af37 },
  { id: 'bakery', label: 'Bakery', station: 'bench', position: { x: -27, z: 30 }, color: 0xc98b5a, accent: 0xf2d6b3 },
  { id: 'cafe', label: 'Cafe', station: 'bench', position: { x: 33, z: 15 }, color: 0x7b5e46, accent: 0xe8c39e },
  { id: 'bookshop', label: 'Bookshop', station: 'info_display', position: { x: 33, z: 24 }, color: 0x5d6b3a, accent: 0xd9e6b3 },
  { id: 'cinema', label: 'Cinema', station: 'bench', position: { x: 27, z: 30 }, color: 0x2b2b3c, accent: 0xe4572e },
  { id: 'arcade', label: 'Arcade', station: 'workbench', position: { x: -24, z: -33 }, color: 0x3b2b52, accent: 0x9b59ff },
  { id: 'music-store', label: 'Music Store', station: 'info_display', position: { x: 24, z: -33 }, color: 0x4a3b2b, accent: 0xf0c987 },
  { id: 'community-centre', label: 'Community Centre', station: 'workbench', position: { x: 0, z: -33 }, color: 0x2f5d50, accent: 0x7fd8be },
]

export const CRUISER_DOCK_POSITION = { x: 11, z: 12 }

const NPC_RADIUS = 0.25
const pointSegmentDistance = (px: number, pz: number, c: WallCollider) => {
  const dx = c.bx - c.ax, dz = c.bz - c.az
  const d2 = dx * dx + dz * dz
  const t = d2 ? Math.max(0, Math.min(1, ((px - c.ax) * dx + (pz - c.az) * dz) / d2)) : 0
  return Math.hypot(px - c.ax - dx * t, pz - c.az - dz * t)
}

function clearSegment(a: { x: number; z: number }, b: { x: number; z: number }, colliders: readonly WallCollider[]) {
  const samePoint = Math.hypot(a.x - b.x, a.z - b.z) <= 1e-6
  const orient = (p: { x: number; z: number }, q: { x: number; z: number }, r: { x: number; z: number }) =>
    (q.x - p.x) * (r.z - p.z) - (q.z - p.z) * (r.x - p.x)
  const intersects = (p1: { x: number; z: number }, p2: { x: number; z: number }, q1: { x: number; z: number }, q2: { x: number; z: number }) => {
    const onSegment = (p: { x: number; z: number }, q: { x: number; z: number }, r: { x: number; z: number }) =>
      q.x <= Math.max(p.x, r.x) + 1e-8 && q.x + 1e-8 >= Math.min(p.x, r.x)
      && q.z <= Math.max(p.z, r.z) + 1e-8 && q.z + 1e-8 >= Math.min(p.z, r.z)
    const a1 = orient(p1, p2, q1), a2 = orient(p1, p2, q2), b1 = orient(q1, q2, p1), b2 = orient(q1, q2, p2)
    if (((a1 > 0 && a2 < 0) || (a1 < 0 && a2 > 0)) && ((b1 > 0 && b2 < 0) || (b1 < 0 && b2 > 0))) return true
    return (Math.abs(a1) < 1e-8 && onSegment(p1, q1, p2)) || (Math.abs(a2) < 1e-8 && onSegment(p1, q2, p2))
      || (Math.abs(b1) < 1e-8 && onSegment(q1, p1, q2)) || (Math.abs(b2) < 1e-8 && onSegment(q1, p2, q2))
  }
  return colliders.every(c => {
    const threshold = c.r + NPC_RADIUS + 0.025
    if (samePoint) return pointSegmentDistance(a.x, a.z, c) >= threshold
    if (intersects(a, b, { x: c.ax, z: c.az }, { x: c.bx, z: c.bz })) return false
    const separation = Math.min(
      pointSegmentDistance(a.x, a.z, c), pointSegmentDistance(b.x, b.z, c),
      pointSegmentDistance(c.ax, c.az, { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: 0 }),
      pointSegmentDistance(c.bx, c.bz, { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: 0 }),
    )
    return separation >= threshold
  })
}

/**
 * Uniform-grid index over wall colliders. The district graph tests thousands of
 * points and segments against every collider; bucketing them by cell keeps the
 * same results while touching only the colliders that can be near a query.
 */
class ColliderIndex {
  private readonly buckets = new Map<string, WallCollider[]>()
  private readonly cell: number
  readonly maxRadius: number

  constructor(colliders: readonly WallCollider[], cell = 4) {
    this.cell = cell
    this.maxRadius = colliders.reduce((max, collider) => Math.max(max, collider.r), 0)
    for (const collider of colliders) {
      const minX = Math.min(collider.ax, collider.bx) - collider.r
      const maxX = Math.max(collider.ax, collider.bx) + collider.r
      const minZ = Math.min(collider.az, collider.bz) - collider.r
      const maxZ = Math.max(collider.az, collider.bz) + collider.r
      for (let ix = Math.floor(minX / cell); ix <= Math.floor(maxX / cell); ix++) {
        for (let iz = Math.floor(minZ / cell); iz <= Math.floor(maxZ / cell); iz++) {
          const key = `${ix}:${iz}`
          const list = this.buckets.get(key)
          if (list) list.push(collider)
          else this.buckets.set(key, [collider])
        }
      }
    }
  }

  query(minX: number, minZ: number, maxX: number, maxZ: number): WallCollider[] {
    const seen = new Set<WallCollider>()
    for (let ix = Math.floor(minX / this.cell); ix <= Math.floor(maxX / this.cell); ix++) {
      for (let iz = Math.floor(minZ / this.cell); iz <= Math.floor(maxZ / this.cell); iz++) {
        for (const collider of this.buckets.get(`${ix}:${iz}`) ?? []) seen.add(collider)
      }
    }
    return [...seen]
  }
}

export function districtSegmentIsClear(a: { x: number; z: number }, b: { x: number; z: number }, colliders: readonly WallCollider[]) {
  return clearSegment(a, b, colliders)
}

function districtGraph(
  minClear: number,
  venues: NavigableDistrictVenue[],
  colliders: readonly WallCollider[],
  homeBounds?: THREE.Box3 | null,
  externalExit?: Portal | null,
): DistrictNavigation {
  const limit = minClear * 1.5 + 6
  const step = Math.max(2, minClear / 12)
  const colliderIndex = new ColliderIndex(colliders)
  const queryPad = NPC_RADIUS + 0.025 + colliderIndex.maxRadius
  const clear = (a: { x: number; z: number }, b: { x: number; z: number }) =>
    clearSegment(a, b, colliderIndex.query(
      Math.min(a.x, b.x) - queryPad, Math.min(a.z, b.z) - queryPad,
      Math.max(a.x, b.x) + queryPad, Math.max(a.z, b.z) + queryPad,
    ))
  const bounds = { minX: -limit, maxX: limit, minZ: -limit, maxZ: limit }
  const nodes: DistrictNavNode[] = []
  const edges: DistrictNavEdge[] = []
  const addNode = (node: DistrictNavNode) => { if (!nodes.some(n => n.id === node.id)) nodes.push(node) }
  const addEdge = (from: DistrictNavNode, to: DistrictNavNode, id: string, points?: DistrictNavNode['position'][]) => {
    const coords = points ?? [from.position, to.position]
    let length = 0
    for (let i = 1; i < coords.length; i++) length += Math.hypot(coords[i].x - coords[i - 1].x, coords[i].z - coords[i - 1].z)
    if (!length || !coords.every((p, i) => i === 0 || clear(coords[i - 1], p))) return false
    edges.push({ id, from: from.id, to: to.id, cost: length, waypoints: coords.slice(1) })
    edges.push({ id: `${id}:reverse`, from: to.id, to: from.id, cost: length, waypoints: coords.slice(0, -1).reverse() })
    return true
  }

  // A visible, level plaza is the district's walkable surface. The home footprint is excluded.
  const home = homeBounds && !homeBounds.isEmpty() ? homeBounds.clone().expandByScalar(1.25) : null
  const grid = new Map<string, DistrictNavNode>()
  const ixMin = Math.floor(bounds.minX / step), ixMax = Math.ceil(bounds.maxX / step)
  const izMin = Math.floor(bounds.minZ / step), izMax = Math.ceil(bounds.maxZ / step)
  for (let ix = ixMin; ix <= ixMax; ix++) for (let iz = izMin; iz <= izMax; iz++) {
    const x = ix * step, z = iz * step
    if (Math.hypot(x, z) < minClear - 3) continue
    if (home && x >= home.min.x && x <= home.max.x && z >= home.min.z && z <= home.max.z) continue
    if (colliderIndex.query(x - queryPad, z - queryPad, x + queryPad, z + queryPad)
      .some(c => pointSegmentDistance(x, z, c) < c.r + NPC_RADIUS + 0.025)) continue
    const node = { id: `district:grid:${ix}:${iz}`, position: { x, y: 0, z }, kind: 'junction' as const }
    grid.set(`${ix}:${iz}`, node)
    addNode(node)
  }
  for (const [key, node] of grid) {
    const [ix, iz] = key.split(':').map(Number)
    for (const [dx, dz] of [[1, 0], [0, 1], [1, 1], [1, -1]]) {
      const adjacent = grid.get(`${ix + dx}:${iz + dz}`)
      if (!adjacent || !clear(node.position, adjacent.position)) continue
      if (dx && dz && (!grid.has(`${ix + dx}:${iz}`) || !grid.has(`${ix}:${iz + dz}`))) continue
      addEdge(node, adjacent, `district:grid-edge:${key}:${dx}:${dz}`)
    }
  }

  const exitInset = externalExit ? externalExit.thickness / 2 + NPC_RADIUS + 0.07 : 0
  const entry = {
    id: 'district:entry',
    position: externalExit?.externalSide
      ? { x: externalExit.center.x + externalExit.normal.x * externalExit.externalSide * exitInset, y: externalExit.elevation, z: externalExit.center.z + externalExit.normal.z * externalExit.externalSide * exitInset }
      : { x: 0, y: 0, z: minClear + 1 },
    kind: 'entry' as const,
  }
  addNode(entry)
  const special: DistrictNavNode[] = [entry]
  for (const venue of venues) {
    const nodesForVenue: DistrictNavNode[] = [
      { id: `venue:${venue.id}:approach`, position: venue.approach, kind: 'approach', venueId: venue.id },
      { id: `venue:${venue.id}:threshold`, position: venue.entrance, kind: 'threshold', venueId: venue.id },
      { id: venue.id, position: venue.interior, kind: 'interior', venueId: venue.id },
    ]
    nodesForVenue.forEach(addNode)
    special.push(nodesForVenue[0])
    const [approach, threshold, interior] = nodesForVenue
    const valid = clearSegment(approach.position, threshold.position, colliders)
      && clearSegment(threshold.position, interior.position, colliders)
    if (valid) {
      addEdge(approach, threshold, `venue:${venue.id}:enter`)
      addEdge(threshold, interior, `venue:${venue.id}:interior`)
    }
  }
  // Join explicit destinations to nearby clear grid junctions; every connector is obstacle checked.
  for (const node of special) {
    const neighbours = [...grid.values()]
      .filter(candidate => clearSegment(node.position, candidate.position, colliders))
      .sort((a, b) => Math.hypot(a.position.x - node.position.x, a.position.z - node.position.z)
        - Math.hypot(b.position.x - node.position.x, b.position.z - node.position.z))
      .slice(0, 3)
    for (const neighbour of neighbours) addEdge(node, neighbour, `district:attach:${node.id}:${neighbour.id}`)
  }

  const adjacency = new Map<string, string[]>()
  edges.forEach(edge => { const list = adjacency.get(edge.from) ?? []; list.push(edge.to); adjacency.set(edge.from, list) })
  const reachable = new Set<string>([entry.id]), queue = [entry.id]
  for (let i = 0; i < queue.length; i++) for (const next of adjacency.get(queue[i]) ?? []) if (!reachable.has(next)) { reachable.add(next); queue.push(next) }
  return { nodes, edges, bounds, entryId: entry.id, reachableVenues: venues.filter(v => reachable.has(v.id)).map(v => v.id), obstacles: [...colliders], snapDistance: Math.max(3, step * 2) }
}

const validatedDistrictEdges = new WeakMap<DistrictNavigation, Map<string, DistrictNavEdge[]>>()
const districtColliderIndexes = new WeakMap<DistrictNavigation, ColliderIndex>()

function adjacencyFor(graph: DistrictNavigation, byId: Map<string, DistrictNavNode>) {
  const cached = validatedDistrictEdges.get(graph)
  if (cached) return cached
  const adjacency = new Map<string, DistrictNavEdge[]>()
  let colliderIndex = districtColliderIndexes.get(graph)
  if (!colliderIndex) {
    colliderIndex = new ColliderIndex(graph.obstacles)
    districtColliderIndexes.set(graph, colliderIndex)
  }
  const queryPad = NPC_RADIUS + 0.025 + colliderIndex.maxRadius
  const clear = (a: { x: number; z: number }, b: { x: number; z: number }) =>
    clearSegment(a, b, colliderIndex!.query(
      Math.min(a.x, b.x) - queryPad, Math.min(a.z, b.z) - queryPad,
      Math.max(a.x, b.x) + queryPad, Math.max(a.z, b.z) + queryPad,
    ))
  for (const edge of graph.edges) {
    const from = byId.get(edge.from), to = byId.get(edge.to)
    if (!from || !to || !Number.isFinite(edge.cost) || edge.cost <= 0) continue
    const points = [from.position, ...edge.waypoints, to.position]
    const valid = points.every(point => Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.z)
      && point.x >= graph.bounds.minX && point.x <= graph.bounds.maxX
      && point.z >= graph.bounds.minZ && point.z <= graph.bounds.maxZ
      && Math.abs(point.y - from.position.y) <= 0.05)
      && points.every((point, index) => index === 0 || clear(points[index - 1], point))
    if (!valid) continue
    const list = adjacency.get(edge.from) ?? []
    list.push(edge)
    adjacency.set(edge.from, list)
  }
  validatedDistrictEdges.set(graph, adjacency)
  return adjacency
}

export function planDistrictPath(
  start: { x: number; z: number },
  destinationId: string,
  graph: DistrictNavigation,
): THREE.Vector3[] {
  const byId = new Map(graph.nodes.map(node => [node.id, node]))
  const goal = byId.get(destinationId)
  if (!goal || !graph.reachableVenues.includes(destinationId as VenueId)
    && destinationId !== graph.entryId && goal.kind !== 'junction') return []
  if (start.x < graph.bounds.minX || start.x > graph.bounds.maxX || start.z < graph.bounds.minZ || start.z > graph.bounds.maxZ) return []
  const near = graph.nodes.filter(node => Math.hypot(node.position.x - start.x, node.position.z - start.z) <= graph.snapDistance)
  const starts = near
    .filter(node => clearSegment(start, node.position, graph.obstacles))
    .map(node => ({ node, cost: Math.hypot(node.position.x - start.x, node.position.z - start.z) }))
    .sort((a, b) => a.cost - b.cost)
    .slice(0, 8)
  if (!starts.length) return []
  const edgesByFrom = adjacencyFor(graph, byId)
  const costs = new Map<string, number>(), previous = new Map<string, DistrictNavEdge>(), open = new Set<string>()
  const heuristic = (id: string) => {
    const point = byId.get(id)!.position
    return Math.hypot(point.x - goal.position.x, point.z - goal.position.z)
  }
  const heap: Array<{ id: string; cost: number; score: number }> = []
  const push = (item: { id: string; cost: number; score: number }) => {
    heap.push(item)
    let i = heap.length - 1
    while (i > 0) {
      const parent = Math.floor((i - 1) / 2)
      if (heap[parent].score <= item.score) break
      heap[i] = heap[parent]
      i = parent
    }
    heap[i] = item
  }
  const pop = () => {
    const first = heap[0], last = heap.pop()!
    if (heap.length) {
      let i = 0
      while (true) {
        const left = i * 2 + 1, right = left + 1
        if (left >= heap.length) break
        const child = right < heap.length && heap[right].score < heap[left].score ? right : left
        if (heap[child].score >= last.score) break
        heap[i] = heap[child]
        i = child
      }
      heap[i] = last
    }
    return first
  }
  for (const item of starts) {
    costs.set(item.node.id, item.cost)
    open.add(item.node.id)
    push({ id: item.node.id, cost: item.cost, score: item.cost + heuristic(item.node.id) })
  }
  while (heap.length) {
    const queued = pop()
    const current = queued.id
    if (!open.has(current) || queued.cost !== costs.get(current)) continue
    open.delete(current)
    if (current === destinationId) break
    const base = queued.cost
    for (const edge of edgesByFrom.get(current) ?? []) {
      const next = base + edge.cost
      if (next >= (costs.get(edge.to) ?? Infinity)) continue
      costs.set(edge.to, next)
      previous.set(edge.to, edge)
      open.add(edge.to)
      push({ id: edge.to, cost: next, score: next + heuristic(edge.to) })
    }
  }
  if (!costs.has(destinationId)) return []
  const chain: DistrictNavEdge[] = []
  for (let at = destinationId; previous.has(at);) {
    const edge = previous.get(at)!
    chain.push(edge)
    at = edge.from
    if (chain.length > graph.nodes.length) return []
  }
  chain.reverse()
  const path = [new THREE.Vector3(start.x, goal.position.y, start.z)]
  const firstNode = byId.get(chain.length ? chain[0].from : destinationId)
  if (firstNode && Math.hypot(firstNode.position.x - start.x, firstNode.position.z - start.z) > 0.01) {
    // Include the selected snap node: omitting it made the route jump diagonally to the
    // next graph edge and could cut across a venue's solid wall from inside its pavilion.
    path.push(new THREE.Vector3(firstNode.position.x, firstNode.position.y, firstNode.position.z))
  }
  for (const edge of chain) for (const point of edge.waypoints) path.push(new THREE.Vector3(point.x, point.y, point.z))
  if (path[path.length - 1].distanceTo(new THREE.Vector3(goal.position.x, goal.position.y, goal.position.z)) > 0.01) {
    path.push(new THREE.Vector3(goal.position.x, goal.position.y, goal.position.z))
  }
  return path
}

export function createDistrict(
  homeBounds?: THREE.Box3 | null,
  homeColliders: readonly WallCollider[] = [],
  externalExit?: Portal | null,
  assignment?: { lot_index: number; lot_count: number; address: string },
): {
  group: THREE.Group
  venues: NavigableDistrictVenue[]
  colliders: WallCollider[]
  navigationColliders: WallCollider[]
  navigation: DistrictNavigation
  cruiserMesh: THREE.Group
  cruiserCollider: WallCollider
  residential: ResidentialLane
  dispose: () => void
} {
  const group = new THREE.Group()
  group.name = 'orvyne-district'

  // Offset venues safely outside any large BATISSE floor plan
  const minClear = homeBounds && !homeBounds.isEmpty()
    ? Math.max(18, Math.ceil(Math.max(
        Math.abs(homeBounds.min.x), Math.abs(homeBounds.max.x),
        Math.abs(homeBounds.min.z), Math.abs(homeBounds.max.z),
      ) + 8))
    : 20
  const scale = minClear / 20
  const venues: NavigableDistrictVenue[] = DISTRICT_VENUES.map(v => ({
    ...v,
    position: { x: Math.round(v.position.x * scale), z: Math.round(v.position.z * scale) },
    entrance: { x: Math.round(v.position.x * scale), y: 0, z: Math.round(v.position.z * scale) + 2.2 },
    approach: { x: Math.round(v.position.x * scale), y: 0, z: Math.round(v.position.z * scale) + 3.15 },
    interior: { x: Math.round(v.position.x * scale), y: 0, z: Math.round(v.position.z * scale) + 1.2 },
  }))

  // Asphalt street loop & sidewalk
  const roadMat = new THREE.MeshStandardMaterial({ color: 0x1e2430, roughness: 0.9 })
  const walkMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 })
  const limit = minClear * 1.5 + 6
  const plaza = new THREE.Mesh(new THREE.PlaneGeometry(2 * limit, 2 * limit), walkMat)
  plaza.rotation.x = -Math.PI / 2
  plaza.position.y = -0.025
  plaza.receiveShadow = true
  group.add(plaza)
  const roadLoop = new THREE.Mesh(new THREE.RingGeometry(minClear - 4, minClear + 1, 4), roadMat)
  roadLoop.rotation.x = -Math.PI / 2
  roadLoop.rotation.z = Math.PI / 4
  roadLoop.position.y = -0.01
  roadLoop.receiveShadow = true
  group.add(roadLoop)

  // Low-poly trees & street lamps along the avenue
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.9 })
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x2d6a4f, roughness: 0.8 })
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.5 })
  const bulbMat = new THREE.MeshStandardMaterial({ color: 0xfde68a, emissive: 0xf59e0b, emissiveIntensity: 0.6 })
  const colliders: WallCollider[] = []

  for (const [tx, tz] of [[-14, 14], [-14, -10], [14, -10], [-10, -22], [10, -22]]) {
    const x = tx * scale
    const z = tz * scale
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.24, 1.4, 8), trunkMat)
    trunk.position.set(x, 0.7, z)
    const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.1, 2.2, 7), leafMat)
    canopy.position.set(x, 2.2, z)
    canopy.castShadow = true
    group.add(trunk, canopy)
    colliders.push({ ax: x, az: z, bx: x, bz: z, r: 0.27 }, { ax: x + 2, az: z, bx: x + 2, bz: z, r: 0.12 })

    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 3.2, 8), poleMat)
    pole.position.set(x + 2, 1.6, z)
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.18, 10, 10), bulbMat)
    bulb.position.set(x + 2, 3.3, z)
    group.add(pole, bulb)
  }

  // Venue pavilions + exterior wall colliders
  const storefrontTextures: THREE.Texture[] = []
  for (const venue of venues) {
    const pad = new THREE.Mesh(new THREE.BoxGeometry(6.4, 0.12, 5.4), walkMat)
    pad.position.set(venue.position.x, 0.05, venue.position.z)
    pad.receiveShadow = true
    const body = new THREE.Group()
    body.position.set(venue.position.x, 0, venue.position.z)
    const wallMat = new THREE.MeshStandardMaterial({ color: venue.color, roughness: 0.75 })
    const wall = (width: number, height: number, depth: number, x: number, y: number, z: number) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), wallMat)
      mesh.position.set(x, y, z)
      mesh.castShadow = true
      mesh.receiveShadow = true
      body.add(mesh)
    }
    wall(5.4, 3.4, 0.16, 0, 1.7, -2.2)
    wall(0.16, 3.4, 4.4, -2.62, 1.7, 0)
    wall(0.16, 3.4, 4.4, 2.62, 1.7, 0)
    wall(1.95, 3.4, 0.16, -1.725, 1.7, 2.2)
    wall(1.95, 3.4, 0.16, 1.725, 1.7, 2.2)
    wall(1.3, 0.35, 0.16, 0, 3.225, 2.2)

    // A real interior: ceiling, warm light and venue-specific fittings. Kept
    // visual-only so the doorway and validated walking routes stay unchanged.
    const interior = new THREE.Group()
    interior.name = `interior:${venue.id}`
    const accentMat = new THREE.MeshStandardMaterial({ color: venue.accent, emissive: venue.accent, emissiveIntensity: 0.25, roughness: 0.5 })
    const woodMat = new THREE.MeshStandardMaterial({ color: 0x2a241e, roughness: 0.85 })
    const caseGlass = new THREE.MeshStandardMaterial({ color: 0xbfe3ff, transparent: true, opacity: 0.28, roughness: 0.1 })
    const interiorLight = new THREE.MeshStandardMaterial({ color: 0xfff2d8, emissive: 0xffe9b0, emissiveIntensity: 0.9 })
    const fitting = (geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number) => {
      const mesh = new THREE.Mesh(geometry, material)
      mesh.position.set(x, y, z)
      mesh.castShadow = true
      mesh.receiveShadow = true
      interior.add(mesh)
    }
    fitting(new THREE.BoxGeometry(5.3, 0.12, 4.4), wallMat, 0, 3.36, 0)
    fitting(new THREE.BoxGeometry(1.8, 0.06, 0.5), interiorLight, 0, 3.28, 0)
    if (venue.id === 'tryon-studio') {
      fitting(new THREE.BoxGeometry(0.06, 2.2, 1.2), caseGlass, 1.95, 1.5, 0)
      fitting(new THREE.BoxGeometry(3.2, 0.06, 0.06), accentMat, 0, 2.6, -1.55)
      fitting(new THREE.BoxGeometry(0.06, 2.6, 0.06), accentMat, -1.6, 1.3, -1.55)
      fitting(new THREE.BoxGeometry(0.06, 2.6, 0.06), accentMat, 1.6, 1.3, -1.55)
      for (const dx of [-1.0, 0, 1.0]) {
        fitting(new THREE.ConeGeometry(0.3, 0.8, 14), accentMat, dx, 2.0, -1.6)
        fitting(new THREE.SphereGeometry(0.16, 12, 10), accentMat, dx, 1.55, -1.6)
      }
      fitting(new THREE.BoxGeometry(2.2, 0.5, 0.6), woodMat, 0, 0.25, 1.35)
    } else if (venue.id === 'velaris-atelier') {
      for (const dx of [-1.25, 1.25]) {
        fitting(new THREE.BoxGeometry(1.0, 0.85, 0.5), woodMat, dx, 0.42, -1.2)
        fitting(new THREE.BoxGeometry(1.0, 0.06, 0.5), caseGlass, dx, 0.88, -1.2)
        fitting(new THREE.TorusGeometry(0.16, 0.035, 8, 24), accentMat, dx, 0.98, -1.2)
      }
      fitting(new THREE.BoxGeometry(0.7, 1.1, 0.7), woodMat, 0, 0.55, -1.65)
      fitting(new THREE.OctahedronGeometry(0.18), accentMat, 0, 1.35, -1.65)
      fitting(new THREE.BoxGeometry(0.05, 2.0, 1.4), caseGlass, -2.1, 1.35, 0.4)
    } else {
      fitting(new THREE.BoxGeometry(3.4, 0.16, 0.9), woodMat, 0, 0.82, -1.35)
      fitting(new THREE.BoxGeometry(3.4, 0.08, 0.9), accentMat, 0, 0.92, -1.35)
      fitting(new THREE.BoxGeometry(0.06, 2.4, 0.06), woodMat, -1.6, 1.2, -1.35)
      fitting(new THREE.BoxGeometry(0.06, 2.4, 0.06), woodMat, 1.6, 1.2, -1.35)
      fitting(new THREE.BoxGeometry(3.2, 0.08, 0.6), woodMat, 0, 2.15, -1.9)
      for (const dx of [-1.1, -0.35, 0.4, 1.15]) {
        fitting(new THREE.CylinderGeometry(0.09, 0.13, 0.34, 10), accentMat, dx, 2.38, -1.9)
      }
    }
    body.add(interior)

    const sign = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.45, 0.2),
      new THREE.MeshStandardMaterial({ color: venue.accent, emissive: venue.accent, emissiveIntensity: 0.55 }),
    )
    sign.position.set(venue.position.x, 3.1, venue.position.z + 2.25)
    storefrontTextures.push(...decorateStorefront(body, venue))
    body.userData.venueId = venue.id
    sign.userData.venueId = venue.id
    group.add(pad, body, sign)
    colliders.push(
      { ax: venue.position.x - 2.7, az: venue.position.z - 2.2, bx: venue.position.x + 2.7, bz: venue.position.z - 2.2, r: 0.12 },
      { ax: venue.position.x - 2.7, az: venue.position.z - 2.2, bx: venue.position.x - 2.7, bz: venue.position.z + 2.2, r: 0.12 },
      { ax: venue.position.x + 2.7, az: venue.position.z - 2.2, bx: venue.position.x + 2.7, bz: venue.position.z + 2.2, r: 0.12 },
      { ax: venue.position.x - 2.7, az: venue.position.z + 2.2, bx: venue.position.x - 0.65, bz: venue.position.z + 2.2, r: 0.12 },
      { ax: venue.position.x + 0.65, az: venue.position.z + 2.2, bx: venue.position.x + 2.7, bz: venue.position.z + 2.2, r: 0.12 },
    )
  }

  // Personal E-Cruiser parked on driveway pad
  const cruiserMesh = new THREE.Group()
  cruiserMesh.name = 'personal-cruiser'
  cruiserMesh.position.set(CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z)
  const chassis = new THREE.Mesh(
    new THREE.BoxGeometry(1.1, 0.35, 2.2),
    new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.6, roughness: 0.3 }),
  )
  chassis.position.y = 0.35
  const trim = new THREE.Mesh(
    new THREE.BoxGeometry(1.14, 0.08, 2.0),
    new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x38bdf8, emissiveIntensity: 0.5 }),
  )
  trim.position.y = 0.48
  const wheelMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.8 })
  for (const [wx, wz] of [[-0.55, 0.75], [0.55, 0.75], [-0.55, -0.75], [0.55, -0.75]]) {
    const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.16, 12), wheelMat)
    wheel.rotation.z = Math.PI / 2
    wheel.position.set(wx, 0.24, wz)
    cruiserMesh.add(wheel)
  }
  cruiserMesh.add(chassis, trim)
  group.add(cruiserMesh)
  const cruiserCollider: WallCollider = { ax: CRUISER_DOCK_POSITION.x, az: CRUISER_DOCK_POSITION.z, bx: CRUISER_DOCK_POSITION.x, bz: CRUISER_DOCK_POSITION.z, r: 0.8, kind: 'vehicle' }
  colliders.push(cruiserCollider)

  // A visible interaction pad gives the player a physically grounded dock target.
  const dockPad = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 2.6, 0.08, 24), new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.8, metalness: 0.2 }))
  dockPad.position.set(CRUISER_DOCK_POSITION.x, 0.04, CRUISER_DOCK_POSITION.z)
  dockPad.receiveShadow = true
  group.add(dockPad)
  const dockRing = new THREE.Mesh(new THREE.RingGeometry(2.0, 2.35, 32), new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.55, side: THREE.DoubleSide }))
  dockRing.rotation.x = -Math.PI / 2
  dockRing.position.set(CRUISER_DOCK_POSITION.x, 0.09, CRUISER_DOCK_POSITION.z)
  group.add(dockRing)

  // A real residential street beyond the public plaza. Houses are individual
  // exteriors; the signed-in user's own home interior is the generated home.
  const residential = createResidentialLane({
    minClear,
    limit,
    assignedLot: assignment?.lot_index,
    lotCount: assignment?.lot_count ?? 12,
  })
  group.add(residential.group)
  colliders.push(...residential.colliders)

  const navigationColliders = [...homeColliders, ...colliders]
  const navigation = districtGraph(minClear, venues, navigationColliders, homeBounds, externalExit)
  const routeMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.82 })
  for (const venueId of navigation.reachableVenues) {
    const route = planDistrictPath(navigation.nodes.find(node => node.id === navigation.entryId)!.position, venueId, navigation)
    for (let index = 1; index < route.length; index++) {
      const a = route[index - 1], b = route[index]
      const dx = b.x - a.x, dz = b.z - a.z
      const length = Math.hypot(dx, dz)
      if (length < 0.05) continue
      const pathMesh = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.02, length), routeMat)
      pathMesh.position.set((a.x + b.x) / 2, 0.005, (a.z + b.z) / 2)
      pathMesh.rotation.y = Math.atan2(dx, dz)
      pathMesh.receiveShadow = true
      group.add(pathMesh)
    }
  }

  const dispose = () => {
    const geos = new Set<THREE.BufferGeometry>()
    const mats = new Set<THREE.Material>()
    group.traverse(obj => {
      const m = obj as THREE.Mesh
      if (m.geometry) geos.add(m.geometry)
      if (Array.isArray(m.material)) m.material.forEach(mat => mats.add(mat))
      else if (m.material) mats.add(m.material)
    })
    geos.forEach(g => g.dispose())
    mats.forEach(m => m.dispose())
    residential.textures.forEach(texture => texture.dispose())
    storefrontTextures.forEach(texture => texture.dispose())
  }

  return { group, venues, colliders, navigation, navigationColliders, cruiserMesh, cruiserCollider, residential, dispose }
}

export function nearestVenue(
  position: { x: number; z: number; y?: number },
  venues: readonly DistrictVenue[],
  maxDistance = 5.0,
): { venue: DistrictVenue; distance: number } | null {
  let best: { venue: DistrictVenue; distance: number } | null = null
  for (const venue of venues) {
    // Venues on another floor of the same building are not reachable from here.
    if (venue.y !== undefined && position.y !== undefined && Math.abs(position.y - venue.y) > 2.4) continue
    const d = Math.hypot(venue.position.x - position.x, venue.position.z - position.z)
    if (d <= maxDistance && (!best || d < best.distance)) best = { venue, distance: d }
  }
  return best
}

/** Street pavilion interior half-extents (metres), measured from the venue centre. */
export const VENUE_INTERIOR_HALF_WIDTH = 2.4
export const VENUE_INTERIOR_HALF_DEPTH = 2.0

/** True when a player is standing inside a venue's walkable interior, not at its doorway. */
export function venueIsInside(
  venue: Pick<DistrictVenue, 'position' | 'y' | 'interiorBounds' | 'rotation'>,
  position: { x: number; z: number; y?: number },
): boolean {
  if (venue.y !== undefined && position.y !== undefined && Math.abs(venue.y - position.y) > 2.4) return false
  const halfWidth = venue.interiorBounds?.halfWidth ?? VENUE_INTERIOR_HALF_WIDTH
  const halfDepth = venue.interiorBounds?.halfDepth ?? VENUE_INTERIOR_HALF_DEPTH
  // Express the player's offset in the venue's local frame so rotated street
  // shops are tested against the room they actually occupy, not world axes.
  const dx = position.x - venue.position.x
  const dz = position.z - venue.position.z
  const angle = venue.rotation ?? 0
  const cos = Math.cos(angle)
  const sin = Math.sin(angle)
  const localX = dx * cos - dz * sin
  const localZ = dx * sin + dz * cos
  return Math.abs(localX) <= halfWidth && Math.abs(localZ) <= halfDepth
}

export function auraStarsCount(params: {
  homeHarmonyAvg: number
  equippedCount: number
  globalLevel: number
}): number {
  let stars = 1
  if (params.homeHarmonyAvg >= 30) stars += 1
  if (params.homeHarmonyAvg >= 60) stars += 1
  if (params.equippedCount >= 1) stars += 1
  if (params.globalLevel >= 3) stars += 1
  return Math.min(5, Math.max(1, stars))
}