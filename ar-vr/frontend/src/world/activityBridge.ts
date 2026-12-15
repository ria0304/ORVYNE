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
]

export class ActivityBridge {
  private readonly byTrigger = new Map<string, ActivityDefinition[]>()
  private readonly records: ActivityRecord[] = []
  private readonly seen = new Set<string>()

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

  /** Handle one world event. Returns the activities it produced (usually zero or one). */
  handle(event: WorldEvent): ActivityRecord[] {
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
    creation: 0, social: 0, narrative: 0, 'world-building': 0,
  }
  for (const record of records) summary[record.category] += 1
  return summary
}
