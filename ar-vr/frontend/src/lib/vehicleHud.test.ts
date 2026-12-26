import { describe, expect, it } from 'vitest'
import { describeVehicleSpeed } from './vehicleHud'
import { VEHICLE_BOOST_SPEED, VEHICLE_MAX_SPEED } from './player'

describe('describeVehicleSpeed', () => {
  it('reads neutral at rest', () => {
    expect(describeVehicleSpeed(0)).toEqual({ kmh: 0, gear: 'N', fraction: 0, boost: false })
    expect(describeVehicleSpeed(0.02).gear).toBe('N')
  })
  it('converts m/s to km/h and shows drive', () => {
    const r = describeVehicleSpeed(10)
    expect(r.kmh).toBe(36)
    expect(r.gear).toBe('D')
    expect(r.boost).toBe(false)
  })
  it('shows reverse with a positive km/h figure', () => {
    const r = describeVehicleSpeed(-3.5)
    expect(r.gear).toBe('R')
    expect(r.kmh).toBe(13)
  })
  it('flags boost only above normal top speed and caps the gauge at 1', () => {
    expect(describeVehicleSpeed(VEHICLE_MAX_SPEED).boost).toBe(false)
    expect(describeVehicleSpeed(VEHICLE_BOOST_SPEED).boost).toBe(true)
    expect(describeVehicleSpeed(VEHICLE_BOOST_SPEED).fraction).toBe(1)
    expect(describeVehicleSpeed(999).fraction).toBe(1)
  })
  it('is safe against NaN and Infinity', () => {
    expect(describeVehicleSpeed(NaN)).toEqual({ kmh: 0, gear: 'N', fraction: 0, boost: false })
    expect(describeVehicleSpeed(Infinity)).toEqual({ kmh: 0, gear: 'N', fraction: 0, boost: false })
  })
})
