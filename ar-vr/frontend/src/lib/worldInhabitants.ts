/**
 * The persistent inhabitants of ORVYNE.
 *
 * These identities are shared with the gateway's NPC catalogue (`NPC_CATALOG`
 * / `NPC_PERSONAS` in `backend/app/main.py`): the id, name, role, palette and
 * relationship graph all match, so a conversation started on the street or in
 * the home continues with the same person inside a venue. The gateway owns the
 * per-user memory (familiarity, affinity, topics); this module only describes
 * *who* the inhabitants are and picks a stable roster for a venue so the same
 * destination is always staffed by the same faces.
 */

export interface InhabitantRelationship {
  name: string
  relation: string
}

export interface InhabitantScheduleEntry {
  hour: number
  activity: string
}

export interface WorldInhabitant {
  npcId: string
  name: string
  /** Role as reported by the gateway catalogue. */
  role: string
  /** Avatar palette so the same person looks the same everywhere. */
  color: number
  traits: string[]
  interests: string[]
  relationships: Record<string, InhabitantRelationship>
  schedule: InhabitantScheduleEntry[]
}

export const WORLD_INHABITANTS: readonly WorldInhabitant[] = [
  {
    npcId: 'lumi', name: 'Lumi', role: 'gardener', color: 0x6fbf73,
    traits: ['gentle', 'observant', 'patient'],
    interests: ['the garden', 'the weather', 'quiet mornings', 'herb cuttings'],
    relationships: {
      orin: { name: 'Orin', relation: 'an old friend from the reading circle' },
      mia: { name: 'Mia', relation: 'she supplies the flowers for the studio' },
      noor: { name: 'Noor', relation: 'she brings me tea on long afternoons' },
    },
    schedule: [
      { hour: 6, activity: 'watering the plants' },
      { hour: 12, activity: 'resting in the shade' },
      { hour: 18, activity: 'closing the greenhouse' },
      { hour: 22, activity: 'heading home' },
    ],
  },
  {
    npcId: 'orin', name: 'Orin', role: 'reader', color: 0x7aa2f7,
    traits: ['thoughtful', 'curious', 'dry-witted'],
    interests: ['books', 'tea', 'rainy days', 'vinyl records'],
    relationships: {
      lumi: { name: 'Lumi', relation: 'an old friend from the reading circle' },
      mia: { name: 'Mia', relation: 'she borrows my art books and never returns them on time' },
    },
    schedule: [
      { hour: 7, activity: 'making tea' },
      { hour: 11, activity: 'reading by the window' },
      { hour: 16, activity: 'listening to music' },
      { hour: 21, activity: 'putting books away' },
    ],
  },
  {
    npcId: 'mia', name: 'Mia', role: 'maker', color: 0xe0a96d,
    traits: ['energetic', 'perfectionist', 'warm'],
    interests: ['fabric', 'colour', 'design sketches', 'handmade gifts'],
    relationships: {
      juno: { name: 'Juno', relation: 'we trade materials more often than we trade stories' },
      sora: { name: 'Sora', relation: 'she models my new pieces when I finish them' },
    },
    schedule: [
      { hour: 8, activity: 'sketching designs' },
      { hour: 14, activity: 'organising fabric samples' },
      { hour: 19, activity: 'arranging the display case' },
    ],
  },
  {
    npcId: 'sora', name: 'Sora', role: 'shop_assistant', color: 0xf59e8b,
    traits: ['chatty', 'helpful', 'stylish'],
    interests: ['new arrivals', 'shoes', 'accessories', 'mall events'],
    relationships: {
      juno: { name: 'Juno', relation: 'she runs the shop and keeps us all in order' },
      noor: { name: 'Noor', relation: 'we share lunch breaks when the shops are quiet' },
    },
    schedule: [
      { hour: 9, activity: 'preparing the display' },
      { hour: 13, activity: 'guiding visitors' },
      { hour: 17, activity: 'restocking shelves' },
    ],
  },
  {
    npcId: 'theo', name: 'Theo', role: 'visitor', color: 0x8bd3c7,
    traits: ['curious', 'easygoing', 'camera-happy'],
    interests: ['planters', 'seasonal colour', 'photography', 'street food', 'hidden corners'],
    relationships: {
      noor: { name: 'Noor', relation: 'I am a regular at the café counter' },
      suki: { name: 'Suki', relation: 'she photographs my planters every spring' },
    },
    schedule: [
      { hour: 10, activity: 'checking the planters' },
      { hour: 15, activity: 'taking photos' },
      { hour: 20, activity: 'heading out' },
    ],
  },
  {
    npcId: 'noor', name: 'Noor', role: 'barista', color: 0xc49a6c,
    traits: ['calm', 'warm', 'witty'],
    interests: ['coffee', 'rainy afternoons', 'pastries', 'quiet corners'],
    relationships: {
      lumi: { name: 'Lumi', relation: 'she grows the herbs I use behind the counter' },
      theo: { name: 'Theo', relation: 'he orders the same thing and pretends it is a surprise' },
    },
    schedule: [
      { hour: 7, activity: 'opening the cafe counter' },
      { hour: 12, activity: 'serving lunch guests' },
      { hour: 18, activity: 'cleaning up' },
    ],
  },
  {
    npcId: 'juno', name: 'Juno', role: 'shop_keeper', color: 0xf2c94c,
    traits: ['sharp', 'playful', 'businesslike'],
    interests: ['displays', 'pricing', 'collectors', 'window design'],
    relationships: {
      mia: { name: 'Mia', relation: 'my favourite local maker' },
      sora: { name: 'Sora', relation: 'my best shop assistant' },
    },
    schedule: [
      { hour: 9, activity: 'arranging products' },
      { hour: 14, activity: 'assisting shoppers' },
      { hour: 20, activity: 'closing the register' },
    ],
  },
]

const INHABITANT_INDEX = new Map(WORLD_INHABITANTS.map(inhabitant => [inhabitant.npcId, inhabitant]))

export function inhabitantById(npcId: string): WorldInhabitant | undefined {
  return INHABITANT_INDEX.get(npcId)
}

/** Deterministic small hash so a destination always gets the same visitors. */
export function rosterSeed(value: string): number {
  let hash = 2166136261
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

/** The activity an inhabitant is doing at a world hour, from their daily schedule. */
export function inhabitantActivity(inhabitant: WorldInhabitant, worldHour: number): string {
  const hour = Number.isFinite(worldHour) ? ((worldHour % 24) + 24) % 24 : 12
  let current = inhabitant.schedule[inhabitant.schedule.length - 1]?.activity ?? 'going about the day'
  for (const entry of inhabitant.schedule) {
    if (entry.hour <= hour) current = entry.activity
  }
  return current
}

/**
 * Pick the stable set of inhabitants for a venue.
 *
 * Commercial venues are always worked by Juno (keeper), Sora (assistant) and
 * Theo (shopper); cultural venues are guided by Orin with Mia and Lumi
 * visiting; residential venues keep Lumi and Orin at home with Mia calling in;
 * everything else rotates through the remaining visitors deterministically.
 */
export function venueInhabitants(destinationId: string, category: string | undefined): WorldInhabitant[] {
  switch (category) {
    case 'commercial':
      return [inhabitantById('juno')!, inhabitantById('sora')!, inhabitantById('theo')!]
    case 'cultural':
      return [inhabitantById('orin')!, inhabitantById('mia')!, inhabitantById('lumi')!]
    case 'residential':
      return [inhabitantById('lumi')!, inhabitantById('orin')!, inhabitantById('mia')!]
    default: {
      const pool = ['theo', 'mia', 'lumi', 'orin', 'sora', 'noor']
      const start = rosterSeed(destinationId) % pool.length
      return [0, 1, 2].map(offset => inhabitantById(pool[(start + offset) % pool.length])!)
    }
  }
}

/** Relationship dialogue both inhabitants can reference when they meet. */
export function relationshipWith(
  inhabitant: Pick<WorldInhabitant, 'npcId' | 'relationships'>,
  other: Pick<WorldInhabitant, 'npcId'>,
): InhabitantRelationship | null {
  return inhabitant.relationships[other.npcId] ?? null
}
