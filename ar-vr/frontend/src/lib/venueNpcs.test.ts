import { describe, expect, it } from 'vitest'
import { isVenueStaff, venueNpcLine, venueNpcPlan, venueSocialExchange, venueStaffedNow } from './venueNpcs'
import { WORLD_INHABITANTS, inhabitantById, venueInhabitants } from './worldInhabitants'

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

describe('world inhabitants', () => {
  it('share stable gateway identities', () => {
    expect(WORLD_INHABITANTS).toHaveLength(7)
    expect(inhabitantById('juno')?.role).toBe('shop_keeper')
    expect(inhabitantById('sora')?.role).toBe('shop_assistant')
    expect(inhabitantById('missing')).toBeUndefined()
    expect(new Set(WORLD_INHABITANTS.map(inhabitant => inhabitant.npcId)).size).toBe(WORLD_INHABITANTS.length)
  })

  it('gives each venue a stable, distinct roster', () => {
    const first = venueInhabitants('luxury-shopping-avenue', 'commercial').map(entry => entry.npcId)
    const again = venueInhabitants('luxury-shopping-avenue', 'commercial').map(entry => entry.npcId)
    expect(again).toEqual(first)
    expect(new Set(first).size).toBe(3)
    const other = venueInhabitants('orvyne-museum', 'cultural').map(entry => entry.npcId)
    expect(new Set(other).size).toBe(3)
  })
})

describe('venueNpcPlan', () => {
  it('staffs commercial venues with the persistent shopkeeper, assistant and shopper', () => {
    const plan = venueNpcPlan('commercial', 12, 'Luxury Shopping Avenue', 'luxury-shopping-avenue')
    expect(plan.map(entry => entry.role)).toEqual(['shopkeeper', 'cashier', 'shopper'])
    expect(plan.map(entry => entry.npcId)).toEqual(['juno', 'sora', 'theo'])
    expect(plan[0].stationed).toBe(true)
    expect(plan[1].stationed).toBe(true)
    expect(plan[2].stationed).toBe(false)
    expect(plan.every(entry => entry.staffedNow)).toBe(true)
    expect(plan[0].lines[0]).toContain('Welcome in')
    expect(plan[0].catalogueRole).toBe('shop_keeper')
  })

  it('closes the counter outside opening hours', () => {
    const plan = venueNpcPlan('commercial', 22, 'Luxury Shopping Avenue', 'luxury-shopping-avenue')
    expect(plan[0].staffedNow).toBe(false)
    expect(plan[0].lines[0]).toContain('closed')
    expect(plan[1].lines[0]).toContain('closed')
    expect(isVenueStaff(plan[0].role)).toBe(true)
    // Off duty: nobody holds a post after closing.
    expect(plan.every(entry => !entry.stationed)).toBe(true)
  })

  it('remembers familiarity: strangers, regulars and friends get different lines', () => {
    const shopkeeper = venueNpcPlan('commercial', 12, 'Luxury Shopping Avenue', 'luxury-shopping-avenue')[0]
    expect(venueNpcLine(shopkeeper, 0)).toContain('Welcome in')
    expect(venueNpcLine(shopkeeper, 1)).toContain('Back again')
    expect(venueNpcLine(shopkeeper, 5)).toContain('Good to see you again')
    // Seed rotates the stranger lines deterministically.
    expect(venueNpcLine(shopkeeper, 0, 1)).not.toBe(venueNpcLine(shopkeeper, 0, 0))
  })

  it('keeps closed staff on their closing line whatever familiarity says', () => {
    const closed = venueNpcPlan('commercial', 23, 'Luxury Shopping Avenue', 'luxury-shopping-avenue')[0]
    expect(venueNpcLine(closed, 9)).toContain('refreshed tomorrow')
  })

  it('gives cultural venues a guide and other categories plain visitors/residents', () => {
    expect(venueNpcPlan('cultural', 12, 'ORVYNE Museum', 'orvyne-museum').map(entry => entry.role)).toEqual(['guide', 'visitor', 'visitor'])
    expect(venueNpcPlan('residential', 12, 'Luxury Residential District', 'luxury-residences').map(entry => entry.role)).toEqual(['resident', 'resident', 'visitor'])
    expect(venueNpcPlan('recreational', 12, 'ORVYNE Beach', 'orvyne-beach').map(entry => entry.role)).toEqual(['visitor', 'visitor', 'visitor'])
    expect(venueNpcPlan(undefined, 12, 'Somewhere', 'somewhere')).toHaveLength(3)
  })

  it('keeps the established identities and gives everyone a grounded activity and lines', () => {
    const plan = venueNpcPlan('commercial', 12, 'Luxury Shopping Avenue', 'luxury-shopping-avenue')
    expect(plan.map(entry => entry.name)).toEqual(['Juno', 'Sora', 'Theo'])
    expect(plan.every(entry => entry.lines.length >= 1)).toBe(true)
    expect(plan.every(entry => entry.activity.length > 0)).toBe(true)
    expect(plan.every(entry => entry.traits.length > 0)).toBe(true)
  })

  it('describes an NPC-to-NPC exchange using the shared relationship graph', () => {
    const plan = venueNpcPlan('residential', 12, 'Luxury Residential District', 'luxury-residences')
    const exchange = venueSocialExchange(plan[0], plan[1], 3)
    expect(exchange).toContain('Lumi')
    expect(exchange).toContain('Orin')
    expect(exchange.length).toBeGreaterThan(10)
  })
})
