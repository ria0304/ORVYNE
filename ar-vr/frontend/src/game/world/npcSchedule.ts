/**
 * Pure NPC schedules for the living Lane (Pack 1).
 *
 * Three-free on purpose: hours and places in, decisions out, so the whole
 * schedule is unit-testable without a renderer. The 3D layer
 * (laneNpcs.ts) only walks figures toward the place this module names.
 * Friendship levels and "remembers what you wore" arrive with Pack 3;
 * these neighbours deliberately carry no relationship state yet.
 */

import type { GarmentKind } from '../../lib/garment'
import type { AvatarType } from '../avatar/types'

export type PlaceId =
  | 'studio' | 'cafe' | 'laneNorth' | 'laneMid' | 'laneSouth' | 'eastHome' | 'westHome'

export interface LanePlace {
  x: number
  z: number
  label: string
}

export const LANE_PLACES: Record<PlaceId, LanePlace> = {
  studio: { x: 1.9, z: -24, label: 'Studio 12' },
  cafe: { x: 6.9, z: -12, label: 'the Lane café' },
  laneNorth: { x: -4.6, z: -18, label: 'the north Lane' },
  laneMid: { x: 4.6, z: -6, label: 'mid-Lane' },
  laneSouth: { x: -4.6, z: 0, label: 'by your front door' },
  eastHome: { x: 6.9, z: 1, label: 'the east house' },
  westHome: { x: -6.9, z: -8, label: 'the west house' },
}

export interface ScheduleSegment {
  from: number
  to: number
  place: PlaceId
  activity: string
}

/** One worn piece for a neighbour figure (Pack 2: dressed, not bare rigs). */
export interface NpcOutfitPiece {
  slot: string
  kind: GarmentKind
  color: string
  name: string
}

export interface LaneNpc {
  id: string
  name: string
  role: string
  primary: number
  secondary: number
  /** Rig form drawn by lib/avatar.createAvatar (Pack 2 variety). */
  avatarType: AvatarType
  /** Garments worn on the rig, fed to createAvatar as outfit pieces. */
  outfit: NpcOutfitPiece[]
  schedule: ScheduleSegment[]
  lines: { morning: string; day: string; evening: string; night: string }
}

const piece = (slot: string, kind: GarmentKind, color: string, name: string): NpcOutfitPiece =>
  ({ slot, kind, color, name })

const seg = (from: number, to: number, place: PlaceId, activity: string): ScheduleSegment =>
  ({ from, to, place, activity })

export const LANE_NPCS: LaneNpc[] = [
  {
    id: 'ines',
    name: 'Ines',
    role: 'Studio 12 keeper',
    primary: 0x8d3f3a,
    secondary: 0xd8b98a,
    avatarType: 'human',
    outfit: [
      piece('dress', 'dress', '#8D3F3A', 'Burgundy wrap dress'),
      piece('shoes', 'shoes', '#2A2320', 'Dark loafers'),
      piece('bag', 'bag', '#D8B98A', 'Champagne tote'),
    ],
    schedule: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 18, 'studio', 'welcoming visitors at Studio 12'),
      seg(18, 21, 'cafe', 'having tea at the café'),
      seg(21, 24, 'eastHome', 'at home, asleep'),
    ],
    lines: {
      morning: 'Studio 12 opens at nine. Come down the Lane and say hello.',
      day: 'Warm neutrals, smart casual — that is the brief for a first impression.',
      evening: 'The Lane looks its best at dusk. Mind the lamps.',
      night: 'Studio hours are over, but the Lane never quite sleeps.',
    },
  },
  {
    id: 'mara',
    name: 'Mara',
    role: 'Café keeper',
    primary: 0x3f6b56,
    secondary: 0xf1e6d4,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#3F6B56', 'Sage café smock'),
      piece('bottom', 'bottom', '#5A3E2B', 'Espresso trousers'),
      piece('shoes', 'shoes', '#8B5E3C', 'Tan work shoes'),
    ],
    schedule: [
      seg(0, 7, 'westHome', 'at home, asleep'),
      seg(7, 15, 'cafe', 'running the café counter'),
      seg(15, 20, 'laneMid', 'doing the afternoon errands'),
      seg(20, 24, 'westHome', 'at home, asleep'),
    ],
    lines: {
      morning: 'First pot is on. You can smell it from the north end.',
      day: 'Everyone on this Lane has an outfit they wear for coffee. I notice.',
      evening: 'Errands done — nearly. The Lane keeps me honest.',
      night: 'Shutters down. See you at the counter in the morning.',
    },
  },
  {
    id: 'theo',
    name: 'Theo',
    role: 'Florist neighbour',
    primary: 0x4a6b8a,
    secondary: 0xa8c686,
    avatarType: 'elf',
    outfit: [
      piece('top', 'top', '#4A6B8A', 'Slate-blue florist shirt'),
      piece('bottom', 'bottom', '#2E3B33', 'Deep-green trousers'),
      piece('shoes', 'shoes', '#4A3428', 'Brown boots'),
      piece('accessory', 'accessory', '#A8C686', 'Leaf-green scarf'),
    ],
    schedule: [
      seg(0, 8, 'westHome', 'at home, asleep'),
      seg(8, 12, 'laneNorth', 'tending the planters'),
      seg(12, 17, 'laneMid', 'arranging flowers mid-Lane'),
      seg(17, 22, 'studio', 'teaching the evening class at Studio 12'),
      seg(22, 24, 'westHome', 'at home, asleep'),
    ],
    lines: {
      morning: 'Planters first, opinions second. That is the order of the Lane.',
      day: 'Colour harmony starts with what grows, honestly.',
      evening: 'Evening class at Studio 12 — bring something you are unsure about.',
      night: 'The planters sleep. So should I.',
    },
  },
  {
    id: 'jun',
    name: 'Jun',
    role: 'Early runner',
    primary: 0x23202a,
    secondary: 0xc9a24a,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#23202A', 'Black running tee'),
      piece('bottom', 'bottom', '#6B6F78', 'Grey running shorts'),
      piece('shoes', 'shoes', '#F1E6D4', 'Pale trainers'),
    ],
    schedule: [
      seg(0, 6, 'westHome', 'at home, asleep'),
      seg(6, 8, 'laneNorth', 'on the dawn run'),
      seg(8, 18, 'eastHome', 'working from home'),
      seg(18, 20, 'laneSouth', 'on the evening jog'),
      seg(20, 24, 'westHome', 'at home, asleep'),
    ],
    lines: {
      morning: 'Six o\'clock run beats every alarm I own.',
      day: 'Working from home, watching the Lane go by. Best office.',
      evening: 'One more loop before dinner. The light is worth it.',
      night: 'Early bed, early run. That is the whole system.',
    },
  },
  {
    id: 'suki',
    name: 'Suki',
    role: 'Student stylist',
    primary: 0xe08aa8,
    secondary: 0x6c5ce7,
    avatarType: 'cat',
    outfit: [
      piece('top', 'top', '#E08AA8', 'Rose knit top'),
      piece('bottom', 'skirt', '#6C5CE7', 'Violet skirt'),
      piece('shoes', 'shoes', '#F4E8E0', 'Cream flats'),
    ],
    schedule: [
      seg(0, 8, 'eastHome', 'at home, asleep'),
      seg(8, 13, 'laneMid', 'walking to class'),
      seg(13, 18, 'cafe', 'studying at the café'),
      seg(18, 22, 'studio', 'at Studio 12 for the evening critique'),
      seg(22, 24, 'eastHome', 'at home, asleep'),
    ],
    lines: {
      morning: 'Walk with me mid-Lane — I will talk your ears off about hemlines.',
      day: 'The café corner table is my second studio, unofficially.',
      evening: 'Critique night. Bring the look you almost wore and defend it.',
      night: 'Notes down, lights low. Tomorrow we look again.',
    },
  },
]

const normaliseHour = (hour: number): number => {
  if (!Number.isFinite(hour)) return 0
  return ((hour % 24) + 24) % 24
}

export function npcById(id: string): LaneNpc | undefined {
  return LANE_NPCS.find(npc => npc.id === id)
}

/** The schedule segment covering a world hour (0..24). */
export function segmentAt(npc: LaneNpc, hour: number): ScheduleSegment {
  const h = normaliseHour(hour)
  const found = npc.schedule.find(segment => h >= segment.from && h < segment.to)
  // A complete schedule always matches; fall back to the first segment
  // rather than crashing the render loop on malformed data.
  return found ?? npc.schedule[0]
}

export function placeAt(npc: LaneNpc, hour: number): LanePlace {
  return LANE_PLACES[segmentAt(npc, hour).place]
}

/** Neighbour line for the hour band: morning 6-12, day 12-18, evening 18-22, night else. */
export function lineAt(npc: LaneNpc, hour: number): string {
  const h = normaliseHour(hour)
  if (h >= 6 && h < 12) return npc.lines.morning
  if (h >= 12 && h < 18) return npc.lines.day
  if (h >= 18 && h < 22) return npc.lines.evening
  return npc.lines.night
}

/** Hour at which this neighbour next changes place (for HUD/debug hints). */
export function nextChangeHour(npc: LaneNpc, hour: number): number {
  const h = normaliseHour(hour)
  const segment = segmentAt(npc, h)
  return segment.to >= 24 ? 0 : segment.to
}

/** True when the segments tile 0..24 with no gaps or overlaps. */
export function scheduleIsComplete(npc: LaneNpc): boolean {
  const sorted = [...npc.schedule].sort((a, b) => a.from - b.from)
  if (sorted.length === 0) return false
  let cursor = 0
  for (const segment of sorted) {
    if (segment.from !== cursor || segment.to <= segment.from) return false
    if (!(segment.place in LANE_PLACES)) return false
    cursor = segment.to
  }
  return cursor === 24
}
