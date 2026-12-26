import type { Look, Mission, Rating, ScoreBreakdown } from './types'
import type { AvatarOutfitItem } from '../../lib/avatarOutfit'
import { DESTINATION_SITES } from '../world/destinations'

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
  if (mission.status === 'completed') return `${mission.title} complete — open Missions for the next chapter`
  if (mission.status === 'available') {
    return mission.locked_reason
      ? `${mission.title} is locked — ${mission.locked_reason}`
      : `Accept “${mission.title}” from ${mission.giver}`
  }
  if (!hasLook) return 'Pick a look at the mirror'
  const undone = mission.objectives?.find(item => !item.done && item.id !== 'accept')
  return undone ? undone.label : `Walk to ${mission.location_label} and present the look`
}

export function canSubmit(mission: Mission | null, hasLook: boolean, atMission: boolean): boolean {
  return Boolean(mission && mission.status === 'accepted' && hasLook && atMission)
}

/** How close the player must stand to a mission's stage to present the look. */
export const MISSION_PRESENT_RADIUS_M = 6.5

/** Metres from (x,z) to the mission's presenting spot (null without a mission). */
export function missionDistanceM(x: number, z: number, mission: Mission | null): number | null {
  if (!mission) return null
  const spot = MISSION_LOCATIONS[mission.location_id]
  if (!spot) return null
  return Math.hypot(x - spot.x, z - spot.z)
}

/** True when the player is standing at the mission's stage (present radius). */
export function atMissionSpot(x: number, z: number, mission: Mission | null): boolean {
  const distance = missionDistanceM(x, z, mission)
  return distance !== null && distance <= MISSION_PRESENT_RADIUS_M
}

/** Lane/home presenting spots (matches WorldCanvas interact spots). The Map
 *  drawer lists these in its first section; destination venues are listed
 *  separately below it, so they must not also appear here. */
export const LANE_MISSION_LOCATIONS: Record<string, { x: number; z: number; label: string }> = {
  'neighbour-studio': { x: 0, z: -22, label: 'Studio 12' },
  'lane-cafe': { x: 6.9, z: -12, label: 'The Lane café' },
  'lane-boutique': { x: -9.5, z: -3.6, label: 'Lane Boutique' },
  'home-mirror': { x: -3.9, z: 8, label: 'Your dressing mirror' },
  'home': { x: 0, z: 11, label: 'Home' },
  'wardrobe-rail': { x: -3.55, z: 14.3, label: 'Bedroom wardrobe' },
  'fitting-room': { x: -12.5, z: -5.6, label: 'Fitting room' },
  'parked-car': { x: 3.4, z: -7, label: 'Your car' },
  'garden-secret': { x: 6.9, z: -16.8, label: 'Café garden corner' },
}

/** World points for each mission location id: the Lane spots above plus every
 *  destination venue. Destination-venue missions (Pack 3.2 side chains)
 *  present at the venue lobby just inside its street door — the same spot the
 *  player passes on entry, within present radius of the front of the room.
 *  Without these, missionDistanceM() returned null for every
 *  destination-located mission and the look could never be presented. */
export const MISSION_LOCATIONS: Record<string, { x: number; z: number; label: string }> = {
  ...LANE_MISSION_LOCATIONS,
  ...Object.fromEntries(DESTINATION_SITES.map(site => [
    site.destinationId,
    { x: site.lobbyPoint.x, z: site.lobbyPoint.z, label: site.name },
  ])),
}

export function locationForMission(mission: Mission | null): { x: number; z: number; label: string } {
  return (mission && MISSION_LOCATIONS[mission.location_id]) || MISSION_LOCATIONS['neighbour-studio']
}

/** Nearest named location id for a world position (for talk context), else 'lane'. */
export function locationIdNear(x: number, z: number): { id: string; label: string } {
  let best: { id: string; label: string } = { id: 'lane', label: 'ORVYNE Lane' }
  let bestDist = 4
  for (const [id, loc] of Object.entries(MISSION_LOCATIONS)) {
    const d = Math.hypot(x - loc.x, z - loc.z)
    if (d < bestDist) { bestDist = d; best = { id, label: loc.label } }
  }
  return best
}

/** The mission the HUD should track: accepted first, then the next unlocked one. */
export function activeMissionFor(missions: Mission[]): Mission | null {
  return missions.find(m => m.status === 'accepted')
    ?? missions.find(m => m.status === 'available' && !m.locked_reason)
    ?? null
}

export interface BreakdownHint {
  key: keyof ScoreBreakdown
  label: string
  score: number
  /** Learner-friendly explainer, e.g. "+ colour harmony" / "− occasion mismatch". */
  hint: string
  positive: boolean
}

/** Only the rush order is scored on speed; every other mission is untimed. */
export function isTimedMission(mission: Pick<Mission, 'id'> | null): boolean {
  return mission?.id === 'rush-order'
}

export interface MissionTimerState {
  missionId: string
  startedAtMs: number
  limitSeconds: number
}

export const MISSION_TIMER_KEY = 'ory-mission-timer-v1'

export function loadMissionTimer(missionId: string): MissionTimerState | null {
  try {
    const raw = globalThis.localStorage?.getItem(MISSION_TIMER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as MissionTimerState
    if (!parsed || parsed.missionId !== missionId) return null
    if (!Number.isFinite(parsed.startedAtMs) || !Number.isFinite(parsed.limitSeconds)) return null
    return parsed
  } catch { return null }
}

export function saveMissionTimer(state: MissionTimerState | null): void {
  try {
    if (!state) globalThis.localStorage?.removeItem(MISSION_TIMER_KEY)
    else globalThis.localStorage?.setItem(MISSION_TIMER_KEY, JSON.stringify(state))
  } catch { /* ignore */ }
}

export function missionSecondsLeft(timer: MissionTimerState | null, nowMs = Date.now()): number | null {
  if (!timer) return null
  const elapsed = (nowMs - timer.startedAtMs) / 1000
  return Math.max(0, Math.ceil(timer.limitSeconds - elapsed))
}

const BREAKDOWN_LABELS: Record<keyof ScoreBreakdown, { label: string; tip: string }> = {
  theme: { label: 'Theme match', tip: 'match the dress-code colours' },
  harmony: { label: 'Colour harmony', tip: 'fewer, related colours harmonise best' },
  occasion: { label: 'Occasion fit', tip: 'a complete look with shoes and a finishing piece' },
  originality: { label: 'Originality', tip: 'new combinations score higher than repeats' },
}

/** Score breakdown with plain-language learning hints (F3.3). Body type is never an input. */
export function breakdownHints(rating: Rating): BreakdownHint[] {
  return (Object.keys(BREAKDOWN_LABELS) as (keyof ScoreBreakdown)[]).map(key => {
    const score = rating.breakdown?.[key] ?? 0
    const { label, tip } = BREAKDOWN_LABELS[key]
    if (score >= 70) return { key, label, score, hint: `+ ${label.toLowerCase()}`, positive: true }
    if (score < 55) return { key, label, score, hint: `− ${label.toLowerCase()} mismatch — ${tip}`, positive: false }
    return { key, label, score, hint: `${label} is getting there — ${tip}`, positive: true }
  })
}

export function metersBetween(ax: number, az: number, bx: number, bz: number): number {
  return Math.round(Math.hypot(ax - bx, az - bz))
}


/** Convert the gateway worn-outfit payload into a game Look (null when empty). */
export function outfitToLook(items: AvatarOutfitItem[]): Look | null {
  if (!items.length) return null
  // Gateway items the player no longer owns (e.g. gifted away while worn)
  // must not render as equipped; external/legacy items pass through.
  const mapped = items.flatMap(item => {
    const slot = item.slot
    if (!slot) return []
    if (item.ownership === 'gateway' && item.owned === false) return []
    return [{
      slot,
      category: item.category || slot,
      item_id: item.item_id,
      name: item.name || slot,
      color: item.color || '#C68B59',
      image_url: item.preview_url ?? undefined,
      fabric: typeof item.metadata.fabric === 'string' ? item.metadata.fabric : undefined,
      size: typeof item.metadata.size === 'string' ? item.metadata.size : undefined,
      ease: typeof item.metadata.ease_metres === 'number' ? item.metadata.ease_metres : undefined,
      asset_url: item.asset_url,
      source: item.source,
      metadata: item.metadata,
      ownership: item.ownership,
      owned: item.owned,
    }]
  })
  if (!mapped.length) return null
  return {
    id: 'worn',
    name: 'Saved look',
    note: 'The look your avatar is wearing.',
    items: mapped,
  }
}
