/**
 * Who inhabits a venue interior, and what they are doing there.
 *
 * A venue is not populated by three identical patrollers. Its inhabitants are
 * drawn from the same persistent identity catalogue the gateway uses for the
 * street and home (`worldInhabitants.ts` / `NPC_CATALOG`), so Juno is the same
 * shopkeeper in every boutique and Orin remembers a conversation from the
 * library. Commercial destinations are staffed (a shopkeeper at a post, a
 * cashier, and a shopper browsing), cultural ones have a guide, and everywhere
 * else the inhabitants are simply visitors/residents going about their day.
 *
 * This module is pure (destination/category + world hour in, plan out) so the
 * roster is testable without a running Three.js scene. `VenueExplorer`
 * executes it and routes conversation through `/api/npcs/{id}/interact`, which
 * owns per-user familiarity, affinity and dialogue history.
 */

import type { DestinationCategory } from './worldDestinations'
import {
  inhabitantActivity,
  relationshipWith,
  venueInhabitants,
  type WorldInhabitant,
} from './worldInhabitants'

export type VenueNpcRole = 'shopkeeper' | 'cashier' | 'shopper' | 'guide' | 'visitor' | 'resident'

export interface VenueNpcPlanEntry {
  /** Gateway NPC id, used for persistent conversation and memory. */
  npcId: string
  name: string
  /** Behavioural role in this venue (may differ from the catalogue role). */
  role: VenueNpcRole
  /** Role as reported by the gateway catalogue, e.g. `shop_assistant`. */
  catalogueRole: string
  color: number
  traits: string[]
  interests: string[]
  /** What they are doing at this world hour. */
  activity: string
  /** Staff hold a post; everyone else patrols the room. */
  stationed: boolean
  /** Whether the venue is in staffed hours (world clock). */
  staffedNow: boolean
  /** Local fallback lines used only when the gateway is unreachable. */
  lines: string[]
  relationships: Record<string, { name: string; relation: string }>
}

export const VENUE_OPENS_HOUR = 9
export const VENUE_CLOSES_HOUR = 21

export function venueStaffedNow(worldHour: number): boolean {
  const hour = Number.isFinite(worldHour) ? ((worldHour % 24) + 24) % 24 : 12
  return hour >= VENUE_OPENS_HOUR && hour < VENUE_CLOSES_HOUR
}

function localLines(
  inhabitant: WorldInhabitant,
  role: VenueNpcRole,
  activity: string,
  venueName: string,
  staffedNow: boolean,
): string[] {
  const interest = inhabitant.interests[0] ?? 'the neighbourhood'
  const second = inhabitant.interests[1] ?? interest
  switch (role) {
    case 'shopkeeper':
      return staffedNow
        ? [
            `Welcome in — ${activity} at the moment, but I can help.`,
            `${venueName} keeps its best pieces here. ${interest.charAt(0).toUpperCase()}${interest.slice(1)} is what I would show you first.`,
          ]
        : [`We are closed for the day now; I am ${activity}.`, 'The displays will be refreshed tomorrow.']
    case 'cashier':
      return staffedNow
        ? [
            `Bring anything you like to the counter. I have been ${activity}.`,
            `We have new pieces in. ${second.charAt(0).toUpperCase()}${second.slice(1)} has been popular today.`,
          ]
        : ['The counter is closed now; come back in the morning.']
    case 'guide':
      return staffedNow
        ? [
            `Happy to walk you through the highlights — I have been ${activity}.`,
            `${venueName} always feels different when the light shifts.`,
          ]
        : ['The tour has finished for today; the exhibits reopen at nine.']
    case 'shopper':
      return [
        `Just browsing — ${activity}, actually.`,
        `I heard ${second} is worth a look while you are here.`,
      ]
    case 'resident':
      return [
        `Make yourself at home — I have been ${activity}.`,
        `Quiet afternoons like this are the best of the district.`,
      ]
    default:
      return [
        `I am ${activity}; ${interest} caught my eye too.`,
        `Take your time — the best corners of ${venueName} are the quiet ones.`,
      ]
  }
}

/**
 * The inhabitant roster for a venue category at a world hour (0–23).
 * Always three inhabitants, matching the scene's avatar budget, and always the
 * same three for a given destination.
 */
export function venueNpcPlan(
  category: DestinationCategory | undefined,
  worldHour: number,
  venueName: string,
  destinationId = 'venue',
): VenueNpcPlanEntry[] {
  const staffedNow = venueStaffedNow(worldHour)
  const identities = venueInhabitants(destinationId, category)
  const roles: VenueNpcRole[] = category === 'commercial'
    ? ['shopkeeper', 'cashier', 'shopper']
    : category === 'cultural'
      ? ['guide', 'visitor', 'visitor']
      : category === 'residential'
        ? ['resident', 'resident', 'visitor']
        : ['visitor', 'visitor', 'visitor']
  return identities.map((inhabitant, index) => {
    const role = roles[index] ?? 'visitor'
    const activity = inhabitantActivity(inhabitant, worldHour)
    return {
      npcId: inhabitant.npcId,
      name: inhabitant.name,
      role,
      catalogueRole: inhabitant.role,
      color: inhabitant.color,
      traits: [...inhabitant.traits],
      interests: [...inhabitant.interests],
      activity,
      // Staff hold their post only during opening hours; after closing they
      // are off duty and wander like everyone else.
      stationed: staffedNow && (role === 'shopkeeper' || role === 'cashier' || role === 'guide'),
      staffedNow,
      lines: localLines(inhabitant, role, activity, venueName, staffedNow),
      relationships: inhabitant.relationships,
    }
  })
}

/**
 * A short, honest description of two inhabitants talking to each other.
 * Uses the shared relationship graph when the pair already know each other.
 */
export function venueSocialExchange(
  first: VenueNpcPlanEntry,
  second: VenueNpcPlanEntry,
  seed = 0,
): string {
  const a = { npcId: first.npcId, relationships: first.relationships }
  const b = { npcId: second.npcId, relationships: second.relationships }
  const related = relationshipWith(a, b) ?? relationshipWith(b, a)
  const topic = first.interests.length ? first.interests[Math.abs(seed) % first.interests.length] : 'the neighbourhood'
  const otherTopic = second.interests.length ? second.interests[Math.abs(seed >> 3) % second.interests.length] : 'the district'
  if (related) return `${first.name} and ${second.name} fall into an easy conversation about ${topic}.`
  return `${first.name} and ${second.name} compare notes about ${topic} and ${otherTopic}.`
}

export function isVenueStaff(role: VenueNpcRole): boolean {
  return role === 'shopkeeper' || role === 'cashier' || role === 'guide'
}

/**
 * Pick what an inhabitant says given how familiar they are with the player
 * (gateway familiarity points from `/api/npcs/{id}/interact`):
 * 0 = stranger greeting, 1 = recognised regular, 2+ = friend who remembers.
 * Closed staff always use their closing line — a shopkeeper off duty does
 * not suddenly pitch you from the doorway.
 */
export function venueNpcLine(entry: VenueNpcPlanEntry, familiarity = 0, seed = 0): string {
  const points = Number.isFinite(familiarity) ? Math.max(0, familiarity) : 0
  if (!entry.staffedNow && isVenueStaff(entry.role)) {
    return entry.lines[entry.lines.length - 1] ?? entry.lines[0] ?? `I am ${entry.activity}.`
  }
  const interest = entry.interests[0] ?? 'the neighbourhood'
  if (points >= 3) {
    return `Good to see you again — I was ${entry.activity}. ${interest.charAt(0).toUpperCase()}${interest.slice(1)} still has my eye; it will have yours too.`
  }
  if (points >= 1) {
    return `Back again — welcome. I was ${entry.activity}; ask me before you choose.`
  }
  const index = Math.abs(Math.floor(seed)) % Math.max(1, entry.lines.length)
  return entry.lines[index] ?? `I am ${entry.activity}.`
}
