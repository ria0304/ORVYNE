/**
 * Who inhabits a venue interior, and what they are doing there.
 *
 * A venue is not populated by three identical patrollers: commercial
 * destinations are staffed (a shopkeeper at a post, a cashier, and a shopper
 * browsing), cultural ones have a guide, and everywhere else the inhabitants
 * are simply visitors/residents going about their visit. Staff work to the
 * world clock: outside opening hours they stay at their post, stop greeting
 * customers, and say so.
 *
 * This module is pure (category + world hour in, plan out) so the roster is
 * testable without a running Three.js scene. `VenueExplorer` executes it.
 */

import type { DestinationCategory } from './worldDestinations'

export type VenueNpcRole = 'shopkeeper' | 'cashier' | 'shopper' | 'guide' | 'visitor' | 'resident'

export interface VenueNpcPlanEntry {
  name: string
  role: VenueNpcRole
  /** Staff hold a post; everyone else patrols the room. */
  stationed: boolean
  /** Whether the venue is in staffed hours (world clock). */
  staffedNow: boolean
  lines: string[]
}

export const VENUE_OPENS_HOUR = 9
export const VENUE_CLOSES_HOUR = 21

export function venueStaffedNow(worldHour: number): boolean {
  const hour = Number.isFinite(worldHour) ? ((worldHour % 24) + 24) % 24 : 12
  return hour >= VENUE_OPENS_HOUR && hour < VENUE_CLOSES_HOUR
}

const NAMES = ['Aster', 'Bryn', 'Cato'] as const

/**
 * The inhabitant roster for a venue category at a world hour (0–23).
 * Always three inhabitants, matching the scene's avatar budget.
 */
export function venueNpcPlan(
  category: DestinationCategory | undefined,
  worldHour: number,
  venueName: string,
): VenueNpcPlanEntry[] {
  const staffedNow = venueStaffedNow(worldHour)
  const openLine = staffedNow
    ? 'Welcome in — shout if you need a hand.'
    : 'We are closed for the day now; the displays will be refreshed tomorrow.'
  switch (category) {
    case 'commercial':
      return [
        { name: NAMES[0], role: 'shopkeeper', stationed: true, staffedNow, lines: [openLine, `${venueName} keeps its best pieces here — take your time.`] },
        { name: NAMES[1], role: 'cashier', stationed: true, staffedNow, lines: [staffedNow ? 'Bring anything you like to the counter when you are ready.' : 'The counter is closed now; come back in the morning.', 'The new pieces arrived this morning.'] },
        { name: NAMES[2], role: 'shopper', stationed: false, staffedNow, lines: ['Just browsing — although that one is calling my name.', 'I heard the next district gathering is going to be worth the walk.'] },
      ]
    case 'cultural':
      return [
        { name: NAMES[0], role: 'guide', stationed: true, staffedNow, lines: [staffedNow ? 'Happy to walk you through the highlights — ask me anything.' : 'The tour has finished for today; the exhibits reopen at nine.', `${venueName} always feels different when the light shifts.`] },
        { name: NAMES[1], role: 'visitor', stationed: false, staffedNow, lines: ['Take your time; the best corners are the quiet ones.', 'I could stand here all afternoon.'] },
        { name: NAMES[2], role: 'visitor', stationed: false, staffedNow, lines: ['Every venue has a station worth trying at least once.', 'Luna seems to know this place as well as you do.'] },
      ]
    case 'residential':
      return [
        { name: NAMES[0], role: 'resident', stationed: false, staffedNow, lines: ['Mind the step — the light in here never fails to cheer me up.', 'The neighbours were just talking about the garden.'] },
        { name: NAMES[1], role: 'resident', stationed: false, staffedNow, lines: ['Make yourself at home; put the kettle on if you like.', 'Quiet evenings like this are the best of the district.'] },
        { name: NAMES[2], role: 'visitor', stationed: false, staffedNow, lines: ['What a lovely place to visit.', 'If you find something you love here, save it before you leave.'] },
      ]
    default:
      return [
        { name: NAMES[0], role: 'visitor', stationed: false, staffedNow, lines: [`${venueName} always feels different when the light shifts.`, 'Take your time; the best corners are the quiet ones.'] },
        { name: NAMES[1], role: 'visitor', stationed: false, staffedNow, lines: ['I heard the next district gathering is going to be worth the walk.', 'If you find something you love here, save it before you leave.'] },
        { name: NAMES[2], role: 'visitor', stationed: false, staffedNow, lines: ['Every venue has a station worth trying at least once.', 'Luna seems to know this place as well as you do.'] },
      ]
  }
}

export function isVenueStaff(role: VenueNpcRole): boolean {
  return role === 'shopkeeper' || role === 'cashier' || role === 'guide'
}
