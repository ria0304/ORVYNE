/**
 * Central typed game-state owner.
 *
 * One store, explicit slices, one reducer. Every slice has a single owner
 * conceptually (player loop / avatar identity / outfit / destination /
 * progression / wallet / inventory / home / companion / settings / ui) and
 * only changes through a typed `GameEvent` (`gameEvents.ts`). React reads it
 * via `useSyncExternalStore` (`useGameRuntime.tsx`); the 3D loop writes the
 * few high-frequency slices (player/clock/interaction) through the same
 * dispatch path the UI uses.
 *
 * `wallet` and `progression` are projections of the server `GameState`
 * slice — the gateway stays authoritative, this store is its typed mirror.
 */
import { loadAudioSettings, type AudioSettings } from '../../lib/audioEngine'
import type { AvatarProps } from '../avatar/types'
import type { DrawerId, GameState, HomeBuildStateData, Look, LookItem, RewardResult, Screen, StyleTab } from '../state/types'
import type { LaneTimeInfo, NearTarget, NpcNear, PlaceInfo, VenueNearInfo } from '../world/worldTypes'
import type { NpcDepthState } from '../net/npcDepthApi'
import type { MallProduct, VelarisCatalogue, WardrobeItem } from '../net/fashionApi'
import type { OwnedItem, OwnedItemKind } from '../net/inventoryApi'
import type { GameEvent, MissionResult, MorningForecast, PhotoState, SeatedSpot, VehicleSnapshot, EmoteKind } from './gameEvents'
import { loadGameSettings, type GameSettings } from '../settings'
import { loadLunaVoiceSettings, type LunaVoiceSettings } from '../luna/lunaVoice'
import { loadQualityTier, type EffectiveTier, type QualityTier } from '../world/quality'
import { clampPreviewScale } from '../world/characterLife'
import { activeMissionFor } from '../state/mission'
import type { LunaAppearanceState } from '../ui/LunaPanel'
import { ActivityState, type ActivityStatus } from '../../lib/destinationActivities'

export const DEFAULT_AVATAR: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }
export const WELCOME_LINE = 'Welcome home. The mirror is on your left; we have a neighbour to impress.'

export interface PlayerSlice {
  x: number; z: number; yaw: number; pitch: number
  seated: SeatedSpot | null
  vehicle: VehicleSnapshot | null
  driving: boolean
  cameraMode: 'follow' | 'first' | 'photo'
}
export interface AvatarSlice {
  props: AvatarProps
  name: string
  saved: boolean
  previewScale: { height: number; build: number }
  starterPreview: Look | null
}
export interface OutfitSlice {
  look: Look | null
  draftLook: Look | null
  previewLook: Look | null
  wardrobeVersion: number
}
export interface DestinationSlice {
  place: PlaceInfo | null
  navigationTarget: { x: number; z: number; label: string; destinationId?: string } | null
  /** Destination being routed to over the city street network, if any. */
  guidanceDestinationId: string | null
  travelRequest: { destinationId: string; nonce: number } | null
  teleportRequest: { x: number; z: number; yaw: number; nonce: number } | null
}
export interface InteractionSlice {
  near: NearTarget
  venueNear: VenueNearInfo | null
  npcNear: NpcNear | null
  seatPrompt: string | null
  seatToggle: number
  carToggle: number
  venueToggle: number
}
export interface ProgressionSlice {
  server: GameState | null
  result: MissionResult | null
}
export interface InventorySlice {
  wardrobe: WardrobeItem[]
  wardrobeLoading: boolean
  wardrobeError: string
  wardrobeLoaded: boolean
  mallCatalog: MallProduct[]
  ownedMall: Record<string, number>
  mallLoading: boolean
  mallError: string
  mallLoaded: boolean
  velaris: VelarisCatalogue | null
  velarisSlot: string
  velarisLoading: boolean
  velarisError: string
  /** Authoritative server-owned ownership projection (unified inventory). */
  ownedItems: OwnedItem[]
  ownedItemsLoading: boolean
  ownedItemsLoaded: boolean
  ownedItemsError: string
  version: number
}
export interface VisitInfo { hostId: string; sessionId: string; hostName: string }
export interface HomeSlice {
  build: HomeBuildStateData | null
  visiting: VisitInfo | null
  visitingBuild: HomeBuildStateData | null
}
export interface CompanionSlice {
  pet: { species: string; name: string; coat_color?: string; accessory?: string } | null
  petsCount: number
  capturesCount: number
  lunaLine: string
  lunaAppearance: (LunaAppearanceState & { drone: boolean }) | null
}
export interface SettingsSlice {
  audio: AudioSettings
  game: GameSettings
  qualityTier: QualityTier
  effectiveTier: EffectiveTier | null
  lunaVoice: LunaVoiceSettings
  reducedMotion: boolean
}
export interface UiSlice {
  screen: Screen
  drawer: DrawerId
  styleTab: StyleTab
  hydrating: boolean
  busy: boolean
  error: string
  briefing: boolean
  introStep: number
  seasonCard: string | null
  morningDay: number | null
  morningForecast: MorningForecast | null
  caption: { text: string; key: number } | null
  coinFlyKey: number
  edgeGlowKey: number
  photo: PhotoState
  emoteOpen: boolean
  emoteRequest: { emote: EmoteKind; nonce: number } | null
}

export interface CentralGameState {
  player: PlayerSlice
  avatar: AvatarSlice
  outfit: OutfitSlice
  destination: DestinationSlice
  interaction: InteractionSlice
  progression: ProgressionSlice
  inventory: InventorySlice
  home: HomeSlice
  companion: CompanionSlice
  settings: SettingsSlice
  ui: UiSlice
  clock: LaneTimeInfo | null
  /** Server NPC depth states (A3), keyed by npc_id. */
  npcDepth: Record<string, NpcDepthState>
  activities: Record<string, ActivityState>
}

function initialPreviewScale(): { height: number; build: number } {
  try {
    const raw = globalThis.localStorage?.getItem('ory-avatar-scale')
    const parsed = raw ? JSON.parse(raw) : null
    return clampPreviewScale(parsed?.height, parsed?.build)
  } catch {
    return { height: 1, build: 1 }
  }
}

export function createInitialCentralState(
  overrides: Partial<CentralGameState> = {},
): CentralGameState {
  const reducedMotion = typeof globalThis.matchMedia === 'function'
    && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches
  return {
    player: { x: 0, z: 9, yaw: 0, pitch: 0, seated: null, vehicle: null, driving: false, cameraMode: 'follow' },
    avatar: { props: DEFAULT_AVATAR, name: '', saved: false, previewScale: initialPreviewScale(), starterPreview: null },
    outfit: { look: null, draftLook: null, previewLook: null, wardrobeVersion: 0 },
    destination: { place: null, navigationTarget: null, guidanceDestinationId: null, travelRequest: null, teleportRequest: null },
    interaction: { near: null, venueNear: null, npcNear: null, seatPrompt: null, seatToggle: 0, carToggle: 0, venueToggle: 0 },
    progression: { server: null, result: null },
    inventory: {
      wardrobe: [], wardrobeLoading: false, wardrobeError: '', wardrobeLoaded: false,
      mallCatalog: [], ownedMall: {}, mallLoading: false, mallError: '', mallLoaded: false,
      velaris: null, velarisSlot: 'all', velarisLoading: false, velarisError: '',
      ownedItems: [], ownedItemsLoading: false, ownedItemsLoaded: false, ownedItemsError: '',
      version: 0,
    },
    home: { build: null, visiting: null, visitingBuild: null },
    companion: { pet: null, petsCount: 0, capturesCount: 0, lunaLine: WELCOME_LINE, lunaAppearance: null },
    settings: {
      audio: loadAudioSettings(),
      game: loadGameSettings(),
      qualityTier: loadQualityTier(),
      effectiveTier: null,
      lunaVoice: loadLunaVoiceSettings(),
      reducedMotion,
    },
    ui: {
      screen: 'title', drawer: null, styleTab: 'passport', hydrating: true,
      busy: false, error: '', briefing: false, introStep: 0, seasonCard: null,
      morningDay: null, morningForecast: null, caption: null,
      coinFlyKey: 0, edgeGlowKey: 0,
      photo: { filter: 'none', sticker: 'none', fov: 55, toggle: 0 },
      emoteOpen: false, emoteRequest: null,
    },
    clock: null,
    npcDepth: {},
    activities: {},
    ...overrides,
  }
}

/** Pure reducer — the only writer of CentralGameState. */
export function reduceGameEvent(state: CentralGameState, event: GameEvent): CentralGameState {
  switch (event.type) {
    case 'screen.changed': return { ...state, ui: { ...state.ui, screen: event.screen } }
    case 'drawer.opened': return { ...state, ui: { ...state.ui, drawer: event.drawer, error: '' } }
    case 'drawer.closed': return { ...state, ui: { ...state.ui, drawer: null } }
    case 'ui.styleTabChanged': return { ...state, ui: { ...state.ui, styleTab: event.tab } }
    case 'ui.hydratingChanged': return { ...state, ui: { ...state.ui, hydrating: event.hydrating } }
    case 'ui.busyChanged': return { ...state, ui: { ...state.ui, busy: event.busy } }
    case 'ui.errorRaised': return { ...state, ui: { ...state.ui, error: event.message } }
    case 'ui.briefingChanged': return { ...state, ui: { ...state.ui, briefing: event.briefing } }
    case 'ui.introChanged': return { ...state, ui: { ...state.ui, introStep: event.step } }
    case 'ui.seasonCardChanged': return { ...state, ui: { ...state.ui, seasonCard: event.season } }
    case 'ui.morningChanged':
      return { ...state, ui: { ...state.ui, morningDay: event.day, morningForecast: event.forecast !== undefined ? event.forecast : (event.day === null ? null : state.ui.morningForecast) } }
    case 'ui.captionShown': return { ...state, ui: { ...state.ui, caption: { text: event.text, key: event.key } } }
    case 'ui.captionCleared': return { ...state, ui: { ...state.ui, caption: null } }
    case 'ui.rewardFx':
      return { ...state, ui: { ...state.ui, coinFlyKey: state.ui.coinFlyKey + (event.coins ? 1 : 0), edgeGlowKey: state.ui.edgeGlowKey + (event.glow ? 1 : 0) } }
    case 'ui.photoChanged': return { ...state, ui: { ...state.ui, photo: { ...state.ui.photo, ...event.patch } } }
    case 'ui.photoToggled': return { ...state, ui: { ...state.ui, photo: { ...state.ui.photo, toggle: state.ui.photo.toggle + 1 } } }
    case 'ui.emoteOpenChanged': return { ...state, ui: { ...state.ui, emoteOpen: event.open } }
    case 'ui.emoteRequested': return { ...state, ui: { ...state.ui, emoteRequest: { emote: event.emote, nonce: event.nonce }, emoteOpen: false } }
    case 'ui.seatToggled': return { ...state, interaction: { ...state.interaction, seatToggle: state.interaction.seatToggle + 1 } }
    case 'ui.carToggled': return { ...state, interaction: { ...state.interaction, carToggle: state.interaction.carToggle + 1 } }
    case 'ui.venueToggled': return { ...state, interaction: { ...state.interaction, venueToggle: state.interaction.venueToggle + 1 } }
    case 'luna.spoke': return { ...state, companion: { ...state.companion, lunaLine: event.text } }
    case 'avatar.changed': return { ...state, avatar: { ...state.avatar, props: event.avatar } }
    case 'avatar.saved': return { ...state, avatar: { ...state.avatar, name: event.name, saved: event.saved ?? true, props: event.avatar } }
    case 'avatar.previewScaleChanged': return { ...state, avatar: { ...state.avatar, previewScale: { height: event.height, build: event.build } } }
    case 'avatar.starterPreviewChanged': return { ...state, avatar: { ...state.avatar, starterPreview: event.look } }
    case 'outfit.worn': return { ...state, outfit: { ...state.outfit, look: event.look, draftLook: event.look, wardrobeVersion: state.outfit.wardrobeVersion + 1 } }
    case 'outfit.draftChanged': return { ...state, outfit: { ...state.outfit, draftLook: event.look } }
    case 'outfit.previewChanged': return { ...state, outfit: { ...state.outfit, previewLook: event.look } }
    case 'outfit.garmentTried': return state
    case 'wardrobe.invalidated':
      return {
        ...state,
        outfit: { ...state.outfit, wardrobeVersion: state.outfit.wardrobeVersion + 1 },
        inventory: { ...state.inventory, version: state.inventory.version + 1, wardrobeLoaded: false, mallLoaded: false, ownedItemsLoaded: false },
      }
    case 'player.moved':
      return { ...state, player: { ...state.player, x: event.x, z: event.z, yaw: event.yaw, pitch: event.pitch } }
    case 'player.seatedChanged': return { ...state, player: { ...state.player, seated: event.seat } }
    case 'vehicle.changed': return { ...state, player: { ...state.player, vehicle: event.vehicle, driving: event.vehicle.driving } }
    case 'driving.changed': return { ...state, player: { ...state.player, driving: event.driving } }
    case 'cameraMode.changed': return { ...state, player: { ...state.player, cameraMode: event.mode } }
    case 'destination.entered': return { ...state, destination: { ...state.destination, place: event.place } }
    case 'destination.exited': return { ...state, destination: { ...state.destination, place: null } }
    case 'destination.travelRequested':
      return { ...state, destination: { ...state.destination, travelRequest: { destinationId: event.destinationId, nonce: event.nonce } } }
    case 'navigation.targetChanged':
      return { ...state, destination: { ...state.destination, navigationTarget: event.target, guidanceDestinationId: event.target?.destinationId ?? null } }
    case 'teleport.requested':
      return { ...state, destination: { ...state.destination, teleportRequest: { x: event.x, z: event.z, yaw: event.yaw, nonce: event.nonce } } }
    case 'interaction.nearChanged': return { ...state, interaction: { ...state.interaction, near: event.near } }
    case 'interaction.venueNearChanged': return { ...state, interaction: { ...state.interaction, venueNear: event.info } }
    case 'interaction.npcNearChanged': return { ...state, interaction: { ...state.interaction, npcNear: event.npc } }
    case 'interaction.seatPromptChanged': return { ...state, interaction: { ...state.interaction, seatPrompt: event.prompt } }
    case 'clock.changed': return { ...state, clock: event.clock }
    case 'npcDepth.states':
      return { ...state, npcDepth: { ...state.npcDepth, ...event.states } }
    case 'progression.loaded': return { ...state, progression: { ...state.progression, server: event.state } }
    case 'progression.result': return { ...state, progression: { ...state.progression, result: event.result } }
    case 'progression.resultCleared': return { ...state, progression: { ...state.progression, result: null } }
    case 'inventory.wardrobeLoadingChanged': return { ...state, inventory: { ...state.inventory, wardrobeLoading: event.loading } }
    case 'inventory.wardrobeLoaded':
      return { ...state, inventory: { ...state.inventory, wardrobe: event.items, wardrobeLoaded: true, wardrobeLoading: false, wardrobeError: '' } }
    case 'inventory.wardrobeFailed':
      return { ...state, inventory: { ...state.inventory, wardrobeError: event.error, wardrobeLoading: false } }
    case 'inventory.mallLoadingChanged': return { ...state, inventory: { ...state.inventory, mallLoading: event.loading } }
    case 'inventory.mallLoaded':
      return { ...state, inventory: { ...state.inventory, mallCatalog: event.catalog, ownedMall: event.owned, mallLoaded: true, mallLoading: false, mallError: '' } }
    case 'inventory.mallFailed':
      return { ...state, inventory: { ...state.inventory, mallError: event.error, mallLoading: false } }
    case 'inventory.itemOwned':
      return { ...state, inventory: { ...state.inventory, ownedMall: { ...state.inventory.ownedMall, [event.id]: 1 } } }
    case 'inventory.velarisLoadingChanged': return { ...state, inventory: { ...state.inventory, velarisLoading: event.loading } }
    case 'inventory.velarisLoaded':
      return { ...state, inventory: { ...state.inventory, velaris: event.catalogue, velarisSlot: event.slot, velarisLoading: false, velarisError: '' } }
    case 'inventory.velarisFailed':
      return { ...state, inventory: { ...state.inventory, velarisError: event.error, velarisSlot: event.slot, velarisLoading: false } }
    case 'inventory.ownedLoadingChanged':
      return { ...state, inventory: { ...state.inventory, ownedItemsLoading: event.loading } }
    case 'inventory.ownedLoaded':
      return { ...state, inventory: { ...state.inventory, ownedItems: event.items, ownedItemsLoaded: true, ownedItemsLoading: false, ownedItemsError: '' } }
    case 'inventory.ownedFailed':
      return { ...state, inventory: { ...state.inventory, ownedItemsError: event.error, ownedItemsLoading: false } }
    case 'jewellery.created': return state
    case 'home.loaded': return { ...state, home: { ...state.home, build: event.build } }
    case 'home.changed': return { ...state, home: { ...state.home, build: event.build } }
    case 'home.visitingBuildChanged': return { ...state, home: { ...state.home, visitingBuild: event.build } }
    case 'home.previewChanged': return { ...state, home: { ...state.home, build: event.build } }
    case 'home.furniturePlaced': return state
    case 'visit.started':
      return { ...state, home: { build: state.home.build, visiting: { hostId: event.hostId, sessionId: event.sessionId, hostName: event.hostName }, visitingBuild: event.build } }
    case 'visit.ended': return { ...state, home: { ...state.home, visiting: null, visitingBuild: null } }
    case 'companion.petChanged': return { ...state, companion: { ...state.companion, pet: event.pet } }
    case 'companion.petRowChanged':
      return { ...state, companion: { ...state.companion, pet: event.pet ? { species: event.pet.species, name: event.pet.name, coat_color: event.pet.coat_color, accessory: event.pet.accessory } : null } }
    case 'companion.countsChanged':
      return { ...state, companion: { ...state.companion, petsCount: event.petsCount ?? state.companion.petsCount, capturesCount: event.capturesCount ?? state.companion.capturesCount } }
    case 'companion.lunaAppearanceChanged': return { ...state, companion: { ...state.companion, lunaAppearance: event.appearance } }
    case 'settings.audioChanged': return { ...state, settings: { ...state.settings, audio: event.settings } }
    case 'settings.gameChanged': return { ...state, settings: { ...state.settings, game: event.settings } }
    case 'settings.qualityTierChanged': return { ...state, settings: { ...state.settings, qualityTier: event.tier } }
    case 'settings.effectiveTierChanged': return { ...state, settings: { ...state.settings, effectiveTier: event.tier } }
    case 'settings.lunaVoiceChanged': return { ...state, settings: { ...state.settings, lunaVoice: event.settings } }
    case 'settings.reducedMotionChanged': return { ...state, settings: { ...state.settings, reducedMotion: event.reduced } }
    case 'activity.started': return { ...state, activities: { ...state.activities, [event.activityId]: event.state } }
    case 'activity.progressed': return {
      ...state,
      activities: {
        ...state.activities,
        [event.activityId]: {
          ...state.activities[event.activityId],
          progress: event.state.progress,
          hits: event.state.hits,
          attempts: event.state.attempts,
          message: event.state.message,
        },
      },
    }
    case 'activity.completed': return { ...state, activities: { ...state.activities, [event.activityId]: { ...state.activities[event.activityId], status: 'completed' } } }
    case 'activity.failed': return { ...state, activities: { ...state.activities, [event.activityId]: { ...state.activities[event.activityId], status: 'failed' } } }
    case 'activity.cancelled': return { ...state, activities: { ...state.activities, [event.activityId]: { ...state.activities[event.activityId], status: 'cancelled' } } }
    default: return state
  }
}

export type GameStateListener = () => void

/** Framework-agnostic store: subscribe/getState/dispatch (useSyncExternalStore-ready). */
export class GameStore {
  private state: CentralGameState
  private readonly listeners = new Set<GameStateListener>()

  constructor(initial: CentralGameState = createInitialCentralState()) {
    this.state = initial
  }

  getState(): CentralGameState { return this.state }

  subscribe(listener: GameStateListener): () => void {
    this.listeners.add(listener)
    return () => { this.listeners.delete(listener) }
  }

  dispatch(event: GameEvent): CentralGameState {
    const next = reduceGameEvent(this.state, event)
    if (next === this.state) return next
    this.state = next
    for (const listener of [...this.listeners]) listener()
    return next
  }
}

// --- selectors (progression / wallet projections) -------------------------

export const selectServerState = (s: CentralGameState): GameState | null => s.progression.server
export const selectWallet = (s: CentralGameState) => s.progression.server?.wallet ?? null
export const selectActiveMission = (s: CentralGameState) =>
  s.progression.server?.active_mission ?? (s.progression.server ? activeMissionFor(s.progression.server.missions) : null)
export const selectSoundOn = (s: CentralGameState): boolean => s.settings.audio.sfx.on
export const selectActiveHomeBuild = (s: CentralGameState): HomeBuildStateData | null =>
  s.home.visitingBuild ?? s.home.build
export const selectUnlockedCount = (s: CentralGameState): number =>
  s.progression.server?.achievements?.filter(a => a.unlocked).length ?? 0

/** Authoritative ownership views — derive, never store a second copy. */
export const selectOwnedItems = (s: CentralGameState): OwnedItem[] => s.inventory.ownedItems
export const selectOwnedItemsOfKind = (s: CentralGameState, kind: OwnedItemKind): OwnedItem[] =>
  s.inventory.ownedItems.filter(item => item.kind === kind)
export const selectOwnedItemIds = (s: CentralGameState): string[] =>
  s.inventory.ownedItems.map(item => item.item_id)
export const selectOwnedQuantity = (s: CentralGameState, itemId: string): number =>
  s.inventory.ownedItems
    .filter(item => item.item_id === itemId)
    .reduce((total, item) => total + Math.max(0, item.quantity || 0), 0)
export const selectOwnsItem = (s: CentralGameState, itemId: string): boolean =>
  selectOwnedQuantity(s, itemId) > 0
