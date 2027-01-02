import { describe, expect, it } from 'vitest'
import { WaypointBeacon } from './waypointBeacon'

describe('WaypointBeacon', () => {
  it('is hidden without a target or outside play, and shown en route', () => {
    const beacon = new WaypointBeacon()
    beacon.update(true, null, { x: 0, z: 0 }, 0)
    expect(beacon.group.visible).toBe(false)
    beacon.update(false, { x: 5, z: 5 }, { x: 0, z: 0 }, 0)
    expect(beacon.group.visible).toBe(false)
    beacon.update(true, { x: 5, z: 5 }, { x: 0, z: 0 }, 1)
    expect(beacon.group.visible).toBe(true)
    expect(beacon.group.position.x).toBeCloseTo(5)
    beacon.dispose()
  })

  it('hides once the player is standing basically on the target', () => {
    const beacon = new WaypointBeacon()
    beacon.update(true, { x: 1, z: 1 }, { x: 1.5, z: 1.2 }, 2)
    expect(beacon.group.visible).toBe(false)
    beacon.dispose()
  })
})
