/**
 * GameRuntime — the coordinator.
 *
 * Owns the central store (`gameState.ts`), the unified gateway port
 * (`gameGateway.ts`) and the headless world runtime (`src/world`). Every
 * gameplay interaction (destination changes, venue objects, outfit/mission
 * flow, inventory purchases, home edits, visits) goes through here:
 *
 *   UI / 3D loop ──dispatch(GameEvent)──▶ store ──▶ React (useSyncExternalStore)
 *        │                                    │
 *        └─ runtime methods (async) ─ gateway ┘ side-effects: world runtime
 *                                                             + activity bridge
 *
 * Panels no longer fetch service state independently: WYA wardrobe/mall,
 * TryOn fit, VELARIS catalogue and BATISSE home build are loaded, cached and
 * mutated through the `services` facades below, which dispatch typed events
 * into the one inventory/home slices.
 */
import { audioEngine, playChime, saveAudioSettings, sanitiseAudioSettings, type AudioSettings } from '../../lib/audioEngine'
import { rumbleGamepad } from '../../lib/haptics'
import { recordNpcWorldEvent, recentNpcWorldEvents } from '../../lib/npcWorldEvents'
import type { AvatarProps } from '../avatar/types'
import type { AvatarModelSpec } from '../../lib/avatarModel'
import type { HomeFurnitureItem, Look, LookItem } from '../state/types'
import type { LunaAppearanceState } from '../ui/LunaPanel'
import { DESTINATION_SITES, DYNAMIC_SLOT_COUNT, dynamicDestinationId, dynamicSites, makeDynamicSite, registerDynamicSite } from '../world/destinations'
import { blueprintFromCreationScene, registerDynamicBlueprint } from '../../lib/venues3d'
import type { DestinationCategory } from '../../lib/worldDestinations'
import { cityRouteTo } from '../world/cityNetworkBridge'
import { createLaneWorldRuntime } from '../world/worldRuntimeBridge'
import { clampPreviewScale } from '../world/characterLife'
import {
  atMissionSpot, locationForMission, locationIdNear, metersBetween, missionDistanceM, outfitToLook, STARTER_LOOKS,
} from '../state/mission'
import {
  beginActivity, performActivityAction, tickActivity, cancelActivity,
  remainingSeconds, activityPercent, ActionQuality, ActivityStatus,
  ActivityState, ActivityContext,
  activitiesForDestination, DestinationActivity, allDestinationActivities,
  contextualActivityOpportunities, recordCompletion, loadCompletions,
} from '../../lib/destinationActivities'
import {
  getCareers, startCareerProject, claimCareerProject, abandonCareerProject,
  type CareerProfile, type ClaimResult,
} from '../../lib/careers'
import {
  readResumeSave, saveGameSettings, sanitiseGameSettings,
  type GameSettings, type ResumeSave, type ResumeSaveInput,
} from '../settings'
import { saveQualityTier, type QualityTier } from '../world/quality'
import { saveLunaVoiceSettings, stopLunaVoice, type LunaVoiceSettings } from '../luna/lunaVoice'
import { GameStore, selectActiveMission, selectSoundOn, WELCOME_LINE, type CentralGameState } from './gameState'
import { gameEventToWorldEvent, type GameEvent, type EmoteKind } from './gameEvents'
import { createGameGateway, type GameGateway } from './gameGateway'
import type { FitReport, MallProduct, VelarisPiece } from '../net/fashionApi'
import { profileToAvatar } from '../net/gameApi'
import type { NearTarget, VenueNearInfo } from '../world/worldTypes'
import type { NpcDepthState } from '../net/npcDepthApi'
import type { WorldRuntime } from '../../world/worldRuntime'
import type { InteractionRequest, InteractionResult } from '../../world/worldRuntime'

const errText = (err: unknown, fallback: string): string =>
  err instanceof Error ? err.message : fallback

export interface GameRuntimeOptions {
  gateway?: GameGateway
  world?: WorldRuntime
  store?: GameStore
}

export class GameRuntime {
  readonly store: GameStore
  readonly gateway: GameGateway
  readonly world: WorldRuntime
  /** Service facades — the only panel-facing path to WYA/TryOn/VELARIS/BATISSE. */
  readonly services: {
    inventory: GameRuntime['inventoryService']
    wya: GameRuntime['wyaService']
    tryon: GameRuntime['tryonService']
    velaris: GameRuntime['velarisService']
    batisse: GameRuntime['batisseService']
  }
  /** Resume snapshot captured once at construction (world mount restores it). */
  readonly initialResume: ResumeSave | null = readResumeSave()
  private emoteNonce = 0
  private travelNonce = 0
  private teleportNonce = 0
  private acceptedMissionRef = false
  private lastLunaSpokeAt = 0
  private activeActivities = new Map<string, ActivityState>()
  private arcadeZonePhase = 0
  private cafeOrderIndex = 0
  private cafeRecipes: ReadonlyArray<{ id: string; name: string; ingredients: string[] }> = [
    { id: 'espresso', name: 'Espresso', ingredients: ['shot', 'water'] },
    { id: 'cappuccino', name: 'Cappuccino', ingredients: ['shot', 'steamed milk', 'foam'] },
    { id: 'latte', name: 'Latte', ingredients: ['shot', 'steamed milk'] },
    { id: 'americano', name: 'Americano', ingredients: ['shot', 'hot water'] },
    { id: 'mocha', name: 'Mocha', ingredients: ['shot', 'chocolate syrup', 'steamed milk'] },
  ]
  private gardenPlants: Map<string, { stage: 'seed'|'growing'|'ready'|'harvested'; progress: number; watered?: boolean }> = new Map()
  /** Wall-clock guards so button-spam cannot substitute for timing/sowing skill. */
  private lastArcadeAttemptAt = 0
  private lastCafeAttemptAt = 0
  private lastGardenAttemptAt = 0
  private lastSkillAttemptAt = 0
  private lastSwimAt = 0
  private lastWheelAttemptAt = 0
  private lastClimbAt = 0
  private lastClimbYaw: number | null = null
  private activityTickTimer: ReturnType<typeof setInterval> | null = null
  /** Stable id of the currently active destination activity. */
  private currentActivityId: string | null = null
  /** The shopkeeper NPC the player is currently buying from, so purchases
   *  update the right shopkeeper's stock/goal instead of every shopkeeper. */
  private currentShopkeeperId: string | null = null
  private inventoryInflight: Promise<void> | null = null
  private ownedItemsInflight: Promise<void> | null = null
  private mallInflight: Promise<void> | null = null
  private velarisInflight: { slot: string; promise: Promise<void> } | null = null
  /** One idempotency key per purchase intent, reused across ambiguous retries. */
  private readonly purchaseIntentKeys = new Map<string, string>()

  private intentKey(intent: string): string {
    const existing = this.purchaseIntentKeys.get(intent)
    if (existing) return existing
    const key = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `buy-${Date.now()}-${Math.random().toString(36).slice(2)}`
    this.purchaseIntentKeys.set(intent, key)
    return key
  }

  constructor(options: GameRuntimeOptions = {}) {
    this.gateway = options.gateway ?? createGameGateway()
    this.store = options.store ?? new GameStore()
    this.world = options.world ?? createLaneWorldRuntime({ services: this.gateway.world })
    this.services = {
      inventory: this.inventoryService,
      wya: this.wyaService,
      tryon: this.tryonService,
      velaris: this.velarisService,
      batisse: this.batisseService,
    }
    // Destination timers (arcade phase, café windows, garden growth, timed
    // expiry) must advance while the player is simply standing there, not
    // only when they happen to press E. A light 500 ms heartbeat drives the
    // same tick path the interact handler uses; it no-ops when idle.
    if (typeof setInterval === 'function') {
      this.activityTickTimer = setInterval(() => {
        if (this.hasActiveActivity() || this.cafeStep > 0 || this.gardenPlants.size > 0) {
          this.tickDestinationActivities(Date.now())
        }
      }, 500)
      ;(this.activityTickTimer as unknown as { unref?: () => void }).unref?.()
    }
  }

  getState(): CentralGameState { return this.store.getState() }
  subscribe(listener: () => void): () => void { return this.store.subscribe(listener) }

  /** Begin a destination activity, recording its state locally and in the store. */
  beginDestinationActivity(activity: DestinationActivity): ActivityState {
    const state = beginActivity(activity)
    this.activeActivities.set(activity.id, state)
    this.currentActivityId = activity.id
    this.initBespokeActivity(activity)
    this.dispatch({ type: 'activity.started', activityId: activity.id, state })
    return state
  }

  /** Reset the per-activity minigame state for a bespoke destination activity. */
  private initBespokeActivity(activity: DestinationActivity): void {
    if (activity.id === 'botanical-gardens:walk-the-glasshouse') {
      this.initGardenPlants()
      this.lastGardenAttemptAt = 0
    } else if (activity.id === 'food-markets:cook-at-the-counter') {
      this.cafeStep = activity.goal
      this.cafeStepStart = Date.now()
      this.lastCafeAttemptAt = 0
    } else if (activity.id === 'orvyne-beach:swim') {
      this.lastSwimAt = 0
    } else if (activity.id === 'theme-parks:ride-the-wheel') {
      this.lastWheelAttemptAt = 0
    } else if (activity.id === 'sports-complex:climb-the-wall') {
      this.lastClimbAt = 0
      this.lastClimbYaw = null
    } else if (activity.id === 'entertainment-complex:play-an-arcade-game') {
      this.lastArcadeAttemptAt = 0
    }
  }

  /** Perform one action on the currently active activity. */
  performDestinationAction(activityId: string, quality: ActionQuality = 'hit'): ActivityState | null {
    const state = this.activeActivities.get(activityId)
    if (!state) return null
    const activity = this.getActivity(activityId)
    if (!activity) return null
    const previous = state.status
    const newState = performActivityAction(activity, state, Date.now(), quality)
    this.activeActivities.set(activityId, newState)
    this.dispatch({ type: 'activity.progressed', activityId, state: newState })
    if (newState.status !== previous) {
      if (newState.status === 'completed') {
        if (this.currentActivityId === activityId) this.currentActivityId = null
        this.dispatch({ type: 'activity.completed', activityId })
        this.dispatch({ type: 'ui.rewardFx', coins: true, glow: true })
        rumbleGamepad('reward')
        // Only sync when the action drives the activity to completion; repeat
        // actions on an already-completed activity must not re-award or re-post.
        void this.syncCompletedActivity(activity)
      } else if (newState.status === 'failed') {
        if (this.currentActivityId === activityId) this.currentActivityId = null
        this.dispatch({ type: 'activity.failed', activityId })
        this.luna(newState.message)
      }
    }
    return newState
  }

  /** Tick all active activities (advance timers, check expirations). */
  tickDestinationActivities(now = Date.now()): ActivityState[] {
    // Advance arcade minigame timing zone (wall-clock based, so it moves
    // continuously whether or not the player is pressing anything).
    this.tickArcadeMinigame(now)
    // Advance café order windows and garden plant growth.
    this.tickCafeOrder(now)
    this.tickGarden(now)
    const results: ActivityState[] = []
    for (const [activityId, state] of this.activeActivities) {
      const activity = this.getActivity(activityId)
      if (!activity) continue
      const newState = tickActivity(activity, state, now)
      this.activeActivities.set(activityId, newState)
      if (newState.status !== state.status) {
        results.push(newState)
        this.dispatch({ type: 'activity.progressed', activityId, state: newState })
        if (newState.status === 'failed' && state.status === 'active') {
          if (this.currentActivityId === activityId) this.currentActivityId = null
          this.dispatch({ type: 'activity.failed', activityId })
          this.luna(newState.message)
        }
      }
    }
    return results
  }

  /** Arcade marker phase (0..1) at a wall-clock instant: a 15 s triangle
   *  wave 0→1→0. Derived from absolute time so the marker keeps sweeping
   *  while the player watches it, instead of advancing 16 ms per press. */
  arcadePhaseAt(now = Date.now()): number {
    const cycleMs = 15000
    const t = ((now % cycleMs) + cycleMs) % cycleMs
    return t < cycleMs / 2 ? t / (cycleMs / 2) : 1 - (t - cycleMs / 2) / (cycleMs / 2)
  }

  /** Refresh the stored arcade phase for the current instant. */
  tickArcadeMinigame(now = Date.now()): void {
    this.arcadeZonePhase = this.arcadePhaseAt(now)
  }

  /** Determine if the current arcade zone position is a hit.
   *  The gold zone is the peak window (phase 0.4–0.6, ~1.5 s on the rise
   *  and ~1.5 s on the fall per 15 s cycle). Pressing outside it misses.
   */
  arcadeZoneIsHit(now = Date.now()): boolean {
    const phase = this.arcadePhaseAt(now)
    return phase >= 0.4 && phase <= 0.6
  }

  /** Café order state: tracks steps through a multi-step drink preparation. */
  private cafeStep = 0
  private cafeStepStart = 0
  private readonly cafeStepMessages: readonly string[] = [
    'Starting your drink order',
    'Adding the shot',
    'Steaming the milk',
    'Adding foam',
    'Finalizing your drink',
  ]

  /** Advance the café order clock. A step window is 8 s; if it lapses with
   *  no well-timed press the window simply rolls over (retry the same step) —
   *  time alone never completes a drink. Only a hit (see interact) moves the
   *  order forward. */
  tickCafeOrder(now = Date.now()): void {
    if (this.cafeStep <= 0) return
    const stepDuration = 8000
    if (now - this.cafeStepStart > stepDuration) {
      this.cafeStepStart = now
    }
  }

  /** Determine if the current café order position is a hit. */
  cafeOrderIsHit(): boolean {
    // A hit when we are in the first half of the current step window.
    // The player must time their press within the step's active window.
    if (this.cafeStep <= 0) return false
    const stepDuration = 8000
    const elapsed = Date.now() - this.cafeStepStart
    return elapsed < stepDuration / 2
  }

  /** Get the current café order step message. */
  cafeStepMessage(): string {
    const index = Math.max(0, Math.min(this.cafeStep - 1, this.cafeStepMessages.length - 1))
    return this.cafeStepMessages[index]
  }

  /** Initialise garden plants when a botanical garden activity begins. */
  private initGardenPlants(): void {
    this.gardenPlants = new Map()
    // Start with 3 dry seed plants: nothing grows until the player waters it.
    for (let i = 0; i < 3; i++) {
      this.gardenPlants.set(`garden-plant-${i}`, { stage: 'seed', progress: Date.now(), watered: false })
    }
  }

  /** Advance plant growth stages. A plant only grows after being watered
   *  (seed → growing after 4 s watered, growing → ready after a further
   *  watering + 4 s). Unwatered plants stay dormant. */
  tickGarden(now = Date.now()): void {
    if (this.gardenPlants.size === 0) return
    const growMs = 4000
    for (const [plantId, plant] of this.gardenPlants) {
      if (!plant.watered) continue
      if (plant.stage === 'seed' && now - plant.progress > growMs) {
        this.gardenPlants.set(plantId, { ...plant, stage: 'growing', progress: now, watered: false })
      } else if (plant.stage === 'growing' && now - plant.progress > growMs) {
        this.gardenPlants.set(plantId, { ...plant, stage: 'ready', progress: now, watered: false })
      }
    }
  }

  /** Determine if the current garden action is a hit (a plant ready for harvest). */
  gardenActionIsHit(): boolean {
    for (const plant of this.gardenPlants.values()) {
      if (plant.stage === 'ready') return true
    }
    return false
  }

  /** One garden interaction: harvest the oldest ready plant if there is one,
   *  otherwise water the most advanced thirsty plant. Returns what happened
   *  so the caller can score it. */
  gardenAct(now = Date.now()): 'harvested' | 'watered' | 'none' {
    this.tickGarden(now)
    let harvestId: string | null = null
    let waterId: string | null = null
    let waterStageScore = -1
    for (const [plantId, plant] of this.gardenPlants) {
      if (plant.stage === 'ready' && harvestId === null) harvestId = plantId
      const score = plant.stage === 'growing' ? 1 : plant.stage === 'seed' ? 0 : -1
      if (score >= 0 && !plant.watered && score > waterStageScore) {
        waterId = plantId
        waterStageScore = score
      }
    }
    if (harvestId !== null) {
      this.harvestPlant(harvestId)
      return 'harvested'
    }
    if (waterId !== null) {
      const plant = this.gardenPlants.get(waterId)!
      this.gardenPlants.set(waterId, { ...plant, progress: now, watered: true })
      return 'watered'
    }
    return 'none'
  }

  /** Harvest a ready plant, resetting it to a dry seed for the next round. */
  private harvestPlant(plantId: string): void {
    const plant = this.gardenPlants.get(plantId)
    if (!plant || plant.stage !== 'ready') return
    this.gardenPlants.set(plantId, { stage: 'seed', progress: Date.now(), watered: false })
  }

  /** Get an activity definition by its id. */
  getActivity(activityId: string): DestinationActivity | undefined {
    return allDestinationActivities().find(a => a.id === activityId)
  }

  /** Cancel a destination activity. */
  cancelDestinationActivity(activityId: string): ActivityState | null {
    const state = this.activeActivities.get(activityId)
    if (!state) return null
    const newState = cancelActivity(state)
    this.activeActivities.set(activityId, newState)
    if (newState.status !== state.status) {
      this.dispatch({ type: 'activity.progressed', activityId, state: newState })
      if (newState.status === 'cancelled') this.dispatch({ type: 'activity.cancelled', activityId })
    }
    if (this.currentActivityId === activityId) this.currentActivityId = null
    return newState
  }

  /** Perform one action for an active destination activity, applying the
   *  mechanic's timing rules. Used by activity station interactives and the
   *  active-activity UI panel. Signature activities have bespoke loops
   *  (arcade gold-zone timing, café order steps, garden watering/harvest,
   *  swim rhythm, ferris-wheel boarding window, climbing grips that require
   *  turning); other skill activities share the golden-zone timing the
   *  catalogue promises, and timed activities land one action per second. */
  actDestinationActivity(activityId: string): ActivityState | null {
    const activity = this.getActivity(activityId)
    const state = this.activeActivities.get(activityId)
    if (!activity || !state || state.status !== 'active') return null
    const now = Date.now()
    let quality: ActionQuality = 'hit'
    let note: string | null = null

    if (activity.id === 'botanical-gardens:walk-the-glasshouse') {
      if (now - this.lastGardenAttemptAt < 800) {
        this.luna('Give the soil a moment — tending lands once at a time.')
        return state
      }
      this.lastGardenAttemptAt = now
      if (this.gardenPlants.size === 0) this.initGardenPlants()
      const outcome = this.gardenAct(now)
      quality = outcome === 'none' ? 'miss' : 'hit'
      note = outcome === 'harvested'
        ? 'Harvested a ready plant.'
        : outcome === 'watered'
          ? 'Watered. Give it a few seconds to grow.'
          : null
    } else if (activity.id === 'food-markets:cook-at-the-counter') {
      if (now - this.lastCafeAttemptAt < 1200) {
        this.luna('One step at a time — finish the current pour first.')
        return state
      }
      this.lastCafeAttemptAt = now
      this.tickCafeOrder(now)
      if (this.cafeStep <= 0) this.cafeStep = activity.goal
      quality = this.cafeOrderIsHit() ? 'hit' : 'miss'
      if (quality === 'hit') this.cafeStep = Math.max(0, this.cafeStep - 1)
      this.cafeStepStart = now
      note = quality === 'hit' ? 'Step done — nice pour (watch the window each step).' : 'Late for that step — the order restarts the step.'
    } else if (activity.id === 'orvyne-beach:swim') {
      // Rhythm strokes: scored intervals of 0.5–2 s count; rushing or
      // drifting between strokes misses. The first stroke always lands.
      if (this.lastSwimAt === 0) {
        quality = 'hit'
        note = 'First stroke in. Keep a steady rhythm — about a second between strokes.'
      } else {
        const dt = now - this.lastSwimAt
        quality = dt >= 500 && dt <= 2000 ? 'hit' : 'miss'
        note = quality === 'hit'
          ? 'Smooth stroke — keep the rhythm.'
          : dt < 500
            ? 'Too rushed — find a steady rhythm between strokes.'
            : 'Too slow — the swell carried you. Stroke again sooner.'
      }
      this.lastSwimAt = now
    } else if (activity.id === 'theme-parks:ride-the-wheel') {
      if (now - this.lastWheelAttemptAt < 750) {
        this.luna('Wait for the gondola to sweep into the platform.')
        return state
      }
      this.lastWheelAttemptAt = now
      // A gondola reaches the boarding platform every 8 s and stays in the
      // boarding window for phase 0.42–0.58, so the 30 s activity is winnable.
      const phase = (now % 8000) / 8000
      quality = phase >= 0.42 && phase <= 0.58 ? 'hit' : 'miss'
      note = quality === 'hit' ? 'Boarded as the gondola swept past!' : null
    } else if (activity.id === 'sports-complex:climb-the-wall') {
      if (now - this.lastClimbAt < 600) {
        this.luna('Settle your grip before reaching again.')
        return state
      }
      this.lastClimbAt = now
      const yaw = this.getState().player.yaw
      if (this.lastClimbYaw === null) {
        quality = 'hit'
        note = 'First grip set — turn your view to reach the next hold.'
      } else {
        let dyaw = Math.abs(yaw - this.lastClimbYaw) % (Math.PI * 2)
        if (dyaw > Math.PI) dyaw = Math.PI * 2 - dyaw
        quality = dyaw > 0.5 ? 'hit' : 'miss'
        note = quality === 'hit' ? 'New hold reached.' : 'Same hold — turn to reach a new grip.'
      }
      this.lastClimbYaw = yaw
    } else if (activity.mechanic === 'skill' || activity.mechanic === 'timed') {
      const cooldown = activity.mechanic === 'skill' ? 750 : 1000
      if (now - this.lastSkillAttemptAt < cooldown) {
        this.luna(activity.mechanic === 'skill'
          ? 'Watch the marker — one clean press in the gold zone counts.'
          : 'Settle into it — actions land one at a time.')
        return state
      }
      this.lastSkillAttemptAt = now
      quality = activity.mechanic === 'skill' && !this.arcadeZoneIsHit(now) ? 'miss' : 'hit'
    }

    const next = this.performDestinationAction(activityId, quality)
    if (!next) return null
    if (next.status === 'completed') {
      this.luna(`Completed: ${activity.label}. ${next.message}`)
    } else if (next.status === 'active') {
      this.luna(note ? `${note} ${next.message}` : next.message)
      this.tickDestinationActivities(now)
    }
    return next
  }

  /** Persist one completed activity to the world server (idempotent, deduped
   *  by activity id so repeats never award twice) and keep the local
   *  completion record in sync. A server failure never blocks the activity:
   *  the local state stays completed and the server record is best-effort.
   *  The local completion record is written only after successful server
   *  synchronisation, so the player's progress honestly reflects what the
   *  server knows. */
  private async syncCompletedActivity(activity: DestinationActivity): Promise<void> {
    try {
      const result = await this.gateway.world.completeActivity(activity.destinationId, activity.id)
      // A completion returned by the server is authoritative even when it was
      // already recorded (e.g. completed on another device).
      if (result?.newly_completed || result?.activity) {
        recordCompletion(activity.destinationId, activity.id)
      }
      void this.refreshProgression().catch(() => undefined)
      this.luna(`Logged: ${activity.label}. +${activity.xp} XP.`)
  } catch {
    this.luna(`${activity.label} complete — world sync is unavailable, so progress is kept for this session.`)
  }
}

/** Restore completed activity IDs from the server, so the player's
 *  progress is consistent across devices and sessions. Uses the server's
 *  completion-list API to avoid trusting client-submitted values. */
  private async restoreCompletedActivities(): Promise<void> {
    try {
      const completions = await this.gateway.world.loadActivityCompletions()
      if (!Array.isArray(completions)) return
      for (const row of completions) {
        const destinationId = row.destination_id
        const activityId = row.activity_id
        // Validate against the canonical activity catalogue.
        const activity = allDestinationActivities().find(
          (candidate) => candidate.id === activityId && candidate.destinationId === destinationId,
        )
        if (activity) recordCompletion(destinationId, activity.id)
      }
    } catch {
      // If the server is unreachable, the player keeps locally recorded
      // completions; the gap will be filled on the next login.
    }
  }

  /** Get the current state of an activity, if active. */
  getActiveActivityState(activityId: string): ActivityState | undefined {
    return this.activeActivities.get(activityId)
  }

  /** Check if any activity is currently active. */
  hasActiveActivity(): boolean {
    return [...this.activeActivities.values()].some(s => s.status === 'active')
  }

  /** Get the set of completed activity IDs from local storage / persistence. */
  getCompletedActivityIds(): Set<string> {
    const completions = loadCompletions()
    const done = new Set<string>()
    for (const [destinationId, ids] of Object.entries(completions)) {
      for (const id of ids) {
        done.add(id)
      }
    }
    return done
  }

  /** List the player's career profiles from the server. */
  listCareers(): Promise<CareerProfile[]> {
    return getCareers().then((overview) => overview.careers.map(c => ({
      careerKey: c.careerKey,
      title: c.title,
      skill: c.skill,
      pillar: c.pillar,
      description: c.description,
      xp: c.xp,
      level: c.level,
      reputation: c.reputation,
      creditsEarned: c.creditsEarned,
      projectsCompleted: c.projectsCompleted,
      templates: c.templates,
    })))
  }

  /** Start a career project. */
  startCareerProject(careerKey: string, templateKey: string): Promise<void> {
    return startCareerProject(careerKey, templateKey)
  }

  /** Claim a career project reward. */
  claimCareerProject(projectId: string): Promise<ClaimResult> {
    return claimCareerProject(projectId)
  }

  /** Abandon a career project. */
  abandonCareerProject(projectId: string): Promise<void> {
    return abandonCareerProject(projectId)
  }

  /** Single write path. Side-effects (world runtime, NPC memory) run after the reduce. */
  dispatch(event: GameEvent): CentralGameState {
    const next = this.store.dispatch(event)
    this.afterEvent(event)
    return next
  }

  private afterEvent(event: GameEvent): void {
    const state = this.store.getState()
    if (event.type === 'luna.spoke') this.lastLunaSpokeAt = Date.now()
    switch (event.type) {
      case 'destination.entered': {
        this.cancelActiveDestinationActivities()
        void this.world.enter(event.place.destinationId).catch(() => undefined)
        recordNpcWorldEvent({
          kind: 'venue_visit',
          label: `visited ${event.place.name}`,
          day: state.clock?.dayIndex ?? null,
          location: event.place.name,
        })
        playChime('interact', !selectSoundOn(state), 0.5)
        this.dispatch({ type: 'luna.spoke', text: `Welcome to ${event.place.name}. Luna is right beside you — the door behind you leads back to the street.` })
        break
      }
      case 'destination.exited':
        this.cancelActiveDestinationActivities()
        void this.world.exit().catch(() => undefined)
        break
      case 'clock.changed':
        // Refresh server NPC depth so schedules follow the live clock.
        void this.syncNpcDepth()
        break
      default:
        break
    }
    const worldEvent = gameEventToWorldEvent(event)
    if (worldEvent) {
      this.world.dispatch({
        ...worldEvent,
        destinationId: worldEvent.destinationId ?? state.destination.place?.destinationId ?? null,
      })
    }
  }

  private cancelActiveDestinationActivities(): void {
    for (const [activityId, state] of this.activeActivities) {
      if (state.status !== 'active') continue
      const next = cancelActivity(state)
      this.activeActivities.set(activityId, next)
      this.dispatch({ type: 'activity.progressed', activityId, state: next })
      this.dispatch({ type: 'activity.cancelled', activityId })
    }
    this.currentActivityId = null
  }

  /** Ambient autonomy speech must not overwrite a fresh explicit Luna line. */
  speakProactiveLuna(text: string): boolean {
    const clean = text.trim()
    if (!clean) return false
    if (this.lastLunaSpokeAt > 0 && Date.now() - this.lastLunaSpokeAt < 8000) return false
    this.dispatch({ type: 'luna.spoke', text: clean })
    return true
  }

  dispose(): void {
    if (this.activityTickTimer !== null) {
      clearInterval(this.activityTickTimer)
      this.activityTickTimer = null
    }
    this.world.dispose()
  }

  // --- hydration -----------------------------------------------------------

  /** Canonical worn look: appearance spec first, legacy outfit as fallback. */
  private async loadCanonicalLook(): Promise<Look | null> {
    try {
      const spec = await this.gateway.identity.loadAppearance()
      return outfitToLook(spec.items)
    } catch {
      const outfit = await this.gateway.identity.loadOutfit()
      return outfitToLook(outfit.items)
    }
  }

  /**
   * Re-register creator venues (owned + active listings) as dynamic world
   * destinations so they are visitable/walk-up every session, not only in
   * the session that clicked Visit. Best-effort and bounded.
   */
  private async registerCreatorVenues(): Promise<void> {
    const creator = this.gateway.creator as Partial<GameGateway['creator']> | undefined
    if (!creator?.listCreations || !creator.getCreation) return
    const eligible = new Set(['environment', 'building', 'experience'])
    const byCategory = (category?: string): DestinationCategory => (
      category === 'fashion' || category === 'jewellery' ? 'commercial'
      : category === 'interior-design' || category === 'home-designs' || category === 'furniture' ? 'residential'
      : category === 'artwork' || category === 'photography' ? 'cultural'
      : 'recreational'
    )
    const byKind = (kind?: string): DestinationCategory => (
      kind === 'building' ? 'commercial' : kind === 'experience' ? 'cultural' : 'recreational'
    )
    const seen = new Map<string, DestinationCategory>()
    try {
      const [creations, listings, owned] = await Promise.all([
        creator.listCreations(true).catch(() => []),
        creator.searchListings?.().catch(() => []) ?? [],
        creator.listOwned?.().catch(() => []) ?? [],
      ])
      for (const creation of creations) {
        if (eligible.has(String(creation.kind || ''))) seen.set(creation.creation_id, byKind(creation.kind))
      }
      for (const listing of listings) {
        if (!seen.has(listing.creation_id)) seen.set(listing.creation_id, byCategory(listing.category))
      }
      for (const row of owned) {
        if (!seen.has(row.creation_id)) seen.set(row.creation_id, 'recreational')
      }
    } catch {
      return
    }
    // Capture the initial dynamic site count before registration begins.
    // This prevents double-counting when registerDynamicSite adds sites to the
    // global dynamicSites list, which would otherwise cause the capacity check
    // (dynamicSites().length + registered) to over-count.
    const initialDynamicSites = dynamicSites().length
    let registered = 0
    for (const [creationId, category] of seen) {
      // Street-slot capacity: claim distinct slots in registration order,
      // bounded by the total dynamic site budget.
      if (initialDynamicSites + registered >= DYNAMIC_SLOT_COUNT) break
      try {
        const detail = await creator.getCreation(creationId)
        if (!eligible.has(String(detail.kind || '')) && !seen.get(creationId)) continue
        const destinationId = dynamicDestinationId(creationId)
        const title = detail.title || 'Creator venue'
        registerDynamicBlueprint(blueprintFromCreationScene(destinationId, title, detail.data))
        registerDynamicSite(makeDynamicSite(destinationId, title, category, initialDynamicSites + registered))
        registered++
      } catch {
        // One broken creation must not block the rest of the world.
      }
    }
  }

  async hydrate(): Promise<void> {
    this.dispatch({ type: 'ui.hydratingChanged', hydrating: true })
    // Anchor the server game clock once per session (idempotent server-side).
    void this.gateway.progression.anchorClock?.().catch(() => undefined)
    void this.registerCreatorVenues().catch(() => undefined)
    try {
      const appearanceTask = this.gateway.identity.loadAppearance()
        .then(spec => ({ profile: spec.avatar, items: spec.items }))
        .catch(async () => {
          const [profile, outfit] = await Promise.all([
            this.gateway.identity.loadAvatar(),
            this.gateway.identity.loadOutfit(),
          ])
          return { profile, items: outfit.items }
        })
      const [appearance, game] = await Promise.all([
        appearanceTask,
        this.gateway.progression.loadState(),
      ])
      const profile = appearance.profile
      const props = profileToAvatar(profile)
      this.dispatch({
        type: 'avatar.saved',
        name: profile.display_name || '',
        avatar: props,
        saved: Boolean(profile.saved && profile.display_name),
      })
      this.dispatch({ type: 'progression.loaded', state: game })
      const worn = outfitToLook(appearance.items)
      if (worn) {
        this.dispatch({ type: 'outfit.worn', look: worn })
        this.dispatch({ type: 'outfit.draftChanged', look: worn })
      }
      this.dispatch({ type: 'luna.spoke', text: WELCOME_LINE })
      void this.loadOwnedInventoryOnce(false)
      void this.syncNpcDepth()
      // Restore completed activities from the server so the player's
      // progress is consistent across devices and sessions.
      void this.restoreCompletedActivities().catch(() => undefined)
    } catch (err) {
      this.dispatch({ type: 'ui.errorRaised', message: errText(err, 'Could not load your ORVYNE state.') })
    } finally {
      this.dispatch({ type: 'ui.hydratingChanged', hydrating: false })
    }
  }

  private npcDepthHourRef = NaN

  /**
   * Load server NPC-depth states (personas + per-NPC state) and merge them
   * into the central store. Throttled: only refetch when the world hour
   * changes, so the live schedule clock stays the single source.
   */
  async syncNpcDepth(force = false): Promise<void> {
    const depth = this.gateway.npcDepth
    if (!depth) return
    try {
      const clock = this.getState().clock
      const hour = clock?.hour ?? 12
      // Clock changes every in-game minute; refetch once per in-game hour.
      const hourBucket = Math.floor(hour)
      if (!force && Number.isFinite(this.npcDepthHourRef) && hourBucket === this.npcDepthHourRef) return
      this.npcDepthHourRef = hourBucket
      const personas = await depth.personas()
      const states: Record<string, NpcDepthState> = {}
      for (const persona of personas.personas ?? []) {
        const state = await depth.state(persona.id, {
          hour,
          weather: clock?.weather ?? 'clear',
        })
        states[state.npc_id] = state
      }
      this.dispatch({ type: 'npcDepth.states', states })
    } catch {
      // Offline: the world stays playable without server NPC depth.
    }
  }

  /** Purchases at a shopkeeper update that shopkeeper's stock/goal via the
   *  depth system, and decrement the local NPC-depth stock so the live
   *  NPC simulation reflects the sale. */
  private async recordDepthPurchase(): Promise<void> {
    try {
      const depth = this.gateway.npcDepth
      if (!depth) return
      const npcId = this.currentShopkeeperId
      this.currentShopkeeperId = null
      if (!npcId) return
      await depth.interact(npcId, { kind: 'buy' })
      // Decrement local stock so the live NPC sim reflects the sale
      // without waiting for a server round-trip.
      const state = this.getState().npcDepth[npcId]
      if (state && typeof state.stock === 'number' && state.stock > 0) {
        this.dispatch({
          type: 'npcDepth.states',
          states: { [npcId]: { ...state, stock: state.stock - 1 } },
        })
      }
    } catch {
      // Best-effort: the depth system is additive to the live sim.
    }
  }

  async refreshProgression(): Promise<CentralGameState['progression']['server']> {
    const next = await this.gateway.progression.loadState()
    this.dispatch({ type: 'progression.loaded', state: next })
    return next
  }

  /** Reload outfit + progression + own home (after Luna executes a world tool). */
  async refreshAfterLunaAction(): Promise<void> {
    try {
      const [worn, game] = await Promise.all([
        this.loadCanonicalLook(),
        this.gateway.progression.loadState(),
      ])
      if (worn) {
        this.dispatch({ type: 'outfit.worn', look: worn })
        this.dispatch({ type: 'outfit.draftChanged', look: worn })
        this.dispatch({ type: 'wardrobe.invalidated' })
      }
      this.dispatch({ type: 'progression.loaded', state: game })
      if (!this.getState().home.visitingBuild) {
        this.dispatch({ type: 'home.loaded', build: await this.gateway.home.loadBuild() })
      }
    } catch {
      // The tool already reported its own honest failure; keep local state.
    }
  }

  /** Companion/home/social bootstrap data (pets, captures, Luna look, home). */
  async loadCompanionData(): Promise<void> {
    const settle = <T,>(p: Promise<T>, apply: (v: T) => void) =>
      p.then(apply).catch(() => undefined)
    await Promise.all([
      settle(this.gateway.home.loadBuild(), build => this.dispatch({ type: 'home.loaded', build })),
      settle(this.gateway.social.listPets(), list => {
        this.dispatch({ type: 'companion.petRowChanged', pet: list[0] ?? null })
        this.dispatch({ type: 'companion.countsChanged', petsCount: list.length })
      }),
      settle(this.gateway.captures.list(), list =>
        this.dispatch({ type: 'companion.countsChanged', capturesCount: list.length })),
      settle(this.gateway.luna.companion(), row =>
        this.dispatch({
          type: 'companion.lunaAppearanceChanged',
          appearance: {
            shellColor: row.shell_color, eyeColor: row.eye_color, accentColor: row.accent_color,
            accessory: (row.accessory as LunaAppearanceState['accessory']) ?? 'none',
            theme: (row.theme as LunaAppearanceState['theme']) ?? 'companion',
            drone: false,
          },
        })),
    ])
  }

  // --- avatar --------------------------------------------------------------

  choosePreviewScale(height: number, build: number): void {
    const next = clampPreviewScale(height, build)
    this.dispatch({ type: 'avatar.previewScaleChanged', height: next.height, build: next.build })
    try { globalThis.localStorage?.setItem('ory-avatar-scale', JSON.stringify(next)) } catch { /* session-only */ }
  }

  async saveAvatar(input: {
    name: string; type: AvatarProps['type']; primary: string; secondary: string
    spec: AvatarModelSpec; photoDataUrl?: string | null
  }): Promise<void> {
    const profile = await this.gateway.identity.saveAvatar({
      display_name: input.name,
      avatar_type: input.type,
      primary_color: input.primary,
      secondary_color: input.secondary,
      full_body_image: input.photoDataUrl ?? undefined,
    })
    let canonicalSpec = input.spec
    try {
      canonicalSpec = (await this.gateway.identity.saveAvatarModel(input.spec)) ?? input.spec
    } catch {
      this.dispatch({ type: 'luna.spoke', text: 'Your name and colours saved, but the body details could not — check settings later.' })
    }
    this.choosePreviewScale(1, 1)
    this.dispatch({ type: 'avatar.saved', name: input.name, avatar: profileToAvatar({ ...profile, model_spec: canonicalSpec, saved: true }) })
    this.dispatch({ type: 'luna.spoke', text: `Welcome home, ${input.name}. The mirror is on your left; Luna has a first mission for you.` })
    this.dispatch({ type: 'screen.changed', screen: 'arrive' })
    void this.refreshProgression().catch(() => undefined)
  }

  // --- outfit / missions / NPC talk (absorbed from useLookFlow) ------------

  private setBusy(busy: boolean): void { this.dispatch({ type: 'ui.busyChanged', busy }) }
  private fail(err: unknown, fallback: string): void {
    this.dispatch({ type: 'ui.errorRaised', message: errText(err, fallback) })
  }
  private luna(text: string): void { this.dispatch({ type: 'luna.spoke', text }) }

  async confirmLook(): Promise<void> {
    const { draftLook } = this.getState().outfit
    const soundOn = selectSoundOn(this.getState())
    if (!draftLook) return
    this.setBusy(true)
    this.dispatch({ type: 'ui.errorRaised', message: '' })
    try {
      await this.gateway.identity.saveOutfit(draftLook)
      const canonical = await this.loadCanonicalLook().catch(() => null)
      this.dispatch({ type: 'outfit.worn', look: canonical ?? draftLook })
      this.dispatch({ type: 'drawer.closed' })
      playChime('interact', !soundOn)
      this.luna('Good. Studio 12 is straight down the Lane. Ines is waiting by the amber ring.')
    } catch (err) {
      this.fail(err, 'The look could not be saved.')
    } finally {
      this.setBusy(false)
    }
  }

  async wearFromWardrobe(next: Look): Promise<boolean> {
    const soundOn = selectSoundOn(this.getState())
    this.setBusy(true)
    this.dispatch({ type: 'ui.errorRaised', message: '' })
    try {
      await this.gateway.identity.saveOutfit(next)
      const canonical = await this.loadCanonicalLook().catch(() => null)
      this.dispatch({ type: 'outfit.worn', look: canonical ?? next })
      playChime('interact', !soundOn)
      this.luna(`Wearing ${next.items.map(item => item.name).slice(0, 3).join(', ')}. The mirror agrees.`)
      return true
    } catch (err) {
      this.fail(err, 'That piece could not be worn.')
      return false
    } finally {
      this.setBusy(false)
    }
  }

  /** A purchase landed in the one wardrobe: invalidate + refresh progression. */
  fashionChanged(): void {
    const state = this.getState()
    this.dispatch({ type: 'wardrobe.invalidated' })
    recordNpcWorldEvent({
      kind: 'purchase',
      label: 'found something new at the shops',
      day: state.clock?.dayIndex ?? null,
      location: 'the Lane',
    })
    void this.refreshProgression().catch(() => undefined)
    playChime('mission', !selectSoundOn(state))
    this.luna('Bought and delivered to your WYA wardrobe. Try it on at the mirror.')
  }

  async submitMission(): Promise<void> {
    const state = this.getState()
    const mission = selectActiveMission(state)
    const look = state.outfit.look
    if (!mission || !look) return
    // Present where the mission lives: the gateway rejects a mismatched
    // location, so refuse early with directions instead of a failed submit.
    if (!atMissionSpot(state.player.x, state.player.z, mission)) {
      const distance = missionDistanceM(state.player.x, state.player.z, mission)
      this.dispatch({
        type: 'ui.errorRaised',
        message: `Head to ${mission.location_label ?? 'the mission stage'} to present the look${distance !== null ? ` — about ${Math.round(distance)} m away` : ''}.`,
      })
      return
    }
    const soundOn = selectSoundOn(state)
    const ngPlus = state.settings.game.iconMode
      && (state.progression.server?.unlocks ?? []).some(u => u.key === 'title:lane-icon')
    this.setBusy(true)
    this.dispatch({ type: 'ui.errorRaised', message: '' })
    try {
      const response = await this.gateway.progression.submitLook(mission.id, look, {
        location_id: mission.location_id,
        weather: state.clock?.weather ?? '',
        hour: state.clock?.hour,
        day_index: state.clock?.dayIndex,
        ngPlus,
      })
      this.dispatch({
        type: 'progression.result',
        result: { rating: response.rating, rewards: response.rewards, giver: mission.giver },
      })
      await this.refreshProgression()
      playChime((response as { replayed?: boolean }).replayed ? 'interact' : 'mission', !soundOn)
      if (!(response as { replayed?: boolean }).replayed) {
        this.dispatch({ type: 'ui.rewardFx', coins: true, glow: true })
        rumbleGamepad('reward')
      }
      this.luna((response as { replayed?: boolean }).replayed
        ? `${mission.giver} already rated this look. The reward stays paid once.`
        : `${mission.giver} loved it. The stars, coins, XP and unlock are saved.`)
    } catch (err) {
      this.fail(err, `${mission.giver} could not rate the look.`)
    } finally {
      this.setBusy(false)
    }
  }

  /**
   * Record the talk in the server NPC-depth system (relationship, memory,
   * dialogue). Returns the depth dialogue when available so the spoken line
   * comes from the single source of truth.
   */
  private async recordTalkDepth(
    npcId: string,
    state: CentralGameState,
  ): Promise<string | null> {
    try {
      const depth = this.gateway.npcDepth
      if (!depth) return null
      const outfit = (state.outfit.look?.items ?? []).map(item => item.name).join(', ')
      const response = await depth.interact(npcId, {
        kind: 'chat',
        outfit,
        gift: false,
        hour: state.clock?.hour ?? 12,
        weather: state.clock?.weather ?? 'clear',
      })
      return typeof response?.dialogue === 'string' ? response.dialogue : null
    } catch {
      return null
    }
  }

  private advanceSocialActivity(): void {
    const place = this.getState().destination.place
    if (!place) return
    for (const [activityId, activityState] of this.activeActivities) {
      if (activityState.status !== 'active') continue
      const activity = this.getActivity(activityId)
      if (!activity || activity.destinationId !== place.destinationId || activity.mechanic !== 'social') continue
      const next = this.performDestinationAction(activityId, 'hit')
      if (next?.status === 'completed') this.luna(`Completed: ${activity.label}. ${next.message}`)
      else if (next) this.luna(next.message)
      return
    }
  }

  async talkToNpc(): Promise<void> {
    const state = this.getState()
    const npc = state.interaction.npcNear
    if (!npc) return
    playChime('interact', !selectSoundOn(state), 0.6)
    // Server NPC depth records the conversation (relationship, memories,
    // dialogue) before the legacy talk path answers.
    const depthLine = await this.recordTalkDepth(npc.id, state)
    // Unified conversation path: venue inhabitants are gateway-catalogue NPCs
    // (/api/npcs/{id}/interact owns familiarity/history); scheduled Lane
    // neighbours use the game talk endpoint below. Same prompt, same E key.
    if (npc.source === 'venue') {
      this.gateway.npcs.interact(npc.id, {
        hour: state.clock?.hour ?? 12,
        lunaPresent: true,
      }).then(response => {
        audioEngine.playSpatialChime(
          'interact',
          { position: { x: state.player.x, y: 0, z: state.player.z }, yaw: state.player.yaw },
          { x: npc.x, y: 1.4, z: npc.z },
        )
        this.luna(`${response.name ?? npc.name}: \u201c${depthLine ?? response.reply}\u201d`)
        this.advanceSocialActivity()
        void this.refreshProgression().catch(() => undefined)
      }).catch(() => {
        this.luna(`${npc.name}: \u201c${npc.line}\u201d`)
        this.dispatch({ type: 'ui.errorRaised', message: 'The Lane servers could not be reached — showing their scheduled line instead.' })
        this.advanceSocialActivity()
      })
      return
    }
    const nearLocation = locationIdNear(state.player.x, state.player.z)
    const place = state.destination.place
    this.gateway.progression.talkToNpc(npc.id, {
      items: state.outfit.look?.items ?? [],
      hour: state.clock?.hour ?? 12,
      weather: state.clock?.weather ?? 'clear',
      day_index: state.clock?.dayIndex ?? 0,
      location_id: place?.destinationId ?? nearLocation.id,
      location_label: place?.name ?? nearLocation.label,
      scheduled_line: npc.line,
      activity: npc.activity ?? '',
      world_events: recentNpcWorldEvents(),
    }).then(response => {
      audioEngine.playSpatialChime(
        'interact',
        { position: { x: state.player.x, y: 0, z: state.player.z }, yaw: state.player.yaw },
        { x: npc.x, y: 1.4, z: npc.z },
      )
      this.luna(`${npc.name}: “${depthLine ?? response.reply}”`)
      this.advanceSocialActivity()
      void this.refreshProgression().catch(() => undefined)
    }).catch(() => {
      this.luna(`${npc.name}: “${npc.line}”`)
      this.dispatch({ type: 'ui.errorRaised', message: 'The Lane servers could not be reached — showing the scheduled line instead.' })
      this.advanceSocialActivity()
    })
  }

  acceptMissionById(id: string): void {
    this.setBusy(true)
    this.dispatch({ type: 'ui.errorRaised', message: '' })
    void this.gateway.progression.acceptMission(id)
      .then(() => this.refreshProgression())
      .catch(err => this.fail(err, 'That mission could not be accepted yet.'))
      .finally(() => this.setBusy(false))
  }

  /** Auto-accept the current available mission once play starts (idempotent). */
  maybeAutoAcceptMission(): void {
    const state = this.getState()
    const mission = selectActiveMission(state)
    if (this.acceptedMissionRef || state.ui.screen !== 'play' || !mission || mission.status !== 'available') return
    this.acceptedMissionRef = true
    this.setBusy(true)
    void this.gateway.progression.acceptMission(mission.id)
      .then(() => this.refreshProgression())
      .catch(err => this.fail(err, 'Luna could not start the mission.'))
      .finally(() => this.setBusy(false))
  }

  resetAutoAccept(): void { this.acceptedMissionRef = false }

  /** Begin a destination activity, storing state in the central store. */
  startActivity(activity: DestinationActivity): void {
    this.beginDestinationActivity(activity)
  }

  /** Perform one action on the current activity. */
  actActivity(quality: ActionQuality = 'hit'): void {
    const activityId = this.currentActivityId
    if (!activityId) return
    const activity = this.getActivity(activityId)
    if (!activity) return
    const next = this.performDestinationAction(activityId, quality)
    if (!next) return
    if (next.status === 'active') {
      this.luna(`${activity.label}: ${activityPercent(next)}% — ${next.message}`)
    }
  }

  /** Tick the current activity's timer. */
  tickCurrentActivity(): void {
    if (!this.currentActivityId) return
    this.tickDestinationActivities(Date.now())
  }

  /** Cancel the current activity. */
  cancelCurrentActivity(): void {
    const activityId = this.currentActivityId
    if (!activityId) return
    const next = this.cancelDestinationActivity(activityId)
    if (!next) return
    if (next.status === 'cancelled') this.luna('Activity cancelled.')
  }

  /** Run one cycle of the daily life loop. Provides a coherent gameplay flow
   *  through waking up, messages, NPC interactions, activities, and returning
   *  home. Connects all gameplay systems into a meaningful player experience. */
  dailyRoutine(): void {
    const state = this.getState()
    const clock = state.clock
    if (!clock) return
    const hour = clock.hour
    const timeOfDay = hour / 24
    const isMorning = timeOfDay < 0.25 || (timeOfDay >= 0.75 && timeOfDay < 1)
    const isAfternoon = timeOfDay >= 0.25 && timeOfDay < 0.5
    const isEvening = timeOfDay >= 0.5 && timeOfDay < 0.75

    // Time-based greeting with season
    const seasonLabels = { Spring: 'Spring', Summer: 'Summer', Autumn: 'Autumn', Winter: 'Winter' }
    const season = hour >= 5 && hour < 19 ? 'Summer' : hour >= 19 || hour < 5 ? 'Winter' : 'Spring'
    const seasonText = seasonLabels[season as keyof typeof seasonLabels] || 'Season'
    if (isMorning) {
      this.luna(`Good morning — ${seasonText} has come to ORVYNE. The sun is rising over the Lane. Check your messages and prepare an outfit.`)
    } else if (isAfternoon) {
      this.luna(`Good afternoon — enjoy your day in ORVYNE. The sun is high in the sky. Visit destinations, participate in activities, or socialise with neighbours.`)
    } else if (isEvening) {
      this.luna(`Good evening — the day is drawing to a close in ORVYNE. Luna is winding down. Consider returning home to decorate, craft, or rest.`)
    }

    // Control tips for new players
    if (state.ui.screen === 'play') {
      const tips = [
        'Press E or the interact button to talk to NPCs and open doors.',
        'Hold Shift to sprint — use it to cover distance quickly.',
        'Space to jump over gaps and obstacles.',
        'Move the camera with right drag or right stick.',
        'Press E on arcade machines to play mini-games.',
        'Press E on café counters to prepare drinks and serve customers.',
      ]
      const tip = tips[Math.floor(Math.random() * tips.length)]
      this.luna(`Tip: ${tip}`)
    }

    // Morning: check messages and NPC routines
    if (isMorning) {
      this.luna(`You have new messages — check the phone for invitations and requests from neighbours. Ines is opening the boutique, Mara is watering the café garden, and Theo is adjusting his planters.`)
    }

    // NPC routine check-ins based on time of day
    if (state.destination.place?.destinationId) {
      const npc = state.interaction.npcNear
      const npcDepth = state.npcDepth[npc?.id ?? ''] ?? {}
      const mood = npcDepth.mood ?? 0.5
      const energy = npcDepth.energy ?? 0.6

      // Morning routines (9-11)
      if (isMorning && hour >= 9 && hour < 11) {
        const morningNPCs = ['ines', 'mara', 'theo', 'jun', 'suki', 'petra'] as const
        const npcId = npc?.id ?? ''
        const activeMorningNpc = morningNPCs.find(npcId => npcId === npcId)
        if (activeMorningNpc && npc) {
          const routines: { [K in typeof activeMorningNpc]: string } = {
            ines: 'Ines is arranging the boutique window display — warm neutrals and cream tones.',
            mara: 'Mara is watering the café garden — the roses need attention today.',
            theo: 'Theo is adjusting his planter arrangements — seasonal colour is important.',
            jun: 'Jun is reading at the corner table — quiet corners and good sentences.',
            suki: 'Suki is preparing for a portrait session — golden hour is approaching.',
            petra: 'Petra is setting up the new-season rails — brave silhouettes first.',
          }
          this.luna(routines[activeMorningNpc])
        }
      }

      // Afternoon check-ins
      if (isAfternoon) {
        if (npc) {
          const npcName = npc.name.toLowerCase()
          if (npcName === 'ines') {
            this.luna(`Ines is at the boutique — she has new season pieces to share if you are interested.`)
          } else if (npcName === 'mara') {
            this.luna(`Mara is at the café — she has gossip about the lane neighbours if you want to hear it.`)
          } else if (npcName === 'theo') {
            this.luna(`Theo is at the planters — he's been busy with the morning market deliveries.`)
          } else if (npcName === 'jun') {
            this.luna(`Jun is at the reading nook — he's looking for a quiet corner and a good sentence.`)
          } else if (npcName === 'suki') {
            this.luna(`Suki is at Studio 12 — she's preparing for an upcoming photoshoot.`)
          } else if (npcName === 'petra') {
            this.luna(`Petra is at the boutique — she has bold silhouettes that nobody dares to wear.`)
          }
        } else {
          this.luna(`The afternoon is warm — many neighbours are out enjoying the lane. Consider visiting the café or taking a walk.`)
        }
      }

      // Evening: wrap up activities and suggest returning home
      if (isEvening) {
        if (this.hasActiveActivity()) {
          const activeActivityId = [...this.activeActivities.keys()].find(k => this.activeActivities.get(k)?.status === 'active')
          if (activeActivityId) {
            const activity = this.getActivity(activeActivityId)
            if (activity) {
              this.luna(`It is getting late — remember to finish your ${activity.label.toLowerCase()} before returning home.`)
            }
          }
        }
        this.luna(`Evening has fallen in ORVYNE. Consider returning home to decorate, craft, or rest. Luna will keep watch through the night.`)
      }
    }
  }

  tryOnPiece(piece: LookItem): void {
    const state = this.getState()
    const base = state.outfit.previewLook ?? state.outfit.look ?? { id: 'preview', name: 'Try-on preview', note: 'Virtual fitting (TryOn).', items: [] }
    let items = base.items.filter(item => item.slot !== piece.slot)
    if (piece.slot === 'dress') items = items.filter(item => item.slot !== 'top' && item.slot !== 'bottom')
    else if (piece.slot === 'top' || piece.slot === 'bottom') items = items.filter(item => item.slot !== 'dress')
    this.dispatch({ type: 'outfit.previewChanged', look: { ...base, id: 'preview', name: 'Try-on preview', items: [...items, piece] } })
    this.dispatch({ type: 'outfit.garmentTried', piece })
    playChime('interact', !selectSoundOn(this.getState()), 0.6)
    this.luna(`Trying on the ${piece.name}. Check the fit in the mirror — nothing saves from a preview.`)
  }

  async wearPreview(): Promise<void> {
    const preview = this.getState().outfit.previewLook
    if (!preview) return
    // Clear only after the server accepts the outfit — a rejected wear
    // (e.g. 409 item-not-owned) must keep the preview for another try.
    const worn = await this.wearFromWardrobe(preview)
    if (worn) this.dispatch({ type: 'outfit.previewChanged', look: null })
  }

  // --- interactions / destinations (the coordinator proper) ----------------

  openDrawer(id: Exclude<import('../state/types').DrawerId, null>): void {
    if (id === 'mirror') {
      this.dispatch({ type: 'outfit.draftChanged', look: this.getState().outfit.look ?? STARTER_LOOKS[0] })
    }
    this.dispatch({ type: 'drawer.opened', drawer: id })
  }

  pickLook(picked: Look): void {
    this.dispatch({ type: 'outfit.draftChanged', look: picked })
    if (this.getState().ui.drawer === 'wardrobe') this.dispatch({ type: 'drawer.opened', drawer: 'mirror' })
  }

  interact(target: NearTarget): void {
    const state = this.getState()
    const mission = selectActiveMission(state)
    const soundOn = selectSoundOn(state)

    // If an destination activity is active, process input through the activity
    // framework before falling through to normal interact handling.
    if (this.hasActiveActivity()) {
      const activeActivityId = [...this.activeActivities.keys()].find(k => this.activeActivities.get(k)?.status === 'active')
      if (activeActivityId) {
        const activity = this.getActivity(activeActivityId)
        if (!activity) {
          this.luna('Activity error — could not load activity definition.')
          return
        }
        // Arcade minigame: press E as the sweeping marker crosses the gold
        // zone. One scored attempt per 750 ms, so mashing cannot substitute
        // for watching the marker.
        if (activity.mechanic === 'skill' && target === 'arcade') {
          const now = Date.now()
          if (now - this.lastArcadeAttemptAt < 750) {
            this.luna('Watch the marker — one clean press in the gold zone counts.')
            return
          }
          this.lastArcadeAttemptAt = now
          const hit = this.arcadeZoneIsHit(now)
          const newState = this.performDestinationAction(activeActivityId, hit ? 'hit' : 'miss')
          if (newState) {
            if (newState.status === 'completed') {
              this.luna(`Completed: ${activity.label}. ${newState.message}`)
              void this.refreshProgression().catch(() => undefined)
            } else {
              this.luna(newState.message)
            }
            this.tickDestinationActivities(Date.now())
          }
          return
        }
        // Café minigame: each order step must be punched in during the first
        // half of its 8 s window. A hit advances the drink; a late press is a
        // miss and the same step restarts. One scored attempt per 1.2 s.
        if (activity.mechanic === 'skill' && target === 'cafe') {
          const now = Date.now()
          if (now - this.lastCafeAttemptAt < 1200) {
            this.luna('One step at a time — finish the current pour first.')
            return
          }
          this.lastCafeAttemptAt = now
          this.tickCafeOrder(now)
          if (this.cafeStep <= 0) this.cafeStep = activity.goal
          const hitAt = Date.now()
          const hit = this.cafeOrderIsHit()
          const newState = this.performDestinationAction(activeActivityId, hit ? 'hit' : 'miss')
          if (newState) {
            if (hit) {
              this.cafeStep = Math.max(0, this.cafeStep - 1)
              this.cafeStepStart = hitAt
            } else {
              // Late press: the step is retried from a fresh window.
              this.cafeStepStart = hitAt
            }
            if (newState.status === 'completed') {
              this.luna(`Completed: ${activity.label}. ${newState.message}`)
              void this.refreshProgression().catch(() => undefined)
            } else {
              this.luna(newState.message)
            }
            this.tickDestinationActivities(Date.now())
          }
          return
        }
        // Botanical garden: tend the actual plants — water a thirsty plant,
        // let it grow, then harvest it ready. Applies to whatever garden
        // activity is running (the catalogue garden activities are timed /
        // explore, not skill), so watering is never bypassed by a generic hit.
        const inGarden = target === 'botanical-gardens'
          || state.destination.place?.destinationId === 'botanical-gardens'
        const gardenActivity = inGarden
          && activity.destinationId === 'botanical-gardens'
          && activity.mechanic === 'timed'
          && /garden|plant|harvest|water/i.test(activity.label)
        if (gardenActivity) {
          const now = Date.now()
          if (now - this.lastGardenAttemptAt < 800) {
            this.luna('Give the soil a moment — tending lands once at a time.')
            return
          }
          this.lastGardenAttemptAt = now
          if (this.gardenPlants.size === 0) this.initGardenPlants()
          const outcome = this.gardenAct(now)
          const newState = this.performDestinationAction(
            activeActivityId,
            outcome === 'none' ? 'miss' : 'hit',
          )
          if (newState) {
            if (newState.status === 'completed') {
              this.luna(`Completed: ${activity.label}. ${newState.message}`)
              void this.refreshProgression().catch(() => undefined)
            } else if (outcome === 'harvested') {
              this.luna(`Harvested a ready plant. ${newState.message}`)
            } else if (outcome === 'watered') {
              this.luna(`Watered. Give it a few seconds to grow. ${newState.message}`)
            } else {
              this.luna(newState.message)
            }
            this.tickDestinationActivities(Date.now())
          }
          return
        }
        // Other skill/timed activities cannot be button-mashed either: one
        // scored action per second.
        if (activity.mechanic === 'skill' || activity.mechanic === 'timed') {
          const now = Date.now()
          if (now - this.lastSkillAttemptAt < 1000) {
            this.luna('Settle into it — actions land one at a time.')
            return
          }
          this.lastSkillAttemptAt = now
        }
        // For other active activities, a single interact advances progress.
        const newState = this.performDestinationAction(activeActivityId, 'hit')
        if (newState === null) {
          this.luna('That action had no effect right now.')
        } else if (newState.status === 'completed') {
          this.luna(`Completed: ${activity.label}. ${newState.message}`)
          void this.refreshProgression().catch(() => undefined)
        } else {
          this.luna(newState.message)
        }
        this.tickDestinationActivities(Date.now())
        return
      }
    }

    if (!target) {
      this.talkToNpc()
      return
    }
    if (target === 'seat') {
      playChime('interact', !soundOn, 0.6)
      this.dispatch({ type: 'ui.seatToggled' })
      return
    }
    if (target === 'car') {
      playChime('interact', !soundOn, 0.6)
      this.dispatch({ type: 'ui.carToggled' })
      return
    }
    if (target === 'boutique') {
      playChime('interact', !soundOn, 0.6)
      // Petra is the Lane Boutique shopkeeper — track her so purchases
      // decrement her stock and advance her goal, not every shopkeeper's.
      this.currentShopkeeperId = 'petra'
      if (mission?.status === 'accepted' && mission.location_id === 'lane-boutique') this.openDrawer('challenge')
      else this.openDrawer('shop')
      this.dispatchWorldObjectInteract('boutique', 'door', 'open')
      return
    }
    if (target === 'trial') {
      playChime('interact', !soundOn, 0.6)
      this.luna('The fitting room — step onto the rug and I will walk the camera around you. Pick a garment, choose a size, watch it drape. Nothing saves until you wear or buy it.')
      this.openDrawer('fitting')
      this.dispatchWorldObjectInteract('trial', 'fitting', 'try-on')
      return
    }
    if (target === 'cafe') {
      const destinationId = state.destination.place?.destinationId
      const cafeActivities = destinationId ? activitiesForDestination(destinationId) : []
      const skillCafeActivities = cafeActivities.filter(a => a.mechanic === 'skill')
      const collectCafeActivities = cafeActivities.filter(a => a.mechanic === 'collect')

      if (skillCafeActivities.length > 0) {
        const activity = skillCafeActivities[0]
        this.beginDestinationActivity(activity)
        this.cafeStep = activity.goal // one well-timed press per order step
        this.cafeStepStart = Date.now()
        this.luna(`Starting café activity: ${activity.label}. ${activity.description}`)
        return
      }

      if (collectCafeActivities.length > 0) {
        const activity = collectCafeActivities[0]
        this.beginDestinationActivity(activity)
        this.luna(`Starting café activity: ${activity.label}. ${activity.description}`)
        return
      }

      playChime('interact', !soundOn, 0.6)
      if (mission?.status === 'accepted' && mission.location_id === 'lane-cafe') this.openDrawer('challenge')
      else this.openDrawer('friends')
      this.dispatchWorldObjectInteract('cafe', 'door', 'open')
      return
    }
    if (target === 'destination') {
      this.dispatch({ type: 'ui.venueToggled' })
      return
    }
    playChime('interact', !soundOn)
    if (target === 'rooftop-secret') {
      void this.gateway.social.claimRooftopSecret(state.clock?.dayIndex ?? 0)
        .then(result => {
          this.luna(result.replayed
            ? "Theo's rooftop shawl is already yours — he waves from the planters below."
            : "Theo's rooftop cache! He climbs up here to sketch the Lane — the rooftop shawl is yours.")
          this.dispatch({ type: 'ui.rewardFx', glow: true })
          void this.refreshProgression().catch(() => undefined)
        })
        .catch(err => this.fail(err, 'The rooftop chest would not open just now.'))
      return
    }
    if (target === 'secret') {
      void this.gateway.social.claimGardenSecret(state.clock?.dayIndex ?? 0)
        .then(result => {
          this.luna(result.replayed
            ? 'The garden chest is already yours — the scarf is in your unlocks.'
            : 'You found the garden chest! Garden scarf unlocked — some secrets are worth the detour.')
          this.dispatch({ type: 'ui.rewardFx', glow: true })
          void this.refreshProgression().catch(() => undefined)
        })
        .catch(err => this.fail(err, 'The chest would not open just now.'))
      return
    }
    if (target === 'wardrobe') {
      this.openDrawer('wardrobe')
      this.dispatchWorldObjectInteract('wardrobe', 'station', 'opened')
    }
    else if (target === 'mirror') {
      this.openDrawer('mirror')
      this.dispatchWorldObjectInteract('mirror', 'station', 'opened')
    }
    else if (target === 'studio') {
      this.openDrawer('challenge')
      this.dispatchWorldObjectInteract('studio', 'station', 'challenge')
    }
    if (target === 'arcade') {
      const activity = allDestinationActivities().find(a => a.mechanic === 'skill' && a.label.includes('arcade'))
      if (activity) {
        this.beginDestinationActivity(activity)
        this.lastArcadeAttemptAt = 0
        this.luna(`Starting arcade mini-game: ${activity.label}. ${activity.description} Press E when the marker crosses the gold zone.`)
      } else {
        const ecActivities = activitiesForDestination('entertainment-complex')
        const arcadeActivity = ecActivities.find(a => a.mechanic === 'skill')
        if (arcadeActivity) {
          this.beginDestinationActivity(arcadeActivity)
          this.lastArcadeAttemptAt = 0
          this.luna(`Starting arcade mini-game: ${arcadeActivity.label}. ${arcadeActivity.description} Press E when the marker crosses the gold zone.`)
        } else {
          this.luna('Arcade machine available — try your skill at the mini-game!')
        }
      }
      return
    }
    if (target === 'botanical-gardens') {
      const activity = allDestinationActivities().find(a => a.mechanic === 'skill' && a.label.includes('garden'))
      if (activity) {
        this.beginDestinationActivity(activity)
        this.luna(`Starting garden activity: ${activity.label}. ${activity.description}`)
        this.initGardenPlants()
      } else {
        // No skill-labeled garden activity found; begin the first available
        // activity and initialise the garden state so tickGarden / harvest
        // logic works even if the activity mechanic is not 'skill'.
        const gardenActivities = activitiesForDestination('botanical-gardens')
        if (gardenActivities.length > 0) {
          this.beginDestinationActivity(gardenActivities[0])
          this.luna(`Starting garden activity: ${gardenActivities[0].label}. ${gardenActivities[0].description}`)
          this.initGardenPlants()
        } else {
          this.luna('Botanical gardens are open — tend the plants and discover rare blooms.')
        }
      }
      return
    }
    // Check for contextual activities when no active activity is running.
    // This allows beginning activities from NPC, seat, or interactive context
    // rather than only at dedicated stations.
    if (!this.hasActiveActivity()) {
      const destinationId = state.destination.place?.destinationId
      const destinationActivities = destinationId ? activitiesForDestination(destinationId) : []
      const context: ActivityContext = {
        nearNpc: !!state.interaction.npcNear,
        nearSeat: false,
        nearInteractive: false,
        nearbyVisitors: 0,
      }
      const opportunities = contextualActivityOpportunities(
        destinationActivities,
        context,
        { completed: [...this.getCompletedActivityIds()] }
      )
      if (opportunities.length > 0) {
        const opp = opportunities[0]
        this.luna(`You can ${opp.activity.label} — press E to begin.`)
        this.beginDestinationActivity(opp.activity)
        return
      }
    }
    return
  }

  private dispatchWorldObjectInteract(target: NearTarget, kind: string, action: string): void {
    const state = this.getState()
    const destinationId = state.destination.place?.destinationId ?? null
    this.world.dispatch({
      kind: 'object.interacted',
      source: 'player',
      destinationId,
      payload: {
        objectKey: target,
        kind,
        action,
        changed: true,
      },
    })
  }

  handleVenueInteract(info: VenueNearInfo): void {
    const soundOn = selectSoundOn(this.getState())
    playChime('interact', !soundOn, 0.6)
    if (info.kind === 'activity' || info.key.startsWith('activity:')) {
      const activityId = info.key.startsWith('activity:') ? info.key.slice('activity:'.length) : info.key
      const activity = this.getActivity(activityId)
      if (!activity) {
        this.luna('That station is not available right now.')
        return
      }
      const active = [...this.activeActivities.entries()].find(([, value]) => value.status === 'active')
      if (active) {
        if (active[0] === activity.id) {
          this.actDestinationActivity(activity.id)
        } else {
          const activeDefinition = this.getActivity(active[0])
          this.luna(`Finish or leave ${activeDefinition?.label ?? 'your current activity'} before starting ${activity.label}.`)
        }
        return
      }
      this.lastSkillAttemptAt = 0
      this.beginDestinationActivity(activity)
      const hint = activity.id === 'botanical-gardens:walk-the-glasshouse'
        ? 'Press E to water a plant, wait for it to grow, water again, then harvest it ready.'
        : activity.id === 'food-markets:cook-at-the-counter'
          ? 'Press E in the first half of each step window to complete the drink order.'
          : activity.id === 'orvyne-beach:swim'
            ? 'Press E in a steady rhythm — about a second between strokes.'
            : activity.id === 'theme-parks:ride-the-wheel'
              ? 'Press E as the gondola sweeps into the platform.'
              : activity.id === 'sports-complex:climb-the-wall'
                ? 'Press E, then turn your view to reach each new hold before pressing again.'
                : activity.mechanic === 'skill'
                  ? 'Press E when the marker crosses the golden zone.'
                  : 'Press E to take part, one step at a time.'
      this.luna(`Starting ${activity.label}. ${activity.description} ${hint}`)
      return
    }
    if (info.service === 'wya') { this.openDrawer('wardrobe'); return }
    if (info.service === 'tryon') { this.openDrawer('fitting'); return }
    if (info.service === 'velaris') { this.openDrawer('jewellery'); return }
    if (info.service === 'luna') { this.openDrawer('luna'); return }
    if (info.kind === 'info_display') this.luna(`${info.label} — stopped for a look.`)
    else if (info.kind === 'streetlight') this.luna(`${info.label} toggled.`)
    else if (info.kind === 'environmental_control') this.luna(`${info.label} cycled — feel the room change.`)
    else if (info.kind === 'door') this.luna(`${info.label} — done.`)
    else if (info.kind === 'bench' || info.kind === 'furniture') this.luna(`${info.label} — comfy.`)
  }

  /** Route a world-object interaction through the headless runtime + gateway. */
  async interactWorldObject(request: InteractionRequest): Promise<InteractionResult> {
    return this.world.interact(request)
  }

  travelToDestination(destinationId: string): void {
    this.travelNonce++
    this.dispatch({ type: 'destination.travelRequested', destinationId, nonce: this.travelNonce })
    playChime('interact', !selectSoundOn(this.getState()), 0.5)
  }

  guideToDestination(destinationId: string): void {
    const site = DESTINATION_SITES.find(candidate => candidate.destinationId === destinationId)
    if (!site) return
    const state = this.getState()
    const route = cityRouteTo({ x: state.player.x, z: state.player.z }, destinationId)
    const target = route
      ? { x: route.guide.next.x, z: route.guide.next.z, label: site.name, destinationId }
      : { x: site.returnSpot.x, z: site.returnSpot.z, label: site.name, destinationId }
    this.dispatch({ type: 'navigation.targetChanged', target })
    this.luna(`The door to ${site.name} is on the street — follow the gold beacon, then walk in.`)
  }

  /**
   * Re-route active guidance over the city street network: moves the beacon
   * (and any driving autopilot) to the next street waypoint. Called on a
   * slow interval by the shell while guidance is active; clears guidance on
   * arrival at the door.
   */
  refreshGuidance(): void {
    const state = this.getState()
    const destinationId = state.destination.guidanceDestinationId
    if (!destinationId || state.ui.screen !== 'play') return
    const site = DESTINATION_SITES.find(candidate => candidate.destinationId === destinationId)
    if (!site) {
      this.dispatch({ type: 'navigation.targetChanged', target: null })
      return
    }
    if (state.destination.place?.destinationId === destinationId) {
      this.dispatch({ type: 'navigation.targetChanged', target: null })
      return
    }
    const route = cityRouteTo({ x: state.player.x, z: state.player.z }, destinationId)
    if (!route || route.guide.remaining < 2.5) {
      this.dispatch({ type: 'navigation.targetChanged', target: null })
      return
    }
    this.dispatch({
      type: 'navigation.targetChanged',
      target: { x: route.guide.next.x, z: route.guide.next.z, label: site.name, destinationId },
    })
  }

  travelToPlace(place: { x: number; z: number; label: string }): void {
    this.teleport(place.x, place.z, 0)
    this.luna(`Travelling to ${place.label} — fast feet today.`)
    playChime('interact', !selectSoundOn(this.getState()), 0.5)
  }

  teleport(x: number, z: number, yaw: number): void {
    this.teleportNonce++
    this.dispatch({ type: 'teleport.requested', x, z, yaw, nonce: this.teleportNonce })
  }

  navigateGuidance(locationId: string): string {
    const state = this.getState()
    const site = DESTINATION_SITES.find(candidate => candidate.destinationId === locationId)
    const mission = selectActiveMission(state)
    const dirs = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west']
    const dirFor = (tx: number, tz: number) => {
      const bearing = Math.atan2(-(tx - state.player.x), -(tz - state.player.z))
      return dirs[Math.round((((bearing % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2)) / (Math.PI / 4)) % 8]
    }
    if (site) {
      // City-network route: street distance + next-waypoint beacon, so Luna
      // guidance follows the actual streets to the physical door.
      const route = cityRouteTo({ x: state.player.x, z: state.player.z }, site.destinationId)
      if (route) {
        const metres = Math.round(route.guide.remaining)
        const line = metres < 4
          ? `We are basically there — ${site.name} is right here.`
          : `${site.name} is about ${metres} metres ${dirFor(route.guide.next.x, route.guide.next.z)} of us along the streets. Follow the gold beacon and I will keep you company.`
        this.dispatch({
          type: 'navigation.targetChanged',
          target: { x: route.guide.next.x, z: route.guide.next.z, label: site.name, destinationId: site.destinationId },
        })
        this.luna(line)
        return line
      }
    }
    const target = site
      ? { x: site.returnSpot.x, z: site.returnSpot.z, label: site.name }
      : locationForMission({ ...(mission ?? {}), location_id: locationId } as never)
    const metres = metersBetween(state.player.x, state.player.z, target.x, target.z)
    const line = metres < 4
      ? `We are basically there — ${target.label} is right here.`
      : `${target.label} is about ${metres} metres ${dirFor(target.x, target.z)} of us. Follow the Lane and I will keep you company.`
    this.dispatch({ type: 'navigation.targetChanged', target: { x: target.x, z: target.z, label: target.label } })
    this.luna(line)
    return line
  }

  // --- home / visits (BATISSE facade targets) ------------------------------

  applyHomeChanged(build: import('../state/types').HomeBuildStateData): void {
    if (this.getState().home.visitingBuild) return
    this.dispatch({ type: 'home.changed', build })
    recordNpcWorldEvent({
      kind: 'home',
      label: 'rearranged the furniture at home',
      day: this.getState().clock?.dayIndex ?? null,
      location: 'home',
    })
  }

  async visitHome(hostId: string, sessionId: string, hostName: string): Promise<void> {
    try {
      const hostBuild = await this.gateway.home.loadVisitedBuild(hostId)
      this.dispatch({ type: 'visit.started', hostId, sessionId, hostName, build: hostBuild })
      this.dispatch({ type: 'drawer.closed' })
      this.teleport(0, 6.5, 0)
      const pieces = hostBuild.furniture?.length ?? 0
      this.luna(`Welcome to ${hostName}'s home — ${pieces} piece${pieces === 1 ? '' : 's'} of furniture, ${hostBuild.floorStyle} floors, ${hostBuild.lighting} light, exactly as they saved it. Read-only while you visit; end it from Friends.`)
      this.dispatch({ type: 'ui.rewardFx', glow: true })
    } catch (err) {
      this.dispatch({ type: 'ui.errorRaised', message: `That visit could not be loaded: ${errText(err, 'That visit could not be loaded — your own home is unchanged.')}` })
    }
  }

  endVisit(preVisitPos: { x: number; z: number; yaw: number } | null): void {
    this.dispatch({ type: 'visit.ended' })
    if (preVisitPos) this.teleport(preVisitPos.x, preVisitPos.z, preVisitPos.yaw)
    this.luna('Back at your own front door — your home kept exactly as you left it.')
  }

  /** Host a party at your home for neighbours to visit. */
  hostParty(): void {
    const homeBuild = this.getState().home.build
    if (!homeBuild || homeBuild.furniture.length === 0) {
      this.luna('Your home needs some furniture before you can host a party.')
      return
    }
    this.luna(`You have hosted a party at home! Neighbours are welcome to visit.`)
    this.dispatch({ type: 'ui.rewardFx', glow: true })
    void this.refreshProgression().catch(() => undefined)
  }

  async importCreationToHome(items: HomeFurnitureItem[], title: string): Promise<number> {
    if (this.getState().home.visitingBuild) throw new Error('End your visit first — imports land in your own home.')
    const current = await this.gateway.home.loadBuild()
    const known = new Set(current.furniture.map(item => item.id))
    const fresh = items.filter(item => !known.has(item.id))
    const merged = [...current.furniture, ...fresh].slice(0, 60)
    const saved = await this.gateway.home.saveBuild({ furniture: merged })
    this.dispatch({ type: 'home.loaded', build: saved })
    this.dispatch({ type: 'home.furniturePlaced', count: fresh.length })
    recordNpcWorldEvent({
      kind: 'home',
      label: `placed ${fresh.length} piece${fresh.length === 1 ? '' : 's'} from “${title}”`,
      day: this.getState().clock?.dayIndex ?? null,
      location: 'home',
    })
    this.luna(`Placed ${fresh.length} piece${fresh.length === 1 ? '' : 's'} from “${title}” in your home. Interior Designer counts every one.`)
    return fresh.length
  }

  // --- emotes / photo --------------------------------------------------------

  handleEmote(emote: EmoteKind | 'sit'): void {
    if (emote === 'sit') {
      this.dispatch({ type: 'ui.seatToggled' })
    } else {
      this.emoteNonce++
      this.dispatch({ type: 'ui.emoteRequested', emote, nonce: this.emoteNonce })
    }
    this.dispatch({ type: 'ui.emoteOpenChanged', open: false })
    playChime('interact', !selectSoundOn(this.getState()), 0.5)
  }

  /** Photo capture: composite filter/frame/sticker locally, persist via gateway. */
  async capturePhoto(): Promise<void> {
    const state = this.getState()
    const canvas = typeof document !== 'undefined'
      ? document.querySelector('.ory-world canvas') as HTMLCanvasElement | null
      : null
    if (!canvas) return
    try {
      const out = document.createElement('canvas')
      out.width = canvas.width
      out.height = canvas.height
      const ctx2d = out.getContext('2d')
      if (ctx2d) {
        const filter = state.ui.photo.filter
        ctx2d.filter = filter === 'warm' ? 'sepia(0.35) saturate(1.25)' : filter === 'mono' ? 'grayscale(1) contrast(1.1)' : 'none'
        ctx2d.drawImage(canvas, 0, 0)
        ctx2d.filter = 'none'
        const lw = Math.max(8, Math.round(out.width * 0.012))
        ctx2d.strokeStyle = 'rgba(216,185,138,0.95)'
        ctx2d.lineWidth = lw
        ctx2d.strokeRect(lw / 2, lw / 2, out.width - lw, out.height - lw)
        if (state.ui.photo.sticker !== 'none') {
          ctx2d.font = `${Math.round(out.width * 0.055)}px serif`
          ctx2d.fillText(state.ui.photo.sticker, out.width - lw - Math.round(out.width * 0.09), lw + Math.round(out.height * 0.07))
        }
      }
      const dataUrl = out.toDataURL('image/png')
      const place = state.destination.place
      await this.gateway.captures.save(
        dataUrl,
        place
          ? `${place.name} · Day ${(state.clock?.dayIndex ?? 0) + 1}`
          : `Lane ${state.clock?.label ?? ''} · Day ${(state.clock?.dayIndex ?? 0) + 1}`,
        place?.destinationId ?? locationIdNear(state.player.x, state.player.z).id,
        { fov: state.ui.photo.fov, mode: 'photo', ...(place ? { destinationId: place.destinationId } : {}) },
      )
      this.dispatch({ type: 'companion.countsChanged', capturesCount: state.companion.capturesCount + 1 })
      this.luna('Captured. It is in your album — the Codex counts photo moments.')
      this.dispatch({ type: 'ui.rewardFx', glow: true })
      playChime('interact', !selectSoundOn(this.getState()), 0.6)
      void this.refreshProgression().catch(() => undefined)
      const photoActivity = [...this.activeActivities.entries()].find(([id, activityState]) => {
        if (activityState.status !== 'active') return false
        const definition = this.getActivity(id)
        if (!definition) return false
        return definition.destinationId === place?.destinationId
          && /photo|picture|snap|capture/i.test(definition.label)
      })
      if (photoActivity) {
        const next = this.performDestinationAction(photoActivity[0], 'hit')
        if (next?.status === 'completed') {
          const activity = this.getActivity(photoActivity[0])
          this.luna(`Completed: ${activity?.label ?? 'photo activity'}. ${next.message}`)
        }
      }
    } catch (err) {
      this.dispatch({ type: 'ui.errorRaised', message: errText(err, 'That capture could not be saved.') })
    }
  }

  // --- settings (persist + apply, owned centrally) --------------------------

  chooseAudioSettings(next: AudioSettings): void {
    const clean = sanitiseAudioSettings(next)
    this.dispatch({ type: 'settings.audioChanged', settings: clean })
    saveAudioSettings(clean)
    audioEngine.applySettings(clean)
  }

  toggleSound(on: boolean): void {
    const audio = this.getState().settings.audio
    this.chooseAudioSettings({ ...audio, sfx: { ...audio.sfx, on } })
    if (on) { audioEngine.unlock(); playChime('interact', false) }
  }

  chooseGameSettings(next: GameSettings): void {
    const clean = sanitiseGameSettings(next)
    this.dispatch({ type: 'settings.gameChanged', settings: clean })
    saveGameSettings(clean)
  }

  chooseQualityTier(tier: QualityTier): void {
    this.dispatch({ type: 'settings.qualityTierChanged', tier })
    saveQualityTier(tier)
  }

  chooseLunaVoice(settings: LunaVoiceSettings): void {
    this.dispatch({ type: 'settings.lunaVoiceChanged', settings })
    saveLunaVoiceSettings(settings)
    if (!settings.enabled) stopLunaVoice()
  }

  /** Snapshot for the versioned resume save (read by useShellEffects). */
  resumeSnapshot(): ResumeSaveInput {
    const s = this.getState()
    return {
      x: s.player.x, z: s.player.z, yaw: s.player.yaw,
      missionId: selectActiveMission(s)?.id ?? null,
      vehicle: s.player.vehicle,
      laneSeconds: s.clock?.elapsed ?? null,
      cameraMode: s.player.cameraMode,
      pitch: s.player.pitch,
      seat: s.player.seated ? { x: s.player.seated.x, z: s.player.seated.z } : null,
      place: s.destination.place
        ? { destinationId: s.destination.place.destinationId, x: s.player.x, z: s.player.z, yaw: s.player.yaw, pitch: s.player.pitch, returnSpot: s.destination.place.returnSpot }
        : null,
    }
  }

  // --- service facades (single owners for WYA / TryOn / VELARIS / BATISSE) ---

  private async loadWardrobeOnce(force: boolean): Promise<void> {
    const inv = this.getState().inventory
    if (inv.wardrobeLoaded && !force && !this.inventoryInflight) return
    if (this.inventoryInflight && !force) return this.inventoryInflight
    this.dispatch({ type: 'inventory.wardrobeLoadingChanged', loading: true })
    const run = this.gateway.wardrobe.load()
      .then(items => { this.dispatch({ type: 'inventory.wardrobeLoaded', items }) })
      .catch(err => { this.dispatch({ type: 'inventory.wardrobeFailed', error: errText(err, 'Wardrobe unavailable.') }) })
      .finally(() => { this.inventoryInflight = null })
    this.inventoryInflight = run
    return run
  }

  private async loadMallOnce(force: boolean): Promise<void> {
    const inv = this.getState().inventory
    if (inv.mallLoaded && !force && !this.mallInflight) return
    if (this.mallInflight && !force) return this.mallInflight
    this.dispatch({ type: 'inventory.mallLoadingChanged', loading: true })
    const run = Promise.all([this.gateway.mall.loadCatalog(), this.gateway.mall.loadOwned()])
      .then(([catalog, owned]) => { this.dispatch({ type: 'inventory.mallLoaded', catalog, owned }) })
      .catch(err => { this.dispatch({ type: 'inventory.mallFailed', error: errText(err, 'The shops are closed right now.') }) })
      .finally(() => { this.mallInflight = null })
    this.mallInflight = run
    return run
  }

  private async loadVelarisOnce(slot: string, force: boolean): Promise<void> {
    const inv = this.getState().inventory
    if (!force && inv.velaris && inv.velarisSlot === slot && !this.velarisInflight) return
    if (this.velarisInflight && this.velarisInflight.slot === slot && !force) return this.velarisInflight.promise
    this.dispatch({ type: 'inventory.velarisLoadingChanged', loading: true })
    const promise = this.gateway.velaris.loadCatalogue(slot)
      .then(catalogue => { this.dispatch({ type: 'inventory.velarisLoaded', slot, catalogue }) })
      .catch(err => { this.dispatch({ type: 'inventory.velarisFailed', slot, error: errText(err, 'The catalogue could not be opened.') }) })
      .finally(() => { if (this.velarisInflight?.slot === slot) this.velarisInflight = null })
    this.velarisInflight = { slot, promise }
    return promise
  }

  private async loadOwnedInventoryOnce(force: boolean): Promise<void> {
    const inv = this.getState().inventory
    if (inv.ownedItemsLoaded && !force && !this.ownedItemsInflight) return
    if (this.ownedItemsInflight && !force) return this.ownedItemsInflight
    this.dispatch({ type: 'inventory.ownedLoadingChanged', loading: true })
    const run = this.gateway.inventory.loadOwned()
      .then(items => { this.dispatch({ type: 'inventory.ownedLoaded', items }) })
      .catch(err => { this.dispatch({ type: 'inventory.ownedFailed', error: errText(err, 'Your inventory could not be loaded.') }) })
      .finally(() => { this.ownedItemsInflight = null })
    this.ownedItemsInflight = run
    return run
  }

  /** Server-owned ownership record + derived views. */
  readonly inventoryService = {
    loadOwned: (force = false) => this.loadOwnedInventoryOnce(force),
    ownedItems: () => this.getState().inventory.ownedItems,
    owns: (itemId: string) =>
      this.getState().inventory.ownedItems.some(item => item.item_id === itemId && (item.quantity || 0) > 0),
  }

  readonly wyaService = {
    loadWardrobe: (force = false) => this.loadWardrobeOnce(force),
    loadMall: (force = false) => this.loadMallOnce(force),
    buyClothing: async (product: MallProduct) => {
      const intent = `clothing:${product.id}`
      const response = await this.gateway.mall.buyClothing(product, this.intentKey(intent))
      this.purchaseIntentKeys.delete(intent)
      this.dispatch({ type: 'inventory.itemOwned', id: product.id })
      this.dispatch({ type: 'wardrobe.invalidated' })
      void this.loadOwnedInventoryOnce(true)
      void this.recordDepthPurchase()
      return response
    },
    scanAddGarment: async (imageDataUrl: string) => {
      const result = await this.gateway.wardrobe.scanAdd(imageDataUrl)
      this.dispatch({ type: 'wardrobe.invalidated' })
      return result
    },
    updateWardrobeItem: async (itemId: string, fields: Parameters<GameGateway['wardrobe']['updateItem']>[1]) => {
      await this.gateway.wardrobe.updateItem(itemId, fields)
      this.dispatch({ type: 'wardrobe.invalidated' })
    },
    deleteWardrobeItem: async (itemId: string) => {
      await this.gateway.wardrobe.deleteItem(itemId)
      this.dispatch({ type: 'wardrobe.invalidated' })
    },
    recordWardrobeWear: (itemId: string) =>
      this.gateway.wardrobe.recordWear(itemId).catch(() => undefined),
  }

  readonly tryonService = {
    loadFitReport: async (input: Parameters<GameGateway['tryon']['loadFitReport']>[0]): Promise<FitReport> => {
      const report = await this.gateway.tryon.loadFitReport(input)
      return report
    },
  }

  readonly velarisService = {
    loadCatalogue: (slot = 'all', force = false) => this.loadVelarisOnce(slot, force),
    buyPiece: async (piece: VelarisPiece | string) => {
      const id = typeof piece === 'string' ? piece : piece.id
      const intent = `velaris:${id}`
      const response = await this.gateway.velaris.buyPiece(id, this.intentKey(intent))
      this.purchaseIntentKeys.delete(intent)
      this.dispatch({ type: 'inventory.itemOwned', id })
      this.dispatch({ type: 'wardrobe.invalidated' })
      void this.loadVelarisOnce(this.getState().inventory.velarisSlot, true)
      void this.loadOwnedInventoryOnce(true)
      void this.recordDepthPurchase()
      return response
    },
    generateMesh: async (design: Parameters<GameGateway['velaris']['generateMesh']>[0]) => {
      const result = await this.gateway.velaris.generateMesh(design)
      if (result.mesh_url) this.dispatch({ type: 'jewellery.created', jewelryType: design.jewelry_type })
      return result
    },
    listDesigns: () => this.gateway.velaris.listDesigns(),
    listSavedDesigns: () => this.gateway.velaris.listSavedDesigns(),
  }

  readonly batisseService = {
    loadBuild: () => this.gateway.home.loadBuild(),
    saveBuild: async (patch: Parameters<GameGateway['home']['saveBuild']>[0]) => {
      const visitingBuild = this.getState().home.visitingBuild
      const visiting = this.getState().home.visiting
      if (visitingBuild && !visitingBuild.can_edit) {
        throw new Error('You are visiting — your own home is read-only.')
      }
      if (visitingBuild && visiting) {
        // Collaborator session: save into the host's build (gateway-gated).
        const saved = await this.gateway.home.saveBuild(patch, visiting.hostId)
        const hosted = { ...saved, can_edit: true, read_only: false, host_user_id: visiting.hostId }
        this.dispatch({ type: 'home.visitingBuildChanged', build: hosted })
        return hosted
      }
      const saved = await this.gateway.home.saveBuild(patch)
      this.dispatch({ type: 'home.changed', build: saved })
      return saved
    },
    loadAssignment: () => this.gateway.home.loadAssignment(),
    proposeMoodboard: (colours: string[]) => this.gateway.home.proposeMoodboard(colours),
    hostHousewarming: (dayIndex: number) => this.gateway.home.hostHousewarming(dayIndex),
    uploadFloorPlan: async (file: File) => {
      const rooms = await this.gateway.home.uploadFloorPlan(file)
      void this.loadCompanionData()
      return rooms
    },
  }

  /** Invalidate every service-owned list (call after any purchase/mutation). */
  invalidateInventory(): void {
    this.dispatch({ type: 'wardrobe.invalidated' })
  }
}
