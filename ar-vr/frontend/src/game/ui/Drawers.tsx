import { STARTER_LOOKS, activeMissionFor, atMissionSpot, breakdownHints, missionDistanceM } from '../state/mission'
import type { DrawerId, GameState, Look, LookItem, RewardResult, StyleTab } from '../state/types'
import { StyleHub } from './StylePanels'
import { SettingsPanel } from '../screens/Screens'
import { SmartMirror } from './SmartMirror'
import { JewelleryPanel } from './JewelleryPanel'
import { BuildPanel } from './BuildPanel'
import { LunaPanel, type LunaAppearanceState } from './LunaPanel'
import { AgentsPanel } from './AgentsPanel'
import { EventsPanel } from './EventsPanel'
import { DiaryList, SocialPanel } from './SocialPanel'
import { MemoriesTimeline } from './MemoriesTimeline'
import { CreatorPanel } from './CreatorPanel'
import { CoopStudioPanel } from './CoopStudioPanel'
import { StoriesPanel } from './StoriesPanel'
import { CommissionsSection, DailyMuseSection, DailyWeeklySection, MiniGamesSection, QuestSection, TravelSection } from './Pack10Sections'
import { PetSection } from './SocialPanel'
import { SharedRidesSection } from './SharedRidesSection'
import { LANE_MISSION_LOCATIONS, metersBetween } from '../state/mission'
import { trendForDay } from '../world/trend'
import type { EffectiveTier, QualityTier } from '../world/quality'
import type { LunaVoiceSettings } from '../luna/lunaVoice'
import type { AudioSettings } from '../../lib/audioEngine'
import type { GameSettings } from '../settings'
import { NAV_ITEMS } from './SideBar'
import { BodyMeasurementsPanel, BoutiqueBrowsePanel, BusinessPanel, FriendsPanel, NpcBusinessPanel, ShopPanel, TryOnPanel, WardrobePanel } from './FashionPanels'
import { DESTINATION_SITES } from '../world/destinations'
import { destinationActivityProgress, loadCompletions } from '../../lib/destinationActivities'
import { CraftingPanel } from './CraftingPanel'
import { DestinationCommissionCard } from './DestinationCommissionCard'
import { PartyCard } from './PartyCard'
import { InventoryPanel } from './InventoryPanel'
import { emptyCraftingState, type CraftingState } from '../../lib/crafting'

interface Props {
  drawer: DrawerId
  state: GameState | null
  look: Look | null
  busy: boolean
  error: string
  result: { rating: GameState['missions'][number]['score']; rewards: RewardResult; giver?: string; client_reaction?: any; replayed?: boolean } | null
  onClose: () => void
  onOpen: (id: Exclude<DrawerId, null>) => void
  onPickLook: (look: Look) => void
  onConfirmLook: () => void
  onSubmit: () => void
  secondsLeft?: number | null
  onAcceptMission?: (id: string) => void
  soundOn?: boolean
  onToggleSound?: (on: boolean) => void
  qualityTier?: QualityTier
  effectiveTier?: EffectiveTier | null
  onQualityTier?: (tier: QualityTier) => void
  lunaVoice?: LunaVoiceSettings
  onLunaVoice?: (settings: LunaVoiceSettings) => void
  onTestLunaVoice?: () => void
  audioSettings?: AudioSettings
  onAudioSettings?: (settings: AudioSettings) => void
  gameSettings?: GameSettings
  onGameSettings?: (settings: GameSettings) => void
  wardrobeVersion?: number
  onWearWardrobe?: (look: Look) => void
  onFashionChanged?: () => void
  laneHour?: number
  laneDayIndex?: number
  playerPos?: { x: number; z: number }
  petsCount?: number
  capturesCount?: number
  onPetChanged?: (pet: unknown) => void
  homeBuild?: import('../state/types').HomeBuildStateData | null
  onHomeChanged?: (build: import('../state/types').HomeBuildStateData) => void
  /** Priority 4: while visiting, homeBuild is the host's saved home. */
  homeReadOnly?: boolean
  homeHostName?: string
  laneWeather?: string
  laneIsNight?: boolean
  styleTab?: StyleTab
  onStyleTab?: (tab: StyleTab) => void
  onSay?: (line: string) => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance') => void
  onOpenPhoto?: () => void
  onVisitHome?: (hostId: string, sessionId: string, hostName: string) => void
  onTravel?: (place: { id: string; x: number; z: number; label: string }) => void
  /** Priority 1: portal-travel straight into a destination interior. */
  onDestinationTravel?: (destinationId: string) => void
  /** Priority 1: beacon-guide to a destination door on the street. */
  onDestinationGuide?: (destinationId: string) => void
  /** Destination the player is currently inside, if any. */
  placeId?: string | null
  iconModeUnlocked?: boolean
  /** Open the avatar creator (photo-replica retake/update) from settings. */
  onUpdateAvatar?: () => void
  /** Account & data controls in Settings (delete avatar/account, guest reset). */
  isGuest?: boolean
  onSignOut?: () => void
  onDownloadData?: () => Promise<void>
  onDeleteAvatar?: () => Promise<void>
  onDeleteAccount?: () => Promise<void>
  onChangePassword?: (currentPassword: string, newPassword: string) => Promise<void>
  onListSessions?: () => Promise<import('../screens/Screens').AccountSession[]>
  onRevokeSession?: (sessionId: string) => Promise<void>
  onClearGuestSave?: () => void
  onEndVisit?: () => void
  visitingSessionId?: string | null
  onLunaAppearance?: (appearance: LunaAppearanceState & { drone: boolean }) => void
  onNavigate?: (locationId: string) => string
  /** Reload outfit/home/wallet after Luna executes a game-state tool. */
  onLunaWorldChanged?: () => void | Promise<void>
  previewLook?: Look | null
  avatarBuild?: number
  avatarBody?: { height_m: number; build: number; shoulder_width: number; head_scale: number; leg_length: number }
  onTryPiece?: (piece: LookItem) => void
  onClearPreview?: () => void
  onWearPreview?: () => void
  /** Priority 4: live presence shared with the Friends drawer. */
  presence?: import('./SocialPanel').PresenceSectionProps
  /** Priority 6: merge purchased/owned creation furniture into my home. */
  onImportCreationToHome?: (items: import('../state/types').HomeFurnitureItem[], title: string) => Promise<number>
  homeImportDisabled?: boolean
  /** Crafting drawer: server state + job actions (owned by the shell). */
  craftingState?: CraftingState | null
  craftingMessage?: string
  onCraftStart?: (recipeId: string, stationId: string) => void
  onCraftCancel?: (jobId: string) => void
  onCraftComplete?: (jobId: string) => void
  /** Place an inventory furniture piece into the signed-in user's home. */
  onPlaceInventoryItem?: (kind: string, label: string) => void
  /** Unified ownership record + mall catalogue, so purchased furniture is placeable. */
  ownedItems?: { item_id: string; quantity?: number }[]
  mallProducts?: { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string }[]
}

const MORE_GROUPS: { label: string; ids: Exclude<DrawerId, null>[] }[] = [
  { label: 'Play', ids: ['missions', 'map', 'mirror', 'challenge'] },
  { label: 'Style', ids: ['wardrobe', 'fitting', 'jewellery', 'style'] },
  { label: 'Home & making', ids: ['home', 'shop', 'crafting'] },
  { label: 'People', ids: ['friends', 'events', 'studio'] },
  { label: 'You', ids: ['luna', 'agents', 'memories', 'stories'] },
  { label: 'System', ids: ['phone', 'settings'] },
]

const TITLES: Record<string, string> = {
  missions: 'Missions',
  map: 'Lane map',
  wardrobe: 'Wardrobe',
  fitting: 'Fitting room',
  jewellery: 'Jewellery boutique',
  home: 'Home build',
  shop: 'Shop & inventory',
  crafting: 'Crafting',
  friends: 'Friends',
  stories: 'Stories',
  memories: 'Memories',
  events: 'Events',
  studio: 'Studio',
  luna: 'Luna',
  agents: 'Personal agents',
  settings: 'Settings',
  phone: 'Phone',
  more: 'More',
  mirror: 'The mirror',
  challenge: 'Studio 12',
  style: 'Style Daybook',
}

function LookList({ look, onPick }: { look: Look | null; onPick: (look: Look) => void }) {
  return (
    <div className="ory-looks">
      {STARTER_LOOKS.map(item => (
        <button key={item.id} type="button" className={look?.id === item.id ? 'active' : ''} onClick={() => onPick(item)}>
          <strong>{item.name}</strong>
          <span>{item.note}</span>
          <i>
            {item.items.map(piece => <b key={`${item.id}-${piece.item_id}`} style={{ background: piece.color }} title={piece.name} />)}
          </i>
        </button>
      ))}
    </div>
  )
}

function Mirror({ look, busy, onPick, onConfirm, onClose, onSay, theme }: {
  look: Look | null
  busy: boolean
  onPick: (look: Look) => void
  onConfirm: () => void
  onClose: () => void
  onSay?: (line: string) => void
  theme?: string
}) {
  return (
    <SmartMirror look={look} busy={busy} onConfirm={onConfirm} onClose={onClose} onSay={onSay} theme={theme}>
      <LookList look={look} onPick={onPick} />
    </SmartMirror>
  )
}

function Challenge({ state, look, busy, error, result, onSubmit, onClose, playerPos, secondsLeft }: {
  state: GameState | null
  look: Look | null
  busy: boolean
  error: string
  result: Props['result']
  onSubmit: () => void
  onClose: () => void
  playerPos?: { x: number; z: number }
  secondsLeft?: number | null
}) {
  const mission = state?.active_mission ?? (state ? activeMissionFor(state.missions) : null)
    ?? state?.missions.find(item => item.status === 'accepted') ?? null
  if (result?.rating) {
    const rating = result.rating
    return (
      <div className="ory-result">
        <p className="ory-eyebrow">{result.giver ?? mission?.giver ?? 'The Lane'} has rated the look</p>
        <div className="ory-stars ory-stars--reveal" aria-label={`${rating.stars} out of 3 stars`}>
          {[0, 1, 2].map(index => (
            <span key={index} className={`ory-star-pop${index < rating.stars ? ' ory-star-pop--on' : ''}`}
              style={{ animationDelay: `${0.25 + index * 0.45}s` }} aria-hidden>
              {index < rating.stars ? '★' : '☆'}
            </span>
          ))}
        </div>
        <strong>{rating.total} / 100</strong>
        <ul className="ory-breakdown">
          {breakdownHints(rating).map(hint => (
            <li key={hint.key}>
              <span>{hint.label} <b>{hint.score}</b></span>
              <small className={hint.positive ? 'ory-hint-good' : 'ory-hint-bad'}>{hint.hint}</small>
            </li>
          ))}
        </ul>
        <div className="ory-rewards">
          <span>⛁ +{result.rewards.coins} ORV</span>
          <span>✧ +{result.rewards.xp} XP</span>
          <span>▤ {result.rewards.unlock_label ?? result.rewards.unlock}</span>
        </div>
        {result.client_reaction?.line && (
          <div className="ory-code" role="status">
            <strong>{result.client_reaction.giver}:</strong> {result.client_reaction.line}
          </div>
        )}
        <p className="ory-note">
          Judged by {rating.judge}{rating.source && rating.source !== rating.judge ? ` (${rating.source})` : ''}.
          Body type is never scored — only theme, harmony, occasion and originality.
        </p>
        <div className="ory-drawer-actions">
          <button type="button" className="ory-btn ory-btn--primary" onClick={onClose}>Back to the Lane</button>
        </div>
      </div>
    )
  }
  const distance = playerPos && mission ? missionDistanceM(playerPos.x, playerPos.z, mission) : null
  const atSpot = playerPos && mission ? atMissionSpot(playerPos.x, playerPos.z, mission) : true
  return (
    <>
      <p className="ory-eyebrow">{mission ? `${mission.season ?? ''} · ${mission.giver}` : 'Mission'}</p>
      <p className="ory-lead">{mission?.description ?? 'Show the Lane what you brought with you.'}</p>
      <div className="ory-code">Dress code · {mission?.dress_code ?? 'Style something you love'}</div>
      {typeof secondsLeft === 'number' && mission?.status === 'accepted' && (
        <p className="ory-note" role="status">Time left: {Math.floor(secondsLeft/60)}:{String(secondsLeft%60).padStart(2,'0')}</p>
      )}
      {look ? <LookList look={look} onPick={() => {}} /> : <p className="ory-error">Pick a look at home first.</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {!atSpot && distance !== null && (
        <p className="ory-note" role="status">
          Present at {mission?.location_label ?? 'the stage'} — about {Math.round(distance)} m away.
          Step outside and walk there; the look is judged where the mission lives.
        </p>
      )}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Step outside</button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy || !mission || !atSpot} onClick={onSubmit}>
          {busy ? 'The look is being judged…' : `Show ${mission?.giver ?? 'them'} the look`}
        </button>
      </div>
    </>
  )
}

function Missions({ state, onOpen, onAcceptMission }: {
  state: GameState | null
  onOpen: (id: Exclude<DrawerId, null>) => void
  onAcceptMission?: (id: string) => void
}) {
  const missions = state?.missions ?? []
  if (!missions.length) return <p>No missions loaded yet.</p>
  const seasons: string[] = []
  for (const mission of missions) {
    const season = mission.season ?? 'Season'
    if (!seasons.includes(season)) seasons.push(season)
  }
  const completed = missions.filter(m => m.status === 'completed').length
  return (
    <>
      <p className="ory-lead">{completed} of {missions.length} chapters complete. Chapters open in order — each one needs the last, and the finale needs Regular rank.</p>
      {seasons.map(season => (
        <div key={season}>
          <h3 className="ory-mission-season">{season}</h3>
          {missions.filter(m => (m.season ?? 'Season') === season).map(mission => (
            <div key={mission.id} className={`ory-mission-card${mission.locked_reason ? ' ory-mission-card--locked' : ''}`}>
              <p className="ory-eyebrow">{mission.giver} · {mission.locked_reason ? 'locked' : mission.status}</p>
              <h3>{mission.title}</h3>
              <p>{mission.description}</p>
              <div className="ory-code">Dress code · {mission.dress_code}</div>
              <p className="ory-note">At · {mission.location_label}</p>
              {mission.locked_reason && <p className="ory-note">{mission.locked_reason}</p>}
              {mission.status === 'accepted' && (
                <>
                  <ul className="ory-objectives">
                    {mission.objectives.map(item => (
                      <li key={item.id} className={item.done ? 'done' : ''}><span aria-hidden>{item.done ? '✓' : '○'}</span>{item.label}</li>
                    ))}
                  </ul>
                  <div className="ory-drawer-actions">
                    <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onOpen('map')}>Lane map</button>
                    <button type="button" className="ory-btn ory-btn--primary" onClick={() => onOpen('challenge')}>Present the look</button>
                  </div>
                </>
              )}
              {mission.status === 'available' && !mission.locked_reason && (
                <div className="ory-drawer-actions">
                  <button type="button" className="ory-btn ory-btn--primary" onClick={() => onAcceptMission?.(mission.id)}>Accept mission</button>
                </div>
              )}
              {mission.stars ? <div className="ory-stars">{'★'.repeat(mission.stars)}{'☆'.repeat(3 - mission.stars)}</div> : null}
            </div>
          ))}
        </div>
      ))}
    </>
  )
}

function Codex({ state, onClose }: { state: GameState | null; onClose: () => void }) {
  const achievements = state?.achievements ?? []
  const unlockedCount = achievements.filter(a => a.unlocked).length
  const categories: string[] = []
  for (const a of achievements) if (!categories.includes(a.category)) categories.push(a.category)
  return (
    <>
      <p className="ory-lead">Your Codex — colours worn, places visited, people befriended, moments kept. {unlockedCount} of {achievements.length} collected.</p>
      {categories.map(category => (
        <div key={category}>
          <h3 className="ory-mission-season">{category}</h3>
          {achievements.filter(a => a.category === category).map(a => (
            <div key={a.id} className={`ory-codex-item${a.unlocked ? ' ory-codex-item--unlocked' : ''}`}>
              <span aria-hidden>{a.unlocked ? '★' : '☆'}</span>
              <div>
                <strong>{a.label}</strong>
                <p>{a.description}</p>
                {a.unlocked && <small>Collected{a.unlocked_at ? ` · ${a.unlocked_at.slice(0, 10)}` : ''}</small>}
              </div>
            </div>
          ))}
        </div>
      ))}
      <h3 className="ory-mission-season">Style evolution</h3>
      <EvolutionTimeline state={state} />
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Back to the Lane</button>
      </div>
    </>
  )
}

function EvolutionTimeline({ state }: { state: GameState | null }) {
  const completed = (state?.missions ?? []).filter(m => m.status === 'completed')
  if (!completed.length) {
    return <p className="ory-note">Your completed looks will appear here as a timeline of how your style evolves season by season.</p>
  }
  return (
    <div className="ory-evolution">
      {completed.map(mission => (
        <div key={mission.id} className="ory-evolution-row">
          <span className="ory-evolution-swatches" aria-hidden>
            {(mission.score?.items ?? []).slice(0, 5).map((piece, index) => (
              <i key={`${mission.id}-${index}`} style={{ background: piece.color || '#888' }} title={piece.name} />
            ))}
          </span>
          <div>
            <strong>{mission.title}</strong>
            <small>
              {mission.season ?? ''} · {mission.location_label}
              {mission.stars ? ` · ${'★'.repeat(mission.stars)}${'☆'.repeat(3 - mission.stars)}` : ''}
              {mission.score ? ` · ${mission.score.total}/100` : ''}
            </small>
            <p>{mission.dress_code}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

function FriendshipList({ state }: { state: GameState | null }) {
  const npcs = state?.npcs ?? []
  if (!npcs.length) return null
  return (
    <div className="ory-friendships">
      <h3 className="ory-mission-season">Friendships</h3>
      {npcs.map(npc => (
        <div key={npc.npc_id} className="ory-friend-row">
          <strong>{npc.name}</strong>
          <span aria-label={`Friendship level ${npc.level} of 5`}>
            {'●'.repeat(npc.level)}{'○'.repeat(5 - npc.level)}
          </span>
          <small>
            Level {npc.level} · {npc.talks} conversation{npc.talks === 1 ? '' : 's'}
            {npc.seen_looks.length ? ` · last seen: ${npc.seen_looks[npc.seen_looks.length - 1].label ?? 'a look'}` : ''}
          </small>
        </div>
      ))}
      <p className="ory-note">Neighbours remember what you wore when you talk to them — new combinations and their favourite colours stand out.</p>
    </div>
  )
}

function Phone({ onOpen, onOpenPhoto, dayIndex }: {
  onOpen: (id: Exclude<DrawerId, null>) => void
  onOpenPhoto?: () => void
  dayIndex?: number
}) {
  const trend = trendForDay(dayIndex ?? 0)
  return (
    <div className="ory-phone-apps-wrap">
      <div className="ory-phone-widget" role="status">
        <strong>📱 Lane Phone</strong>
        <p className="ory-note">Trend this week: {trend.label.toLowerCase()} — {trend.mood} · {trend.silhouette}.</p>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onOpenPhoto?.()}>📷 Camera</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onOpen('luna')}>💬 Luna messages</button>
        </div>
      </div>
      <div className="ory-phone-apps">
        {NAV_ITEMS.filter(item => !['missions', 'map', 'wardrobe', 'shop'].includes(item.id)).map(item => (
          <button key={item.id} type="button" onClick={() => onOpen(item.id)}>
            <span aria-hidden>{item.icon}</span><strong>{item.label}</strong>
          </button>
        ))}
      </div>
    </div>
  )
}

export function Drawers(props: Props) {
  const {
    drawer, state, look, busy, error, result, onClose, onOpen, onPickLook, onConfirmLook, onSubmit,
    soundOn, onToggleSound, qualityTier, effectiveTier, onQualityTier, lunaVoice, onLunaVoice, onTestLunaVoice,
    wardrobeVersion = 0, onWearWardrobe, onFashionChanged, laneHour = 12, onSay, previewLook = null, onTryPiece, onClearPreview, onWearPreview,
  } = props
  if (!drawer) return null
  const title = TITLES[drawer] ?? 'ORVYNE'
  const wide = drawer === 'mirror' || drawer === 'challenge' || drawer === 'style' || drawer === 'home'
  return (
    <aside className={`ory-drawer${wide ? ' ory-drawer--wide' : ''}`} aria-label={title}>
      <header>
        <div><p className="ory-eyebrow">ORVYNE</p><h2>{title}</h2></div>
        <button type="button" onClick={onClose} aria-label="Close">×</button>
      </header>
      <div className="ory-drawer-body">
        {drawer === 'mirror' && <Mirror look={look} busy={busy} onPick={onPickLook} onConfirm={onConfirmLook} onClose={onClose} onSay={onSay} theme={(state?.active_mission ?? state?.missions.find(m => m.status === 'accepted'))?.theme} />}
        {drawer === 'challenge' && <Challenge state={state} look={look} busy={busy} error={error} result={result} onSubmit={onSubmit} onClose={onClose} playerPos={props.playerPos} secondsLeft={props.secondsLeft} />}
        {drawer === 'missions' && <Missions state={state} onOpen={onOpen} onAcceptMission={props.onAcceptMission} />}
        {drawer === 'map' && (
          <>
            <p className="ory-lead">The Lane at a glance — distances update as you walk. “Guide me” asks Luna for the way; roads themselves are walked, never teleported.</p>
            <PartyCard onDestinationTravel={(id) => { props.onDestinationTravel?.(id); onClose() }} />
            {Object.entries(LANE_MISSION_LOCATIONS).map(([id, place]) => {
              const metres = props.playerPos ? metersBetween(props.playerPos.x, props.playerPos.z, place.x, place.z) : null
              return (
                <div key={id} className="ory-codex-item">
                  <div>
                    <strong>{place.label}</strong>
                    <p>{metres === null ? 'You are here-ish' : metres < 4 ? 'You are here' : `About ${metres} metres away`}</p>
                  </div>
                  <span className="ory-row">
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      onClick={() => { props.onNavigate?.(id); onClose() }}
                    >
                      Guide me
                    </button>
                    {(id === 'home' || id === 'home-mirror'
                      || (state?.missions ?? []).some(m => m.status === 'completed' && m.location_id === id)) && (
                      <button
                        type="button" className="ory-btn ory-btn--ghost"
                        onClick={() => { props.onTravel?.({ id, x: place.x, z: place.z, label: place.label }); onClose() }}
                      >
                        Travel
                      </button>
                    )}
                  </span>
                </div>
              )
            })}
            <h3 className="ory-mission-season">City destinations</h3>
            <p className="ory-lead">All 24 destinations front onto the Lane, East and West Avenues and North Avenue — walk or drive to any door and step in. “Visit” uses the doorway itself (same world, same you, car stays parked outside).</p>
            {DESTINATION_SITES.map(site => {
              const metres = props.playerPos && !props.placeId
                ? metersBetween(props.playerPos.x, props.playerPos.z, site.returnSpot.x, site.returnSpot.z)
                : null
              const here = props.placeId === site.destinationId
              const activityProgress = destinationActivityProgress(site.destinationId, loadCompletions())
              return (
                <div key={site.destinationId}>
                  <div className="ory-codex-item">
                    <div>
                      <strong>{site.name}</strong>
                      <p>{here ? 'You are inside' : metres === null ? site.category : metres < 4 ? 'At the door' : `About ${metres} metres to the door`}</p>
                      {activityProgress.total > 0 && <p className="ory-note">{activityProgress.completed}/{activityProgress.total} activities · {activityProgress.percent}% complete</p>}
                    </div>
                    <span className="ory-row">
                      {!here && (
                        <button
                          type="button" className="ory-btn ory-btn--ghost"
                          onClick={() => { props.onDestinationGuide?.(site.destinationId); onClose() }}
                        >
                          Guide me
                        </button>
                      )}
                      <button
                        type="button" className="ory-btn ory-btn--ghost"
                        disabled={here}
                        onClick={() => { props.onDestinationTravel?.(site.destinationId); onClose() }}
                      >
                        {here ? 'Inside' : 'Visit'}
                      </button>
                    </span>
                  </div>
                  {here && <DestinationCommissionCard destinationId={site.destinationId} />}
                </div>
              )
            })}
          </>
        )}
        {drawer === 'wardrobe' && (
          <WardrobePanel
            look={look}
            reloadKey={wardrobeVersion}
            onWear={(next) => onWearWardrobe?.(next)}
            onWearLook={(next) => onWearWardrobe?.(next)}
            onTryPiece={piece => { onTryPiece?.(piece); onOpen('fitting') }}
            onOpenMirror={() => onOpen('mirror')}
            onOpenShop={() => onOpen('shop')}
          />
        )}
        {drawer === 'shop' && (
          <>
            <ShopPanel
              wallet={state?.wallet ?? null}
              reloadKey={wardrobeVersion}
              onBought={() => onFashionChanged?.()}
              onOpenWardrobe={() => onOpen('wardrobe')}
            />
            <BoutiqueBrowsePanel reloadKey={wardrobeVersion} onBought={() => onFashionChanged?.()} />
            <BusinessPanel reloadKey={wardrobeVersion} onChanged={() => onFashionChanged?.()} />
            <NpcBusinessPanel onChanged={() => onFashionChanged?.()} />
            <InventoryPanel
              onPlaceItem={props.onPlaceInventoryItem}
              ownedItems={props.ownedItems}
              mallProducts={props.mallProducts}
            />
          </>
        )}
        {drawer === 'crafting' && (
          <>
            <p className="ory-lead">Gather at the glowing resource nodes around your home, then craft at a workbench you have placed in Home Build. Starting a job needs the matching bench in reach; collecting a finished job works from here too.</p>
            <CraftingPanel
              state={props.craftingState ?? emptyCraftingState()}
              message={props.craftingMessage}
              playerPos={props.playerPos ?? null}
              onStart={props.onCraftStart ?? (() => undefined)}
              onCancel={props.onCraftCancel ?? (() => undefined)}
              onComplete={props.onCraftComplete ?? (() => undefined)}
            />
          </>
        )}
        {drawer === 'phone' && <Phone onOpen={onOpen} onOpenPhoto={props.onOpenPhoto} dayIndex={props.laneDayIndex ?? 0} />}
        {drawer === 'more' && (
          <section className="ory-more">
            <h3>More</h3>
            <p className="ory-note">Every corner of the Lane in one place.</p>
            {MORE_GROUPS.map(group => (
              <div key={group.label}>
                <h4>{group.label}</h4>
                <div className="ory-chip-row">
                  {group.ids.map(id => (
                    <button key={id} type="button" onClick={() => onOpen(id)}>{TITLES[id] ?? id}</button>
                  ))}
                </div>
              </div>
            ))}
          </section>
        )}
        {drawer === 'settings' && (
          <SettingsPanel
            soundOn={soundOn}
            onToggleSound={onToggleSound}
            qualityTier={qualityTier}
            effectiveTier={effectiveTier}
            onQualityTier={onQualityTier}
            lunaVoice={lunaVoice}
            onLunaVoice={onLunaVoice}
            onTestLunaVoice={onTestLunaVoice}
            audioSettings={props.audioSettings}
            onAudioSettings={props.onAudioSettings}
            gameSettings={props.gameSettings}
            onGameSettings={props.onGameSettings}
            iconModeUnlocked={props.iconModeUnlocked}
            onUpdateAvatar={props.onUpdateAvatar}
            isGuest={props.isGuest}
            onSignOut={props.onSignOut}
            onDownloadData={props.onDownloadData}
            onDeleteAvatar={props.onDeleteAvatar}
            onDeleteAccount={props.onDeleteAccount}
            onChangePassword={props.onChangePassword}
            onListSessions={props.onListSessions}
            onRevokeSession={props.onRevokeSession}
            onClearGuestSave={props.onClearGuestSave}
          />
        )}
        {drawer === 'agents' && <AgentsPanel />}
        {drawer === 'luna' && (
          <LunaPanel
            lunaVoice={props.lunaVoice}
            onSay={onSay}
            onNavigate={props.onNavigate}
            onOpen={onOpen}
            onAppearanceChange={props.onLunaAppearance}
            onWorldChanged={props.onLunaWorldChanged}
            look={look}
          />
        )}
        {drawer === 'fitting' && (
          <TryOnPanel
            look={look}
            preview={previewLook}
            onTry={piece => onTryPiece?.(piece)}
            onClearPreview={() => onClearPreview?.()}
            onWearPreview={() => onWearPreview?.()}
            onBought={() => onFashionChanged?.()}
            onOpenShop={() => onOpen('shop')}
            onOpenWardrobe={() => onOpen('wardrobe')}
            avatarBuild={props.avatarBuild}
            avatarBody={props.avatarBody}
          />
        )}
        {drawer === 'fitting' && <BodyMeasurementsPanel />}
        {drawer === 'jewellery' && (
          <JewelleryPanel
            onTryPiece={piece => onTryPiece?.(piece)}
            walletCredits={state?.wallet.credits}
            onBought={() => onFashionChanged?.()}
            onWearPiece={piece => {
              const base = look ?? { id: 'worn', name: 'Worn look', note: 'Dressed from your wardrobe.', items: [] }
              onWearWardrobe?.({
                ...base,
                name: 'Worn look',
                items: [...base.items.filter(entry => entry.slot !== piece.slot), piece],
              })
            }}
          />
        )}
        {drawer === 'home' && <BuildPanel build={props.homeBuild ?? null} dayIndex={props.laneDayIndex ?? 0} onSay={onSay} onChanged={props.onHomeChanged} readOnly={props.homeReadOnly} hostName={props.homeHostName} />}
        {drawer === 'friends' && (
          <>
            <FriendshipList state={state} />
            <SocialPanel
              look={look}
              dayIndex={props.laneDayIndex ?? 0}
              onWearLook={next => onWearWardrobe?.(next)}
              onVisit={props.onVisitHome}
              visitingSessionId={props.visitingSessionId}
              onEndVisit={props.onEndVisit}
              presence={props.presence}
            />
            <PetSection onSay={onSay} onPetChanged={next => props.onPetChanged?.(next)} />
            <SharedRidesSection playerPos={props.playerPos} />
            <FriendsPanel hour={laneHour} onSay={line => onSay?.(line)} />
          </>
        )}
        {drawer === 'stories' && <StoriesPanel state={state} petsCount={props.petsCount ?? 0} capturesCount={props.capturesCount ?? 0} onClose={onClose} />}
        {drawer === 'memories' && (
          <>
            <Codex state={state} onClose={onClose} />
            <MemoriesTimeline />
            <DiaryList />
          </>
        )}
        {drawer === 'studio' && (
          <>
            <CoopStudioPanel presence={props.presence} look={look} onPickLook={onPickLook} onWearWardrobe={props.onWearWardrobe} />
            <CreatorPanel onSay={onSay} onImportToHome={props.onImportCreationToHome} importDisabled={props.homeImportDisabled} />
          </>
        )}
        {drawer === 'events' && (
          <>
          <EventsPanel
            look={look}
            dayIndex={props.laneDayIndex ?? 0}
            rankIndex={state?.player.rank_index ?? 0}
            onSay={onSay}
            onEmote={props.onEmote}
            onOpenPhoto={props.onOpenPhoto}
          />
          <CommissionsSection look={look} dayIndex={props.laneDayIndex ?? 0} onSay={onSay} />
          <QuestSection look={look} dayIndex={props.laneDayIndex ?? 0} onSay={onSay} />
          <TravelSection look={look} dayIndex={props.laneDayIndex ?? 0} onSay={onSay} />
          <MiniGamesSection dayIndex={props.laneDayIndex ?? 0} onSay={onSay} />
          <DailyMuseSection look={look} dayIndex={props.laneDayIndex ?? 0} onSay={onSay} />
          <DailyWeeklySection />
          </>
        )}
        {drawer === 'style' && (
          <StyleHub
            look={look}
            laneDayIndex={props.laneDayIndex ?? 0}
            laneWeather={props.laneWeather ?? 'clear'}
            laneHour={laneHour}
            laneIsNight={props.laneIsNight ?? false}
            soundOn={soundOn ?? true}
            tab={props.styleTab ?? 'passport'}
            onTabChange={tab => props.onStyleTab?.(tab)}
            onSay={line => onSay?.(line)}
            onWearLook={next => { if (onWearWardrobe) onWearWardrobe(next); else onPickLook(next) }}
            onFashionChanged={onFashionChanged}
          />
        )}
      </div>
    </aside>
  )
}
