/**
 * ORVYNE destination catalogue.
 *
 * The world is data-driven: every destination declares its category, identity,
 * activities and the interactive object kinds it contains. The 3D scene and the
 * Explore panel read the same catalogue, so a destination never claims an
 * interaction the world cannot actually provide.
 */

export type DestinationCategory = 'residential' | 'commercial' | 'recreational' | 'cultural'

export interface Destination {
  id: string
  name: string
  category: DestinationCategory
  theme: string
  description: string
  activities: string[]
  interactions: string[]
  indoor: boolean
}

export const DESTINATION_CATEGORIES: Record<DestinationCategory, { label: string; icon: string }> = {
  residential: { label: 'Residential', icon: '⌂' },
  commercial: { label: 'Commercial', icon: '◫' },
  recreational: { label: 'Recreational', icon: '❋' },
  cultural: { label: 'Cultural', icon: '◈' },
}

export const DESTINATIONS: readonly Destination[] = [
  {
    id: 'luxury-residences',
    name: 'Luxury Residential District',
    category: 'residential',
    theme: 'marble-courtyard',
    description: 'Quiet courtyards, private gardens and residences with interactive doors, elevators and furniture.',
    activities: ['Tour a residence', 'Decorate a room', 'Host a home visit'],
    interactions: ['door', 'elevator', 'furniture', 'environmental_control'],
    indoor: false,
  },
  {
    id: 'apartment-towers',
    name: 'Modern Apartment Complex',
    category: 'residential',
    theme: 'glass-urban',
    description: 'Stacked apartments linked by elevators and shared rooftops with transit access.',
    activities: ['Ride the elevator', 'Visit the rooftop', 'Meet a neighbour'],
    interactions: ['elevator', 'door', 'bench', 'transit_interface'],
    indoor: true,
  },
  {
    id: 'waterfront-residences',
    name: 'Waterfront Residences',
    category: 'residential',
    theme: 'coastal-light',
    description: 'Harbour homes on stilts, a boardwalk and an archive that hides the Harbour Ledger story.',
    activities: ['Walk the boardwalk', 'Start the Harbour Ledger', 'Photograph the harbour'],
    interactions: ['door', 'bench', 'sign', 'streetlight'],
    indoor: false,
  },
  {
    id: 'mountain-retreats',
    name: 'Mountain Retreats',
    category: 'residential',
    theme: 'pine-mist',
    description: 'Timber cabins above the clouds with trail access and the Long Ascent adventure.',
    activities: ['Hike the trail', 'Rest by the fire', 'Start the Long Ascent'],
    interactions: ['door', 'furniture', 'environmental_control', 'bench'],
    indoor: true,
  },
  {
    id: 'countryside-villas',
    name: 'Countryside Villas',
    category: 'residential',
    theme: 'orchard-sun',
    description: 'Gated villas with orchards, a greenhouse and long garden paths.',
    activities: ['Tour a villa', 'Walk the orchard', 'Garden at the greenhouse'],
    interactions: ['door', 'bench', 'decoration', 'streetlight'],
    indoor: false,
  },
  {
    id: 'luxury-shopping-avenue',
    name: 'Luxury Shopping Avenue',
    category: 'commercial',
    theme: 'brass-vitrine',
    description: 'Boutiques and ateliers with interactive displays, vending points and streetlights.',
    activities: ['Browse boutiques', 'Inspect a window display', 'People-watch on a bench'],
    interactions: ['info_display', 'vending_machine', 'bench', 'streetlight'],
    indoor: false,
  },
  {
    id: 'jewellery-district',
    name: 'Jewellery District',
    category: 'commercial',
    theme: 'velvet-gold',
    description: 'Ateliers, a gem market and VELARIS exhibition cases in warm lamplight.',
    activities: ['Visit the VELARIS atelier', 'Inspect a gem display', 'Attend a design talk'],
    interactions: ['info_display', 'furniture', 'door', 'sign'],
    indoor: true,
  },
  {
    id: 'furniture-market',
    name: 'Furniture Market',
    category: 'commercial',
    theme: 'timber-hall',
    description: 'Workshops and showrooms where furniture can be tried, compared and collected.',
    activities: ['Try a chair', 'Compare materials', 'Collect a furniture design'],
    interactions: ['furniture', 'bench', 'info_display', 'vending_machine'],
    indoor: true,
  },
  {
    id: 'technology-centre',
    name: 'Technology Centre',
    category: 'commercial',
    theme: 'neon-lab',
    description: 'A demo hall for avatars, media walls and transit interfaces.',
    activities: ['Test an avatar pose', 'Read a tech display', 'Ride the transit loop'],
    interactions: ['info_display', 'vending_machine', 'escalator', 'transit_interface'],
    indoor: true,
  },
  {
    id: 'libraries-bookstores',
    name: 'Libraries & Bookstores',
    category: 'commercial',
    theme: 'paper-lantern',
    description: 'Reading rooms, rare shelves and quiet benches; a natural starting point for cultural stories.',
    activities: ['Read a rare book', 'Sit in the reading room', 'Browse the poetry shelf'],
    interactions: ['furniture', 'bench', 'sign', 'info_display'],
    indoor: true,
  },
  {
    id: 'food-markets',
    name: 'Food Markets',
    category: 'commercial',
    theme: 'spice-market',
    description: 'Seasonal stalls, cooking counters and the Festival at the Market story.',
    activities: ['Taste a stall', 'Cook at the counter', 'Start the festival story'],
    interactions: ['vending_machine', 'bench', 'info_display', 'furniture'],
    indoor: false,
  },
  {
    id: 'entertainment-complex',
    name: 'Entertainment Complex',
    category: 'commercial',
    theme: 'midnight-arcade',
    description: 'Arcade cabinets, a cinema lobby and escalators between floors.',
    activities: ['Play an arcade game', 'Watch a short film', 'Ride the escalator'],
    interactions: ['vending_machine', 'info_display', 'escalator', 'atm'],
    indoor: true,
  },
  {
    id: 'orvyne-beach',
    name: 'ORVYNE Beach',
    category: 'recreational',
    theme: 'sunlit-sand',
    description: 'A long beach with boardwalk lights, benches and sunset photography spots.',
    activities: ['Swim', 'Photograph the sunset', 'Walk the boardwalk'],
    interactions: ['bench', 'streetlight', 'sign', 'transit_interface'],
    indoor: false,
  },
  {
    id: 'island-getaway',
    name: 'Island Getaway',
    category: 'recreational',
    theme: 'palm-lagoon',
    description: 'A small island reached by the transit loop, with a pavilion and diving deck.',
    activities: ['Take the ferry', 'Explore the lagoon', 'Picnic at the pavilion'],
    interactions: ['transit_interface', 'bench', 'door', 'environmental_control'],
    indoor: false,
  },
  {
    id: 'botanical-gardens',
    name: 'Botanical Gardens',
    category: 'recreational',
    theme: 'glasshouse-green',
    description: 'Glasshouses, labelled beds and shaded seating across every biome.',
    activities: ['Walk the glasshouse', 'Photograph a rare bloom', 'Rest in the shade'],
    interactions: ['bench', 'sign', 'environmental_control', 'decoration'],
    indoor: false,
  },
  {
    id: 'theme-parks',
    name: 'Theme & Amusement Parks',
    category: 'recreational',
    theme: 'candy-lights',
    description: 'Rides, arcade booths and a ferris wheel with elevator access.',
    activities: ['Ride the wheel', 'Play a booth game', 'Watch the parade'],
    interactions: ['elevator', 'vending_machine', 'bench', 'streetlight'],
    indoor: false,
  },
  {
    id: 'sports-complex',
    name: 'Sports Complex',
    category: 'recreational',
    theme: 'track-green',
    description: 'Courts, a climbing wall and spectator seating with live activity boards.',
    activities: ['Join a match', 'Climb the wall', 'Watch from the stands'],
    interactions: ['bench', 'info_display', 'furniture', 'environmental_control'],
    indoor: true,
  },
  {
    id: 'wellness-centre',
    name: 'Wellness Centre',
    category: 'recreational',
    theme: 'stone-water',
    description: 'Thermal pools, quiet rooms and a garden for slow afternoons.',
    activities: ['Soak in the pool', 'Rest in the quiet room', 'Walk the garden'],
    interactions: ['furniture', 'bench', 'environmental_control', 'door'],
    indoor: true,
  },
  {
    id: 'orvyne-museum',
    name: 'ORVYNE Museum',
    category: 'cultural',
    theme: 'stone-gallery',
    description: 'Permanent collections and rotating exhibitions; home of the gallery story.',
    activities: ['Attend an exhibition', 'View a collection', 'Photograph an exhibit'],
    interactions: ['info_display', 'bench', 'door', 'sign'],
    indoor: true,
  },
  {
    id: 'art-galleries',
    name: 'Art Galleries',
    category: 'cultural',
    theme: 'white-cube',
    description: 'Small galleries with changing shows, artist talks and a shared guestbook.',
    activities: ['View a show', 'Attend a talk', 'Leave a guestbook note'],
    interactions: ['info_display', 'bench', 'furniture', 'sign'],
    indoor: true,
  },
  {
    id: 'historical-quarter',
    name: 'Historical Quarter',
    category: 'cultural',
    theme: 'cobblestone-dusk',
    description: 'Old streets, plaques and a square with lamplight and benches.',
    activities: ['Read a plaque', 'Walk the old streets', 'Photograph the square'],
    interactions: ['sign', 'streetlight', 'bench', 'door'],
    indoor: false,
  },
  {
    id: 'concert-venues',
    name: 'Concert Venues',
    category: 'cultural',
    theme: 'stage-purple',
    description: 'An indoor hall and an outdoor stage with lighting controls and a box office.',
    activities: ['Watch a performance', 'Tune the lights', 'Meet friends at the stage'],
    interactions: ['environmental_control', 'info_display', 'bench', 'vending_machine'],
    indoor: true,
  },
  {
    id: 'theatres',
    name: 'Theatres',
    category: 'cultural',
    theme: 'velvet-stage',
    description: 'A classic theatre with a foyer, box office and interactive programme stands.',
    activities: ['See a play', 'Read the programme', 'Explore the foyer'],
    interactions: ['door', 'info_display', 'bench', 'furniture'],
    indoor: true,
  },
  {
    id: 'cultural-festivals',
    name: 'Cultural Festivals',
    category: 'cultural',
    theme: 'lantern-festival',
    description: 'Seasonal festival grounds that change with ORVYNE\'s calendar.',
    activities: ['Join a seasonal activity', 'Try festival food', 'Watch a procession'],
    interactions: ['vending_machine', 'streetlight', 'bench', 'decoration'],
    indoor: false,
  },
]

const DESTINATION_INDEX = new Map(DESTINATIONS.map(destination => [destination.id, destination]))

export function findDestination(id: string): Destination | undefined {
  return DESTINATION_INDEX.get(id)
}

export function destinationsByCategory(category?: DestinationCategory): Destination[] {
  return category ? DESTINATIONS.filter(destination => destination.category === category) : [...DESTINATIONS]
}

/** Every other destination reachable from the current venue, optionally filtered. */
export function travelOptions(currentId: string | null, category?: DestinationCategory, query?: string): Destination[] {
  const needle = query?.trim().toLowerCase()
  return destinationsByCategory(category).filter(destination => {
    if (destination.id === currentId) return false
    if (!needle) return true
    return `${destination.name} ${destination.category} ${destination.activities.join(' ')}`.toLowerCase().includes(needle)
  })
}

export interface DestinationVisit { destination_id: string; visit_count?: number; category?: string }

export interface DiscoveryProgress {
  discovered: number
  total: number
  percent: number
  byCategory: Record<DestinationCategory, { discovered: number; total: number }>
}

export function discoveryProgress(visits: readonly DestinationVisit[]): DiscoveryProgress {
  const visited = new Set(visits.map(visit => visit.destination_id))
  const byCategory = {
    residential: { discovered: 0, total: 0 },
    commercial: { discovered: 0, total: 0 },
    recreational: { discovered: 0, total: 0 },
    cultural: { discovered: 0, total: 0 },
  } satisfies Record<DestinationCategory, { discovered: number; total: number }>
  for (const destination of DESTINATIONS) {
    byCategory[destination.category].total += 1
    if (visited.has(destination.id)) byCategory[destination.category].discovered += 1
  }
  const total = DESTINATIONS.length
  const discovered = [...visited].filter(id => DESTINATION_INDEX.has(id)).length
  return { discovered, total, percent: total ? Math.round((discovered / total) * 100) : 0, byCategory }
}

export interface DiscoveryPreferences {
  indoor?: boolean
  activities?: readonly string[]
  visited?: readonly string[]
  limit?: number
}

/** Deterministic recommendation: unvisited first, matching indoor/activity hints. */
export function suggestDestinations(preferences: DiscoveryPreferences = {}): Destination[] {
  const visited = new Set(preferences.visited ?? [])
  const wantedActivities = (preferences.activities ?? []).map(activity => activity.toLowerCase())
  const scored = DESTINATIONS.map(destination => {
    let score = 0
    if (!visited.has(destination.id)) score += 4
    if (preferences.indoor !== undefined && destination.indoor === preferences.indoor) score += 2
    if (wantedActivities.length) {
      const haystack = [...destination.activities, ...destination.interactions].join(' ').toLowerCase()
      score += wantedActivities.filter(activity => haystack.includes(activity)).length * 3
    }
    return { destination, score }
  })
  return scored
    .sort((a, b) => b.score - a.score || a.destination.name.localeCompare(b.destination.name))
    .slice(0, preferences.limit ?? 4)
    .map(entry => entry.destination)
}
