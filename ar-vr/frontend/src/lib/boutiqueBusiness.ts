/** Shared-ownership maths for player boutiques (kept pure for tests). */

export interface PartnerShare {
  share_percent: number
}

/** The owner keeps everything partners do not hold. */
export function ownerSharePercent(partners: PartnerShare[]): number {
  const allocated = partners.reduce((total, partner) => total + Math.max(0, Math.trunc(Number(partner.share_percent) || 0)), 0)
  return Math.max(0, 100 - allocated)
}

/** Validate the share input shown in the boutique partner form. */
export function parsePartnerShare(raw: string): number | null {
  const value = Math.trunc(Number(raw))
  if (!Number.isFinite(value) || value < 1 || value > 90) return null
  return value
}

export function partnerRoleLabel(role: string): string {
  return role === 'owner' ? 'Owner' : role === 'partner' ? 'Partner' : 'Member'
}


/** Wholesale order quantity accepted by the backend (1-50 units). */
export function parseSupplyQuantity(raw: string): number | null {
  const value = Math.trunc(Number(raw))
  if (!Number.isFinite(value) || value < 1 || value > 50) return null
  return value
}


/** Boutique price multiplier accepted by the backend (0.5x-3x). */
export function parsePriceMultiplier(raw: string): number | null {
  const value = Number(raw)
  if (!Number.isFinite(value) || value < 0.5 || value > 3) return null
  return Math.round(value * 100) / 100
}
