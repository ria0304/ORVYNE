import { describe, expect, it } from 'vitest'
import { auraStarsCount, createDistrict, districtSegmentIsClear, DISTRICT_VENUES, nearestVenue, planDistrictPath, venueIsInside } from './district'

describe('district & GTA HUD helpers', () => {
  it('finds the nearest district venue within range', () => {
    const hit = nearestVenue({ x: 0.5, z: -22.5 }, DISTRICT_VENUES, 5)
    expect(hit?.venue.id).toBe('artisan-plaza')
    expect(nearestVenue({ x: 0, z: 0 }, DISTRICT_VENUES, 5)).toBeNull()
  })

  it('treats the pavilion interior as inside and the doorway as outside', () => {
    const venue = DISTRICT_VENUES.find(item => item.id === 'tryon-studio')!
    expect(venueIsInside(venue, { x: venue.position.x, z: venue.position.z + 1.2 })).toBe(true)
    expect(venueIsInside(venue, { x: venue.position.x, z: venue.position.z + 2.2 })).toBe(false)
    expect(venueIsInside(venue, { x: venue.position.x + 4, z: venue.position.z })).toBe(false)
  })

  it('honours venue-specific interior bounds and rotation', () => {
    const shop = {
      ...DISTRICT_VENUES[0],
      position: { x: 10, z: 10 },
      interiorBounds: { halfWidth: 4, halfDepth: 1.5 },
      rotation: Math.PI / 2,
    }
    // Local x runs along world -z after a quarter turn: 3 m along it is inside.
    expect(venueIsInside(shop, { x: 10, z: 7 })).toBe(true)
    // 3 m along world +x is local depth and exceeds the shallow half-depth.
    expect(venueIsInside(shop, { x: 13, z: 10 })).toBe(false)
    expect(venueIsInside(shop, { x: 10, z: 5.6 })).toBe(false)
  })

  it('builds a dressed interior for every street venue', () => {
    const district = createDistrict()
    try {
      for (const venue of district.venues) {
        const interior = district.group.getObjectByName(`interior:${venue.id}`)
        expect(interior, `${venue.id} interior`).toBeDefined()
        expect(interior!.children.length).toBeGreaterThan(4)
      }
    } finally {
      district.dispose()
    }
  })

  it('computes 1 to 5 Aura stars from harmony, outfit, and level', () => {
    expect(auraStarsCount({ homeHarmonyAvg: 0, equippedCount: 0, globalLevel: 1 })).toBe(1)
    expect(auraStarsCount({ homeHarmonyAvg: 65, equippedCount: 2, globalLevel: 3 })).toBe(5)
  })

  it('builds validated outdoor routes to district venue entrances', () => {
    const district = createDistrict()
    try {
      expect(district.navigation.reachableVenues).toEqual(DISTRICT_VENUES.map(venue => venue.id))
      expect(DISTRICT_VENUES.some(v => /wya/i.test(v.id) || /wya/i.test(v.label))).toBe(false)
      const entry = district.navigation.nodes.find(node => node.id === district.navigation.entryId)!
      for (const venue of district.venues) {
        const approach = district.navigation.nodes.find(node => node.id === `venue:${venue.id}:approach`)!
        const threshold = district.navigation.nodes.find(node => node.id === `venue:${venue.id}:threshold`)!
        const interior = district.navigation.nodes.find(node => node.id === venue.id)!
        const route = planDistrictPath(entry.position, venue.id, district.navigation)
        expect(route.length).toBeGreaterThan(3)
        expect(route[route.length - 1].x).toBeCloseTo(interior.position.x)
        expect(route[route.length - 1].z).toBeCloseTo(interior.position.z)
        expect(districtSegmentIsClear(approach.position, threshold.position, district.navigationColliders)).toBe(true)
        expect(districtSegmentIsClear(threshold.position, interior.position, district.navigationColliders)).toBe(true)
      }
      for (const edge of district.navigation.edges) {
        const from = district.navigation.nodes.find(node => node.id === edge.from)!
        const to = district.navigation.nodes.find(node => node.id === edge.to)!
        const points = [from.position, ...edge.waypoints, to.position]
        expect(points.every(point => Math.abs(point.y) < 0.001)).toBe(true)
        for (let i = 1; i < points.length; i++) expect(districtSegmentIsClear(points[i - 1], points[i], district.navigationColliders)).toBe(true)
      }
      expect(planDistrictPath({ x: 999, z: 999 }, 'velaris-atelier', district.navigation)).toEqual([])
      expect(planDistrictPath(entry.position, 'missing-venue', district.navigation)).toEqual([])
      const target = district.navigation.nodes.find(node => node.id === 'velaris-atelier')!
      const blockedGraph = {
        ...district.navigation,
        nodes: [entry, target],
        reachableVenues: ['velaris-atelier' as 'velaris-atelier'],
        edges: [{ id: 'invalid-through-wall', from: entry.id, to: target.id, cost: 1, waypoints: [target.position] }],
        obstacles: [...district.navigation.obstacles, {
          ax: (entry.position.x + target.position.x) / 2, az: (entry.position.z + target.position.z) / 2,
          bx: (entry.position.x + target.position.x) / 2, bz: (entry.position.z + target.position.z) / 2, r: 1,
        }],
      }
      expect(planDistrictPath(entry.position, target.id, blockedGraph)).toEqual([])
    } finally {
      district.dispose()
    }
  })
})
