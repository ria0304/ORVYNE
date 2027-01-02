/**
 * Client-side NPC-depth helpers (Agent 2 / A3).
 *
 * Mirrors the server ``npc_depth`` contract: archetype behaviour intents,
 * stuck detection with recovery targets, and outfit hints from world
 * signals. Pure functions — the server stays authoritative for state;
 * these only interpret what the server (or the local schedule) already said.
 */
export type NpcArchetype = 'shopkeeper' | 'shopper' | 'socialiser'

export interface NpcDepthView {
  id: string
  archetype: NpcArchetype
  mood: number
  energy: number
  activity: string
  place: string
  shopOpen: boolean
  stock: number
  bagsCarried: number
  relationship: 'friend' | 'neutral' | 'rival'
}

export interface NpcIntent {
  kind: 'open_shop' | 'close_shop' | 'restock' | 'serve' | 'browse' | 'buy' | 'carry_bags'
    | 'gather' | 'chat' | 'join_activity' | 'idle'
  moveTargetPlace: string
  carriesBag: boolean
}

/** Deterministic archetype intent from schedule activity + shop state. */
export function intentForActivity(archetype: NpcArchetype, activity: string, shopOpen: boolean): NpcIntent {
  if (archetype === 'shopkeeper') {
    if (activity === 'open_shop') return { kind: shopOpen ? 'open_shop' : 'idle', moveTargetPlace: 'shop', carriesBag: false }
    if (activity === 'serve_customers') return { kind: 'serve', moveTargetPlace: 'shop', carriesBag: false }
    if (activity === 'restock') return { kind: 'restock', moveTargetPlace: 'shop', carriesBag: true }
    if (activity === 'close_shop') return { kind: 'close_shop', moveTargetPlace: 'shop', carriesBag: false }
  }
  if (archetype === 'shopper') {
    if (activity === 'browse') return { kind: 'browse', moveTargetPlace: 'market', carriesBag: false }
    if (activity === 'buy') return { kind: 'buy', moveTargetPlace: 'boutique', carriesBag: true }
    if (activity === 'carry_bags_home') return { kind: 'carry_bags', moveTargetPlace: 'plaza', carriesBag: true }
  }
  if (archetype === 'socialiser') {
    if (activity === 'gather') return { kind: 'gather', moveTargetPlace: 'plaza', carriesBag: false }
    if (activity === 'chat') return { kind: 'chat', moveTargetPlace: 'cafe', carriesBag: false }
    if (activity === 'join_activity') return { kind: 'join_activity', moveTargetPlace: 'park', carriesBag: false }
  }
  return { kind: 'idle', moveTargetPlace: 'plaza', carriesBag: false }
}

export interface NpcSample { x: number; z: number; t: number }

/** Stuck = position range stays tiny for >5s while the NPC intends to move. */
export function detectNpcStuck(samples: readonly NpcSample[], intendsMove: boolean): boolean {
  if (!intendsMove || samples.length < 2) return false
  const last = samples[samples.length - 1]
  const first = samples[0]
  if (last.t - first.t < 5) return false
  const xs = samples.map(s => s.x)
  const zs = samples.map(s => s.z)
  return Math.max(...xs) - Math.min(...xs) < 0.05 && Math.max(...zs) - Math.min(...zs) < 0.05
}

/** Recovery waypoint: a nearby offset point the walker detour-steers toward. */
export function recoveryWaypoint(pos: { x: number; z: number }, seed: number): { x: number; z: number } {
  const angle = (seed % 360) * (Math.PI / 180)
  return { x: pos.x + Math.cos(angle) * 3, z: pos.z + Math.sin(angle) * 3 }
}

/** Outfit layer hint from weather+hour (deterministic, mirrors server). */
export function outfitHint(weather: string, hour: number): { palette: string; layer: string } {
  const palette = weather === 'rain' ? 'rainproof' : 'warm'
  const layer = hour >= 10 && hour < 17 ? 'light' : 'warm'
  return { palette, layer }
}
