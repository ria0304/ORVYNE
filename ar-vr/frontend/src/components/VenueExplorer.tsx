/**
 * First-person explorer for a real ORVYNE destination venue.
 *
 * The room shell, props, colliders and interactives come from the shared
 * `venues3d` blueprints. Movement uses the same collision solver as the home
 * world, interactive state is authoritative on the gateway
 * (`/api/world/objects`), and the renderer applies the Phase 6 streaming policy
 * (frustum culling, distance LOD, bounded proxy-geometry cache) with real
 * frame-time instrumentation.
 */
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import * as THREE from 'three'
import { api } from '../lib/api'
import { playSpatialChime, spatialGain, spatialPan, type ChimeKind } from '../lib/audio'
import { buildVenueScene, getVenueBlueprint, venueCellPlacement, venueEntryYaw, type CustomVenueObject, type VenueBuild, type VenueInteractiveHandle } from '../lib/venues3d'
import { PLAYER_RADIUS, resolveCollisions } from '../lib/collision'
import { formatStats, PerformanceMonitor } from '../lib/performance'
import { LruAssetCache, visibleItems, type Point3, type StreamableItem } from '../lib/worldStreaming'
import { currentGamepadState, gamepadButtonPressed, gamepadFirstPersonIntent } from '../lib/input'
import { createLuna, type LunaAppearance } from '../lib/luna'
import { createPet } from '../lib/petModel'
import { createAvatar } from '../lib/avatar'
import { advanceStory, listStories, type StoryProgress } from '../lib/studio'
import { storyTargetMatchesInteraction, storyTargetMatchesVenue } from '../lib/storyLandmarks'
import { DESTINATION_CATEGORIES, DESTINATIONS, findDestination, travelOptions, type DestinationCategory } from '../lib/worldDestinations'
import {
  activitiesForDestination,
  activityPercent,
  activityStationAnchors,
  beginActivity,
  cancelActivity,
  contextualActivityOpportunities,
  destinationActivityProgress,
  isActivityComplete,
  loadCompletions,
  performActivityAction,
  recordCompletion,
  remainingSeconds,
  tickActivity,
  ACTIVITY_MECHANICS,
  type ActivityState,
  type DestinationActivity,
} from '../lib/destinationActivities'
import { createWorldGateway } from '../world/worldGateway'
import { loadWorldSettings } from '../hooks/useHUD'
import { MallChat } from './MallChat'
import { usePresence } from '../hooks/usePresence'
import type { PlayerState } from '../lib/player'
import type { PresenceAvatar, PresenceCompanion, PresencePlayer } from '../lib/presence'
import { normalizePresenceCompanion } from '../lib/presence'
import { isWorldServiceOpen, requestWorldService } from '../lib/worldServices'
import { askLuna, setLunaWorldZone } from '../lib/lunaChat'
import { sunState } from '../lib/realism'
import { BASE_FOV } from '../lib/drive'
import { parseCompoundFollowUp, parseLunaCommand, parseLunaNavigation } from '../lib/lunaCommands'
import { isVenueStaff, venueNpcPlan, venueSocialExchange } from '../lib/venueNpcs'

export interface VenueExplorerProps {
  destinationId: string
  onExit(): void
  /** Travel to another destination without returning to the Studio catalogue. */
  onTravel?(destinationId: string, category: DestinationCategory): void
  /** Called once when the venue is entered so discovery progress is recorded. */
  onVisit?(): void
  /** Open the World Creation Studio for this venue. Omitted when read-only. */
  onEdit?(): void
  /** The signed-in user's saved layout for this venue (or one shared with them). */
  customObjects?: CustomVenueObject[]
  /** Human-readable layout ownership, e.g. "Atrium refresh · shared as editor". */
  layoutLabel?: string
  /** Cosmetic Luna identity; when omitted the venue loads it from the gateway. */
  lunaAppearance?: LunaAppearance
  /** The signed-in visitor's display name, shared with people in the venue. */
  displayName?: string
  /** Palette published to other visitors so they render this avatar. */
  presenceAvatar?: PresenceAvatar
  /** Interaction chimes are silenced when the host muted audio. */
  audioMuted?: boolean
  /** Master volume (0..1) for positional interaction feedback. */
  audioVolume?: number
  /**
   * Render into an existing world renderer instead of creating a second WebGL
   * context. The host owns canvas size, disposal and the animation surface.
   */
  renderer?: THREE.WebGLRenderer | null
  /** The host page owns the canvas, so the venue chrome stays click-through. */
  embedded?: boolean
  /**
   * The host city's scene. When given, the venue lives inside it as a
   * world-space cell at a far offset — one scene graph, one renderer, one
   * camera strategy — instead of a separate scene swapped in at the door.
   * All simulation stays in venue-local coordinates under the cell root.
   */
  hostScene?: THREE.Scene | null
  /** Heading the player had on the street; entry blends it toward the room. */
  entryYaw?: number | null
  /** Camera pitch the player had at the doorway; fresh entries keep that tilt. */
  entryPitch?: number | null
  /** City time of day (0..1) so interior light matches the street outside. */
  timeOfDay?: number
  /** City weather, dimming interior light on rainy days. */
  weather?: 'clear' | 'cloudy' | 'rain'
  /**
   * Whether Luna should follow on entry — the shared companion state from
   * the street/home. Omitted defaults to following. Changes made inside the
   * venue are reported back through `onLunaFollowingChange` so the same
   * persisted companion continues outside unchanged.
   */
  lunaFollowing?: boolean
  onLunaFollowingChange?(following: boolean): void
  /**
   * Street entrance (world x/z) this venue belongs to. When given with a
   * host scene, the venue cell is placed at that entrance — front wall just
   * behind the doorframe — instead of a far offset, and the host's bulk city
   * groups are hidden while inside so their geometry cannot intersect the
   * room. Omitted falls back to the far cell (standalone/studio hosting).
   */
  cellOrigin?: { x: number; z: number } | null
  /** Venue-local spot to resume at after a reload (see worldSession). */
  initialPosition?: { x: number; z: number; yaw: number; pitch?: number } | null
  /** Throttled venue-local position reports so a reload resumes mid-room. */
  onPlayerPosition?(position: { x: number; z: number; yaw: number; pitch?: number }): void
}

const SERVER_KIND: Record<string, string> = {
  door: 'door',
  bench: 'bench',
  streetlight: 'streetlight',
  info_display: 'info_display',
  furniture: 'furniture',
  environmental_control: 'decoration',
}

const SERVER_ACTION: Record<string, string> = {
  open: 'open',
  read: 'read',
  sit: 'sit',
  toggle: 'toggle',
  cycle: 'rotate',
}

const MAX_STREAM_DISTANCE = 60
const PROXY_CACHE_BYTES = 512 * 1024

interface StreamEntity {
  item: StreamableItem
  full: THREE.Object3D
  proxy: THREE.Mesh
}

export function VenueExplorer({ destinationId, onExit, onTravel, onVisit, onEdit, customObjects = [], layoutLabel, lunaAppearance, displayName, presenceAvatar, audioMuted = false, audioVolume = 0.7, renderer: sharedRenderer = null, embedded = false, hostScene = null, entryYaw = null, entryPitch = null, timeOfDay = 0.35, weather = 'clear', lunaFollowing, onLunaFollowingChange, cellOrigin = null, initialPosition = null, onPlayerPosition }: VenueExplorerProps) {
  const blueprint = getVenueBlueprint(destinationId)
  const mountRef = useRef<HTMLDivElement | null>(null)
  const rootRef = useRef<HTMLDivElement | null>(null)
  const onExitRef = useRef(onExit)
  const onVisitRef = useRef(onVisit)
  const audioMutedRef = useRef(audioMuted)
  const audioVolumeRef = useRef(audioVolume)
  const timeOfDayRef = useRef(timeOfDay)
  const weatherRef = useRef(weather)
  onExitRef.current = onExit
  onVisitRef.current = onVisit
  audioMutedRef.current = audioMuted
  audioVolumeRef.current = audioVolume
  timeOfDayRef.current = timeOfDay
  weatherRef.current = weather

  const [prompt, setPrompt] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  // Luna inside the venue: the same companion as the street/home, with local
  // follow/stay/interact actions executed against this venue's world.
  const [lunaText, setLunaText] = useState('')
  const [lunaBusy, setLunaBusy] = useState(false)
  const [lunaReply, setLunaReply] = useState<string | null>(null)
  const lunaModeRef = useRef<'following' | 'waiting'>(lunaFollowing === false ? 'waiting' : 'following')
  const lunaComeCloserRef = useRef<(() => void) | null>(null)
  const onLunaFollowingChangeRef = useRef(onLunaFollowingChange)
  onLunaFollowingChangeRef.current = onLunaFollowingChange
  const onPlayerPositionRef = useRef(onPlayerPosition)
  onPlayerPositionRef.current = onPlayerPosition
  // The host owns Luna's persisted follow state; keep the venue mirror in
  // step when it changes elsewhere (e.g. the street HUD while hosted).
  useEffect(() => {
    if (lunaFollowing === undefined) return
    lunaModeRef.current = lunaFollowing ? 'following' : 'waiting'
  }, [lunaFollowing])
  const [stats, setStats] = useState<string>('')
  const [ready, setReady] = useState(false)
  const [ambient, setAmbient] = useState(false)
  const [companionPresence, setCompanionPresence] = useState<PresenceCompanion | null>(null)
  const [travelOpen, setTravelOpen] = useState(false)
  const [travelCategory, setTravelCategory] = useState<DestinationCategory | 'all'>('all')
  const [travelQuery, setTravelQuery] = useState('')
  const [activitiesOpen, setActivitiesOpen] = useState(false)
  const [travelTarget, setTravelTarget] = useState<string | null>(null)
  const [completions, setCompletions] = useState<Record<string, string[]>>(() => loadCompletions())
  const [activeActivity, setActiveActivity] = useState<ActivityState | null>(null)
  const activities = activitiesForDestination(destinationId)
  const activityProgress = destinationActivityProgress(destinationId, completions)
  const currentDestination = findDestination(destinationId)
  const travelDestinations = travelOptions(destinationId, travelCategory === 'all' ? undefined : travelCategory, travelQuery)
  const inputRef = useRef({ forward: false, backward: false, left: false, right: false, sprint: false })
  const interactRef = useRef<(() => void) | null>(null)
  /** Luna-driven interaction aimed at a named/kind-matched venue object. */
  const interactByHintRef = useRef<((hint: string) => boolean) | null>(null)
  const activityStateRef = useRef<ActivityState | null>(null)
  const activityActionRef = useRef<(() => void) | null>(null)
  const timingPhaseRef = useRef(0)
  const timingMarkerRef = useRef<HTMLDivElement | null>(null)
  const activitiesByIdRef = useRef(new Map(activities.map(activity => [activity.id, activity])))
  activitiesByIdRef.current = new Map(activities.map(activity => [activity.id, activity]))
  // The scene effect outlives completions updates; a ref keeps the contextual
  // activity filter current without rebuilding the venue.
  const completionsRef = useRef(completions)
  completionsRef.current = completions

  const playerStateRef = useRef<PlayerState>({
    position: new THREE.Vector3(),
    velocityY: 0,
    onGround: true,
    yaw: 0,
    pitch: 0,
    crouching: false,
    sprinting: false,
  })
  // Shared object state: handles are registered by the scene effect, and a
  // peer's change is applied through the same path as a local interaction.
  const venueHandlesRef = useRef(new Map<string, VenueInteractiveHandle>())
  const applyHandleRef = useRef<((handle: VenueInteractiveHandle, state: Record<string, unknown>) => void) | null>(null)
  const presence = usePresence({
    playerRef: playerStateRef,
    avatar: presenceAvatar ?? { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe },
    displayName,
    roomId: destinationId,
    scope: `venue:${destinationId}`,
    companion: companionPresence,
    onObjectUpdate: update => {
      const handle = venueHandlesRef.current.get(update.objectKey)
      if (handle) applyHandleRef.current?.(handle, update.state)
    },
  })
  const sendObjectStateRef = useRef(presence.sendObjectState)
  sendObjectStateRef.current = presence.sendObjectState
  const remotePlayersRef = useRef<PresencePlayer[]>(presence.players)
  remotePlayersRef.current = presence.players

  const markComplete = (activity: DestinationActivity) => {
    setCompletions(prev => {
      const list = prev[destinationId] ?? []
      if (list.includes(activity.id)) return prev
      return { ...prev, [destinationId]: [...list, activity.id] }
    })
    recordCompletion(destinationId, activity.id)
    void createWorldGateway().completeActivity(destinationId, activity.id).catch(() => undefined)
  }

  const startActivity = (activity: DestinationActivity) => {
    const state = beginActivity(activity, performance.now())
    activityStateRef.current = state
    setActiveActivity(state)
    setActivitiesOpen(false)
    setMessage(`Started: ${activity.label}`)
  }

  // Luna's chat context follows the venue the player is standing in.
  useEffect(() => {
    setLunaWorldZone(`venue:${destinationId}`)
    return () => setLunaWorldZone(null)
  }, [destinationId])

  useEffect(() => {
    if (!travelOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setTravelOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [travelOpen])

  // Keep the countdown readable without re-rendering the whole venue each frame.
  useEffect(() => {
    if (activeActivity?.status !== 'active' || activeActivity.deadline === null) return
    const id = window.setInterval(() => {
      setActiveActivity(prev => (prev && prev.status === 'active' ? { ...prev } : prev))
    }, 500)
    return () => window.clearInterval(id)
  }, [activeActivity?.activityId, activeActivity?.status, activeActivity?.deadline])

  useEffect(() => {
    if (!blueprint || !mountRef.current) return
    const mount = mountRef.current

    // Standalone: our own scene. Hosted: the city's scene, with this venue
    // as a world cell. When the host supplies the street entrance, the cell
    // sits at that entrance (front wall just behind its doorframe) so the
    // interior is where the building is; the host's bulk city groups are
    // hidden while inside so their geometry cannot intersect the room.
    // Without an entrance the cell falls back to a far offset. Either way
    // there is one scene graph and simulation stays venue-local.
    const scene = hostScene ?? new THREE.Scene()
    if (!hostScene) {
      scene.background = new THREE.Color(0x0d0e14)
      scene.fog = new THREE.Fog(0x0d0e14, 18, 48)
    }
    const placedAtEntrance = Boolean(hostScene && cellOrigin && Number.isFinite(cellOrigin.x) && Number.isFinite(cellOrigin.z))
    const VENUE_CELL_OFFSET = placedAtEntrance
      ? (() => { const p = venueCellPlacement(cellOrigin!, blueprint.size); return new THREE.Vector3(p.x, p.y, p.z) })()
      : new THREE.Vector3(0, 0, -3000)
    const cellOffsetX = hostScene ? VENUE_CELL_OFFSET.x : 0
    const cellOffsetY = hostScene ? VENUE_CELL_OFFSET.y : 0
    const cellOffsetZ = hostScene ? VENUE_CELL_OFFSET.z : 0
    const venueRoot: THREE.Object3D = hostScene ? new THREE.Group() : scene
    const hiddenHostGroups: THREE.Object3D[] = []
    if (hostScene) {
      venueRoot.name = 'orvyne-venue-cell'
      venueRoot.position.copy(VENUE_CELL_OFFSET)
      hostScene.add(venueRoot)
      if (placedAtEntrance) {
        // Street inhabitants freeze with the paused city; hiding their layer
        // stops stale street copies rendering in/around the venue cell (the
        // venue's own inhabitants are the same identities indoors).
        for (const name of ['orvyne-city', 'orvyne-district', 'orvyne-galleria', 'world-inhabitants']) {
          const group = hostScene.getObjectByName(name)
          if (group && group.visible) {
            group.visible = false
            hiddenHostGroups.push(group)
          }
        }
      }
    }

    // When the city page hosts the venue, render into its WebGL context so the
    // browser keeps exactly one canvas and one GPU context for the world.
    const ownsRenderer = !sharedRenderer
    const renderer = sharedRenderer ?? new THREE.WebGLRenderer({ antialias: true })
    if (ownsRenderer) {
      // Standalone hosting honours the saved graphics quality; shared hosting
      // leaves the city renderer's live quality settings untouched.
      const quality = loadWorldSettings().graphicsQuality
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, quality === 'high' ? 2 : quality === 'balanced' ? 1.5 : 1))
      renderer.setSize(Math.max(1, mount.clientWidth), Math.max(1, mount.clientHeight))
      mount.appendChild(renderer.domElement)
      renderer.shadowMap.enabled = quality !== 'low'
      renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    }
    const viewWidth = Math.max(1, ownsRenderer ? mount.clientWidth : renderer.domElement.clientWidth)
    const viewHeight = Math.max(1, ownsRenderer ? mount.clientHeight : renderer.domElement.clientHeight)
    // Same base FOV as the city camera, so the doorway does not change the
    // perceived lens width when the interior takes over the shared canvas.
    const camera = new THREE.PerspectiveCamera(BASE_FOV, viewWidth / viewHeight, 0.1, 120)

    const hemi = new THREE.HemisphereLight(0xfff4e0, 0x2a2530, 1.05)
    const sun = new THREE.DirectionalLight(blueprint.palette.light, 2.1)
    sun.position.set(6, Math.max(8, blueprint.size.height + 4), 8)
    sun.castShadow = true
    sun.shadow.mapSize.set(1024, 1024)
    sun.shadow.camera.left = -14
    sun.shadow.camera.right = 14
    sun.shadow.camera.top = 14
    sun.shadow.camera.bottom = -14
    // Parent the light target to the cell: an unparented target sits at the
    // world origin, which skews shadow direction whenever the cell is
    // offset from it (at the street entrance, not just far away).
    sun.target.position.set(0, 0, 0)
    venueRoot.add(hemi, sun, sun.target)
    const fill = new THREE.PointLight(blueprint.palette.light, 18, 24)
    fill.position.set(0, blueprint.size.height - 0.8, 0)
    venueRoot.add(fill)

    const venue: VenueBuild = buildVenueScene(blueprint, { customObjects })
    venueRoot.add(venue.group)

    // ── Playable activity stations ──────────────────────────────────────────
    // Every advertised destination activity gets a marker in the room. The
    // rules live in `destinationActivities`; this only builds and animates the
    // physical station the player walks up to.
    const activityDefs = activitiesForDestination(destinationId)
    const activityAnchors = activityStationAnchors(blueprint.size, blueprint.spawn, activityDefs.length)
    const activityStations = activityDefs.map((activity, index) => {
      const group = new THREE.Group()
      group.name = `venue-activity-${activity.id}`
      const anchor = activityAnchors[index]
      group.position.set(anchor.x, 0, anchor.z)
      const disc = new THREE.Mesh(
        new THREE.CylinderGeometry(0.55, 0.65, 0.12, 24),
        new THREE.MeshStandardMaterial({
          color: blueprint.palette.accent, metalness: 0.4, roughness: 0.5,
          emissive: blueprint.palette.accent, emissiveIntensity: 0.15,
        }),
      )
      disc.position.y = 0.06
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(0.5, 0.05, 10, 32),
        new THREE.MeshStandardMaterial({ color: 0xffe6b8, emissive: 0xffe6b8, emissiveIntensity: 0.8 }),
      )
      ring.rotation.x = Math.PI / 2
      ring.position.y = 0.5
      ring.name = 'activity-ring'
      const beacon = new THREE.Mesh(
        new THREE.SphereGeometry(0.16, 16, 16),
        new THREE.MeshStandardMaterial({ color: 0xfff2d8, emissive: 0xfff2d8, emissiveIntensity: 1.4 }),
      )
      beacon.position.y = 1.1
      const light = new THREE.PointLight(blueprint.palette.light, 6, 6)
      light.position.y = 1.2
      group.add(disc, ring, beacon, light)
      venueRoot.add(group)
      return { activity, group, ring }
    })

    activityStateRef.current = null
    setActiveActivity(null)
    timingPhaseRef.current = 0
    void createWorldGateway().loadActivityCompletions(destinationId)
      .then(rows => {
        if (!rows.length) return
        setCompletions(prev => {
          const list = new Set([...(prev[destinationId] ?? []), ...rows.map(row => row.activity_id)])
          return { ...prev, [destinationId]: [...list] }
        })
      })
      .catch(() => undefined)

    // ── Ambient venue inhabitants ───────────────────────────────────────────
    // Deterministic patrol routes inside the actual room. They use the same
    // avatar renderer and collision solver as the player, and are pure scene
    // dressing: they never claim to be a specific user's companion.
    // The roster follows the destination: shops are staffed, museums have a
    // guide, everywhere else the inhabitants are visiting. Staff hold a post
    // at the head of their rectangle route; the world clock decides whether
    // they are serving or closed for the day.
    const npcPlan = venueNpcPlan(findDestination(destinationId)?.category, timeOfDayRef.current * 24, blueprint.name, destinationId)
    const npcSeeds = [
      { speed: 0.8, type: 'human' as const },
      { speed: 0.62, type: 'elf' as const },
      { speed: 0.72, type: 'human' as const },
    ]
    const npcs = npcSeeds.map((seed, index) => {
      const plan = npcPlan[index]!
      const secondary = new THREE.Color(plan.color).offsetHSL(0, 0, 0.18).getHex()
      const avatar = createAvatar({ type: seed.type, primary: plan.color, secondary })
      const route = [
        new THREE.Vector3(-blueprint.size.width / 3, 0, -blueprint.size.depth / 4 + index),
        new THREE.Vector3(blueprint.size.width / 3, 0, -blueprint.size.depth / 4 - index),
        new THREE.Vector3(blueprint.size.width / 3 - index, 0, blueprint.size.depth / 4 - 1),
        new THREE.Vector3(-blueprint.size.width / 3 + index, 0, blueprint.size.depth / 4 - 1),
      ]
      avatar.mesh.position.copy(route[0])
      avatar.mesh.name = `venue-npc-${plan.npcId}`
      avatar.mesh.userData.npcId = plan.npcId
      venueRoot.add(avatar.mesh)
      return {
        avatar, route, target: 1, speed: seed.speed, pause: 0, name: plan.name, role: plan.role,
        npcId: plan.npcId, activity: plan.activity, catalogueRole: plan.catalogueRole,
        stationed: plan.stationed, staffedNow: plan.staffedNow, lines: plan.lines, lineIndex: 0,
        plan, familiarity: 0, lastTopic: null as string | null, busy: false,
        socialUntil: 0, socialWith: null as string | null, socialCooldownUntil: 0,
        waveArm: avatar.mesh.getObjectByName('avatar-arm-right') as THREE.Group | undefined,
      }
    })

    // Other visitors in the same venue, reconciled from the presence socket.
    const remoteAvatars = new Map<string, {
      avatar: ReturnType<typeof createAvatar>
      target: THREE.Vector3
      appearanceKey: string
      companionKey: string
      companion: { mesh: THREE.Object3D; dispose(): void } | null
      petKey: string
      pets: Array<{ group: THREE.Group; dispose(): void }>
    }>()

    // Resume where the player actually was when the last session ended
    // inside this venue; a fresh entry starts at the spawn.
    const resumed = initialPosition && Number.isFinite(initialPosition.x) && Number.isFinite(initialPosition.z)
      ? initialPosition
      : null
    const player = resumed
      ? new THREE.Vector3(resumed.x, 0, resumed.z)
      : new THREE.Vector3(blueprint.spawn.x, 0, blueprint.spawn.z)
    if (resumed) {
      const halfW = blueprint.size.width / 2 - 0.5
      const halfD = blueprint.size.depth / 2 - 0.5
      player.x = Math.max(-halfW, Math.min(halfW, player.x))
      player.z = Math.max(-halfD, Math.min(halfD, player.z))
      resolveCollisions(player, venue.colliders, PLAYER_RADIUS)
    }
    // Step in facing the room, not the entrance wall behind you.
    let yaw = resumed && Number.isFinite(resumed.yaw) ? resumed.yaw : venueEntryYaw(blueprint, entryYaw)
    // Entry dolly: the camera glides in from just behind the spawn (as if
    // stepping through the doorway) instead of cutting to the room. A resumed
    // session is already inside, so it starts settled.
    let introT = resumed ? 1 : 0
    const clampVenuePitch = (value: number) => Math.max(-1.52, Math.min(1.52, value))
    let doorwayExitTriggered = false
    let doorwayWaitSince: number | null = null
    let lastLunaWaitNotice = 0
    let pitch = resumed && typeof resumed.pitch === 'number' && Number.isFinite(resumed.pitch)
      ? clampVenuePitch(resumed.pitch)
      : typeof entryPitch === 'number' && Number.isFinite(entryPitch)
        ? clampVenuePitch(entryPitch)
        : 0
    const keys = inputRef.current

    // Luna travels with her owner: the same persisted identity appears in every
    // venue and follows using the venue's own colliders. Basic following is
    // independent of any AI provider.
    const luna = createLuna(lunaAppearance)
    luna.mesh.name = 'venue-luna'
    // Fresh entries: Luna steps through the same doorway behind the player
    // (just inside the entrance gap) and follows in — she does not materialise
    // beside you mid-room. Resumed sessions keep her beside the player.
    if (resumed) {
      luna.mesh.position.set(player.x + 1.1, 0, player.z + 0.6)
    } else {
      luna.mesh.position.set(
        Math.max(-1.2, Math.min(1.2, player.x)),
        0,
        blueprint.size.depth / 2 - 0.9,
      )
    }
    venueRoot.add(luna.mesh)
    lunaComeCloserRef.current = () => {
      lunaModeRef.current = 'following'
      luna.mesh.position.set(player.x + 1.1, 0, player.z + 0.6)
      onLunaFollowingChangeRef.current?.(true)
      setCompanionPresence(prev => (prev ? { ...prev, mode: 'following' } : prev))
    }
    if (!lunaAppearance) {
      void api<Record<string, unknown>>('/api/luna/companion')
        .then(data => {
          luna.setAppearance({
            shellColor: data.shell_color as string,
            eyeColor: data.eye_color as string,
            accentColor: data.accent_color as string,
            accessory: data.accessory as LunaAppearance['accessory'],
          })
          setCompanionPresence(data.share_in_presence === false
            ? null
            : normalizePresenceCompanion({
              name: data.name,
              mode: lunaModeRef.current,
              accessory: data.accessory,
            }))
        })
        .catch(() => { /* the default Luna appearance stays in use */ })
    }

    const proxyCache = new LruAssetCache<THREE.BoxGeometry>(PROXY_CACHE_BYTES)
    const streamEntities: StreamEntity[] = []
    for (const child of [...venue.group.children]) {
      if (child === venue.customGroup || (child.type === 'Group' && child.name === 'venue-shell')) continue
      if (!child.position || child.userData.interactiveKey) continue
      const box = new THREE.Box3().setFromObject(child)
      if (box.isEmpty()) continue
      const size = box.getSize(new THREE.Vector3())
      const center = box.getCenter(new THREE.Vector3())
      const key = `${Math.max(0.2, Math.round(size.x * 4) / 4)}:${Math.max(0.2, Math.round(size.y * 4) / 4)}:${Math.max(0.2, Math.round(size.z * 4) / 4)}`
      let geometry = proxyCache.get(key)
      let bytes = 0
      if (!geometry) {
        geometry = new THREE.BoxGeometry(size.x, size.y, size.z)
        bytes = Math.max(64, size.x * size.y * size.z * 96)
        proxyCache.set(key, geometry, bytes)
      }
      const proxy = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: blueprint.palette.accent, roughness: 0.9 }))
      proxy.position.copy(center)
      proxy.visible = false
      proxy.userData.streamProxy = true
      venueRoot.add(proxy)
      streamEntities.push({
        item: {
          id: child.uuid,
          bounds: { center: { x: center.x, y: center.y, z: center.z }, radius: Math.max(0.5, size.length() / 2) },
          lodDistances: [14, 30],
          priority: child.userData.interactiveKey ? 2 : 1,
        },
        full: child,
        proxy,
      })
    }

    const stateByKey = new Map<string, Record<string, unknown>>()
    const applyHandle = (handle: VenueInteractiveHandle, state: Record<string, unknown>) => {
      stateByKey.set(handle.key, state)
      if (handle.kind === 'environmental_control') {
        const presets = ['day', 'evening', 'night', 'rain', 'clear']
        const rotation = Math.abs(Number(state.rotation ?? 0))
        handle.applyState({ preset: presets[Math.floor(rotation / 90) % presets.length] })
      } else {
        handle.applyState(state)
      }
    }

    applyHandleRef.current = applyHandle
    venueHandlesRef.current = new Map(venue.interactives.map(handle => [`venue:${destinationId}:${handle.key}`, handle]))
    const locationId = `venue:${destinationId}`
    void api<{ objects: Array<{ object_key: string; state: Record<string, unknown> }> }>(`/api/world/objects?location_id=${encodeURIComponent(locationId)}`)
      .then(result => {
        for (const row of result.objects) {
          const handle = venue.interactives.find(entry => `venue:${destinationId}:${entry.key}` === row.object_key)
          if (handle) applyHandle(handle, row.state)
        }
      })
      .catch(() => setMessage('Saved object state is unavailable; interactions will still work.'))

    onVisitRef.current?.()

    // In-world story landmarks. The gateway validates that the reported
    // objective is the player's current one; the client only reports what the
    // player actually did in this venue.
    let activeStories: StoryProgress[] = []
    const refreshStories = () => listStories()
      .then(result => { activeStories = result.stories.filter(story => story.status === 'active' && story.current_objective) })
      .catch(() => undefined)
    void refreshStories().then(() => {
      for (const story of activeStories) {
        const objective = story.current_objective
        if (!objective || !['explore', 'attend'].includes(objective.activity) || !storyTargetMatchesVenue(objective.target, destinationId)) continue
        void advanceStory(story.story_id, objective.objective_id, { source: 'venue-entry', venue_id: destinationId })
          .then(progress => {
            setMessage(`Story objective complete: ${objective.label}`)
            activeStories = activeStories.map(entry => entry.story_id === story.story_id ? progress : entry)
          })
          .catch(() => undefined)
      }
    })

    let interactCooldown = false
    const nearest = { current: null as VenueInteractiveHandle | null }
    const nearestActivity = { current: null as { activity: DestinationActivity } | null }
    const nearestNpc = { current: null as (typeof npcs)[number] | null }
    const finishActivityRun = (activity: DestinationActivity) => {
      markComplete(activity)
      const here = playerStateRef.current.position
      const neighbours = remotePlayersRef.current.filter(visitor =>
        Math.hypot(visitor.position.x - here.x, visitor.position.z - here.z) <= 6,
      ).length
      setMessage(neighbours > 0
        ? `Activity complete: ${activity.label} · shared with ${neighbours} neighbour${neighbours === 1 ? '' : 's'} (+${activity.xp} XP)`
        : `Activity complete: ${activity.label} (+${activity.xp} XP)`)
      hear({ x: here.x, y: here.y, z: here.z }, 'levelup')
    }
    const performActivity = () => {
      const state = activityStateRef.current
      if (!state || state.status !== 'active') return
      const activity = activitiesByIdRef.current.get(state.activityId)
      if (!activity) return
      let quality: 'hit' | 'miss' = 'hit'
      if (activity.mechanic === 'skill') {
        const phase = timingPhaseRef.current
        quality = phase >= 0.35 && phase <= 0.65 ? 'hit' : 'miss'
      }
      const next = performActivityAction(activity, state, performance.now(), quality)
      activityStateRef.current = next
      setActiveActivity(next)
      setMessage(next.message)
      if (next.status === 'completed') finishActivityRun(activity)
    }
    activityActionRef.current = performActivity

    // Positional feedback: a chime panned and attenuated by where the sound
    // comes from, so a door across the room sounds different from one nearby.
    const hear = (source: { x: number; y: number; z: number }, kind: ChimeKind = 'interact') => {
      const listener = { position: { x: player.x, y: player.y, z: player.z }, yaw }
      const gain = spatialGain(audioVolumeRef.current, listener, source)
      if (gain <= 0) return
      playSpatialChime(kind, spatialPan(listener, source), gain, audioMutedRef.current)
    }
    const handlePosition = (handle: VenueInteractiveHandle) => {
      const position = handle.object.getWorldPosition(new THREE.Vector3())
      // Back to venue-local space for positional audio (host cell is offset).
      if (hostScene) position.sub(VENUE_CELL_OFFSET)
      return position
    }

    const interact = () => {
      if (isWorldServiceOpen()) return
      if (activityStateRef.current?.status === 'active') { performActivity(); return }
      if (interactCooldown) return
      if (nearestActivity.current) {
        startActivity(nearestActivity.current.activity)
        interactCooldown = true
        window.setTimeout(() => { interactCooldown = false }, 350)
        return
      }
      if (nearestNpc.current) {
        const npc = nearestNpc.current
        interactCooldown = true
        window.setTimeout(() => { interactCooldown = false }, 350)
        hear(npc.avatar.mesh.position)
        if (npc.busy) return
        npc.busy = true
        // Conversation is authored by the gateway NPC persona with the
        // player's stored familiarity/history; the local line is only a
        // fallback when the gateway cannot be reached.
        const hour = timeOfDayRef.current * 24
        const lunaPresent = lunaModeRef.current === 'following'
        void api<{ reply?: string; name?: string; tier?: string; familiarity?: number; topic?: string }>(
          `/api/npcs/${encodeURIComponent(npc.npcId)}/interact?hour=${encodeURIComponent(hour.toFixed(2))}${lunaPresent ? '&luna_present=true' : ''}`,
          { method: 'POST' },
        )
          .then(result => {
            if (typeof result.familiarity === 'number') npc.familiarity = result.familiarity
            if (typeof result.topic === 'string') npc.lastTopic = result.topic
            const tier = result.tier ? ` · ${result.tier.charAt(0).toUpperCase()}${result.tier.slice(1)}` : ''
            setMessage(`${result.name ?? npc.name}${tier}: ${result.reply ?? npc.lines[npc.lineIndex++ % npc.lines.length]}`)
          })
          .catch(() => {
            // No gateway: answer in character from the local identity, and do
            // not claim the memory/familiarity the server would have applied.
            const line = npc.lines[npc.lineIndex++ % npc.lines.length]
            setMessage(`${npc.name}: “${line}”`)
          })
          .finally(() => { npc.busy = false })
        return
      }
      if (!nearest.current) return
      const handle = nearest.current
      interactCooldown = true
      if (handle.service) {
        requestWorldService(handle.service)
        setMessage(`Entering ${handle.label}…`)
        hear(handlePosition(handle))
        window.setTimeout(() => { interactCooldown = false }, 350)
        return
      }
      const kind = SERVER_KIND[handle.kind] ?? 'info_display'
      const action = SERVER_ACTION[handle.action] ?? 'inspect'
      void api<{ state: Record<string, unknown> }>('/api/world/objects/interact', {
        method: 'POST',
        body: JSON.stringify({
          object_key: `venue:${destinationId}:${handle.key}`,
          kind,
          action,
          location_id: locationId,
        }),
      })
        .then(result => {
          applyHandle(handle, result.state)
          sendObjectStateRef.current(`venue:${destinationId}:${handle.key}`, kind, result.state as Record<string, unknown>)
          setMessage(`${handle.label}: ${handle.action}`)
          hear(handlePosition(handle))
          for (const story of activeStories) {
            const objective = story.current_objective
            if (!objective || !['interact', 'hidden-object'].includes(objective.activity) || !storyTargetMatchesInteraction(objective.target, handle.key, handle.label)) continue
            void advanceStory(story.story_id, objective.objective_id, { source: 'venue-interaction', venue_id: destinationId, object: handle.key })
              .then(progress => {
                setMessage(`Story objective complete: ${objective.label}`)
                activeStories = activeStories.map(entry => entry.story_id === story.story_id ? progress : entry)
              })
              .catch(() => undefined)
          }
        })
        .catch(reason => setMessage(reason instanceof Error ? reason.message : 'The object did not respond'))
        .finally(() => { window.setTimeout(() => { interactCooldown = false }, 350) })
    }
    interactRef.current = interact
    // Luna aims here: "open the door", "talk to Bryn", "sit on the bench".
    // Named targets resolve to the nearest matching inhabitant/object; with
    // no match (or nothing within reach) her caller reports honestly.
    interactByHintRef.current = (hint: string) => {
      const stop = new Set(['that', 'this', 'open', 'talk', 'greet', 'with', 'what', 'hello', 'please', 'interact', 'use', 'turn', 'toggle', 'read', 'sit', 'the', 'and'])
      const words = hint.toLowerCase().split(/[^a-z0-9]+/).filter(word => word.length > 2 && !stop.has(word))
      if (!words.length) { interact(); return true }
      const npc = npcs.find(entry => words.some(word => entry.name.toLowerCase().includes(word)))
      if (npc) {
        const d = Math.hypot(npc.avatar.mesh.position.x - player.x, npc.avatar.mesh.position.z - player.z)
        if (d > 6) return false
        nearestNpc.current = npc
        interact()
        return true
      }
      let best: VenueInteractiveHandle | null = null
      let bestDistance = Number.POSITIVE_INFINITY
      for (const handle of venue.interactives) {
        const haystack = `${handle.label} ${handle.key} ${handle.kind}`.toLowerCase()
        if (!words.some(word => haystack.includes(word))) continue
        const position = handlePosition(handle)
        const distance = Math.hypot(position.x - player.x, position.z - player.z)
        if (distance < bestDistance) { bestDistance = distance; best = handle }
      }
      if (!best || bestDistance > 6) return false
      nearest.current = best
      interact()
      return true
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (isWorldServiceOpen()) return
      if (event.repeat && !['KeyW', 'KeyA', 'KeyS', 'KeyD'].includes(event.code)) return
      switch (event.code) {
        case 'KeyW': case 'ArrowUp': keys.forward = true; break
        case 'KeyS': case 'ArrowDown': keys.backward = true; break
        case 'KeyA': case 'ArrowLeft': keys.left = true; break
        case 'KeyD': case 'ArrowRight': keys.right = true; break
        case 'ShiftLeft': case 'ShiftRight': keys.sprint = true; break
        case 'KeyE': interact(); break
        case 'Escape': onExitRef.current(); break
      }
    }
    const handleKeyUp = (event: KeyboardEvent) => {
      if (isWorldServiceOpen()) {
        keys.forward = keys.backward = keys.left = keys.right = keys.sprint = false
        return
      }
      switch (event.code) {
        case 'KeyW': case 'ArrowUp': keys.forward = false; break
        case 'KeyS': case 'ArrowDown': keys.backward = false; break
        case 'KeyA': case 'ArrowLeft': keys.left = false; break
        case 'KeyD': case 'ArrowRight': keys.right = false; break
        case 'ShiftLeft': case 'ShiftRight': keys.sprint = false; break
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    window.addEventListener('keyup', handleKeyUp)

    let looking = false
    let lastPointer: { x: number; y: number } | null = null
    const onPointerDown = (event: PointerEvent) => {
      looking = true
      lastPointer = { x: event.clientX, y: event.clientY }
      renderer.domElement.setPointerCapture(event.pointerId)
    }
    const onPointerMove = (event: PointerEvent) => {
      if (!looking || !lastPointer) return
      const dx = event.clientX - lastPointer.x
      const dy = event.clientY - lastPointer.y
      lastPointer = { x: event.clientX, y: event.clientY }
      yaw -= dx * 0.0035
      pitch = Math.max(-1.2, Math.min(1.2, pitch - dy * 0.0035))
    }
    const onPointerUp = () => { looking = false; lastPointer = null }
    renderer.domElement.addEventListener('pointerdown', onPointerDown)
    renderer.domElement.addEventListener('pointermove', onPointerMove)
    renderer.domElement.addEventListener('pointerup', onPointerUp)
    renderer.domElement.addEventListener('pointercancel', onPointerUp)

    const resize = () => {
      const width = Math.max(1, mount.clientWidth)
      const height = Math.max(1, mount.clientHeight)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
      if (ownsRenderer) renderer.setSize(width, height)
    }
    const observer = new ResizeObserver(resize)
    observer.observe(mount)

    const monitor = new PerformanceMonitor(90)
    const clock = new THREE.Clock()
    let hudAccumulator = 0
    let positionAccumulator = 0
    let frame = 0
    let promptRef: { current: string | null } = { current: null }
    let previousPadButtons: readonly boolean[] = []
    const forward = new THREE.Vector3()
    const cameraInput = { position: { x: 0, y: 0, z: 0 } as Point3, forward: { x: 0, y: 0, z: -1 } as Point3, fov: camera.fov, aspect: camera.aspect, near: camera.near, far: camera.far }

    const loop = () => {
      frame = requestAnimationFrame(loop)
      const dt = Math.min(clock.getDelta(), 0.05)
      // Interior light follows the street outside: the same time of day and
      // weather dim the room, so stepping in at noon vs. midnight reads
      // differently (the venue's own palette lights carry the interior).
      const daylight = sunState(timeOfDayRef.current).daylight
      const weatherDim = weatherRef.current === 'rain' ? 0.55 : weatherRef.current === 'cloudy' ? 0.8 : 1
      const lightLevel = (0.25 + daylight * 0.75) * weatherDim
      hemi.intensity = 1.05 * lightLevel
      sun.intensity = 2.1 * lightLevel
      fill.intensity = 18 * (0.4 + lightLevel * 0.6)
      if (!hostScene && scene.background instanceof THREE.Color) {
        const base = 0x0d0e14
        const lift = Math.round(daylight * 22 * weatherDim)
        scene.background.setHex(base + lift)
      }
      forward.set(-Math.sin(yaw), 0, -Math.cos(yaw))
      const right = new THREE.Vector3(-forward.z, 0, forward.x)
      const move = new THREE.Vector3()
      const serviceOpen = isWorldServiceOpen()
      if (serviceOpen) {
        keys.forward = keys.backward = keys.left = keys.right = keys.sprint = false
        inputRef.current.forward = inputRef.current.backward = inputRef.current.left = inputRef.current.right = inputRef.current.sprint = false
      }
      if (!serviceOpen && keys.forward) move.add(forward)
      if (!serviceOpen && keys.backward) move.sub(forward)
      if (!serviceOpen && keys.right) move.add(right)
      if (!serviceOpen && keys.left) move.sub(right)
      let moved = move.lengthSq() > 0
      if (moved) move.normalize().multiplyScalar((keys.sprint ? 5 : 2.8) * dt)

      // Gamepad: movement/look every frame, actions edge-triggered so holding a
      // button cannot repeat an interaction or an exit.
      const pad = currentGamepadState()
      if (pad.connected && !serviceOpen) {
        const intent = gamepadFirstPersonIntent(pad, dt, keys.sprint ? 5 : 2.8)
        move.addScaledVector(forward, intent.forward).addScaledVector(right, intent.strafe)
        yaw += intent.yaw
        pitch = Math.max(-1.2, Math.min(1.2, pitch + intent.pitch))
        moved = moved || Math.abs(intent.forward) + Math.abs(intent.strafe) > 0
        if (gamepadButtonPressed(pad, 0, previousPadButtons)) interact()
        if (gamepadButtonPressed(pad, 1, previousPadButtons)) onExitRef.current()
      }
      previousPadButtons = pad.buttons

      if (moved) {
        player.add(move)
        resolveCollisions(player, venue.colliders, PLAYER_RADIUS)
      }
      const halfWidth = blueprint.size.width / 2 - 0.5
      const halfDepth = blueprint.size.depth / 2 - 0.5
      player.x = Math.max(-halfWidth, Math.min(halfWidth, player.x))
      player.z = Math.max(-halfDepth, Math.min(halfDepth, player.z))
      // Walk out through the entrance gap: reaching the front threshold
      // (inside the 3.6 m doorway, past the entry grace) leaves through the
      // same physical door the player entered by, instead of only via prompt.
      if (!doorwayExitTriggered && moved && introT >= 1 && clock.elapsedTime > 1.2
        && Math.abs(player.x) <= 1.8 && player.z >= halfDepth - 0.6) {
        // If Luna is following, she walks out through the same doorway: wait
        // at the threshold until she reaches it (bounded, so a blocked Luna
        // can never soft-lock the exit).
        let lunaReady = true
        if (lunaModeRef.current === 'following') {
          const lunaGap = Math.hypot(luna.mesh.position.x - player.x, luna.mesh.position.z - player.z)
          const lunaAtDoor = Math.abs(luna.mesh.position.x) <= 2 && luna.mesh.position.z >= halfDepth - 1.6
          if (!lunaAtDoor && lunaGap > 1.2) {
            doorwayWaitSince ??= clock.elapsedTime
            if (clock.elapsedTime - doorwayWaitSince < 6) {
              lunaReady = false
              if (clock.elapsedTime - lastLunaWaitNotice > 3) {
                lastLunaWaitNotice = clock.elapsedTime
                setLunaReply('Coming through the doorway — give me a moment to catch up.')
              }
            } else {
              doorwayWaitSince = null
            }
          } else {
            doorwayWaitSince = null
          }
        }
        if (lunaReady) {
          doorwayExitTriggered = true
          onExitRef.current()
          return
        }
      }

      if (lunaModeRef.current === 'following') {
        luna.follow(
          { position: player, yaw, velocityY: 0, onGround: true, pitch: 0, crouching: false, sprinting: keys.sprint },
          dt,
          clock.elapsedTime,
          venue.colliders,
        )
        if (moved) luna.animateWalking(dt, 1, clock.elapsedTime)
        else luna.animateIdle(dt, clock.elapsedTime)
      } else {
        // Told to stay: hold position here and idle until called back.
        luna.animateIdle(dt, clock.elapsedTime)
      }

      // Inhabitants acknowledge each other, not just the player. When two
      // patrolling inhabitants pass close, they stop, face one another and
      // exchange a line drawn from their shared relationship graph. Staff stay
      // at their post, so pairings are between visitors/residents.
      for (let a = 0; a < npcs.length; a += 1) {
        const first = npcs[a]
        if (first.stationed || clock.elapsedTime < first.socialCooldownUntil) continue
        for (let b = a + 1; b < npcs.length; b += 1) {
          const second = npcs[b]
          if (second.stationed || clock.elapsedTime < second.socialCooldownUntil) continue
          const gap = Math.hypot(
            first.avatar.mesh.position.x - second.avatar.mesh.position.x,
            first.avatar.mesh.position.z - second.avatar.mesh.position.z,
          )
          if (gap > 2.2) continue
          first.socialUntil = clock.elapsedTime + 2.6
          second.socialUntil = clock.elapsedTime + 2.6
          first.socialWith = second.npcId
          second.socialWith = first.npcId
          first.socialCooldownUntil = clock.elapsedTime + 24
          second.socialCooldownUntil = clock.elapsedTime + 24
          const playerNear = Math.hypot(
            player.x - (first.avatar.mesh.position.x + second.avatar.mesh.position.x) / 2,
            player.z - (first.avatar.mesh.position.z + second.avatar.mesh.position.z) / 2,
          ) < 4
          if (playerNear) setMessage(venueSocialExchange(first.plan, second.plan, Math.floor(clock.elapsedTime)))
          break
        }
      }

      for (const npc of npcs) {
        const target = npc.route[npc.target]
        const dx = target.x - npc.avatar.mesh.position.x
        const dz = target.z - npc.avatar.mesh.position.z
        const distance = Math.hypot(dx, dz)
        // Routine: greet the player instead of walking through them. Within
        // greeting range the NPC stops, faces the player and idles; once the
        // player moves away it resumes its patrol (and its waypoint pause).
        const toPlayerX = player.x - npc.avatar.mesh.position.x
        const toPlayerZ = player.z - npc.avatar.mesh.position.z
        const playerDistance = Math.hypot(toPlayerX, toPlayerZ)
        if (npc.socialUntil > clock.elapsedTime && npc.socialWith) {
          const partner = npcs.find(entry => entry.npcId === npc.socialWith)
          if (partner) {
            npc.avatar.mesh.rotation.y = Math.atan2(
              partner.avatar.mesh.position.x - npc.avatar.mesh.position.x,
              partner.avatar.mesh.position.z - npc.avatar.mesh.position.z,
            )
            npc.avatar.animate(dt, { moving: false, speed: 0, expression: 'happy' })
            if (npc.waveArm) npc.waveArm.rotation.z = 0
            continue
          }
        }
        if (npc.stationed) {
          // Staff hold their post. While the venue is staffed they greet and
          // wave customers in; after closing they stay put, face whoever is
          // near, and do not wave — the counter really is closed.
          if (playerDistance < 2) {
            npc.avatar.mesh.rotation.y = Math.atan2(toPlayerX, toPlayerZ)
            npc.avatar.animate(dt, { moving: false, speed: 0, expression: npc.staffedNow ? 'happy' : 'neutral' })
            if (npc.waveArm) npc.waveArm.rotation.z = npc.staffedNow ? -2.2 + Math.sin(clock.elapsedTime * 6) * 0.45 : 0
          } else {
            if (npc.waveArm) npc.waveArm.rotation.z = 0
            npc.avatar.animate(dt, { moving: false, speed: 0 })
          }
        } else if (distance < 0.5) {
          npc.target = (npc.target + 1) % npc.route.length
          npc.pause = 1.2
          npc.avatar.animate(dt, { moving: false, speed: 0 })
        } else if (playerDistance < 2) {
          npc.avatar.mesh.rotation.y = Math.atan2(toPlayerX, toPlayerZ)
          npc.avatar.animate(dt, { moving: false, speed: 0, expression: 'happy' })
          if (npc.waveArm) npc.waveArm.rotation.z = -2.2 + Math.sin(clock.elapsedTime * 6) * 0.45
        } else if (npc.pause > 0) {
          npc.pause -= dt
          npc.avatar.animate(dt, { moving: false, speed: 0 })
        } else {
          const step = Math.min(distance, npc.speed * dt)
          npc.avatar.mesh.position.x += (dx / distance) * step
          npc.avatar.mesh.position.z += (dz / distance) * step
          npc.avatar.mesh.rotation.y = Math.atan2(dx, dz)
          resolveCollisions(npc.avatar.mesh.position, venue.colliders, PLAYER_RADIUS)
          if (npc.waveArm) npc.waveArm.rotation.z = 0
          npc.avatar.animate(dt, { moving: true, speed: 1 })
        }
      }

      playerStateRef.current.position.copy(player)
      playerStateRef.current.yaw = yaw
      playerStateRef.current.pitch = pitch
      playerStateRef.current.sprinting = keys.sprint

      // Persist the venue-local spot (throttled) so a reload resumes here
      // instead of at the spawn. The final spot is reported on cleanup.
      positionAccumulator += dt
      if (positionAccumulator >= 1) {
        positionAccumulator = 0
        onPlayerPositionRef.current?.({ x: player.x, z: player.z, yaw, pitch })
      }

      const remote = remotePlayersRef.current
      const seenRemote = new Set<string>()
      for (const visitor of remote) {
        seenRemote.add(visitor.userId)
        const appearanceKey = `${visitor.avatar.type}:${visitor.avatar.primary}:${visitor.avatar.secondary}:${visitor.avatar.modelSpec?.fingerprint ?? ''}:${JSON.stringify(visitor.avatar.outfit ?? [])}`
        let entry = remoteAvatars.get(visitor.userId)
        if (!entry) {
          const avatar = createAvatar({
            type: visitor.avatar.type,
            primary: visitor.avatar.primary,
            secondary: visitor.avatar.secondary,
            modelSpec: visitor.avatar.modelSpec ?? null,
          }, visitor.avatar.outfit ?? [])
          avatar.mesh.name = `venue-visitor-${visitor.userId}`
          avatar.mesh.position.set(visitor.position.x, 0, visitor.position.z)
          venueRoot.add(avatar.mesh)
          entry = {
            avatar,
            target: new THREE.Vector3(),
            appearanceKey,
            companionKey: '',
            companion: null,
            petKey: '',
            pets: [],
          }
          remoteAvatars.set(visitor.userId, entry)
        } else if (entry.appearanceKey !== appearanceKey) {
          entry.avatar.setAppearance({
            type: visitor.avatar.type,
            primary: visitor.avatar.primary,
            secondary: visitor.avatar.secondary,
            modelSpec: visitor.avatar.modelSpec ?? null,
          }, visitor.avatar.outfit ?? [])
          entry.appearanceKey = appearanceKey
        }
        // Remote Luna and pets are server-sanitised identity-only state. They
        // ride along with the visitor's avatar and are rebuilt only when their
        // cosmetics change.
        const companionKey = visitor.companion
          ? `${visitor.companion.name}:${visitor.companion.mode}:${visitor.companion.accessory}`
          : ''
        if (companionKey !== entry.companionKey) {
          entry.companionKey = companionKey
          if (entry.companion) {
            entry.avatar.mesh.remove(entry.companion.mesh)
            entry.companion.dispose()
            entry.companion = null
          }
          if (visitor.companion) {
            const remoteLuna = createLuna({ accessory: visitor.companion.accessory })
            remoteLuna.mesh.scale.setScalar(0.75)
            const mode = visitor.companion.mode
            remoteLuna.mesh.position.set(mode === 'following' ? 0.62 : mode === 'waiting' ? -0.6 : 0, 0, 0.18)
            entry.avatar.mesh.add(remoteLuna.mesh)
            entry.companion = { mesh: remoteLuna.mesh, dispose: () => remoteLuna.dispose() }
          }
        }
        const petKey = visitor.pets.map(pet => `${pet.species}:${pet.coatColor}:${pet.accessory}`).join('|')
        if (petKey !== entry.petKey) {
          entry.petKey = petKey
          for (const pet of entry.pets) {
            entry.avatar.mesh.remove(pet.group)
            pet.dispose()
          }
          entry.pets = visitor.pets.map((pet, index) => {
            const model = createPet({ species: pet.species, coatColor: pet.coatColor, accessory: pet.accessory })
            model.group.scale.setScalar(0.8)
            model.group.position.set(-0.5 - index * 0.45, 0, 0.15)
            entry!.avatar.mesh.add(model.group)
            return { group: model.group, dispose: () => model.dispose() }
          })
        }
        entry.target.set(visitor.position.x, 0, visitor.position.z)
        const gap = entry.avatar.mesh.position.distanceTo(entry.target)
        entry.avatar.mesh.position.lerp(entry.target, Math.min(1, dt * 8))
        const remoteYawDelta = Math.atan2(
          Math.sin(visitor.yaw - entry.avatar.mesh.rotation.y),
          Math.cos(visitor.yaw - entry.avatar.mesh.rotation.y),
        )
        entry.avatar.mesh.rotation.y = visitor.yaw
        entry.avatar.animate(dt, { moving: gap > 0.05, speed: 1, turnRate: dt > 0 ? remoteYawDelta / dt : 0 })
      }
      for (const [userId, entry] of remoteAvatars) {
        if (seenRemote.has(userId)) continue
        venueRoot.remove(entry.avatar.mesh)
        entry.companion?.dispose()
        for (const pet of entry.pets) pet.dispose()
        entry.avatar.dispose()
        remoteAvatars.delete(userId)
      }
      if (rootRef.current) {
        rootRef.current.dataset.remoteAvatars = String(remoteAvatars.size)
        rootRef.current.dataset.remoteCompanions = String([...remoteAvatars.values()].filter(entry => entry.companion).length)
        rootRef.current.dataset.remotePets = String([...remoteAvatars.values()].reduce((total, entry) => total + entry.pets.length, 0))
        rootRef.current.dataset.venueNpcs = String(npcs.length)
        rootRef.current.dataset.venueNpcIds = npcs.map(npc => npc.npcId).join(',')
      }

      introT = Math.min(1, introT + dt / 0.9)
      const introEase = 1 - (1 - introT) ** 3
      const introBack = (1 - introEase) * 1.4
      camera.position.set(player.x + cellOffsetX - forward.x * introBack, 1.6 + cellOffsetY - (1 - introEase) * 0.25, player.z + cellOffsetZ - forward.z * introBack)
      camera.rotation.order = 'YXZ'
      camera.rotation.y = yaw
      camera.rotation.x = pitch

      // Streaming bounds are venue-local; keep the query local even when the
      // cell lives at a world offset inside the host scene.
      cameraInput.position = { x: player.x, y: 1.6, z: player.z }
      cameraInput.forward = { x: forward.x, y: 0, z: forward.z }
      cameraInput.aspect = camera.aspect
      const visible = visibleItems(streamEntities.map(entity => entity.item), cameraInput, MAX_STREAM_DISTANCE)
      const byId = new Map(visible.map(entry => [entry.id, entry]))
      for (const entity of streamEntities) {
        const entry = byId.get(entity.item.id)
        if (!entry) {
          entity.full.visible = false
          entity.proxy.visible = false
          continue
        }
        const useProxy = entry.lod >= 2
        entity.full.visible = !useProxy
        entity.proxy.visible = useProxy
      }

      let closest: VenueInteractiveHandle | null = null
      let closestDistance = 2.4
      for (const handle of venue.interactives) {
        const distance = Math.hypot(handle.object.position.x - player.x, handle.object.position.z - player.z)
        if (distance < closestDistance) { closest = handle; closestDistance = distance }
      }
      let closestActivity: DestinationActivity | null = null
      let closestActivityDistance = 2.2
      for (const station of activityStations) {
        for (const ring of [station.ring]) ring.rotation.z += dt * 0.8
        const distance = Math.hypot(station.group.position.x - player.x, station.group.position.z - player.z)
        if (distance < closestActivityDistance) {
          closestActivity = station.activity
          closestActivityDistance = distance
        }
      }
      let closestNpc: (typeof npcs)[number] | null = null
      let closestNpcDistance = 2.2
      for (const npc of npcs) {
        const distance = Math.hypot(npc.avatar.mesh.position.x - player.x, npc.avatar.mesh.position.z - player.z)
        if (distance < closestNpcDistance) {
          closestNpc = npc
          closestNpcDistance = distance
        }
      }
      // Activities do not live only on their stations: a social activity can
      // start beside a person, a relax activity by a seat, an explore/collect
      // activity at the object it is about. The nearest valid source wins.
      let closestSeatDistance = Infinity
      for (const handle of venue.interactives) {
        if (handle.kind !== 'bench') continue
        const distance = Math.hypot(handle.object.position.x - player.x, handle.object.position.z - player.z)
        if (distance < closestSeatDistance) closestSeatDistance = distance
      }
      const run = activityStateRef.current
      const opportunities = contextualActivityOpportunities(
        [...activitiesByIdRef.current.values()],
        {
          nearNpc: closestNpc !== null,
          nearSeat: closestSeatDistance <= 2.2,
          nearInteractive: closest !== null,
          nearbyVisitors: remoteAvatars.size,
        },
        { completed: completionsRef.current[destinationId] ?? [], activeId: run?.activityId ?? null },
      )
      let closestOpportunity: DestinationActivity | null = null
      let closestOpportunityDistance = Infinity
      for (const opportunity of opportunities) {
        const distance = opportunity.source === 'npc'
          ? closestNpcDistance
          : opportunity.source === 'seat'
            ? closestSeatDistance
            : closestDistance
        if (distance < closestOpportunityDistance) {
          closestOpportunity = opportunity.activity
          closestOpportunityDistance = distance
        }
      }
      if (closestOpportunity && closestOpportunityDistance < closestActivityDistance) {
        closestActivity = closestOpportunity
        closestActivityDistance = closestOpportunityDistance
      }
      nearestNpc.current = closestNpc && (!closest || closestNpcDistance < closestDistance) &&
        (!closestActivity || closestNpcDistance < closestActivityDistance)
        ? closestNpc
        : null
      nearestActivity.current = closestActivity && (!closestNpc || closestActivityDistance <= closestNpcDistance)
        ? { activity: closestActivity }
        : null
      if (closest !== nearest.current) nearest.current = closest

      if (run && run.status === 'active') {
        const activity = activitiesByIdRef.current.get(run.activityId)
        if (activity && run.deadline !== null) {
          const ticked = tickActivity(activity, run, performance.now())
          if (ticked !== run) {
            activityStateRef.current = ticked
            setActiveActivity(ticked)
            setMessage(ticked.message)
          }
        }
        if (activity?.mechanic === 'skill') {
          const t = (clock.elapsedTime % 1.4) / 1.4
          timingPhaseRef.current = t < 0.5 ? t * 2 : (1 - t) * 2
          if (timingMarkerRef.current) timingMarkerRef.current.style.left = `${Math.round(timingPhaseRef.current * 100)}%`
        }
        const nextPrompt = `Activity · ${run.message}`
        if (promptRef.current !== nextPrompt) { promptRef.current = nextPrompt; setPrompt(nextPrompt) }
      } else if (nearestActivity.current) {
        const nextPrompt = `Start ${nearestActivity.current.activity.label} · press E`
        if (promptRef.current !== nextPrompt) { promptRef.current = nextPrompt; setPrompt(nextPrompt) }
      } else if (nearestNpc.current) {
        const nextPrompt = `Talk to ${nearestNpc.current.name} · ${nearestNpc.current.activity} · press E`
        if (promptRef.current !== nextPrompt) { promptRef.current = nextPrompt; setPrompt(nextPrompt) }
      } else {
        const nextPrompt = closest ? `${closest.label} · press E to ${closest.action}` : null
        if (promptRef.current !== nextPrompt) { promptRef.current = nextPrompt; setPrompt(nextPrompt) }
      }

      renderer.render(scene, camera)
      monitor.frame(dt * 1000, {
        drawCalls: renderer.info.render.calls,
        triangles: renderer.info.render.triangles,
        geometries: renderer.info.memory.geometries,
        textures: renderer.info.memory.textures,
      })
      hudAccumulator += dt
      if (hudAccumulator >= 0.5) {
        hudAccumulator = 0
        setStats(formatStats(monitor.stats()))
      }
    }
    setReady(true)
    loop()

    return () => {
      cancelAnimationFrame(frame)
      onPlayerPositionRef.current?.({ x: player.x, z: player.z, yaw, pitch })
      window.removeEventListener('keydown', handleKeyDown)
      window.removeEventListener('keyup', handleKeyUp)
      renderer.domElement.removeEventListener('pointerdown', onPointerDown)
      renderer.domElement.removeEventListener('pointermove', onPointerMove)
      renderer.domElement.removeEventListener('pointerup', onPointerUp)
      renderer.domElement.removeEventListener('pointercancel', onPointerUp)
      observer.disconnect()
      for (const entity of streamEntities) {
        venueRoot.remove(entity.proxy)
        ;(entity.proxy.material as THREE.Material).dispose()
      }
      for (const npc of npcs) {
        venueRoot.remove(npc.avatar.mesh)
        npc.avatar.dispose()
      }
      venueRoot.remove(luna.mesh)
      luna.dispose()
      for (const station of activityStations) {
        venueRoot.remove(station.group)
        station.group.traverse(child => {
          const mesh = child as THREE.Mesh
          if (!mesh.isMesh) return
          mesh.geometry?.dispose()
          const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
          materials.forEach(material => material?.dispose())
        })
      }
      for (const entry of remoteAvatars.values()) {
        venueRoot.remove(entry.avatar.mesh)
        entry.avatar.dispose()
      }
      remoteAvatars.clear()
      venue.dispose()
      if (hostScene) {
        hostScene.remove(venueRoot)
        for (const group of hiddenHostGroups) group.visible = true
      }
      if (ownsRenderer) {
        renderer.dispose()
        if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement)
      }
      interactRef.current = null
      interactByHintRef.current = null
      activityActionRef.current = null
    }
  }, [blueprint, destinationId, customObjects, sharedRenderer, hostScene])

  // Location-specific ambience: a quiet procedural chord derived from the
  // venue palette. It is opt-in so the browser never plays sound unasked.
  useEffect(() => {
    if (!ambient || !blueprint) return
    const AudioCtor = window.AudioContext
      ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtor) return
    const context = new AudioCtor()
    const master = context.createGain()
    master.gain.value = 0.02
    master.connect(context.destination)
    const root = 96 + (blueprint.palette.accent % 24) * 2
    const oscillators = [1, 1.5, 2.01].map((ratio, index) => {
      const oscillator = context.createOscillator()
      oscillator.type = index === 2 ? 'triangle' : 'sine'
      oscillator.frequency.value = root * ratio
      const voice = context.createGain()
      voice.gain.value = index === 0 ? 0.6 : 0.3
      oscillator.connect(voice).connect(master)
      oscillator.start()
      return oscillator
    })
    void context.resume().catch(() => undefined)
    return () => {
      oscillators.forEach(oscillator => { try { oscillator.stop() } catch { /* already stopped */ } })
      void context.close().catch(() => undefined)
    }
  }, [ambient, blueprint])

  // Luna in this venue: local actions run against this room's world;
  // everything else goes through the shared Luna chat with the venue zone.
  const runLuna = async (rawText: string) => {
    const text = rawText.trim()
    if (!text || lunaBusy) return
    setLunaText('')
    const intent = parseLunaCommand(text)
    if (intent === 'interact') {
      const aimed = interactByHintRef.current?.(text) ?? false
      if (aimed) {
        setLunaReply('Done — I used that for you.')
      } else {
        // Named something Luna cannot reach here: say so instead of faking it.
        const named = /^(?:open|use|talk to|greet|sit on)\s+(.+)$/i.test(text.trim())
        setLunaReply(named ? 'I could not find that within reach here — walk a little closer and ask again.' : 'Done — I interacted with what is in reach here.')
        if (!named) interactRef.current?.()
      }
      return
    }
    if (intent === 'stay') {
      lunaModeRef.current = 'waiting'
      // Luna is one companion: persist the choice with the shared controller
      // so she is still waiting when you step back onto the street.
      onLunaFollowingChangeRef.current?.(false)
      setCompanionPresence(prev => (prev ? { ...prev, mode: 'waiting' } : prev))
      setLunaReply('I will wait here. Say “follow me” when you want me along.')
      return
    }
    if (intent === 'follow') {
      lunaModeRef.current = 'following'
      onLunaFollowingChangeRef.current?.(true)
      setCompanionPresence(prev => (prev ? { ...prev, mode: 'following' } : prev))
      setLunaReply('Right behind you.')
      return
    }
    if (intent === 'closer') {
      lunaComeCloserRef.current?.()
      setLunaReply('Here I am.')
      return
    }
    if (parseCompoundFollowUp(text) === 'interact') {
      interactRef.current?.()
      setLunaReply('Done — I interacted with what is in reach here.')
      return
    }
    if (intent === 'wardrobe') {
      try {
        const wardrobe = await api<{ items?: Array<{ name?: string }> }>('/api/wardrobe/browse', { method: 'POST' })
        const items = wardrobe?.items ?? []
        setLunaReply(items.length
          ? `Your top wardrobe items: ${items.slice(0, 5).map(item => item?.name ?? 'an item').join(', ')}.`
          : 'Your wardrobe is empty right now.')
      } catch {
        setLunaReply('I cannot reach your wardrobe right now.')
      }
      return
    }
    if (intent === 'help') {
      setLunaReply('Here I can follow or stay, come closer, use what is in reach (“open the door”, “talk to Juno”), take you to another destination, open the Studio editor, show your wardrobe, or answer questions about this place.')
      return
    }
    if (intent === 'status') {
      setLunaReply(`I am ${lunaModeRef.current === 'following' ? 'following you' : 'waiting here'} in ${findDestination(destinationId)?.name ?? 'this venue'}.`)
      return
    }
    if (intent === 'studio') {
      if (!onEdit) {
        setLunaReply('The Studio editor is not available for this venue visit.')
        return
      }
      setLunaReply('Opening the Studio editor for this venue.')
      onEdit()
      return
    }
    if (intent === 'navigate') {
      // Real travel through the same in-venue travel path as the Travel
      // panel — never a chat claim that she took you somewhere she did not.
      const target = parseLunaNavigation(text, DESTINATIONS)
      if (!target) {
        setLunaReply('I could not find that place in ORVYNE. Try a destination like the museum, the beach or the mall.')
        return
      }
      if (target.destinationId === destinationId) {
        setLunaReply(`You are already in ${target.label}.`)
        return
      }
      if (!onTravel) {
        setLunaReply(`I can see the way to ${target.label}, but travel is not available from this visit.`)
        return
      }
      const category = findDestination(target.destinationId)?.category
      if (!category) {
        setLunaReply('I could not find that place in ORVYNE.')
        return
      }
      setLunaReply(`Travelling to ${target.label} — follow me.`)
      onTravel(target.destinationId, category)
      return
    }
    setLunaBusy(true)
    try {
      const response = await askLuna(text)
      setLunaReply(response.reply)
    } catch {
      setLunaReply('I could not reach the Luna service just now — try again in a moment.')
    } finally {
      setLunaBusy(false)
    }
  }

  const submitLuna = (event: { preventDefault(): void }) => {
    event.preventDefault()
    void runLuna(lunaText)
  }

  const hold = (key: 'forward' | 'backward' | 'left' | 'right') => ({
    onPointerDown: (event: ReactPointerEvent) => { event.preventDefault(); inputRef.current[key] = true },
    onPointerUp: () => { inputRef.current[key] = false },
    onPointerLeave: () => { inputRef.current[key] = false },
  })

  if (!blueprint) {
    return (
      <div className="ory-venue" role="dialog" aria-label="Destination venue">
        <div className="ory-venue-empty">
          <h2>This destination has no explorable 3D venue yet</h2>
          <p>It is part of the discovery catalogue, but only venues with a real built environment can be entered. Nothing is simulated here.</p>
          <button type="button" className="ory-btn" onClick={onExit}>Back to Studio</button>
        </div>
      </div>
    )
  }

  return (
    <div ref={rootRef} className={`ory-venue${embedded ? ' ory-venue--embedded' : ''}`} role="dialog" aria-label={`${blueprint.name} venue`} data-venue-id={destinationId} data-custom-objects={customObjects.length} data-luna="present" data-embedded={embedded ? 'true' : undefined}>
      <div ref={mountRef} className="ory-venue-canvas" data-testid="venue-canvas" />
      <header className="ory-venue-head">
        <div>
          <p className="ory-eyebrow">Destination venue</p>
          <h2>{blueprint.name}</h2>
          <p className="ory-eyebrow" role="status" aria-label="Venue presence">
            {presence.connected
              ? `${presence.players.length + 1} visitor${presence.players.length === 0 ? '' : 's'} here`
              : 'Local visit'}
          </p>
        </div>
        <div className="ory-studio-row">
          {onTravel && (
            <button type="button" className="ory-btn ory-btn--ghost" aria-expanded={travelOpen} onClick={() => { setActivitiesOpen(false); setTravelOpen(value => !value) }}>
              {travelOpen ? 'Close travel' : 'Travel'}
            </button>
          )}
          {activities.length > 0 && (
            <button type="button" className="ory-btn ory-btn--ghost" aria-expanded={activitiesOpen} onClick={() => { setTravelOpen(false); setActivitiesOpen(value => !value) }}>
              Activities {activityProgress.completed}/{activityProgress.total}
            </button>
          )}
          <button type="button" className="ory-btn ory-btn--ghost" aria-pressed={ambient} onClick={() => setAmbient(value => !value)}>
            {ambient ? 'Ambience on' : 'Ambience off'}
          </button>
          {onEdit && <button type="button" className="ory-btn" onClick={onEdit}>Edit venue</button>}
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onExit}>Leave venue</button>
        </div>
      </header>
      {travelOpen && onTravel && (
        <section className="ory-venue-travel" aria-label="Travel to another destination">
          <div className="ory-studio-row">
            <strong>Travel from {currentDestination?.name ?? blueprint.name}</strong>
            <select aria-label="Filter destinations by category" value={travelCategory} onChange={event => setTravelCategory(event.target.value as DestinationCategory | 'all')}>
              <option value="all">All categories</option>
              {Object.entries(DESTINATION_CATEGORIES).map(([id, meta]) => <option key={id} value={id}>{meta.label}</option>)}
            </select>
          </div>
          <input
            aria-label="Search destinations"
            placeholder="Search destinations or activities"
            value={travelQuery}
            onChange={event => setTravelQuery(event.target.value)}
          />
          <ul className="ory-studio-list">
            {travelDestinations.map(destination => (
              <li key={destination.id}>
                <span>{destination.name} · {DESTINATION_CATEGORIES[destination.category].label}</span>
                <button
                  type="button"
                  className="ory-btn ory-btn--ghost"
                  onClick={() => { setTravelOpen(false); onTravel(destination.id, destination.category) }}
                >
                  Travel
                </button>
              </li>
            ))}
          </ul>
          {travelDestinations.length === 0 && <p className="ory-eyebrow">No other destinations in this category.</p>}
        </section>
      )}
      {activitiesOpen && (
        <section className="ory-venue-travel ory-venue-activities" aria-label="Destination activities">
          <div className="ory-studio-row">
            <strong>{blueprint.name} activities</strong>
            <span className="ory-eyebrow">{activityProgress.completed}/{activityProgress.total} complete</span>
          </div>
          <ul className="ory-studio-list">
            {activities.map(activity => {
              const done = isActivityComplete(completions, destinationId, activity.id)
              const running = activeActivity?.activityId === activity.id && activeActivity.status === 'active'
              return (
                <li key={activity.id}>
                  <div>
                    <strong>{activity.label}</strong>
                    <p className="ory-studio-muted">{ACTIVITY_MECHANICS[activity.mechanic].label} · {activity.goal} steps · {activity.xp} XP</p>
                    <p className="ory-studio-muted">{activity.description}</p>
                  </div>
                  <button
                    type="button"
                    className="ory-btn ory-btn--ghost"
                    disabled={done || running}
                    onClick={() => startActivity(activity)}
                  >
                    {done ? 'Completed' : running ? 'In progress' : 'Start'}
                  </button>
                </li>
              )
            })}
          </ul>
          <p className="ory-eyebrow">Walk to a glowing station and press E to take part.</p>
          {presence.players.length > 0 && (
            <p className="ory-eyebrow">Sharing this venue with {presence.players.map(player => player.displayName).join(', ')}</p>
          )}
        </section>
      )}
      <MallChat
        title="Venue chat"
        testId="venue-chat"
        emptyHint="Say hello, wave, or start a shared activity with this venue's visitors."
        style={{ left: 12, bottom: 96, width: 'min(320px, calc(100vw - 24px))' }}
        messages={presence.messages}
        activity={presence.activity}
        selfId={presence.selfId}
        activityError={presence.activityError}
        connected={presence.connected}
        onSendChat={presence.sendChat}
        onSendEmote={presence.sendEmote}
        onStartActivity={presence.startActivity}
        onJoinActivity={presence.joinActivity}
        onLeaveActivity={presence.leaveActivity}
        onFinishActivity={presence.finishActivity}
        onClearActivityError={presence.clearActivityError}
      />
      <p className="ory-venue-description">{blueprint.description}</p>
      {layoutLabel && <p className="ory-eyebrow" role="status" aria-label="Venue layout">{layoutLabel}</p>}
      {!ready && <p className="ory-eyebrow">Building the venue…</p>}
      <div className="ory-venue-hud" role="status" aria-label="Venue performance">{stats}</div>
      {prompt && <div className="ory-venue-prompt" role="status" aria-label="Interaction prompt">{prompt}</div>}
      {message && <div className="ory-venue-message" role="status" aria-label="Venue message">{message}</div>}
      {activeActivity?.status === 'active' && (() => {
        const activity = activities.find(entry => entry.id === activeActivity.activityId)
        if (!activity) return null
        const secondsLeft = remainingSeconds(activeActivity, performance.now())
        return (
          <section className="ory-venue-activity" role="status" aria-label="Active activity">
            <div className="ory-studio-row">
              <strong>{activity.label}</strong>
              <span className="ory-eyebrow">{ACTIVITY_MECHANICS[activity.mechanic].label} · {activity.xp} XP</span>
            </div>
            <div className="ory-venue-activity-bar" aria-label="Activity progress">
              <span style={{ width: `${activityPercent(activeActivity)}%` }} />
            </div>
            <p>{activeActivity.message}</p>
            {secondsLeft !== null && <p className="ory-eyebrow">Time left: {Math.ceil(secondsLeft)}s</p>}
            {activity.mechanic === 'skill' && (
              <div className="ory-venue-timing" aria-label="Timing bar">
                <span className="ory-venue-timing-zone" />
                <div ref={timingMarkerRef} className="ory-venue-timing-marker" />
              </div>
            )}
            <div className="ory-studio-row">
              <button type="button" className="ory-btn" onClick={() => activityActionRef.current?.()}>Act</button>
              <button
                type="button"
                className="ory-btn ory-btn--ghost"
                onClick={() => {
                  const next = cancelActivity(activeActivity)
                  activityStateRef.current = next
                  setActiveActivity(next)
                  setMessage(next.message)
                }}
              >
                Leave activity
              </button>
            </div>
          </section>
        )
      })()}
      <form onSubmit={submitLuna} aria-label="Ask Luna in this venue" style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
        <label htmlFor="venue-luna-input" className="ory-eyebrow">Luna</label>
        <input
          id="venue-luna-input"
          value={lunaText}
          onChange={event => setLunaText(event.target.value)}
          placeholder="Ask Luna — or say “interact” / “stay”"
          disabled={lunaBusy}
          style={{ flex: '1 1 220px', minWidth: 160, padding: '0.4rem 0.55rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}
        />
        <button type="submit" className="ory-btn ory-btn--ghost" disabled={lunaBusy || !lunaText.trim()}>{lunaBusy ? '…' : 'Ask'}</button>
        <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', flexBasis: '100%' }} aria-label="Quick Luna actions">
          <button type="button" className="ory-btn ory-btn--ghost" disabled={lunaBusy} onClick={() => void runLuna('interact')}>Interact</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={lunaBusy} onClick={() => void runLuna('stay')}>Stay here</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={lunaBusy} onClick={() => void runLuna('follow me')}>Follow me</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={lunaBusy} onClick={() => void runLuna('come closer')}>Come closer</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={lunaBusy} onClick={() => void runLuna('What is there to do here?')}>What's here?</button>
        </span>
        {lunaReply && <span role="status" aria-label="Luna reply" style={{ flexBasis: '100%', fontSize: '0.85rem', color: 'var(--ory-text)' }}>{lunaReply}</span>}
      </form>
      <div className="ory-venue-controls" aria-label="Touch controls">
        <button type="button" aria-label="Move forward" {...hold('forward')}>▲</button>
        <button type="button" aria-label="Move backward" {...hold('backward')}>▼</button>
        <button type="button" aria-label="Strafe left" {...hold('left')}>◀</button>
        <button type="button" aria-label="Strafe right" {...hold('right')}>▶</button>
        <button type="button" aria-label="Interact with nearby object" onClick={() => interactRef.current?.()}>E</button>
      </div>
    </div>
  )
}
