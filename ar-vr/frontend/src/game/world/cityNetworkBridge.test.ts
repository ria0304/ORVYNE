import { describe, expect, it, beforeAll, afterAll } from 'vitest'
import { cityRouteTo, laneCityNetwork, primeNavigationGraph } from './cityNetworkBridge'
import { DESTINATION_SITES } from './destinations'
import { findCityDestinationAt } from '../../lib/cityNetwork'

describe('city network bridge (active Lane path)', () => {
  beforeAll(async () => {
    await primeNavigationGraph()
  })

  it('pins every active destination entrance at its physical Lane door', () => {
    const plan = laneCityNetwork()
    expect(plan.entrances).toHaveLength(DESTINATION_SITES.length)
    for (const site of DESTINATION_SITES) {
      const entrance = plan.entrances.find(e => e.destinationId === site.destinationId)
      expect(entrance?.position.x).toBeCloseTo(site.entrance.x, 5)
      expect(entrance?.position.z).toBeCloseTo(site.entrance.z, 5)
    }
  })

  it('routes from the home spawn to every door and ends at the exact entrance', async () => {
    for (const site of DESTINATION_SITES) {
      const route = await cityRouteTo({ x: 0, z: 9 }, site.destinationId)
      expect(route, site.destinationId).not.toBeNull()
      const last = route!.path[route!.path.length - 1]
      expect(Math.hypot(last.x - site.entrance.x, last.z - site.entrance.z), site.destinationId).toBeLessThan(0.05)
      expect(route!.guide.remaining, site.destinationId).toBeGreaterThan(0)
      expect(route!.path.length, site.destinationId).toBeGreaterThan(1)
    }
  })

  it('finds the destination when standing at its door', () => {
    const plan = laneCityNetwork()
    const site = DESTINATION_SITES.find(s => s.destinationId === 'orvyne-museum') ?? DESTINATION_SITES[0]
    const found = findCityDestinationAt({ x: site.entrance.x, z: site.entrance.z }, 5, plan)
    expect(found?.destinationId).toBe(site.destinationId)
  })

  it('returns null for unknown destinations', async () => {
    const route = await cityRouteTo({ x: 0, z: 9 }, 'no-such-place')
    expect(route).toBeNull()
  })
})