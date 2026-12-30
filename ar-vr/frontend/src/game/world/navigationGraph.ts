import { api } from '../../lib/api'
import {
  buildCityNetwork, nextCityWaypoint, planCityPath,
  type CityNetworkPlan, type CityPoint, type CityRouteGuide,
  type CityRoute,
} from '../../lib/cityNetwork'
import { DESTINATION_SITES } from './destinations'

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

export interface RouteResult {
  reachable: boolean
  reason?: string
  route: string[]
  coordinates: { x: number; z: number }[]
  legs: {
    from: string
    to: string
    edge_id: string
    feature: string
    distance: number
    minutes: number
    indoor_start: boolean
    indoor_end: boolean
  }[]
  minutes: number
  distance: number
  revision: number
}

let cachedManifest: NavigationManifest | null = null
let cachedRevision = -1

/** Fetch the authoritative navigation graph from the backend gateway. */
export async function fetchNavigationManifest(): Promise<NavigationManifest> {
  const result = await api<NavigationManifest>('/api/navigation/graph')
  // Map backend obstacle payload to frontend NavObstacle shape
  result.obstacles = (result.obstacles || []).map((o: any) => ({
    id: o.obstacle_id || o.id,
    obstacle_id: o.obstacle_id,
    x: parseFloat(o.x),
    z: parseFloat(o.z),
    kind: o.kind,
    radius: parseFloat(o.radius),
    description: o.description || '',
    active: o.active,
    durable: o.durable,
    source: o.source ?? null,
    created_at: o.created_at,
    last_seen: parseFloat(o.last_seen || 0),
    expires_at: o.expires_at,
    details: o.details || {},
  }))
  cachedManifest = result
  cachedRevision = result.revision
  return result
}

/** Get the current cached manifest, fetching fresh if stale or unavailable. */
export async function getManifest(): Promise<NavigationManifest | null> {
  try {
    return await fetchNavigationManifest()
  } catch {
    if (cachedManifest) return cachedManifest
    return null
  }
}

/** A* route planning on the fetched backend graph, with fallback to local city network. */
export async function planRoute(
  from: CityPoint,
  destinationId: string,
  options: { mode?: 'walk' | 'drive'; snapDistance?: number } = {},
): Promise<RouteResult> {
  const { mode = 'walk', snapDistance = 20 } = options

  try {
    const manifest = await getManifest()
    return planRouteOnManifest(from, destinationId, manifest, mode, snapDistance)
  } catch {
    return fallbackRoute(from, destinationId, mode, snapDistance)
  }
}

function planRouteOnManifest(
  from: CityPoint,
  destinationId: string,
  manifest: NavigationManifest,
  mode: 'walk' | 'drive',
  snapDistance: number,
): RouteResult {
  const nodes: Record<string, NavNode> = {}
  manifest.nodes.forEach(n => {
    nodes[n.node_id] = n
  })

  const obstacles: NavObstacle[] = manifest.obstacles || []

  const edgeBlockedCache: Record<string, boolean> = {}
  manifest.edges.forEach(e => {
    edgeBlockedCache[e.edge_id] = e.blocked
  })

  const startKey = _resolveStart(from, nodes, manifest.entrances, snapDistance)
  const goalKey = _resolveGoal(destinationId, nodes, manifest.entrances, snapDistance)

  if (!startKey || !goalKey) {
    return fallbackRoute(from, destinationId, mode, snapDistance)
  }

  // A* search
  const startNode = nodes[startKey]
  const goalNode = nodes[goalKey]

  if (!startNode || !goalNode) {
    return fallbackRoute(from, destinationId, mode, snapDistance)
  }

  const speed = mode === 'drive' ? 600.0 : 72.0

  function edgePenalty(edge: NavEdge): number {
    if (edge.feature === 'door' || edge.feature === 'crosswalk') return 0.3
    if (edge.feature === 'elevator') return 2.0
    return 0.0
  }

  const openSet: Array<{ node_id: string; cost: number; path: string[] }> = []
  const visited: Set<string> = new Set()
  const best: Record<string, number> = {}

  openSet.push({ node_id: startNode.node_id, cost: 0, path: [startNode.node_id] })
  best[startNode.node_id] = 0

  while (openSet.length > 0) {
    openSet.sort((a, b) => a.cost - b.cost)
    const current = openSet.shift()!

    if (visited.has(current.node_id)) continue
    visited.add(current.node_id)

    if (current.node_id === goalNode.node_id) {
      // Reconstruct route
      const route: string[] = current.path
      const legs: RouteResult['legs'] = []
      let distance = 0.0

      for (let i = 0; i < route.length - 1; i++) {
        const pair = new Set([route[i], route[i + 1]])
        const edge = manifest.edges.find(
          e => (e.from_node === route[i] && e.to_node === route[i + 1]) ||
               (e.from_node === route[i + 1] && e.to_node === route[i])
        )
        if (edge && !edgeBlockedCache[edge.edge_id]) {
          distance += edge.distance
          legs.push({
            from: edge.from_node,
            to: edge.to_node,
            edge_id: edge.edge_id,
            feature: edge.feature,
            distance: edge.distance,
            minutes: Math.round((edge.distance / speed + edgePenalty(edge)) * 10000) / 10000,
            indoor_start: edge.indoor_start !== undefined ? edge.indoor_start : nodes[edge.from_node].indoor,
            indoor_end: edge.indoor_end !== undefined ? edge.indoor_end : nodes[edge.to_node].indoor,
          })
        }
      }

      const coordinates = route.map(nodeId => nodes[nodeId] ? { x: nodes[nodeId].x, z: nodes[nodeId].z } : { x: 0, z: 0 })

      return {
        reachable: true,
        route,
        coordinates,
        legs,
        minutes: Math.round((current.cost + (best[route[0]] || 0) / speed) * 10000) / 10000,
        distance: Math.round(distance * 10000) / 10000,
        revision: manifest.revision,
      }
    }

    const neighbors: NavEdge[] = []
    manifest.edges.forEach(e => {
      if (e.from_node === current.node_id) neighbors.push(e)
      if (e.to_node === current.node_id) neighbors.push(e)
    })

    for (const edge of neighbors) {
      const nextNode = nodes[edge.to_node] || nodes[edge.from_node]
      if (!nextNode || visited.has(nextNode.node_id)) continue
      if (edgeBlockedCache[edge.edge_id]) continue

      const step = edge.distance / speed + edgePenalty(edge)
      const total = (best[current.node_id] || 0) + step

      if (!best[nextNode.node_id] || total < best[nextNode.node_id]) {
        best[nextNode.node_id] = total
        openSet.push({
          node_id: nextNode.node_id,
          cost: total,
          path: [...current.path, nextNode.node_id],
        })
      }
    }
  }

  return fallbackRoute(from, destinationId, mode, snapDistance)
}

function _resolveStart(
  from: CityPoint,
  nodes: Record<string, NavNode>,
  entrances: Record<string, string>,
  snapDistance: number,
): string | null {
  // Try direct node match
  for (const [key, node] of Object.entries(nodes)) {
    const dist = Math.hypot(node.x - from.x, node.z - from.z)
    if (dist <= snapDistance) return key
  }
  // Try entrance match
  for (const [destId, doorNodeId] of Object.entries(entrances)) {
    const node = nodes[doorNodeId]
    if (node) {
      const dist = Math.hypot(node.x - from.x, node.z - from.z)
      if (dist <= snapDistance) return doorNodeId
    }
  }
  // Snap to nearest junction
  let best: { key: string; dist: number } | null = null
  for (const [key, node] of Object.entries(nodes)) {
    if (node.kind !== 'junction') continue
    const dist = Math.hypot(node.x - from.x, node.z - from.z)
    if (!best || dist < best.dist) {
      best = { key, dist }
    }
  }
  return best ? best.key : null
}

function _resolveGoal(
  destinationId: string,
  nodes: Record<string, NavNode>,
  entrances: Record<string, string>,
  snapDistance: number,
): string | null {
  // Check if destination has an entrance node
  const doorNodeId = entrances[destinationId]
  if (doorNodeId && nodes[doorNodeId]) {
    const node = nodes[doorNodeId]
    const dist = Math.hypot(node.x - 0, node.z - 0) // placeholder - will be computed with actual position
    return doorNodeId
  }
  // Check for direct node match by destination_id
  for (const [key, node] of Object.entries(nodes)) {
    if (node.destination_id === destinationId) {
      const dist = Math.hypot(node.x - 0, node.z - 0) // placeholder
      return key
    }
  }
  // Fallback: find nearest destination entrance
  let best: { key: string; destId: string; dist: number } | null = null
  for (const [key, node] of Object.entries(nodes)) {
    if (node.kind === 'door' && node.destination_id === destinationId) {
      if (!best || node.x < (best.key as any).x) { // placeholder comparison
        best = { key: key, destId: node.destination_id || '', dist: 0 }
      }
    }
  }
  return best ? best.key : null
}

function fallbackRoute(
  from: CityPoint,
  destinationId: string,
  mode: 'walk' | 'drive',
  snapDistance: number,
): RouteResult {
  const plan = laneCityNetwork()
  const guide = nextCityWaypoint(from, destinationId, plan)
  if (!guide) {
    return { reachable: false, reason: 'no-route', route: [], coordinates: [], legs: [], minutes: 0, distance: 0, revision: 0 }
  }
  const path = planCityPath(from, destinationId, plan).map(point => ({ x: point.x, z: point.z }))
  const speed = mode === 'drive' ? 600.0 : 72.0
  const distance = path.reduce((sum, p, i, arr) => {
    if (i === 0) return sum
    const dx = p.x - arr[i - 1].x
    const dz = p.z - arr[i - 1].z
    return sum + Math.hypot(dx, dz)
  }, 0 as number)

  return {
    reachable: true,
    route: path.map(p => `${p.x.toFixed(1)},${p.z.toFixed(1)}`),
    coordinates: path.map(p => ({ x: p.x, z: p.z })),
    legs: path.map((p, i) => ({
      from: i === 0 ? `${from.x},${from.z}` : `${path[i - 1].x},${path[i - 1].z}`,
      to: `${p.x},${p.z}`,
      edge_id: `fallback:${i}`,
      feature: i === 0 ? 'street' : 'street',
      distance: Math.hypot(p.x - (i > 0 ? path[i - 1].x : from.x), p.z - (i > 0 ? path[i - 1].z : from.z)),
      minutes: Math.round((Math.hypot(p.x - (i > 0 ? path[i - 1].x : from.x), p.z - (i > 0 ? path[i - 1].z : from.z)) / speed) * 10000) / 10000,
      indoor_start: false,
      indoor_end: false,
    })),
    minutes: Math.round((distance / speed) * 10000) / 10000,
    distance: Math.round(distance * 10000) / 10000,
    revision: 0,
  }
}