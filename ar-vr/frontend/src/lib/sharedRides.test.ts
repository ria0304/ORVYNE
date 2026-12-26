import { describe, expect, it } from 'vitest'
import {
  isAboard, isVehicleFull, normalizeFleetId, seatSlotLabel, seatSlots,
  shortUserId, vehicleActionLabel, vehicleStatusLabel,
} from './sharedRides'

describe('shared rides seat model', () => {
  const shared = {
    vehicle_id: 'cafe-shuttle',
    driver_user_id: 'alice-user-id',
    role: 'passenger' as const,
    parked: false,
    capacity: 4,
    occupant_count: 2,
    seats: { 'alice-user-id': 0, 'bob-user-id': 1 },
  }

  it('normalizes fleet ids like the gateway', () => {
    expect(normalizeFleetId('  Plaza Bus!! ')).toBe('plazabus')
    expect(normalizeFleetId('cafe-shuttle_2')).toBe('cafe-shuttle_2')
    expect(normalizeFleetId('')).toBe('')
    expect(normalizeFleetId('x'.repeat(90))).toHaveLength(64)
  })

  it('builds ordered driver/passenger/open seat slots', () => {
    expect(seatSlots(shared)).toEqual([
      { seat: 0, user_id: 'alice-user-id', role: 'driver' },
      { seat: 1, user_id: 'bob-user-id', role: 'passenger' },
      { seat: 2, user_id: null, role: 'empty' },
      { seat: 3, user_id: null, role: 'empty' },
    ])
  })

  it('falls back to the driver when no seat map is present and ignores duplicate seats', () => {
    const slots = seatSlots({
      driver_user_id: 'driver-1', capacity: 2, seats: { 'rider-1': 1, 'rider-2': 1, 'rider-3': 9 },
    })
    expect(slots[0]).toEqual({ seat: 0, user_id: 'driver-1', role: 'driver' })
    expect(slots[1]).toEqual({ seat: 1, user_id: 'rider-1', role: 'passenger' })
  })

  it('labels boarding actions from the server-personalised role', () => {
    expect(vehicleActionLabel({ ...shared, role: 'driver' })).toBe('Step out and hand over wheel')
    expect(vehicleActionLabel(shared)).toBe('Leave seat')
    expect(vehicleActionLabel({ ...shared, role: null, parked: true, driver_user_id: null, seats: {}, occupant_count: 0 }))
      .toBe('Take the wheel')
    expect(vehicleActionLabel({ ...shared, role: null })).toBe('Take a passenger seat')
    expect(vehicleActionLabel({ ...shared, role: null, occupant_count: 4 })).toBe('Vehicle full')
  })

  it('reports aboard/full and readable labels', () => {
    expect(isAboard(shared)).toBe(true)
    expect(isAboard({ ...shared, role: null })).toBe(false)
    expect(isVehicleFull({ ...shared, occupant_count: 4 })).toBe(true)
    expect(isVehicleFull(shared)).toBe(false)
    expect(shortUserId('alice-user-id')).toBe('alice-user…')
    expect(shortUserId('short')).toBe('short')
    expect(seatSlotLabel({ seat: 0, user_id: 'alice-user-id', role: 'driver' })).toContain('Driver seat')
    expect(seatSlotLabel({ seat: 2, user_id: null, role: 'empty' })).toBe('Passenger seat 2 · open')
    expect(vehicleStatusLabel(shared)).toContain('2/4 seats')
    expect(vehicleStatusLabel(shared)).toContain('riding passenger')
  })
})
