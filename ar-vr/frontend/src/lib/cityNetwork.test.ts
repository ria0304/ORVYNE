import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import {
  CITY_ROAD_WIDTH, buildCityNetwork, createCityNetworkScene,
  findCityDestinationAt, planCityPath,
} from './cityNetwork'
import { DESTINATIONS } from './worldDestinations'

const plan = buildCityNetwork()

describe('city street network plan', () => {
  it('builds grid nodes with home, plaza, city and mall anchors', () => {
    const byId = plan.nodeById
    expect(byId.get('grid:0,0')?.kind).toBe('home')
    expect(byId.get('grid:0,-48')?.kind).toBe('plaza')
    expect(byId.get('grid:0,48')?.kind).toBe('city')
    expect(byId.get('grid:48,48')?.kind).toBe('mall')
  })

  it('gives every catalogue destination a distinct entrance on the street grid', () => {
    expect(plan.entrances).toHaveLength(DESTINATIONS.length)
    const seen = new Set<string>()
    for (const entrance of plan.entrances) {
      expect(seen.has(entrance.nodeId)).toBe(false)
      seen.add(entrance.nodeId)
      expect(plan.nodeById.get(entrance.nodeId)?.kind).toBe('destination')
      expect(plan.nodeById.get(entrance.nodeId)?.destinationId).toBe(entrance.destinationId)
    }
  })

  it('builds roads along the grid, two sidewalks per segment and crosswalks at nodes', () => {
    expect(plan.segments.length).toBeGreaterThan(0)
    expect(plan.segments.every(segment => Math.abs(segment.length - Math.hypot(segment.b.x - segment.a.x, segment.b.z - segment.a.z)) < 1e-6)).toBe(true)
    for (const segment of plan.segments) {
      expect(plan.adjacency.get(segment.a.id)).toContain(segment.b.id)
      expect(plan.adjacency.get(segment.b.id)).toContain(segment.a.id)
    }
    expect(plan.crosswalks).toHaveLength(plan.nodes.length)
    expect(new Set(plan.crosswalks.map(crosswalk => crosswalk.id)).size).toBe(plan.nodes.length)
  })
})

describe('city navigation', () => {
  it('finds a walkable path to every destination entrance', () => {
    for (const destination of DESTINATIONS) {
      const path = planCityPath({ x: 0, z: 0 }, destination.id, plan)
      expect(path.length).toBeGreaterThan(1)
      const entrance = plan.entrances.find(item => item.destinationId === destination.id)!
      const end = path[path.length - 1]
      expect(Math.hypot(end.x - entrance.position.x, end.z - entrance.position.z)).toBeLessThanOrEqual(0.01)
    }
  })

  it('snap radius and proximity detection find the nearest destination', () => {
    const entrance = plan.entrances[0]
    expect(findCityDestinationAt({ x: entrance.position.x, z: entrance.position.z }, 1, plan)?.destinationId).toBe(entrance.destinationId)
    expect(findCityDestinationAt({ x: 500, z: 500 }, 5, plan)).toBeNull()
  })
})

describe('city network scene', () => {
  it('builds road, sidewalk, crosswalk and entrance objects', () => {
    const { group } = createCityNetworkScene(plan)
    const names = group.children.map(child => child.name)
    expect(names.filter(name => name.startsWith('road:')).length).toBe(plan.segments.length)
    expect(names.filter(name => name.startsWith('sidewalk:')).length).toBe(plan.segments.length * 2)
    expect(names.filter(name => name.startsWith('crosswalk:')).length).toBe(plan.crosswalks.length * 2)
    expect(names.filter(name => name.startsWith('entrance:')).length).toBe(plan.entrances.length)
  })

  it('road widths match the design constants', () => {
    const { group } = createCityNetworkScene(plan)
    const road = group.children.find(child => child.name.startsWith('road:')) as THREE.Mesh
    expect((road.geometry as THREE.BoxGeometry).parameters.depth).toBe(CITY_ROAD_WIDTH)
  })
})
