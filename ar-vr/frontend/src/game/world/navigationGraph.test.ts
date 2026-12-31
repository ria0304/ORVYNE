import { describe, expect, it } from 'vitest'
import {
  planRouteOnManifest,
  type NavigationManifest,
  type NavNode,
  type NavEdge,
} from './navigationGraph'

const STEP = 24

function buildManifest(): NavigationManifest {
  const nodes: NavNode[] = []
  const edges: NavEdge[] = []

  for (let gx = 0; gx < 3; gx++) {
    for (let gz = 0; gz < 3; gz++) {
      nodes.push({
        node_id: `grid:${gx},${gz}`,
        x: gx * STEP,
        z: gz * STEP,
        kind: 'junction',
        destination_id: null,
        indoor: false,
        region_key: 'region:0,0',
      })
    }
  }

  for (let gz = 0; gz < 3; gz++) {
    for (let gx = 0; gx < 2; gx++) {
      edges.push({
        edge_id: `h:${gx},${gz}`,
        from_node: `grid:${gx},${gz}`,
        to_node: `grid:${gx + 1},${gz}`,
        distance: STEP,
        feature: 'street',
        blocked: false,
        block_reason: null,
        region_key: 'region:0,0',
      })
    }
  }
  for (let gx = 0; gx < 3; gx++) {
    for (let gz = 0; gz < 2; gz++) {
      edges.push({
        edge_id: `v:${gx},${gz}`,
        from_node: `grid:${gx},${gz}`,
        to_node: `grid:${gx},${gz + 1}`,
        distance: STEP,
        feature: 'street',
        blocked: false,
        block_reason: null,
        region_key: 'region:0,0',
      })
    }
  }

  const doors: Record<string, { x: number; z: number; grid: string }> = {
    a: { x: -8, z: -8, grid: 'grid:0,0' },
    b: { x: 56, z: -8, grid: 'grid:2,0' },
    c: { x: -8, z: 56, grid: 'grid:0,2' },
    d: { x: 56, z: 56, grid: 'grid:2,2' },
  }
  const entrances: Record<string, string> = {}
  for (const [id, door] of Object.entries(doors)) {
    const doorId = `door:${id}`
    entrances[id] = doorId
    nodes.push({
      node_id: doorId,
      x: door.x,
      z: door.z,
      kind: 'door',
      destination_id: id,
      indoor: true,
      region_key: 'region:0,0',
    })
    edges.push({
      edge_id: `door-edge:${id}`,
      from_node: door.grid,
      to_node: doorId,
      distance: 12,
      feature: 'door',
      blocked: false,
      block_reason: null,
      region_key: 'region:0,0',
    })
  }

  return {
    revision: 7,
    fingerprint: 'test',
    node_count: nodes.length,
    edge_count: edges.length,
    blocked_edge_count: 0,
    generated_day: 1,
    nodes,
    edges,
    entrances,
    obstacles: [],
  }
}

describe('planRouteOnManifest reverse-edge correctness', () => {
  const manifest = buildManifest()
  const ids = ['a', 'b', 'c', 'd']

  it('routes every destination pair in both directions with directional legs', () => {
    for (const start of ids) {
      for (const goal of ids) {
        if (start === goal) continue
        const startNode = manifest.nodes.find(n => n.node_id === `door:${start}`)!
        const result = planRouteOnManifest(
          { x: startNode.x, z: startNode.z },
          goal,
          manifest,
          'walk',
          20,
        )
        expect(result.reachable, `${start}->${goal}: ${result.reason}`).toBe(true)
        expect(result.revision).toBe(7)
        expect(result.route[0]).toBe(`door:${start}`)
        expect(result.route[result.route.length - 1]).toBe(`door:${goal}`)
        expect(result.legs.length).toBe(result.route.length - 1)
        for (let i = 0; i < result.legs.length; i++) {
          expect(result.legs[i].from).toBe(result.route[i])
          expect(result.legs[i].to).toBe(result.route[i + 1])
        }
        expect(result.distance).toBeGreaterThan(0)
      }
    }
  })

  it('traverses stored edges in reverse orientation (c -> a goes -z)', () => {
    const c = manifest.nodes.find(n => n.node_id === 'door:c')!
    const result = planRouteOnManifest({ x: c.x, z: c.z }, 'a', manifest, 'walk', 20)
    expect(result.reachable).toBe(true)
    const verticalReverseLeg = result.legs.find(
      leg => leg.from === 'grid:0,1' && leg.to === 'grid:0,0',
    )
    expect(verticalReverseLeg).toBeDefined()
  })

  it('produces symmetric distances in both directions', () => {
    const a = manifest.nodes.find(n => n.node_id === 'door:a')!
    const d = manifest.nodes.find(n => n.node_id === 'door:d')!
    const forward = planRouteOnManifest({ x: a.x, z: a.z }, 'd', manifest, 'walk', 20)
    const reverse = planRouteOnManifest({ x: d.x, z: d.z }, 'a', manifest, 'walk', 20)
    expect(forward.reachable && reverse.reachable).toBe(true)
    expect(Math.abs(forward.distance - reverse.distance)).toBeLessThan(0.01)
  })

  it('does not use a blocked edge and reroutes around it', () => {
    const blockedManifest: NavigationManifest = {
      ...manifest,
      edges: manifest.edges.map(e =>
        e.edge_id === 'h:0,0' ? { ...e, blocked: true } : e,
      ),
      blocked_edge_count: 1,
    }
    const a = blockedManifest.nodes.find(n => n.node_id === 'door:a')!
    const result = planRouteOnManifest({ x: a.x, z: a.z }, 'b', blockedManifest, 'walk', 20)
    expect(result.reachable).toBe(true)
    expect(result.legs.some(leg => leg.edge_id === 'h:0,0')).toBe(false)
  })

  it('returns an unreachable result (not a throw) when the goal is unknown', () => {
    const a = manifest.nodes.find(n => n.node_id === 'door:a')!
    const result = planRouteOnManifest({ x: a.x, z: a.z }, 'does-not-exist', manifest, 'walk', 20)
    expect(result.reachable).toBe(false)
  })
})
