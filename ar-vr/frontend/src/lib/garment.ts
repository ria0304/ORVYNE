export type GarmentKind = 'top' | 'outer' | 'dress' | 'bottom' | 'skirt' | 'shoes' | 'bag' | 'accessory'

export function garmentKind(category = ''): GarmentKind {
  const c = category.toLowerCase()
  if (/(shoe|sneaker|boot|heel|sandal|loafer|flat)/.test(c)) return 'shoes'
  if (/(bag|purse|backpack|clutch|tote)/.test(c)) return 'bag'
  if (/(necklace|ring|earring|watch|bracelet|jewel|accessor|scarf|belt|hat|cap)/.test(c)) return 'accessory'
  if (/(dress|gown|jumpsuit|romper)/.test(c)) return 'dress'
  if (/skirt/.test(c)) return 'skirt'
  if (/(pant|jean|trouser|chino|short|legging|bottom|jogger)/.test(c)) return 'bottom'
  if (/(jacket|coat|blazer|outer|cardigan|hoodie|parka)/.test(c)) return 'outer'
  return 'top'
}

export const isHanging = (kind: GarmentKind) => kind === 'top' || kind === 'outer' || kind === 'dress' || kind === 'bottom' || kind === 'skirt'
