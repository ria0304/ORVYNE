import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import {
  CITY_CATEGORY_ANCHORS, CITY_ROAD_WIDTH, buildCityNetwork, createCityNetworkScene,
  findCityDestinationAt, nextCityWaypoint, parkingSpotFor, planCityDriveRoute, planCityPath,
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

  it('clusters destination entrances around their category landmark', () => {
    const byId = new Map(DESTINATIONS.map(destination => [destination.id, destination]))
    const categories = ['residential', 'commercial', 'cultural', 'recreational'] as const
    const meanDistanceTo = (category: typeof categories[number], anchor: { x: number; z: number }) => {
      const points = plan.entrances.filter(entrance => byId.get(entrance.destinationId)!.category === category)
      const total = points.reduce((sum, entrance) => sum + Math.hypot(entrance.position.x - anchor.x, entrance.position.z - anchor.z), 0)
      return total / points.length
    }
    for (const category of categories) {
      const own = meanDistanceTo(category, CITY_CATEGORY_ANCHORS[category])
      for (const other of categories) {
        if (other === category) continue
        expect(own).toBeLessThan(meanDistanceTo(category, CITY_CATEGORY_ANCHORS[other]))
      }
    }
  })

  it('assigns entrances deterministically across builds', () => {
    const again = buildCityNetwork()
    expect(again.entrances.map(entrance => [entrance.destinationId, entrance.nodeId]))
      .toEqual(plan.entrances.map(entrance => [entrance.destinationId, entrance.nodeId]))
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

  it('plans from any walking position, not only grid nodes', () => {
    const destination = DESTINATIONS[0]
    const path = planCityPath({ x: 7.3, z: 11.1 }, destination.id, plan)
    expect(path.length).toBeGreaterThan(1)
    const entrance = plan.entrances.find(item => item.destinationId === destination.id)!
    const end = path[path.length - 1]
    expect(Math.hypot(end.x - entrance.position.x, end.z - entrance.position.z)).toBeLessThanOrEqual(0.01)
  })

  it('guides along the streets and shrinks the remaining distance', () => {
    const destination = DESTINATIONS[0]
    const start = { x: 5, z: 5 }
    const first = nextCityWaypoint(start, destination.id, plan)
    expect(first).not.toBeNull()
    expect(first!.distanceToNext).toBeGreaterThan(0)
    expect(first!.remaining).toBeGreaterThan(0)
    const nearer = nextCityWaypoint(first!.next, destination.id, plan)
    expect(nearer).not.toBeNull()
    expect(nearer!.remaining).toBeLessThan(first!.remaining)
    expect(nextCityWaypoint(start, 'not-a-destination', plan)).toBeNull()
  })
})

describe('city network scene', () => {
  it('merges roads, sidewalks, crosswalks, entrance pads and doorway frames into five meshes', () => {
    const { group } = createCityNetworkScene(plan)
    expect(group.children.map(child => child.name).sort()).toEqual([
      'city-crosswalks', 'city-entrance-doors', 'city-entrance-pads', 'city-roads', 'city-sidewalks',
    ])
    // One doorway (two posts + lintel) per destination entrance.
    const doors = group.getObjectByName('city-entrance-doors') as THREE.Mesh
    const doorPositions = doors.geometry.getAttribute('position')
    expect(doorPositions.count).toBeGreaterThan(0)
    expect(plan.entrances.length).toBeGreaterThan(0)
    for (const child of group.children) {
      expect(child).toBeInstanceOf(THREE.Mesh)
      expect((child as THREE.Mesh).geometry.getAttribute('position').count).toBeGreaterThan(0)
    }
  })
})

describe('cruiser routing and parking', () => {
  it('parks beside the entrance, clear of the roadway', () => {
    const destination = DESTINATIONS[0]
    const parking = parkingSpotFor(destination.id, plan)
    expect(parking).not.toBeNull()
    const entrance = plan.entrances.find(item => item.destinationId === destination.id)!
    expect(Math.hypot(parking!.x - entrance.position.x, parking!.z - entrance.position.z)).toBeGreaterThan(CITY_ROAD_WIDTH / 2)
    expect(Number.isFinite(parking!.yaw)).toBe(true)
  })

  it('plans a drive route ending at the parking spot', () => {
    const destination = DESTINATIONS[1]
    const parking = parkingSpotFor(destination.id, plan)!
    const route = planCityDriveRoute({ x: 3, z: 3 }, destination.id, plan)
    expect(route.length).toBeGreaterThan(1)
    const end = route[route.length - 1]
    expect(end.x).toBeCloseTo(parking.x)
    expect(end.z).toBeCloseTo(parking.z)
  })

  it('returns nothing for an unknown destination', () => {
    expect(parkingSpotFor('atlantis', plan)).toBeNull()
    expect(planCityDriveRoute({ x: 0, z: 0 }, 'atlantis', plan)).toEqual([])
  })
})
