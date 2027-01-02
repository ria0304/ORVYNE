import { describe, expect, it } from 'vitest'
import { isValidParking, nearestParking, parkingZoneAt, pedestrianAhead } from './parkingZones'

describe('parking zones', () => {
  it('recognises named bays before the street fallback', () => {
    expect(parkingZoneAt(3, -7)).toBe('cruiser-home')
    expect(parkingZoneAt(-50, 0)).toBe('lane-curb-west')
    expect(isValidParking(20, 0)).toBe(true)
  })

  it('keeps avenue parking in place on the seamless street network', () => {
    expect(parkingZoneAt(0, -80)).toBe('avenues')
    expect(isValidParking(0, -80)).toBe(true)
    expect(nearestParking(0, -80)).toEqual({ x: 0, z: -80 })
    expect(isValidParking(200, 200)).toBe(false)
  })

  it('snaps an invalid stop to the nearest valid zone edge', () => {
    const snapped = nearestParking(200, 200)
    expect(isValidParking(snapped.x, snapped.z)).toBe(true)
  })

  it('detects pedestrians only inside the corridor ahead', () => {
    const car = { x: 0, z: 0, yaw: 0 }
    expect(pedestrianAhead(car, [{ x: 0, z: -4 }])).toBe(true)
    expect(pedestrianAhead(car, [{ x: 0, z: 4 }])).toBe(false)
    expect(pedestrianAhead(car, [{ x: 5, z: -4 }])).toBe(false)
    expect(pedestrianAhead(car, [{ x: 0, z: -30 }])).toBe(false)
  })
})
