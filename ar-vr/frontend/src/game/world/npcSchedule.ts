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
  | 'boutique' | 'cafeTables' | 'market'

export interface LanePlace {
  x: number
  z: number
  label: string
  /**
   * Street-side threshold for interior places (Priority 5): pedestrians
   * route via the door instead of walking through shopfront walls.
   */
  door?: { x: number; z: number }
}

export const LANE_PLACES: Record<PlaceId, LanePlace> = {
  studio: { x: 1.9, z: -24, label: 'Studio 12' },
  cafe: { x: 6.9, z: -12, label: 'the Lane café' },
  laneNorth: { x: -4.6, z: -18, label: 'the north Lane' },
  laneMid: { x: 4.6, z: -6, label: 'mid-Lane' },
  laneSouth: { x: -4.6, z: 0, label: 'by your front door' },
  eastHome: { x: 6.9, z: 1, label: 'the east house' },
  westHome: { x: -6.9, z: -8, label: 'the west house' },
  // Inside the Lane Boutique (west lot), just past the counter greeting point.
  boutique: { x: -9.8, z: -1.4, label: 'the Lane Boutique', door: { x: -8.0, z: -2 } },
  // Inside Café Mara (east lot), among the tables.
  cafeTables: { x: 11.4, z: -12.4, label: 'Café Mara’s tables', door: { x: 8.2, z: -12 } },
  // Weekend market stalls by Theo’s north-Lane planters.
  market: { x: -6.8, z: -19.8, label: 'the north-Lane market stalls' },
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
  /** Weekend routine (Priority 5): when set, Saturdays/Sundays (Lane day
   * index % 7 >= 5) follow this table instead of the weekday one. */
  weekend?: ScheduleSegment[]
  /** Relationship notes keyed by neighbour id, surfaced when the two are
   * standing together near the player (Priority 5). */
  bondNotes?: Record<string, string>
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
    bondNotes: {
      mara: 'Mara keeps my studio mornings fuelled — she leaves a cup by the door before I’ve even unlocked.',
      petra: 'Petra at the boutique borrows my display rail every launch week. I pretend to mind.',
      suki: 'Suki shoots my Studio 12 launches. Her eye is the reason my windows look half as good as they do.',
    },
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
    bondNotes: {
      ines: 'Ines orders tea by the potful for Studio 12 crits. I keep a pot with her name on it.',
      omar: 'Omar’s market honey is the only sweetener I’ll put in the house blend — don’t tell him I said so.',
      jun: 'Jun writes at my corner table and pays in perfect posture and poems I’m not allowed to read aloud.',
    },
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
    bondNotes: {
      suki: 'Suki photographs my planters every spring. Half the Lane thinks the winters are mine alone.',
      omar: 'Omar trades me seedlings for market-morning coffee. Fairest deal on the Lane.',
      ines: 'Ines lets me teach the evening class at Studio 12 — my students bring the bravest colour stories.',
    },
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
    bondNotes: {
      mara: 'Mara’s corner table is my second office. She pretends not to notice the laptop.',
      otto: 'Otto walks his night round past my window. On good nights we time each other’s loops.',
    },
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
    weekend: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 15, 'market', 'sketching the market stalls for class'),
      seg(15, 20, 'cafeTables', 'marking sketches over hot chocolate'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      theo: 'Theo lets me shoot his planters at dawn. The light there is unfairly good.',
      bea: 'Bea and I critique each other’s outfits every Friday. She is merciless and usually right.',
      ines: 'Ines runs the critique I live for. Bring the brave look, she says. I do.',
    },
    lines: {
      morning: 'Walk with me mid-Lane — I will talk your ears off about hemlines.',
      day: 'The café corner table is my second studio, unofficially.',
      evening: 'Critique night. Bring the look you almost wore and defend it.',
      night: 'Notes down, lights low. Tomorrow we look again.',
    },
  },
  {
    id: 'petra',
    name: 'Petra',
    role: 'Lane Boutique shopkeeper',
    primary: 0x6e2b35,
    secondary: 0xe9dcc6,
    avatarType: 'human',
    outfit: [
      piece('dress', 'dress', '#6E2B35', 'Burgundy boutique dress'),
      piece('shoes', 'shoes', '#2A2320', 'Black heeled boots'),
      piece('accessory', 'accessory', '#D8B98A', 'Gold pendant'),
    ],
    schedule: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 18, 'boutique', 'running the Lane Boutique floor'),
      seg(18, 21, 'cafe', 'debriefing over tea at the café'),
      seg(21, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 10, 'eastHome', 'at home, asleep'),
      seg(10, 16, 'boutique', 'Saturday rail — new-season fittings'),
      seg(16, 21, 'cafeTables', 'people-watching from the café tables'),
      seg(21, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      ines: 'Ines launches her season at my boutique window. We argue happily about everything except the colour burgundy.',
      bea: 'Bea tries on half the rail every Saturday. She buys the brave things and makes the right call.',
      mara: 'Mara sends me her overflow of gift-buyers with a wink. The Lane looks after its own.',
    },
    lines: {
      morning: 'Rails dressed, lights up. The boutique opens at nine — come and be tempted.',
      day: 'Try the brave silhouette. The fitting room forgives everything.',
      evening: 'Floor swept, till counted. Tea at Mara’s, then home.',
      night: 'The boutique sleeps behind glass. I dream in new-season colours.',
    },
  },
  {
    id: 'omar',
    name: 'Omar',
    role: 'Market vendor & delivery rider',
    primary: 0xa9522f,
    secondary: 0xf1e6d4,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#A9522F', 'Rust market jacket'),
      piece('bottom', 'bottom', '#3B332A', 'Work trousers'),
      piece('shoes', 'shoes', '#F1E6D4', 'Canvas sneakers'),
      piece('bag', 'bag', '#8B5E3C', 'Delivery satchel'),
    ],
    schedule: [
      seg(0, 7, 'westHome', 'at home, asleep'),
      seg(7, 13, 'market', 'stalling at the north-Lane market'),
      seg(13, 17, 'laneMid', 'delivering parcels mid-Lane'),
      seg(17, 21, 'cafe', 'coffee and the market ledger at the café'),
      seg(21, 24, 'westHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 8, 'westHome', 'at home, asleep'),
      seg(8, 18, 'market', 'market day — every stall on the Lane is his cousin'),
      seg(18, 22, 'laneSouth', 'walking the evening rounds'),
      seg(22, 24, 'westHome', 'at home, asleep'),
    ],
    bondNotes: {
      theo: 'Theo grows half my stall. His planters get the sunny end and the credit.',
      mara: 'Mara’s coffee runs my market mornings. I pay in honey and gossip — both fairly priced.',
      otto: 'Otto checks my stall locks on his night round. The Lane is safer for his lantern.',
    },
    lines: {
      morning: 'Stall up by seven, honey out, kettle on. The market finds its own crowd.',
      day: 'Parcels to mid-Lane, then back. Speed is a kindness.',
      evening: 'Ledger balanced over coffee. Mara pretends not to listen to my prices.',
      night: 'Satchel hung up. Even the Lane’s busiest cousin sleeps eventually.',
    },
  },
  {
    id: 'bea',
    name: 'Bea',
    role: 'Jewellery apprentice & boutique regular',
    primary: 0x35604a,
    secondary: 0xd8b98a,
    avatarType: 'elf',
    outfit: [
      piece('top', 'top', '#35604A', 'Deep-green apprentice smock'),
      piece('bottom', 'skirt', '#5B4C63', 'Plum skirt'),
      piece('shoes', 'shoes', '#2A2320', 'Black flats'),
      piece('necklace', 'accessory', '#D8B98A', 'Practice gold necklace'),
    ],
    schedule: [
      seg(0, 8, 'eastHome', 'at home, asleep'),
      seg(8, 12, 'cafeTables', 'bench experiments over breakfast at the café'),
      seg(12, 17, 'boutique', 'browsing the boutique rails for inspiration'),
      seg(17, 20, 'laneSouth', 'evening walk by the front doors'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 10, 'eastHome', 'at home, asleep'),
      seg(10, 15, 'boutique', 'Saturday fitting marathon with Petra'),
      seg(15, 20, 'market', 'hunting vintage silver at the market stalls'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      petra: 'Petra lets me raid the returns rail for “study”. My bench is full of her cast-offs and gratitude.',
      suki: 'Suki critiques my outfits every Friday — merciless, precise, and annoyingly right about hemlines.',
      mara: 'Mara’s corner table is my second bench. She checks my clasps like a master jeweller.',
    },
    lines: {
      morning: 'Bench first, breakfast second. A clasp that survives morning tea survives anything.',
      day: 'The boutique rails are a mood board you can wear. I take notes with my hands.',
      evening: 'One walk down the Lane and the day’s design resolves itself. Usually.',
      night: 'Tools down, necklace on its stand. Tomorrow I file something braver.',
    },
  },
  {
    id: 'otto',
    name: 'Otto',
    role: 'Night watch of the Lane',
    primary: 0x23202a,
    secondary: 0x8a939e,
    avatarType: 'human',
    outfit: [
      piece('outer', 'outer', '#23202A', 'Night-watch coat'),
      piece('top', 'top', '#3B3F4A', 'Grey watch sweater'),
      piece('bottom', 'bottom', '#2E2E35', 'Dark trousers'),
      piece('shoes', 'shoes', '#2A2320', 'Quiet-soled shoes'),
    ],
    schedule: [
      seg(0, 6, 'laneNorth', 'on the night round, north Lane'),
      seg(6, 9, 'laneSouth', 'finishing the round by the front doors'),
      seg(9, 17, 'eastHome', 'asleep behind drawn curtains'),
      seg(17, 21, 'cafe', 'evening coffee, off duty'),
      seg(21, 24, 'laneMid', 'starting the night round'),
    ],
    weekend: [
      seg(0, 6, 'laneNorth', 'on the night round, north Lane'),
      seg(6, 10, 'laneSouth', 'finishing the round by the front doors'),
      seg(10, 18, 'westHome', 'weekend sleep, blinds down'),
      seg(18, 22, 'cafeTables', 'weekend coffee among the market crowd'),
      seg(22, 24, 'laneMid', 'starting the night round'),
    ],
    bondNotes: {
      jun: 'Jun runs his dawn loop as I finish mine. We nod like two clocks agreeing.',
      omar: 'I check Omar’s stall locks last on the round. His kettle is always left warm for me.',
    },
    lines: {
      morning: 'Round done. Locks checked, lamps counted, Lane dreaming. Now I sleep.',
      day: 'Curtains drawn, watch asleep. The Lane looks after itself till dusk.',
      evening: 'Off duty, one coffee, no lantern. Ordinary hours feel luxurious.',
      night: 'Lantern lit. North Lane first — Omar’s locks, Theo’s planters, then home.',
    },
  },
  {
    id: 'rhea',
    name: 'Rhea',
    role: 'Studio 12 tutor & maker',
    primary: 0x4a6b8a,
    secondary: 0xf4dfb8,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#4A6B8A', 'Slate-blue tutor shirt'),
      piece('bottom', 'bottom', '#F1E6D4', 'Cream trousers'),
      piece('shoes', 'shoes', '#8B5E3C', 'Tan boots'),
      piece('bag', 'bag', '#6E2B35', 'Pattern-book tote'),
    ],
    schedule: [
      seg(0, 8, 'eastHome', 'at home, asleep'),
      seg(8, 12, 'market', 'morning sketching at the market stalls'),
      seg(12, 18, 'studio', 'teaching at Studio 12'),
      seg(18, 21, 'laneSouth', 'evening walk, marking patterns in her head'),
      seg(21, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 14, 'studio', 'Saturday open-studio class'),
      seg(14, 19, 'market', 'market sketching club'),
      seg(19, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      ines: 'Ines keeps Studio 12 like a lighthouse. I teach in her light gladly.',
      theo: 'Theo’s planters are my colour theory final exam. I set it every spring.',
      suki: 'Suki photographs my students’ best work. Her portraits make the bold ones braver.',
    },
    lines: {
      morning: 'Sketch first, opinions second — Theo said it, I stole it, we both benefit.',
      day: 'Studio 12, brushes out. Bring the look you almost wore; we start there.',
      evening: 'Marking patterns on the walk home. The Lane is my notebook.',
      night: 'Books shut. Tomorrow the brave looks come back for revision.',
    },
  },
  {
    id: 'lumi',
    name: 'Lumi',
    role: 'Lane gardener',
    primary: 0x7a9b6d,
    secondary: 0xc9a86a,
    avatarType: 'elf',
    outfit: [
      piece('top', 'top', '#7A9B6D', 'Moss-green gardening smock'),
      piece('bottom', 'bottom', '#6B5B45', 'Canvas work trousers'),
      piece('shoes', 'shoes', '#4A3B2A', 'Mud boots'),
      piece('bag', 'bag', '#C9A86A', 'Herb basket'),
    ],
    schedule: [
      seg(0, 6, 'westHome', 'at home, asleep'),
      seg(6, 12, 'market', 'watering the north-Lane planters'),
      seg(12, 17, 'laneSouth', 'tending the gardens by the front doors'),
      seg(17, 20, 'cafeTables', 'herbal tea among the quiet corners'),
      seg(20, 24, 'westHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 8, 'westHome', 'at home, asleep'),
      seg(8, 18, 'market', 'Saturday seedlings at the market stalls'),
      seg(18, 21, 'laneSouth', 'evening bench by the planters'),
      seg(21, 24, 'westHome', 'at home, asleep'),
    ],
    bondNotes: {
      orin: 'Orin reads by my planters on rainy days and never steps on a shoot. A true friend.',
      mia: 'Mia brings me fabric offcuts for tie-backs. Her scraps become my garden ribbons.',
      noor: 'Noor’s counter herbs come straight from my pots. She pays in pastries.',
    },
    lines: {
      morning: 'Water first, then opinions. The planters have waited all night.',
      day: 'Theo’s sunny end is thriving. Mine is catching up by Friday.',
      evening: 'Quiet corners and warm tea after the stalls close. My favourite hour.',
      night: 'Pots covered, seedlings tucked in. The garden dreams in green.',
    },
  },
  {
    id: 'orin',
    name: 'Orin',
    role: 'Reader & record collector',
    primary: 0x8a8378,
    secondary: 0xe8e2d5,
    avatarType: 'human',
    outfit: [
      piece('outer', 'outer', '#8A8378', 'Taupe reading coat'),
      piece('top', 'top', '#E8E2D5', 'Cream roll-neck'),
      piece('bottom', 'bottom', '#4A4640', 'Charcoal trousers'),
      piece('shoes', 'shoes', '#2A2320', 'Soft leather shoes'),
    ],
    schedule: [
      seg(0, 8, 'eastHome', 'at home, asleep'),
      seg(8, 12, 'cafeTables', 'reading at the café tables'),
      seg(12, 16, 'laneMid', 'walking off chapter breaks mid-Lane'),
      seg(16, 20, 'studio', 'browsing art books at Studio 12'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 17, 'cafeTables', 'a whole rainy-day read at the café'),
      seg(17, 20, 'laneMid', 'vinyl errands, late light'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      lumi: 'Lumi’s planters are my reading room in summer. She tolerates my mug rings.',
      mia: 'Mia borrows my art books and returns them with sketches in the margins. Fair trade.',
      juno: 'Juno saves me the art-section arrivals. She notices what I notice first.',
    },
    lines: {
      morning: 'Corner table, strong tea, one chapter before the Lane wakes up properly.',
      day: 'Rain on the awning and a good spy novel — the café is my library annex.',
      evening: 'Studio windows, late light, a book I shouldn’t have started at eight.',
      night: 'One more page. Then sleep, and the Lane keeps the story warm.',
    },
  },
  {
    id: 'mia',
    name: 'Mia',
    role: 'Maker & small-batch designer',
    primary: 0xd96c4a,
    secondary: 0x35486b,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#D96C4A', 'Terracotta maker top'),
      piece('bottom', 'bottom', '#35486B', 'Indigo work trousers'),
      piece('shoes', 'shoes', '#2A2320', 'Black flats'),
      piece('accessory', 'accessory', '#E9C46A', 'Brass pin cluster'),
    ],
    schedule: [
      seg(0, 9, 'westHome', 'at home, asleep'),
      seg(9, 15, 'studio', 'making samples at Studio 12'),
      seg(15, 19, 'market', 'selling small-batch pieces at the stalls'),
      seg(19, 21, 'cafe', 'sketching over Mara’s counter'),
      seg(21, 24, 'westHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 10, 'westHome', 'at home, asleep'),
      seg(10, 18, 'market', 'market day — every new piece on the rail'),
      seg(18, 21, 'studio', 'finishing Saturday’s orders'),
      seg(21, 24, 'westHome', 'at home, asleep'),
    ],
    bondNotes: {
      juno: 'Juno trades materials with me more often than stories — and both fairly.',
      sora: 'Sora models my new pieces when I finish them. She makes canvas look couture.',
      lumi: 'Lumi turns my fabric offcuts into garden ribbons. Nothing wasted, nothing dull.',
    },
    lines: {
      morning: 'Studio table cleared, samples pinned. Today we make the brave version.',
      day: 'Small batch, big colour. If it survives the market rail, it ships.',
      evening: 'Sketchbook out at Mara’s. Tomorrow’s palette is arguing with itself.',
      night: 'Pins in the cushion, lights out. The mannequin keeps watch.',
    },
  },
  {
    id: 'sora',
    name: 'Sora',
    role: 'Boutique assistant',
    primary: 0xd94f70,
    secondary: 0x2e2a4a,
    avatarType: 'elf',
    outfit: [
      piece('top', 'top', '#D94F70', 'Rose boutique blouse'),
      piece('bottom', 'skirt', '#2E2A4A', 'Plum A-line skirt'),
      piece('shoes', 'shoes', '#F1E6D4', 'Cream heeled sandals'),
      piece('bag', 'bag', '#E9C46A', 'Mustard handbag'),
    ],
    schedule: [
      seg(0, 9, 'eastHome', 'at home, asleep'),
      seg(9, 18, 'boutique', 'assisting on the Lane Boutique floor'),
      seg(18, 20, 'market', 'checking new arrivals at the stalls'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 10, 'eastHome', 'at home, asleep'),
      seg(10, 17, 'boutique', 'Saturday fittings and fresh rails'),
      seg(17, 20, 'cafeTables', 'people-watching with the weekend crowd'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      juno: 'Juno runs the shop and keeps us all in order — windows, rails, and my lunch breaks.',
      noor: 'Noor knows the exact hour the lunch rush ends. Strategy, not gossip. Mostly.',
      petra: 'Petra trusts me with the Saturday rail. I intend to keep earning that.',
    },
    lines: {
      morning: 'Rails steamed, sandals on. The boutique floor is my runway by nine.',
      day: 'That silhouette? Brave is the house style. Try it.',
      evening: 'New arrivals checked, till sung for. The market still owes me a scarf.',
      night: 'Heels off, feet up. Tomorrow the window gets treated better.',
    },
  },
  {
    id: 'noor',
    name: 'Noor',
    role: 'Café barista',
    primary: 0x8b5e3c,
    secondary: 0xc97b4a,
    avatarType: 'human',
    outfit: [
      piece('top', 'top', '#8B5E3C', 'Copper barista apron top'),
      piece('bottom', 'bottom', '#3B332A', 'Dark café trousers'),
      piece('shoes', 'shoes', '#F1E6D4', 'Canvas work shoes'),
      piece('accessory', 'accessory', '#C97B4A', 'Copper cuff'),
    ],
    schedule: [
      seg(0, 10, 'westHome', 'at home, asleep'),
      seg(10, 18, 'cafe', 'on the café counter for the afternoon rush'),
      seg(18, 21, 'cafeTables', 'off-shift tea in the quiet corner'),
      seg(21, 24, 'westHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 11, 'westHome', 'at home, asleep'),
      seg(11, 19, 'cafe', 'weekend counter, market crowd coffee'),
      seg(19, 22, 'cafeTables', 'rainy-afternoon pastries, off shift'),
      seg(22, 24, 'westHome', 'at home, asleep'),
    ],
    bondNotes: {
      lumi: 'Lumi grows the herbs I use behind the counter. Fresh beats everything.',
      theo: 'Theo orders the same thing every visit. I have it ready before he sits.',
      sora: 'Sora knows the exact hour the lunch rush ends — she times her breaks around mine.',
    },
    lines: {
      morning: 'Quiet corner by eleven, tray ready. The rush can bring its weather.',
      day: 'Coffee-house tones and a steady hand — the rush is a kind of music.',
      evening: 'Off shift, same corner. Best seat in the café is the one you pay for last.',
      night: 'Counter wiped, herbs watered by memory. Tomorrow, same warmth.',
    },
  },
  {
    id: 'juno',
    name: 'Juno',
    role: 'Shop keeper & window stylist',
    primary: 0x2e2a4a,
    secondary: 0xc9a24a,
    avatarType: 'human',
    outfit: [
      piece('outer', 'outer', '#2E2A4A', 'Sharp plum shop coat'),
      piece('top', 'top', '#F1E6D4', 'Ivory window-stylist shirt'),
      piece('bottom', 'bottom', '#23202A', 'Black tailored trousers'),
      piece('shoes', 'shoes', '#2A2320', 'Polished loafers'),
      piece('accessory', 'accessory', '#C9A24A', 'Gold window key'),
    ],
    schedule: [
      seg(0, 7, 'eastHome', 'at home, asleep'),
      seg(7, 13, 'boutique', 'opening the boutique, dressing the windows'),
      seg(13, 17, 'laneNorth', 'visiting collectors up the north Lane'),
      seg(17, 20, 'cafe', 'pricing notes over evening coffee'),
      seg(20, 24, 'eastHome', 'at home, asleep'),
    ],
    weekend: [
      seg(0, 8, 'eastHome', 'at home, asleep'),
      seg(8, 14, 'boutique', 'Saturday windows and collectors’ morning'),
      seg(14, 19, 'market', 'sourcing pieces at the market stalls'),
      seg(19, 24, 'eastHome', 'at home, asleep'),
    ],
    bondNotes: {
      mia: 'Mia is my favourite local maker. Her rails sell before the windows do.',
      sora: 'Sora is my best shop assistant — she runs the floor like she owns the lease.',
      orin: 'Orin notices every window change first. I dress them for critics like him.',
    },
    lines: {
      morning: 'Windows first. Seven a.m. light is the honest critic.',
      day: 'Displays, pricing, collectors — order is a kind of hospitality.',
      evening: 'Ledger and espresso. Mara pretends not to read over my shoulder.',
      night: 'Shutters down, key safe. The Lane’s shops dream in order.',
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

/** Lane weekends (Priority 5): day index 5, 6, 12, 13, … of each 7-day cycle. */
export function isWeekendDay(dayIndex: number): boolean {
  if (!Number.isFinite(dayIndex)) return false
  const day = Math.floor(dayIndex) % 7
  return day >= 5
}

/** The schedule segment covering a world hour (0..24), honouring the
 * weekend table when a day index is supplied and the neighbour has one. */
export function segmentAt(npc: LaneNpc, hour: number, dayIndex?: number): ScheduleSegment {
  const h = normaliseHour(hour)
  const table = dayIndex !== undefined && isWeekendDay(dayIndex) && npc.weekend ? npc.weekend : npc.schedule
  const found = table.find(segment => h >= segment.from && h < segment.to)
  // A complete schedule always matches; fall back to the first segment
  // rather than crashing the render loop on malformed data.
  return found ?? table[0]
}

export function placeAt(npc: LaneNpc, hour: number, dayIndex?: number): LanePlace {
  return LANE_PLACES[segmentAt(npc, hour, dayIndex).place]
}

/**
 * Door-aware pedestrian steering (Priority 5): where should a walker at
 * `pos` head next on the way to `place`? Interior places (inside the
 * boutique/café, |x| beyond the shopfront line) are entered via their
 * street-side door; leaving an interior to a street place exits via that
 * building's door. Pure geometry — the 3D layer just walks the returned
 * point, so shopfront walls are never crossed.
 */
export interface LanePoint { x: number; z: number }

const INTERIOR_DOORS: { door: LanePoint; contains: (p: LanePoint) => boolean }[] = [
  { door: { x: -8.0, z: -2 }, contains: p => p.x < -8.5 && p.z > -6.8 && p.z < 2.8 },   // west boutique
  { door: { x: 8.2, z: -12 }, contains: p => p.x > 8.5 && p.z > -16.2 && p.z < -7.8 },  // east café
]

export function waypointFor(place: LanePlace, pos: LanePoint): LanePoint {
  if (place.door) {
    const inside = place.x < 0 ? pos.x < -8.5 : pos.x > 8.5
    const doorDistance = Math.hypot(pos.x - place.door.x, pos.z - place.door.z)
    if (!inside && doorDistance > 0.7) return place.door
    return place
  }
  // Heading for the street from inside a building: exit via its door first.
  for (const { door, contains } of INTERIOR_DOORS) {
    if (contains(pos) && Math.hypot(pos.x - door.x, pos.z - door.z) > 0.7) return door
  }
  return place
}

/** Relationship note `npc` has about `otherId`, if any (Priority 5). */
export function bondLineAt(npc: LaneNpc, otherId: string): string | null {
  return npc.bondNotes?.[otherId] ?? null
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

function tableTiles24(table: ScheduleSegment[]): boolean {
  const sorted = [...table].sort((a, b) => a.from - b.from)
  if (sorted.length === 0) return false
  let cursor = 0
  for (const segment of sorted) {
    if (segment.from !== cursor || segment.to <= segment.from) return false
    if (!(segment.place in LANE_PLACES)) return false
    cursor = segment.to
  }
  return cursor === 24
}

/** True when the weekday (and weekend, if any) segments tile 0..24 cleanly. */
export function scheduleIsComplete(npc: LaneNpc): boolean {
  return tableTiles24(npc.schedule) && (!npc.weekend || tableTiles24(npc.weekend))
}
