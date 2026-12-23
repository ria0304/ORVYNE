import { describe, expect, it } from 'vitest'
import { ownerSharePercent, parsePartnerShare, parsePriceMultiplier, parseSupplyQuantity, partnerRoleLabel } from './boutiqueBusiness'

describe('boutique business helpers', () => {
  it('keeps the owner remainder after partner shares', () => {
    expect(ownerSharePercent([])).toBe(100)
    expect(ownerSharePercent([{ share_percent: 25 }, { share_percent: 15 }])).toBe(60)
    expect(ownerSharePercent([{ share_percent: 90 }, { share_percent: 30 }])).toBe(0)
  })

  it('accepts only partner shares the backend allows', () => {
    expect(parsePartnerShare('25')).toBe(25)
    expect(parsePartnerShare('1')).toBe(1)
    expect(parsePartnerShare('90')).toBe(90)
    expect(parsePartnerShare('0')).toBeNull()
    expect(parsePartnerShare('91')).toBeNull()
    expect(parsePartnerShare('nope')).toBeNull()
    expect(parsePartnerShare('12.9')).toBe(12)
  })

  it('bounds wholesale order quantities', () => {
    expect(parseSupplyQuantity('1')).toBe(1)
    expect(parseSupplyQuantity('50')).toBe(50)
    expect(parseSupplyQuantity('0')).toBeNull()
    expect(parseSupplyQuantity('51')).toBeNull()
    expect(parseSupplyQuantity('many')).toBeNull()
  })

  it('bounds boutique price multipliers', () => {
    expect(parsePriceMultiplier('1')).toBe(1)
    expect(parsePriceMultiplier('0.5')).toBe(0.5)
    expect(parsePriceMultiplier('3')).toBe(3)
    expect(parsePriceMultiplier('1.234')).toBe(1.23)
    expect(parsePriceMultiplier('0.49')).toBeNull()
    expect(parsePriceMultiplier('3.01')).toBeNull()
    expect(parsePriceMultiplier('free')).toBeNull()
  })

  it('labels ownership roles', () => {
    expect(partnerRoleLabel('owner')).toBe('Owner')
    expect(partnerRoleLabel('partner')).toBe('Partner')
    expect(partnerRoleLabel('member')).toBe('Member')
  })
})
