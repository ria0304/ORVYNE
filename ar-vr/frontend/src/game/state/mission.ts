import type { Look, Mission } from './types'
import type { AvatarOutfitItem } from '../../lib/avatarOutfit'

export const STARTER_LOOKS: Look[] = [
  {
    id: 'warm-lane',
    name: 'Warm Lane',
    note: 'Camel knit, espresso trousers, tan loafers and a cream coat.',
    items: [
      { slot: 'top', category: 'top', item_id: 'starter-camel-knit', name: 'Camel knit', color: '#C68B59' },
      { slot: 'bottom', category: 'bottom', item_id: 'starter-espresso-trouser', name: 'Espresso trousers', color: '#5A3E2B' },
      { slot: 'shoes', category: 'shoes', item_id: 'starter-tan-loafer', name: 'Tan loafers', color: '#8B5E3C' },
      { slot: 'outer', category: 'outer', item_id: 'starter-cream-coat', name: 'Cream coat', color: '#D9B99B' },
    ],
  },
  {
    id: 'studio-night',
    name: 'Studio Night',
    note: 'Ink dress, bronze earrings and a burgundy bag.',
    items: [
      { slot: 'dress', category: 'dress', item_id: 'starter-ink-dress', name: 'Ink slip dress', color: '#23202A' },
      { slot: 'shoes', category: 'shoes', item_id: 'starter-black-heel', name: 'Black heels', color: '#1B1A1F' },
      { slot: 'earrings', category: 'earrings', item_id: 'starter-bronze-earring', name: 'Bronze drops', color: '#B07A45' },
      { slot: 'bag', category: 'bag', item_id: 'starter-burgundy-bag', name: 'Burgundy bag', color: '#6E2B35' },
    ],
  },
  {
    id: 'soft-tailoring',
    name: 'Soft Tailoring',
    note: 'Ivory shirt, rust skirt, gold jewellery and nude flats.',
    items: [
      { slot: 'top', category: 'top', item_id: 'starter-ivory-shirt', name: 'Ivory shirt', color: '#F1E6D4' },
      { slot: 'bottom', category: 'bottom', item_id: 'starter-rust-skirt', name: 'Rust skirt', color: '#A9522F' },
      { slot: 'shoes', category: 'shoes', item_id: 'starter-nude-flat', name: 'Nude flats', color: '#C99A7A' },
      { slot: 'necklace', category: 'necklace', item_id: 'starter-gold-chain', name: 'Gold chain', color: '#C9A24A' },
    ],
  },
]

export const lookById = (id: string): Look | null => STARTER_LOOKS.find(look => look.id === id) ?? null

export function objectiveFor(mission: Mission | null, hasLook: boolean): string {
  if (!mission) return 'Explore ORVYNE Lane'
  if (mission.status === 'completed') return 'First Impression complete — next chapter soon'
  if (mission.status === 'available') return 'Talk to Luna'
  if (!hasLook) return 'Pick a look at the mirror'
  return `Walk to ${mission.location_label}`
}

export function canSubmit(mission: Mission | null, hasLook: boolean, atStudio: boolean): boolean {
  return Boolean(mission && mission.status === 'accepted' && hasLook && atStudio)
}

export function metersBetween(ax: number, az: number, bx: number, bz: number): number {
  return Math.round(Math.hypot(ax - bx, az - bz))
}


/** Convert the gateway worn-outfit payload into a game Look (null when empty). */
export function outfitToLook(items: AvatarOutfitItem[]): Look | null {
  if (!items.length) return null
  return {
    id: 'worn',
    name: 'Saved look',
    note: 'The look your avatar is wearing.',
    items: items.flatMap(item => {
      const slot = item.slot
      if (!slot) return []
      return [{
        slot,
        category: item.category || slot,
        item_id: item.item_id,
        name: item.name || slot,
        color: item.color || '#C68B59',
      }]
    }),
  }
}
