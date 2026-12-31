import { api } from '../../lib/api'
import {
  buildCityNetwork, nextCityWaypoint, planCityPath,
  type CityNetworkPlan, type CityPoint,
} from '../../lib/cityNetwork'
import { DESTINATION_SITES } from './destinations'

let localPlan: CityNetworkPlan | null = null

function laneCityNetwork(): CityNetworkPlan {
  if (localPlan) return localPlan
  localPlan = buildCityNetwork({
    destinationIds: DESTINATION_SITES.map(site => site.destinationId),
    entrancePositions: Object.fromEntries(
      DESTINATION_SITES.map(site => [site.destinationId, { x: site.entrance.x, z: site.entrance.z }]),
    ),
  })
  return localPlan
}

export interface NavNode {
  node_id: string
  x: number
  z: number
  kind: string
  destination_id: string | null
  indoor: boolean
  region_key: string
}

export interface NavEdge {
  edge_id: string
  from_node: string
  to_node: string
  distance: number
  feature: string
  blocked: boolean
  block_reason: string | null
  region_key: string
}

export interface NavObstacle {
  id: string
  obstacle_id: string
  x: number
  z: number
  kind: string
  radius: number
  description: string
  active: boolean
  durable: boolean
  source: string | null
  created_at: string | null
  last_seen: number
  expires_at: string | null
  details: Record<string, any>
}

export interface NavigationManifest {
  revision: number
  fingerprint: string
  node_count: number
  edge_count: number
  blocked_edge_count: number
  generated_day: number
  nodes: NavNode[]
  edges: NavEdge[]
  entrances: Record<string, string>
  obstacles: NavObstacle[]
}

export interface RouteLeg {
  from: string
  to: string
  edge_id: string
  feature: string
  distance: number
  minutes: number
  indoor_start: boolean
  indoor_end: boolean
}

export interface RouteResult {
  reachable: boolean
  reason?: string
  route: string[]
  coordinates: { x: number; z: number }[]
  legs: RouteLeg[]
  minutes: number
  distance: number
  revision: number
  obstacle_aware?: boolean
  warnings?: string[]
}

let cachedManifest: NavigationManifest | null = null
let cachedRevision = -1

const ROUTE_CACHE_MAX = 256
const routeCache = new Map<string, RouteResult>()

function edgeKey(a: string, b: string): string {
  return a < b ? `${a}|${b}` : `${b}|${a}`
}

class MinHeap<T extends { cost: number }> {
  private items: T[] = []

  get size(): number {
    return this.items.length
  }

  push(item: T): void {
    const heap = this.items
    heap.push(item)
    let index = heap.length - 1
    while (index > 0) {
      const parent = (index - 1) >> 1
      if (heap[parent].cost <= heap[index].cost) break
      ;[heap[parent], heap[index]] = [heap[index], heap[parent]]
      index = parent
    }
  }

  pop(): T | undefined {
    const heap = this.items
    if (heap.length === 0) return undefined
    const top = heap[0]
    const last = heap.pop()!
    if (heap.length > 0) {
      heap[0] = last
      let index = 0
      for (;;) {
        const left = index * 2 + 1
        const right = left + 1
        let smallest = index
        if (left < heap.length && heap[left].cost < heap[smallest].cost) smallest = left
        if (right < heap.length && heap[right].cost < heap[smallest].cost) smallest = right
        if (smallest === index) break
        ;[heap[smallest], heap[index]] = [heap[index], heap[smallest]]
        index = smallest
      }
    }
    return top
  }
}

function _obstacleSignature(obstacles: NavObstacle[]): string {
  const hashState = obstacles.map(o => `${o.obstacle_id}:${o.kind}:${o.x}:${o.z}:${o.radius}:${JSON.stringify(o.details || {})}`).sort().join('|')
  let hash = 0
  for (let i = 0; i < hashState.length; i++) {
    hash = ((hash << 5) - hash + hashState.charCodeAt(i)) | 0
  }
  return (Math.abs(hash).toString(16) + '00000000').substring(0, 16)
}

function normalizeObstacle(o: any): NavObstacle {
  return {
    id: o.obstacle_id || o.id,
    obstacle_id: o.obstacle_id || o.id,
    x: parseFloat(o.x),
    z: parseFloat(o.z),
    kind: o.kind,
    radius: parseFloat(o.radius),
    description: o.description || '',
    active: o.active !== false,
    durable: !!o.durable,
    source: o.source ?? null,
    created_at: o.created_at ?? null,
    last_seen: parseFloat(o.last_seen || 0),
    expires_at: o.expires_at ?? null,
    details: o.details || {},
  }
}

function normalizeManifest(raw: any): NavigationManifest {
  const nodes: NavNode[] = (raw?.nodes || []).map((n: any) => ({
    node_id: String(n.node_id ?? n.id),
    x: parseFloat(n.x),
    z: parseFloat(n.z),
    kind: String(n.kind ?? 'junction'),
    destination_id: n.destination_id ?? null,
    indoor: Boolean(n.indoor ?? n.details?.indoor ?? false),
    region_key: String(n.region_key ?? ''),
  }))
  const edges: NavEdge[] = (raw?.edges || []).map((e: any) => ({
    edge_id: String(e.edge_id ?? e.id),
    from_node: String(e.from_node ?? e.from),
    to_node: String(e.to_node ?? e.to),
    distance: parseFloat(e.distance),
    feature: String(e.feature ?? 'street'),
    blocked: Boolean(e.blocked),
    block_reason: e.block_reason ?? null,
    region_key: String(e.region_key ?? ''),
  }))
  const doorEntrances: Record<string, string> = {}
  for (const node of nodes) {
    if (node.destination_id && (node.kind === 'door' || !(node.destination_id in doorEntrances))) {
      doorEntrances[node.destination_id] = node.node_id
    }
  }
  const entrances = raw?.entrances && Object.keys(raw.entrances).length > 0
    ? { ...raw.entrances }
    : doorEntrances
  return {
    revision: Number(raw?.revision ?? 0),
    fingerprint: String(raw?.fingerprint ?? ''),
    node_count: Number(raw?.node_count ?? nodes.length),
    edge_count: Number(raw?.edge_count ?? edges.length),
    blocked_edge_count: Number(raw?.blocked_edge_count ?? edges.filter(e => e.blocked).length),
    generated_day: Number(raw?.generated_day ?? 0),
    nodes,
    edges,
    entrances,
    obstacles: (raw?.obstacles || []).map(normalizeObstacle),
  }
}

export async function fetchNavigationManifest(): Promise<NavigationManifest> {
  const raw = await api<any>('/api/navigation/graph?include_geometry=true')
  const result = normalizeManifest(raw)
  cachedManifest = result
  cachedRevision = result.revision
  return result
}

export async function getManifest(forceRefresh: boolean = false): Promise<NavigationManifest | null> {
  try {
    if (forceRefresh) {
      cachedManifest = null
      cachedRevision = -1
    }
    if (!cachedManifest) {
      const raw = await api<any>('/api/navigation/graph?include_geometry=true')
      const result = normalizeManifest(raw)
      cachedManifest = result
      cachedRevision = result.revision
    }
    return cachedManifest
  } catch {
    if (cachedManifest) return cachedManifest
    return null
  }
}

export async function planRoute(
  from: CityPoint,
  destinationId: string,
  options: { mode?: 'walk' | 'drive'; snapDistance?: number } = {},
): Promise<RouteResult> {
  const { mode = 'walk', snapDistance = 20 } = options
  try {
    const manifest = await getManifest()
    if (!manifest || manifest.nodes.length === 0) {
      return fallbackRoute(from, destinationId, mode, snapDistance, 0, ['navigation-graph-unavailable'])
    }
    return planRouteOnManifest(from, destinationId, manifest, mode, snapDistance)
  } catch {
    return fallbackRoute(from, destinationId, mode, snapDistance, 0, ['navigation-request-failed'])
  }
}

export function planRouteOnManifest(
  from: CityPoint,
  destinationId: string,
  manifest: NavigationManifest,
  mode: 'walk' | 'drive',
  snapDistance: number,
): RouteResult {
  const nodes: Record<string, NavNode> = {}
  for (const node of manifest.nodes) nodes[node.node_id] = node

  const startKey = resolveStart(from, nodes, snapDistance)
  const goalKey = resolveGoal(destinationId, nodes, manifest.entrances)

  if (!startKey || !goalKey || !nodes[startKey] || !nodes[goalKey]) {
    return fallbackRoute(
      from, destinationId, mode, snapDistance,
      manifest.obstacles.filter(o => o.active).length,
      ['endpoint-snap-failed'],
    )
  }

  const speed = mode === 'drive' ? 600.0 : 72.0
  const penalty = (edge: NavEdge): number => {
    if (edge.feature === 'door' || edge.feature === 'crosswalk') return 0.3
    if (edge.feature === 'elevator') return 2.0
    return 0.0
  }
  const edgeMinutes = (edge: NavEdge): number => edge.distance / speed + penalty(edge)

  const adjacency = new Map<string, NavEdge[]>()
  const edgeBetween = new Map<string, NavEdge>()
  for (const edge of manifest.edges) {
    if (edge.blocked) continue
    if (!nodes[edge.from_node] || !nodes[edge.to_node]) continue
    if (!adjacency.has(edge.from_node)) adjacency.set(edge.from_node, [])
    if (!adjacency.has(edge.to_node)) adjacency.set(edge.to_node, [])
    adjacency.get(edge.from_node)!.push(edge)
    adjacency.get(edge.to_node)!.push(edge)
    edgeBetween.set(edgeKey(edge.from_node, edge.to_node), edge)
    edgeBetween.set(edgeKey(edge.to_node, edge.from_node), edge)
  }

  const obstacleSignature = _obstacleSignature(manifest.obstacles)
  const blockedSignature = manifest.edges
    .filter(edge => edge.blocked)
    .map(edge => edge.edge_id)
    .sort()
    .join(',')
  const cacheKey = [
    manifest.revision, manifest.fingerprint, mode, startKey, goalKey, blockedSignature, obstacleSignature,
  ].join('|')
  const cached = routeCache.get(cacheKey)
  if (cached) return cached

  const startNode = nodes[startKey]
  const startSnap = Math.hypot(startNode.x - from.x, startNode.z - from.z)

  const dist: Record<string, number> = { [startKey]: 0 }
  const previous: Record<string, { from: string; edge: NavEdge }> = {}
  const heap = new MinHeap<{ cost: number; id: string }>()
  heap.push({ cost: 0, id: startKey })
  const settled = new Set<string>()

  let reached = false
  while (heap.size > 0) {
    const current = heap.pop()!
    if (settled.has(current.id)) continue
    settled.add(current.id)
    if (current.id === goalKey) {
      reached = true
      break
    }
    for (const edge of adjacency.get(current.id) || []) {
      const nextId = edge.from_node === current.id ? edge.to_node : edge.from_node
      if (settled.has(nextId)) continue
      const candidate = current.cost + edgeMinutes(edge)
      if (candidate < (dist[nextId] ?? Number.POSITIVE_INFINITY)) {
        dist[nextId] = candidate
        previous[nextId] = { from: current.id, edge }
        heap.push({ cost: candidate, id: nextId })
      }
    }
  }

  if (!reached) {
    const activeObstacleCount = manifest.obstacles.filter(o => o.active).length
    if (activeObstacleCount > 0) {
      return {
        reachable: false, reason: 'no-route-on-authoritative-graph-obstacles-present',
        route: [], coordinates: [], legs: [],
        minutes: 0, distance: 0, revision: manifest.revision,
        obstacle_aware: false,
        warnings: ['authoritative-graph-no-route-obstacles-present',
          ` ${activeObstacleCount} active obstacle(s) block all paths`],
      }
    }
    return fallbackRoute(
      from, destinationId, mode, snapDistance,
      activeObstacleCount,
      ['no-route-on-authoritative-graph'],
    )
  }

  const route: string[] = []
  let cursor = goalKey
  while (cursor !== startKey) {
    route.unshift(cursor)
    const step = previous[cursor]
    if (!step) break
    cursor = step.from
  }
  route.unshift(startKey)

  const legs: RouteLeg[] = []
  let edgeDistance = 0
  let edgeMinutesTotal = 0
  for (let i = 0; i < route.length - 1; i++) {
    const a = route[i]
    const b = route[i + 1]
    const edgeForward = edgeBetween.get(edgeKey(a, b))
    const edgeReverse = edgeBetween.get(edgeKey(b, a))
    const edge = edgeForward || edgeReverse
    if (!edge) continue
    edgeDistance += edge.distance
    edgeMinutesTotal += edgeMinutes(edge)
    legs.push({
      from: a,
      to: b,
      edge_id: edge.edge_id,
      feature: edge.feature,
      distance: Math.round(edge.distance * 10000) / 10000,
      minutes: Math.round(edgeMinutes(edge) * 10000) / 10000,
      indoor_start: nodes[a]?.indoor ?? false,
      indoor_end: nodes[b]?.indoor ?? false,
    })
  }

  const result: RouteResult = {
    reachable: true,
    route,
    coordinates: route.map(id => ({ x: nodes[id].x, z: nodes[id].z })),
    legs,
    minutes: Math.round((edgeMinutesTotal + startSnap / speed) * 10000) / 10000,
    distance: Math.round((edgeDistance + startSnap) * 10000) / 10000,
    revision: manifest.revision,
    obstacle_aware: true,
  }

  routeCache.set(cacheKey, result)
  if (routeCache.size > ROUTE_CACHE_MAX) {
    const oldest = routeCache.keys().next().value
    if (oldest !== undefined) routeCache.delete(oldest)
  }
  return result
}

function resolveStart(
  from: CityPoint,
  nodes: Record<string, NavNode>,
  snapDistance: number,
): string | null {
  let bestKey: string | null = null
  let bestDist = Number.POSITIVE_INFINITY
  for (const node of Object.values(nodes)) {
    const distance = Math.hypot(node.x - from.x, node.z - from.z)
    if (distance <= snapDistance && distance < bestDist) {
      bestDist = distance
      bestKey = node.node_id
    }
  }
  return bestKey
}

function resolveGoal(
  destinationId: string,
  nodes: Record<string, NavNode>,
  entrances: Record<string, string>,
): string | null {
  const doorId = entrances[destinationId]
  if (doorId && nodes[doorId]) return doorId
  let doorMatch: string | null = null
  let anyMatch: string | null = null
  for (const node of Object.values(nodes)) {
    if (node.destination_id !== destinationId) continue
    if (node.kind === 'door' && !doorMatch) doorMatch = node.node_id
    if (!anyMatch) anyMatch = node.node_id
  }
  return doorMatch ?? anyMatch
}

function fallbackRoute(
  from: CityPoint,
  destinationId: string,
  mode: 'walk' | 'drive',
  snapDistance: number,
  activeObstacles = 0,
  warnings: string[] = [],
): RouteResult {
  const plan = laneCityNetwork()
  const guide = nextCityWaypoint(from, destinationId, plan)
  if (!guide) {
    return {
      reachable: false, reason: 'no-route', route: [], coordinates: [], legs: [],
      minutes: 0, distance: 0, revision: 0,
      warnings: [...warnings, 'local-fallback-no-route'],
    }
  }
  const path = planCityPath(from, destinationId, plan).map(point => ({ x: point.x, z: point.z }))
  const speed = mode === 'drive' ? 600.0 : 72.0
  const segmentDistance = (i: number): number => {
    const previous = i === 0 ? from : path[i - 1]
    return Math.hypot(path[i].x - previous.x, path[i].z - previous.z)
  }
  const distance = path.reduce((sum, _point, i) => sum + segmentDistance(i), 0)

  const result: RouteResult = {
    reachable: true,
    route: path.map(p => `${p.x.toFixed(1)},${p.z.toFixed(1)}`),
    coordinates: path.map(p => ({ x: p.x, z: p.z })),
    legs: path.map((_p, i) => {
      const legDistance = segmentDistance(i)
      return {
        from: i === 0 ? `${from.x},${from.z}` : `${path[i - 1].x},${path[i - 1].z}`,
        to: `${path[i].x},${path[i].z}`,
        edge_id: `fallback:${i}`,
        feature: 'street',
        distance: Math.round(legDistance * 10000) / 10000,
        minutes: Math.round((legDistance / speed) * 10000) / 10000,
        indoor_start: false,
        indoor_end: false,
      }
    }),
    minutes: Math.round((distance / speed) * 10000) / 10000,
    distance: Math.round(distance * 10000) / 10000,
    revision: 0,
    obstacle_aware: false,
    warnings: activeObstacles > 0
      ? [...warnings, `local-fallback-ignores-${activeObstacles}-active-obstacles`]
      : warnings,
  }
  void snapDistance
  return result
}
