import { describe, expect, it } from 'vitest'
import { isVenueStaff, venueNpcPlan, venueStaffedNow } from './venueNpcs'

describe('venueStaffedNow', () => {
  it('is staffed during opening hours only', () => {
    expect(venueStaffedNow(9)).toBe(true)
    expect(venueStaffedNow(12)).toBe(true)
    expect(venueStaffedNow(20.5)).toBe(true)
    expect(venueStaffedNow(21)).toBe(false)
    expect(venueStaffedNow(8.9)).toBe(false)
    expect(venueStaffedNow(0)).toBe(false)
    expect(venueStaffedNow(Number.NaN)).toBe(true)
  })
})

describe('venueNpcPlan', () => {
  it('staffs commercial venues with a shopkeeper, a cashier and a shopper', () => {
    const plan = venueNpcPlan('commercial', 12, 'Luxury Shopping Avenue')
    expect(plan.map(entry => entry.role)).toEqual(['shopkeeper', 'cashier', 'shopper'])
    expect(plan[0].stationed).toBe(true)
    expect(plan[1].stationed).toBe(true)
    expect(plan[2].stationed).toBe(false)
    expect(plan.every(entry => entry.staffedNow)).toBe(true)
    expect(plan[0].lines[0]).toContain('Welcome in')
  })

  it('closes the counter outside opening hours', () => {
    const plan = venueNpcPlan('commercial', 22, 'Luxury Shopping Avenue')
    expect(plan[0].staffedNow).toBe(false)
    expect(plan[0].lines[0]).toContain('closed')
    expect(plan[1].lines[0]).toContain('closed')
    expect(isVenueStaff(plan[0].role)).toBe(true)
  })

  it('gives cultural venues a guide and other categories plain visitors/residents', () => {
    expect(venueNpcPlan('cultural', 12, 'ORVYNE Museum').map(entry => entry.role)).toEqual(['guide', 'visitor', 'visitor'])
    expect(venueNpcPlan('residential', 12, 'Luxury Residential District').map(entry => entry.role)).toEqual(['resident', 'resident', 'visitor'])
    expect(venueNpcPlan('recreational', 12, 'ORVYNE Beach').map(entry => entry.role)).toEqual(['visitor', 'visitor', 'visitor'])
    expect(venueNpcPlan(undefined, 12, 'Somewhere')).toHaveLength(3)
  })

  it('keeps the established inhabitant names and gives everyone lines', () => {
    const plan = venueNpcPlan('commercial', 12, 'Luxury Shopping Avenue')
    expect(plan.map(entry => entry.name)).toEqual(['Aster', 'Bryn', 'Cato'])
    expect(plan.every(entry => entry.lines.length >= 2)).toBe(true)
  })
})
