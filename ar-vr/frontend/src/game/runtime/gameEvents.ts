/**
 * Typed game events — the single vocabulary every gameplay system uses to
 * talk to the central game-state owner (`gameState.ts`) and, through
 * `gameEventToWorldEvent`, to the headless world runtime / activity bridge.
 *
 * Rules:
 * - UI and the 3D loop never mutate state directly; they dispatch an event.
 * - The runtime reducer (`reduceGameEvent`) is the only writer.
 * - Async gateway work lives in `GameRuntime` methods, which dispatch events
 *   when results land — panels/world never call the gateway for game state
 *   behind the runtime's back (service facades excepted, see gameRuntime).
 */
import type { AvatarProps } from '../avatar/types'
import type { ActivityState } from '../../lib/destinationActivities'
import type {
  DrawerId, GameState, HomeBuildStateData, Look, LookItem, RewardResult, Screen, StyleTab,
} from '../state/types'
import type { LaneTimeInfo, NearTarget, NpcNear, PlaceInfo, VenueNearInfo } from '../world/worldTypes'
import type { NpcDepthState } from '../net/npcDepthApi'
import type { MallProduct, VelarisCatalogue, WardrobeItem } from '../net/fashionApi'
import type { OwnedItem } from '../net/inventoryApi'
import type { PetRow } from '../net/socialApi'
import type { AudioSettings } from '../../lib/audioEngine'
import type { GameSettings } from '../settings'
import type { EffectiveTier, QualityTier } from '../world/quality'
import type { LunaVoiceSettings } from '../luna/lunaVoice'
import type { LunaAppearanceState } from '../ui/LunaPanel'
import type { WorldEventInput } from '../../world/worldEvents'

export type { NearTarget, NpcNear, PlaceInfo, VenueNearInfo, LaneTimeInfo }

export interface SeatedSpot { x: number; z: number; label: string }
export interface VehicleSnapshot { driving: boolean; x: number; z: number; yaw: number }
export interface MissionResult {
  rating: GameState['missions'][number]['score']
  rewards: RewardResult
  giver?: string
  client_reaction?: { giver: string; line: string; mood: string; stars: number } | null
  replayed?: boolean
}
export interface MorningForecast { headline: string; palette: string[] }
export interface PhotoState {
  filter: 'none' | 'warm' | 'mono'
  sticker: string
  fov: number
  /** Incremented to toggle photo mode from React UI. */
  toggle: number
}
export type EmoteKind = 'wave' | 'twirl' | 'pose' | 'dance'

export type GameEvent =
  // activities
  | { type: 'activity.started'; activityId: string; state: ActivityState }
  | { type: 'activity.progressed'; activityId: string; state: ActivityState }
  | { type: 'activity.completed'; activityId: string }
  | { type: 'activity.failed'; activityId: string }
  | { type: 'activity.cancelled'; activityId: string }
  // shell / ui
  | { type: 'screen.changed'; screen: Screen }
  | { type: 'drawer.opened'; drawer: Exclude<DrawerId, null> }
  | { type: 'drawer.closed' }
  | { type: 'ui.styleTabChanged'; tab: StyleTab }
  | { type: 'ui.hydratingChanged'; hydrating: boolean }
  | { type: 'ui.busyChanged'; busy: boolean }
  | { type: 'ui.errorRaised'; message: string }
  | { type: 'ui.briefingChanged'; briefing: boolean }
  | { type: 'ui.introChanged'; step: number }
  | { type: 'ui.seasonCardChanged'; season: string | null }
  | { type: 'ui.morningChanged'; day: number | null; forecast?: MorningForecast | null }
  | { type: 'ui.captionShown'; text: string; key: number }
  | { type: 'ui.captionCleared' }
  | { type: 'ui.rewardFx'; coins?: boolean; glow?: boolean }
  | { type: 'ui.photoChanged'; patch: Partial<Omit<PhotoState, 'toggle'>> }
  | { type: 'ui.photoToggled' }
  | { type: 'ui.emoteOpenChanged'; open: boolean }
  | { type: 'ui.emoteRequested'; emote: EmoteKind; nonce: number }
  | { type: 'ui.seatToggled' }
  | { type: 'ui.carToggled' }
  | { type: 'ui.venueToggled' }
  // luna line (source 'chat' bridges to a luna.chatted world event)
  | { type: 'luna.spoke'; text: string; source?: 'chat' | 'system' }
  // avatar identity (creator + saved profile)
  | { type: 'avatar.changed'; avatar: AvatarProps }
  | { type: 'avatar.saved'; name: string; avatar: AvatarProps; saved?: boolean }
  | { type: 'avatar.previewScaleChanged'; height: number; build: number }
  | { type: 'avatar.starterPreviewChanged'; look: Look | null }
  // outfit / look flow
  | { type: 'outfit.worn'; look: Look }
  | { type: 'outfit.draftChanged'; look: Look | null }
  | { type: 'outfit.previewChanged'; look: Look | null }
  | { type: 'outfit.garmentTried'; piece: LookItem }
  | { type: 'wardrobe.invalidated' }
  // player transform streamed from the 3D loop
  | { type: 'player.moved'; x: number; z: number; yaw: number; pitch: number }
  | { type: 'player.seatedChanged'; seat: SeatedSpot | null }
  | { type: 'vehicle.changed'; vehicle: VehicleSnapshot }
  | { type: 'driving.changed'; driving: boolean }
  | { type: 'cameraMode.changed'; mode: 'follow' | 'first' | 'photo' }
  // destination + navigation (coordinated by GameRuntime with the world runtime)
  | { type: 'destination.entered'; place: PlaceInfo }
  | { type: 'destination.exited' }
  | { type: 'destination.travelRequested'; destinationId: string; nonce: number }
  | { type: 'navigation.targetChanged'; target: { x: number; z: number; label: string; destinationId?: string } | null }
  | { type: 'teleport.requested'; x: number; z: number; yaw: number; nonce: number }
  // proximity / interaction state streamed from the world loop
  | { type: 'interaction.nearChanged'; near: NearTarget }
  | { type: 'interaction.venueNearChanged'; info: VenueNearInfo | null }
  | { type: 'interaction.npcNearChanged'; npc: NpcNear | null }
  | { type: 'interaction.seatPromptChanged'; prompt: string | null }
  // lane clock
  | { type: 'clock.changed'; clock: LaneTimeInfo }
  // server NPC depth (A3) states, keyed by npc_id
  | { type: 'npcDepth.states'; states: Record<string, NpcDepthState> }
  // server progression (missions, wallet, xp, achievements — one slice)
  | { type: 'progression.loaded'; state: GameState }
  | { type: 'progression.result'; result: MissionResult }
  | { type: 'progression.resultCleared' }
  // inventory: WYA wardrobe + mall + VELARIS catalogue, owned centrally
  | { type: 'inventory.wardrobeLoadingChanged'; loading: boolean }
  | { type: 'inventory.wardrobeLoaded'; items: WardrobeItem[] }
  | { type: 'inventory.wardrobeFailed'; error: string }
  | { type: 'inventory.mallLoadingChanged'; loading: boolean }
  | { type: 'inventory.mallLoaded'; catalog: MallProduct[]; owned: Record<string, number> }
  | { type: 'inventory.mallFailed'; error: string }
  | { type: 'inventory.itemOwned'; id: string }
  | { type: 'inventory.velarisLoadingChanged'; loading: boolean }
  | { type: 'inventory.velarisLoaded'; slot: string; catalogue: VelarisCatalogue }
  | { type: 'inventory.velarisFailed'; slot: string; error: string }
  /** The unified, server-owned ownership record (authoritative). */
  | { type: 'inventory.ownedLoadingChanged'; loading: boolean }
  | { type: 'inventory.ownedLoaded'; items: OwnedItem[] }
  | { type: 'inventory.ownedFailed'; error: string }
  | { type: 'jewellery.created'; jewelryType: string }
  // home (BATISSE) + visits
  | { type: 'home.loaded'; build: HomeBuildStateData }
  | { type: 'home.changed'; build: HomeBuildStateData }
  | { type: 'home.visitingBuildChanged'; build: HomeBuildStateData }
  /** Live 2D→3D draft preview (BuildPanel): renders like home.changed but
   *  emits no world/progression event and is not persisted until Save. */
  | { type: 'home.previewChanged'; build: HomeBuildStateData }
  | { type: 'home.furniturePlaced'; count: number }
  | { type: 'visit.started'; hostId: string; sessionId: string; hostName: string; build: HomeBuildStateData }
  | { type: 'visit.ended' }
  // companion + social counts
  | { type: 'companion.petChanged'; pet: { species: string; name: string; coat_color?: string; accessory?: string } | null }
  | { type: 'companion.petRowChanged'; pet: PetRow | null }
  | { type: 'companion.countsChanged'; petsCount?: number; capturesCount?: number }
  | { type: 'companion.lunaAppearanceChanged'; appearance: (LunaAppearanceState & { drone: boolean }) | null }
  // settings (persisted by GameRuntime methods, owned here)
  | { type: 'settings.audioChanged'; settings: AudioSettings }
  | { type: 'settings.gameChanged'; settings: GameSettings }
  | { type: 'settings.qualityTierChanged'; tier: QualityTier }
  | { type: 'settings.effectiveTierChanged'; tier: EffectiveTier }
  | { type: 'settings.lunaVoiceChanged'; settings: LunaVoiceSettings }
  | { type: 'settings.reducedMotionChanged'; reduced: boolean }

export type GameEventType = GameEvent['type']

/**
 * Pure mapping from a game event onto the headless world-event vocabulary the
 * activity bridge / progression service understand. Destination enter/exit are
 * deliberately absent: `WorldRuntime.enter/exit` publishes those itself when
 * the GameRuntime forwards the transition, so mapping them here would
 * double-count.
 */
export function gameEventToWorldEvent(event: GameEvent): WorldEventInput | null {
  switch (event.type) {
    case 'outfit.worn':
      return { kind: 'outfit.saved', source: 'player', payload: { lookId: event.look.id, items: event.look.items.length } }
    case 'outfit.garmentTried':
      return { kind: 'garment.tried', source: 'player', payload: { itemId: event.piece.item_id, name: event.piece.name } }
    case 'drawer.opened':
      return event.drawer === 'wardrobe'
        ? { kind: 'station.opened', source: 'player', payload: { station: 'wardrobe' } }
        : null
    case 'home.changed':
      return { kind: 'home.built', source: 'player', payload: { rooms: event.build.rooms?.length ?? 0 } }
    case 'home.furniturePlaced':
      return { kind: 'furniture.placed', source: 'player', payload: { count: event.count } }
    case 'jewellery.created':
      return { kind: 'jewellery.created', source: 'player', payload: { jewelryType: event.jewelryType } }
    case 'progression.result':
      return { kind: 'story.advanced', source: 'player', payload: { giver: event.result.giver ?? '' } }
    case 'luna.spoke':
      return event.source === 'chat'
        ? { kind: 'luna.chatted', source: 'player', payload: {} }
        : null
    default:
      return null
  }
}
