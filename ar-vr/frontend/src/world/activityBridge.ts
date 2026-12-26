/**
 * ORVYNE activity bridge.
 *
 * Maps world events to meaningful activities and progression intents. The
 * bridge never awards XP itself: it produces a `ProgressionIntent` that the
 * authoritative server applies with its own rules and dedupe keys
 * (`progression_service.EVENT_XP_RULES`). That keeps "what happened in the
 * world" and "what the player earned" separate and auditable.
 *
 * Activities are declarative. Adding a new activity is a definition, not code.
 */

import type { WorldEvent } from './worldEvents'

export type ActivityCategory =
  | 'construction' | 'wardrobe' | 'fitting' | 'exploration'
  | 'creation' | 'social' | 'narrative' | 'world-building'
  | 'leisure'

export interface ActivityDefinition {
  id: string
  label: string
  category: ActivityCategory
  /** World event kind that triggers this activity. */
  trigger: string
  /** Optional destination kinds where it applies (interior, exterior, home). */
  destinationKinds?: string[]
  /** Server progression event kind (a key in EVENT_XP_RULES). */
  progressionEvent: string
  /** Default XP for display; the server remains authoritative. */
  xp: number
}

export interface ActivityRecord {
  activityId: string
  category: ActivityCategory
  label: string
  eventId: string
  destinationId: string | null
  timestamp: number
}

export interface ProgressionIntent {
  eventKind: string
  /** Dedupe key so replaying the same world event never double-awards. */
  dedupeKey: string
  destinationId: string | null
  /** Destination kind from the world event, for server journey context rules. */
  destinationKind?: string | null
  activityId: string
}

export interface ActivityBridgeOptions {
  /** Called for each matched activity, in event order. */
  onActivity?: (record: ActivityRecord) => void
  /** Called with a progression intent for the server. */
  onProgression?: (intent: ProgressionIntent) => void
}

const DEFAULT_DEFINITIONS: readonly ActivityDefinition[] = [
  { id: 'home-built', label: 'Build your home', category: 'construction', trigger: 'home.built', progressionEvent: 'batisse_home_built', xp: 30 },
  { id: 'room-discovered', label: 'Discover a room', category: 'construction', trigger: 'room.discovered', progressionEvent: 'room_discovered', xp: 10 },
  { id: 'furniture-placed', label: 'Place furniture', category: 'construction', trigger: 'furniture.placed', progressionEvent: 'furniture_placed', xp: 5 },
  { id: 'wardrobe-opened', label: 'Open your wardrobe', category: 'wardrobe', trigger: 'station.opened', progressionEvent: 'wardrobe_synced', xp: 15 },
  { id: 'outfit-saved', label: 'Save an outfit', category: 'wardrobe', trigger: 'outfit.saved', progressionEvent: 'look_saved', xp: 20 },
  { id: 'garment-tried', label: 'Try on a garment', category: 'fitting', trigger: 'garment.tried', progressionEvent: 'tryon_generated', xp: 15 },
  { id: 'destination-explored', label: 'Explore a destination', category: 'exploration', trigger: 'destination.entered', progressionEvent: 'destination_visited', xp: 5 },
  { id: 'jewellery-created', label: 'Create jewellery', category: 'creation', trigger: 'jewellery.created', progressionEvent: 'velaris_design_generated', xp: 12 },
  { id: 'creation-saved', label: 'Save a world creation', category: 'world-building', trigger: 'creation.saved', progressionEvent: 'space_saved', xp: 15 },
  { id: 'friend-met', label: 'Meet a friend', category: 'social', trigger: 'presence.player_met', progressionEvent: 'npc_conversation', xp: 8 },
  { id: 'activity-completed', label: 'Complete a shared activity', category: 'social', trigger: 'presence.activity_completed', progressionEvent: 'shared_activity_completed', xp: 10 },
  { id: 'story-advanced', label: 'Advance a story', category: 'narrative', trigger: 'story.advanced', progressionEvent: 'story_advanced', xp: 10 },
  { id: 'luna-talked', label: 'Talk with Luna', category: 'narrative', trigger: 'luna.chatted', progressionEvent: 'luna_chat', xp: 6 },
  { id: 'door-interacted', label: 'Use a door', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'door_used', xp: 3 },
  { id: 'furniture-used', label: 'Use furniture', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'furniture_used', xp: 3 },
  { id: 'bench-sat', label: 'Sit on a bench', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'bench_sat', xp: 3 },
  { id: 'sign-read', label: 'Read a sign', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'sign_read', xp: 2 },
  { id: 'vending-used', label: 'Use a vending machine', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'vending_used', xp: 3 },
  { id: 'elevator-used', label: 'Use an elevator', category: 'exploration', trigger: 'object.interacted', progressionEvent: 'elevator_used', xp: 3 },
  { id: 'collection-completed', label: 'Complete a collection', category: 'exploration', trigger: 'collection.completed', progressionEvent: 'collection_completed', xp: 15 },
  { id: 'puzzle-solved', label: 'Solve an environmental puzzle', category: 'exploration', trigger: 'puzzle.solved', progressionEvent: 'puzzle_solved', xp: 10 },
  { id: 'fashion-competed', label: 'Complete a fashion competition', category: 'social', trigger: 'fashion.competition', progressionEvent: 'fashion_competed', xp: 25 },
  { id: 'home-visited', label: 'Visit another home', category: 'social', trigger: 'home.visited', progressionEvent: 'home_visited', xp: 12 },
  { id: 'garden-planted', label: 'Plant a garden', category: 'construction', trigger: 'garden.planted', progressionEvent: 'garden_planted', xp: 10 },
  { id: 'fish-caught', label: 'Catch a fish', category: 'leisure', trigger: 'fish.caught', progressionEvent: 'fish_caught', xp: 8 },
  { id: 'race-completed', label: 'Complete a race', category: 'leisure', trigger: 'race.completed', progressionEvent: 'race_completed', xp: 15 },
  { id: 'dance-performed', label: 'Perform a dance', category: 'leisure', trigger: 'dance.performed', progressionEvent: 'dance_performed', xp: 10 },
  { id: 'song-recorded', label: 'Record a music track', category: 'creation', trigger: 'song.recorded', progressionEvent: 'song_recorded', xp: 12 },
  { id: 'photo-awarded', label: 'Photo awarded in album', category: 'exploration', trigger: 'photo.awarded', progressionEvent: 'photo_awarded', xp: 12 },
  { id: 'friend-visited', label: 'Visit a friend\'s home', category: 'social', trigger: 'home.visited', progressionEvent: 'friend_home_visited', xp: 15 },
  { id: 'photo-shared', label: 'Share a photo album', category: 'social', trigger: 'photo.shared', progressionEvent: 'photo_shared', xp: 8 },
  { id: 'gift-exchanged', label: 'Exchange a gift', category: 'social', trigger: 'gift.exchanged', progressionEvent: 'gift_exchanged', xp: 10 },
]

export class ActivityBridge {
  private readonly byTrigger = new Map<string, ActivityDefinition[]>()
  private readonly records: ActivityRecord[] = []
  private readonly seen = new Set<string>()
  private readonly seenTimestamps = new Map<string, number>()
  private readonly maxSeenAgeMs = 24 * 60 * 60 * 1000 // 24h

  constructor(
    definitions: readonly ActivityDefinition[] = DEFAULT_DEFINITIONS,
    private readonly options: ActivityBridgeOptions = {},
  ) {
    for (const definition of definitions) {
      const list = this.byTrigger.get(definition.trigger) ?? []
      list.push(definition)
      this.byTrigger.set(definition.trigger, list)
    }
  }

  /** Reset the bridge state. Clears the seen dedup set and history. Call when starting a new game session. */
  reset(): void {
    this.seen.clear()
    this.seenTimestamps.clear()
    this.records.length = 0
  }

  /** Handle one world event. Returns the activities it produced (usually zero or one). */
  handle(event: WorldEvent): ActivityRecord[] {
    // Purge old seen entries outside the validity window
    const now = event.timestamp
    for (const [key, ts] of this.seenTimestamps) {
      if (now - ts > this.maxSeenAgeMs) {
        this.seen.delete(key)
        this.seenTimestamps.delete(key)
      }
    }
    const definitions = this.byTrigger.get(event.kind)
    if (!definitions?.length) return []
    const destinationKind = typeof event.payload?.destinationKind === 'string' ? event.payload.destinationKind : undefined
    const produced: ActivityRecord[] = []
    for (const definition of definitions) {
      if (definition.destinationKinds && destinationKind && !definition.destinationKinds.includes(destinationKind)) continue
      const record: ActivityRecord = {
        activityId: definition.id,
        category: definition.category,
        label: definition.label,
        eventId: event.id,
        destinationId: event.destinationId,
        timestamp: event.timestamp,
      }
      produced.push(record)
      this.records.push(record)
      this.options.onActivity?.(record)
      const dedupeKey = `${definition.progressionEvent}:${event.idempotencyKey ?? event.id}`
      if (!this.seen.has(dedupeKey)) {
        this.seen.add(dedupeKey)
        this.seenTimestamps.set(dedupeKey, now)
        this.options.onProgression?.({
          eventKind: definition.progressionEvent,
          dedupeKey,
          destinationId: event.destinationId,
          destinationKind: destinationKind ?? null,
          activityId: definition.id,
        })
      }
    }
    return produced
  }

  history(): ActivityRecord[] { return [...this.records] }

  definitionsFor(trigger: string): readonly ActivityDefinition[] { return this.byTrigger.get(trigger) ?? [] }

  static defaultDefinitions(): readonly ActivityDefinition[] { return DEFAULT_DEFINITIONS }
}

export function summaryByCategory(records: readonly ActivityRecord[]): Record<ActivityCategory, number> {
  const summary: Record<ActivityCategory, number> = {
    construction: 0, wardrobe: 0, fitting: 0, exploration: 0,
    creation: 0, social: 0, narrative: 0, 'world-building': 0, leisure: 0,
  }
  for (const record of records) {
    const cat = record.category
    if (cat in summary) summary[cat] += 1
  }
  return summary
}
