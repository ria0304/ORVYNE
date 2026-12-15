import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { applyLook, createPlayer, createVehicleState, emptyInput, stepPlayer, stepVehicle, type InputState, type VehicleState } from '../../lib/player'
import { createCarModel, type CarModel } from '../../lib/vehicleModel'
import { createAvatar, type AvatarEmote, type AvatarOutfitPiece, type AvatarPresence } from '../../lib/avatar'
import { surfaceAt, SURFACE_DUST_COLOR, type FootstepSurface } from './footsteps'
import { garmentKind } from '../../lib/garment'
import { createEnvironment } from '../../lib/environment'
import { InputController } from './inputController'
import type { AvatarProps } from '../avatar/types'
import type { HomeFurnitureItem, Look } from '../state/types'
import { buildLuna, buildWorld, type LunaAppearanceSpec, type SeatSpot } from './scene'
import { PetFollower, rebuildPlacedFurniture } from './entities'
import { AmbientFx } from './ambientFx'
import { cruiserAutopilotInput } from '../../lib/cruiserAutopilot'
import { clockState, daylightFor } from './laneClock'
import { trendForDay } from './trend'
import { LaneNpcLayer, finaleWindow } from './laneNpcs'
import { RemotePlayerLayer } from './remotePlayers'
import { AmbientTrafficLayer } from './traffic'
import { applyHomeAppearance } from './homeAppearance'
import { WaypointBeacon } from './waypointBeacon'
import type { PresencePlayer } from '../../lib/presence'
import { lineAt, segmentAt } from './npcSchedule'
import { lookAngles } from './characterLife'
import { CameraController } from './cameraController'
import { exposureForDaylight, resolveQuality, type EffectiveTier, type ResolvedQuality } from './quality'
import { RenderPipeline } from './rendererPipeline'
import { backdropVisible, facadeVisible, lodRanges } from './lod'
import { platformGroundAt } from './platforms'
import { DebugOverlay } from './DebugOverlay'
import { TouchControls } from './TouchControls'
import { cullTinyPropShadows, loadHdriEnvironment } from './renderSetup'
import {
  CITY_BOUNDS, DESTINATION_SITES, DOOR_GAP, VENUE_DISPOSE_RADIUS, VENUE_PREFETCH_RADIUS,
  isInsideVenueRoom, localToWorld, siteForDestination, siteNearEntrance,
  unionBounds, venuePlacement, venueWorldBounds, worldToLocal, yawFacing, type DestinationSite,
} from './destinations'
import { buildVenueScene, getVenueBlueprint, venueEntryYaw, type VenueBuild } from '../../lib/venues3d'
import { VenueLifeLayer } from './venueLife'
import { savedVenueStates, venueInteractionRequest } from './venueObjects'
import { interactWorldObject, listWorldObjects } from '../net/worldObjectsApi'
import type { KeyBindings, ResumePlace } from '../settings'

const DEFAULT_BINDINGS: KeyBindings = {
  forward: 'w', back: 's', left: 'a', right: 'd',
  jump: ' ', sprint: 'shift', crouch: 'c',
  photo: 'p', firstPerson: 'v', autopilot: 't', resetLook: 'r',
}
import {
  captureWorldSnapshot, compareWorldSnapshots, totalTransitionMs, transitionTiming,
  type WorldSnapshot,
} from '../../lib/worldTransition'

interface ActiveVenueState {
  site: DestinationSite
  build: VenueBuild
  /** Blueprint footprint, for zone tests without a lookup per frame. */
  size: { width: number; depth: number; height: number }
  colliders: ReturnType<typeof buildVenueScene>['colliders']
  seats: SeatSpot[]
  life: VenueLifeLayer
  returnSpot: { x: number; z: number; yaw: number }
}

/** A short guided walk through a doorway (E at a door): centre-line points
 *  the player glides along at walking pace while input is suspended. */
interface GuidedMove {
  points: { x: number; z: number }[]
  segment: number
  t: number
}


export type { LaneTimeInfo, NearTarget, NpcNear, PlaceInfo, VenueNearInfo } from './worldTypes'
import type { LaneTimeInfo, NearTarget, NpcNear, PlaceInfo, VenueNearInfo } from './worldTypes'
interface Props {
  avatar: AvatarProps
  look: Look | null
  paused: boolean
  onNear: (target: NearTarget) => void
  onInteract: (target: NearTarget) => void
  onPosition: (x: number, z: number, yaw: number, pitch: number) => void
  onClock?: (info: LaneTimeInfo) => void
  onNpcNear?: (near: NpcNear | null) => void
  onTalkNpc?: () => void
  /** Label for the seat prompt ("Sit · Sofa" / "Stand up"), or null. */
  onSeatPrompt?: (label: string | null) => void
  /** Player walked head-on into something solid. */
  onBump?: () => void
  /** Increment to toggle sitting on the nearest seat (HUD pill / touch E). */
  seatToggle?: number
  /** Increment to enter/exit the Lane car (HUD pill / touch E). */
  carToggle?: number
  /** Resolved graphics tier (Pack 2, F2.5); defaults to auto→medium. */
  quality?: ResolvedQuality
  /** Fired when the perf governor steps the effective tier down. */
  onQualityEffective?: (tier: EffectiveTier) => void
  /**
   * Pack 2 living screens: 'play' uses the follow camera + input;
   * title/avatar/arrive keep the same renderer mounted with cinematic
   * cameras (the world never unmounts).
   */
  mode?: 'play' | 'title' | 'avatar' | 'arrive' | 'reveal' | 'fitting'
  /** Photo-mode focal length as vertical FOV (Pack 4); default 55. */
  photoFov?: number
  /** Increment to toggle photo mode from React UI (HUD exit button). */
  photoToggle?: number
  /** Fired when the camera mode changes (follow / first-person / photo). */
  onCameraMode?: (mode: 'follow' | 'first' | 'photo') => void
  /** Pack 4 emote request from the radial wheel; nonce increments per trigger. */
  emoteRequest?: { emote: Exclude<AvatarEmote, 'none'>; nonce: number } | null
  /** Fired on each footfall with the surface underfoot (audio footsteps). */
  onFootstep?: (surface: FootstepSurface) => void
  /** Pack 6 placed furniture (plan coords) rendered inside the house. */
  furniture?: HomeFurnitureItem[]
  /** Pack 6 zone wall colours keyed living/bedroom/kitchen/bath. */
  wallPaint?: Record<string, string>
  /** Pack 6 floor style: wood | tile | carpet. */
  floorStyle?: string
  /** Pack 6 lighting preset: warm | bright | romantic | studio. */
  lightingPreset?: string
  /** Pack 6: a room functions as a studio → photo mode gets a fill light. */
  photoStudio?: boolean
  /** Pack 8 Luna appearance (dress-Luna + drone upgrade from the Luna drawer). */
  lunaAppearance?: LunaAppearanceSpec
  /** Pack 10 adopted pet following at the player's shoulder (ground level). */
  pet?: { species: string; name: string; coat_color?: string; accessory?: string } | null
  /** Waypoint for driving autopilot (T key while driving). */
  waypoint?: { x: number; z: number } | null
  onDrivingChange?: (driving: boolean) => void
  /** Pack 11 settings: base FOV, look sensitivity, interact remap, southpaw pads. */
  baseFov?: number
  lookSensitivity?: number
  interactKey?: string
  /** R2 E1 full key remap (movement + actions); arrows stay as aliases. */
  keyBindings?: KeyBindings
  southpaw?: boolean
  /** Pack 11 resume/fast-travel teleport request. */
  teleportRequest?: { x: number; z: number; yaw: number; nonce: number } | null
  /** Restore the Lane car / driving state on world mount (resume). */
  resumeVehicle?: { driving: boolean; x: number; z: number; yaw: number } | null
  /** Restore the Lane clock (world day/time) on world mount (resume). */
  resumeClockSeconds?: number | null
  /** Restore the last camera mode on mount (photo falls back to follow). */
  resumeCameraMode?: 'follow' | 'first' | 'photo' | null
  /** Restore vertical look angle on mount. */
  resumePitch?: number | null
  /** Restore sitting on the nearest seat to this position. */
  resumeSeat?: { x: number; z: number } | null
  /** Priority 1: resume inside a streamed destination cell (exact spot + street return). */
  resumePlace?: ResumePlace | null
  /**
   * Priority 1: portal-travel to a destination interior (map "Visit").
   * From the streets the door\'s own return spot is used; from inside
   * another venue the original street return spot is kept.
   */
  travelRequest?: { destinationId: string; nonce: number } | null
  /** Fired when entering/leaving a streamed destination (null on the streets). */
  onPlace?: (info: PlaceInfo | null) => void
  /** Plain-language notice for the player (e.g. a venue with no interior yet). */
  onNotice?: (message: string) => void
  /** Nearest destination door / venue interactive in reach, or null. */
  onVenueNear?: (info: VenueNearInfo | null) => void
  /** A venue interactive was used (service doors open drawers in the shell). */
  onVenueInteract?: (info: VenueNearInfo) => void
  /** Broadcast a shared venue-object state change to peers in the same place. */
  onVenueObjectChange?: (objectKey: string, kind: string, state: Record<string, string | number | boolean | null>) => void
  /** Latest peer venue-object states keyed by object key (nonce fires once). */
  remoteObjects?: Record<string, { state: Record<string, string | number | boolean | null>; userId: string; nonce: number }>
  /** Increment to use the nearest destination door / venue interactive (HUD/touch E). */
  venueToggle?: number
  /** Reports the seat the player sits on (or null when standing). */
  onSeatChange?: (seat: { x: number; z: number; label: string } | null) => void
  /** Reports the car's parked position and whether the player is driving. */
  onVehicleChange?: (state: { driving: boolean; x: number; z: number; yaw: number }) => void
  /** Colour-vision simulation mode for the canvas (accessibility). */
  colourBlind?: 'none' | 'protan' | 'deutan' | 'tritan'
  /** Priority 4: remote visitors/neighbours from the presence socket. */
  remotePlayers?: PresencePlayer[]
  /** Remote emote events keyed by user id (nonce fires each rig once). */
  remoteEmotes?: Record<string, { emote: string; nonce: number }>
}

function outfitPieces(look: Look | null): AvatarOutfitPiece[] {
  if (!look) return []
  return look.items.map(item => ({
    kind: garmentKind(item.category),
    slot: item.slot,
    color: item.color,
    name: item.name,
    fabric: item.fabric,
    easeMetres: item.ease,
    image_url: item.image_url,
    asset_url: item.asset_url,
  }))
}

export function WorldCanvas({ avatar, look, paused, onNear, onInteract, onPosition, onClock, onNpcNear, onTalkNpc, onSeatPrompt, onBump, seatToggle = 0, carToggle = 0, quality, onQualityEffective, mode = 'play', photoFov = 55, photoToggle = 0, onCameraMode, emoteRequest = null, onFootstep, furniture = [], wallPaint, floorStyle, lightingPreset, photoStudio = false, lunaAppearance, pet = null, waypoint = null, onDrivingChange, baseFov = 58, lookSensitivity = 1, interactKey = 'e', keyBindings, southpaw = false, teleportRequest = null, resumeVehicle = null, resumeClockSeconds = null, resumeCameraMode = null, resumePitch = null, resumeSeat = null, resumePlace = null, travelRequest = null, onPlace, onNotice, onVenueNear, onVenueInteract, onVenueObjectChange, remoteObjects = {}, venueToggle = 0, onSeatChange, onVehicleChange, colourBlind = 'none', remotePlayers = [], remoteEmotes = {} }: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const fpsRef = useRef<HTMLSpanElement>(null)
  const debugRef = useRef<HTMLSpanElement>(null)
  const pausedRef = useRef(paused)
  const onNearRef = useRef(onNear)
  const onInteractRef = useRef(onInteract)
  const onPositionRef = useRef(onPosition)
  const onClockRef = useRef(onClock)
  const onNpcNearRef = useRef(onNpcNear)
  const onTalkNpcRef = useRef(onTalkNpc)
  const onSeatPromptRef = useRef(onSeatPrompt)
  const onSeatChangeRef = useRef(onSeatChange)
  const onBumpRef = useRef(onBump)
  const qualityRef = useRef<ResolvedQuality>(quality ?? resolveQuality('auto', 1, false))
  const onQualityEffectiveRef = useRef(onQualityEffective)
  const modeRef = useRef(mode)
  const photoFovRef = useRef(photoFov)
  const onCameraModeRef = useRef(onCameraMode)
  const photoActionRef = useRef<(() => void) | null>(null)
  const photoToggleSeenRef = useRef(photoToggle)
  const emoteActionRef = useRef<((emote: Exclude<AvatarEmote, 'none'>) => void) | null>(null)
  const emoteSeenRef = useRef(0)
  const onFootstepRef = useRef(onFootstep)
  const furnitureRef = useRef<HomeFurnitureItem[]>(furniture)
  const furnitureRebuildRef = useRef<(() => void) | null>(null)
  const lunaAppearanceRef = useRef(lunaAppearance)
  const lunaRebuildRef = useRef<(() => void) | null>(null)
  const petRef = useRef(pet)
  const petRebuildRef = useRef<(() => void) | null>(null)
  const waypointRef = useRef(waypoint)
  const onDrivingChangeRef = useRef(onDrivingChange)
  const resumeVehicleRef = useRef(resumeVehicle)
  const resumeClockRef = useRef(resumeClockSeconds)
  const onVehicleChangeRef = useRef(onVehicleChange)
  const baseFovRef = useRef(baseFov)
  const sensitivityRef = useRef(lookSensitivity)
  const interactKeyRef = useRef(interactKey)
  const keyBindingsRef = useRef(keyBindings ?? DEFAULT_BINDINGS)
  const southpawRef = useRef(southpaw)
  const remotePlayersRef = useRef<PresencePlayer[]>(remotePlayers)
  const remoteEmotesRef = useRef(remoteEmotes)
  const remoteObjectsRef = useRef(remoteObjects)
  const onVenueObjectChangeRef = useRef(onVenueObjectChange)
  const resumePlaceRef = useRef(resumePlace)
  const onPlaceRef = useRef(onPlace)
  const lookRef = useRef(look)
  const onVenueNearRef = useRef(onVenueNear)
  const onVenueInteractRef = useRef(onVenueInteract)
  const onNoticeRef = useRef(onNotice)
  const travelActionRef = useRef<((destinationId: string) => void) | null>(null)
  const travelSeenRef = useRef(0)
  const venueActionRef = useRef<(() => void) | null>(null)
  const venueToggleSeenRef = useRef(venueToggle)
  const [portalFade, setPortalFade] = useState(false)
  const teleportActionRef = useRef<((x: number, z: number, yaw: number) => void) | null>(null)
  const teleportSeenRef = useRef(0)
  const seekRef = useRef<((seconds: number) => void) | null>(null)
  const [debugOn, setDebugOn] = useState(() =>
    typeof globalThis.location !== 'undefined' && new URLSearchParams(globalThis.location.search).has('debug'))
  const seatActionRef = useRef<(() => void) | null>(null)
  const seatToggleSeenRef = useRef(seatToggle)
  const carActionRef = useRef<(() => void) | null>(null)
  const carToggleSeenRef = useRef(carToggle)
  const interactionRef = useRef<NearTarget>(null)
  const npcNearRef = useRef<string | null>(null)
  const avatarRef = useRef<AvatarPresence | null>(null)
  const layoutRef = useRef<ReturnType<typeof buildWorld> | null>(null)
  const inputRef = useRef<InputState | null>(null)
  const inputControllerRef = useRef<InputController | null>(null)
  pausedRef.current = paused
  onNearRef.current = onNear
  onInteractRef.current = onInteract
  onPositionRef.current = onPosition
  onClockRef.current = onClock
  onNpcNearRef.current = onNpcNear
  onTalkNpcRef.current = onTalkNpc
  onSeatPromptRef.current = onSeatPrompt
  onSeatChangeRef.current = onSeatChange
  onBumpRef.current = onBump
  qualityRef.current = quality ?? qualityRef.current
  onQualityEffectiveRef.current = onQualityEffective
  modeRef.current = mode
  photoFovRef.current = photoFov
  onCameraModeRef.current = onCameraMode
  onFootstepRef.current = onFootstep
  furnitureRef.current = furniture
  lunaAppearanceRef.current = lunaAppearance
  petRef.current = pet
  waypointRef.current = waypoint
  onDrivingChangeRef.current = onDrivingChange
  resumeVehicleRef.current = resumeVehicle
  resumeClockRef.current = resumeClockSeconds
  resumePlaceRef.current = resumePlace
  onPlaceRef.current = onPlace
  lookRef.current = look
  onVenueNearRef.current = onVenueNear
  onVenueInteractRef.current = onVenueInteract
  onNoticeRef.current = onNotice
  onVehicleChangeRef.current = onVehicleChange
  baseFovRef.current = baseFov
  sensitivityRef.current = lookSensitivity
  interactKeyRef.current = interactKey
  keyBindingsRef.current = keyBindings ?? DEFAULT_BINDINGS
  southpawRef.current = southpaw
  remotePlayersRef.current = remotePlayers
  remoteEmotesRef.current = remoteEmotes
  remoteObjectsRef.current = remoteObjects
  onVenueObjectChangeRef.current = onVenueObjectChange

  useEffect(() => {
    if (seatToggleSeenRef.current === seatToggle) return
    seatToggleSeenRef.current = seatToggle
    seatActionRef.current?.()
  }, [seatToggle])

  useEffect(() => {
    if (!teleportRequest || teleportSeenRef.current === teleportRequest.nonce) return
    teleportSeenRef.current = teleportRequest.nonce
    teleportActionRef.current?.(teleportRequest.x, teleportRequest.z, teleportRequest.yaw)
  }, [teleportRequest])

  useEffect(() => {
    if (photoToggleSeenRef.current === photoToggle) return
    photoToggleSeenRef.current = photoToggle
    photoActionRef.current?.()
  }, [photoToggle])

  useEffect(() => {
    furnitureRebuildRef.current?.()
  }, [furniture])

  useEffect(() => {
    lunaRebuildRef.current?.()
  }, [lunaAppearance])

  useEffect(() => {
    petRebuildRef.current?.()
  }, [pet])

  useEffect(() => {
    if (!emoteRequest || emoteSeenRef.current === emoteRequest.nonce) return
    emoteSeenRef.current = emoteRequest.nonce
    emoteActionRef.current?.(emoteRequest.emote)
  }, [emoteRequest])

  useEffect(() => {
    if (carToggleSeenRef.current === carToggle) return
    carToggleSeenRef.current = carToggle
    carActionRef.current?.()
  }, [carToggle])

  useEffect(() => {
    if (!travelRequest || travelSeenRef.current === travelRequest.nonce) return
    travelSeenRef.current = travelRequest.nonce
    travelActionRef.current?.(travelRequest.destinationId)
  }, [travelRequest])

  useEffect(() => {
    if (venueToggleSeenRef.current === venueToggle) return
    venueToggleSeenRef.current = venueToggle
    venueActionRef.current?.()
  }, [venueToggle])

  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    const scene = new THREE.Scene()
    const layout = buildWorld(scene)
    layoutRef.current = layout
    // Perf: tiny props (<0.35m) do not cast shadows (renderSetup.ts).
    cullTinyPropShadows(scene)
    // Day/night sky, sun/moon and rain from the tested environment module.
    const environment = createEnvironment()
    scene.add(environment.group)
    const npcLayer = new LaneNpcLayer(clockState(0).hour)
    // R2 D8: neighbour weather comments ride the same Luna line as notices.
    npcLayer.onWeatherComment = (name, line) => onNoticeRef.current?.(`${name}: “${line}”`)
    scene.add(npcLayer.group)
    // Priority 4: remote visitors (presence socket) as rigged avatars.
    const remoteLayer = new RemotePlayerLayer()
    scene.add(remoteLayer.group)
    const trafficLayer = new AmbientTrafficLayer()
    scene.add(trafficLayer.group)
    let lastRemoteSync: PresencePlayer[] | null = null
    const camera = new THREE.PerspectiveCamera(58, 1, 0.1, 320)
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: true })
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2))
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.5
    host.appendChild(renderer.domElement)
    // Pack 2 graphics tiers: composer behind direct-render fallback.
    renderer.info.autoReset = false // debug overlay accumulates all composer passes per frame
    const pipeline = new RenderPipeline(renderer, scene, camera, tier => onQualityEffectiveRef.current?.(tier))
    pipeline.resize(Math.max(1, host.clientWidth), Math.max(1, host.clientHeight))
    pipeline.applyTier(qualityRef.current)

    // Pack 2b (R2 C3): licensed HDRI as image-based lighting when a valid
    // pack provides one; the shipped empty manifest keeps the procedural sky.
    let hdriTarget: THREE.WebGLRenderTarget | null = null
    void loadHdriEnvironment(scene, renderer).then(target => { hdriTarget = target })

    const player = createPlayer(layout.spawn)
    if (Number.isFinite(resumePitch)) player.pitch = Math.max(-1.2, Math.min(1.2, resumePitch as number))
    ;(globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer = player
    // Debug hooks (R2 A2 perf breakdowns; same pattern as __oryPlayer).
    ;(globalThis as unknown as { __oryScene?: THREE.Scene }).__oryScene = scene
    ;(globalThis as unknown as { __oryCamera?: THREE.Camera }).__oryCamera = camera
    ;(globalThis as unknown as { __oryTHREE?: typeof THREE }).__oryTHREE = THREE
    const avatarPresence = createAvatar(avatar, outfitPieces(look))
    avatarRef.current = avatarPresence
    scene.add(avatarPresence.mesh)
    let luna = buildLuna(lunaAppearanceRef.current)
    luna.group.position.set(1.2, 1.4, 8)
    luna.group.scale.setScalar(0.62)
    scene.add(luna.group)
    lunaRebuildRef.current = () => {
      const previous = luna
      scene.remove(previous.group)
      luna = buildLuna(lunaAppearanceRef.current)
      luna.group.position.copy(previous.group.position)
      luna.group.scale.copy(previous.group.scale)
      scene.add(luna.group)
    }

    // Pack 6 placed furniture: rebuilt when the build state changes, with
    // a grow-in animation per piece (construction reveal, scaled by age).
    const furnitureGroup = new THREE.Group()
    furnitureGroup.name = 'placed-furniture'
    scene.add(furnitureGroup)
    const furnitureBorn = new Map<string, number>()
    let furnitureClock = 0
    const rebuildFurniture = () =>
      rebuildPlacedFurniture(furnitureGroup, furnitureRef.current, layout.colliders, furnitureBorn, furnitureClock)
    furnitureRebuildRef.current = rebuildFurniture
    rebuildFurniture()

    // Pack 10 pet follower (entities.ts): rebuilds on appearance change.
    const petFollower = new PetFollower(scene)
    petRebuildRef.current = () => petFollower.rebuild(petRef.current)
    petFollower.rebuild(petRef.current)

    // Continuous world zones: the city streets always stand; the nearest
    // venue interior is built in place at its real lot on approach and its
    // colliders/bounds UNION with the street's, so the player walks through
    // the real door gap with position/yaw/pitch/camera untouched (no
    // teleport, no fade, no hidden city). `activeVenue` = the built room;
    // `playerInsideVenue` = the player's zone (presence scope follows it).
    // The player, avatar, Luna, pet and car objects never rebuild.
    let activeVenue: ActiveVenueState | null = null
    let playerInsideVenue = false
    let guidedMove: GuidedMove | null = null
    // Bumped on every build/dispose so a slow `/api/world/objects` load can
    // never apply one venue's saved lights to a different venue.
    let venueLoadSeq = 0
    let currentColliders: typeof layout.colliders = layout.colliders
    let currentBounds: { minX: number; maxX: number; minZ: number; maxZ: number } = CITY_BOUNDS
    // Vehicles may not drive through destination doorways: invisible
    // blockers span each facade gap for the car only (walking is unaffected).
    const doorVehicleBlockers = DESTINATION_SITES.map(site => {
      const along = Math.abs(site.outward.x) > 0.5 ? { x: 0, z: 1 } : { x: 1, z: 0 }
      const half = DOOR_GAP / 2
      return {
        ax: site.entrance.x - along.x * half, az: site.entrance.z - along.z * half,
        bx: site.entrance.x + along.x * half, bz: site.entrance.z + along.z * half, r: 0.16,
      }
    })
    let vehicleColliders: typeof layout.colliders = layout.colliders
    const refreshWorldCollision = () => {
      currentColliders = activeVenue ? [...layout.colliders, ...activeVenue.colliders] : layout.colliders
      currentBounds = activeVenue
        ? unionBounds(CITY_BOUNDS, venueWorldBounds(activeVenue.site, activeVenue.size))
        : CITY_BOUNDS
      vehicleColliders = [...currentColliders, ...doorVehicleBlockers]
    }
    const interactiveState = new Map<string, Record<string, unknown>>()
    // Highest peer nonce already applied per object key, so a peer's change is
    // applied exactly once and never re-fires on later frames.
    const remoteObjectNonce = new Map<string, number>()
    let venueNearInfo: VenueNearInfo | null = null
    let streetSiteNear: DestinationSite | null = null
    let lastVenueNearKey: string | null = null
    let transitioning = false
    const reportVenueNear = (info: VenueNearInfo | null) => {
      venueNearInfo = info
      const key = info ? `${info.destinationId}:${info.key}` : null
      if (key !== lastVenueNearKey) {
        lastVenueNearKey = key
        onVenueNearRef.current?.(info)
      }
    }
    const snapFollowers = () => {
      const up = new THREE.Vector3(0, 1, 0)
      const lunaOffset = new THREE.Vector3(0.95, 1.45, -0.25).applyAxisAngle(up, player.yaw)
      luna.group.position.set(player.position.x + lunaOffset.x, lunaOffset.y, player.position.z + lunaOffset.z)
      const petOffset = new THREE.Vector3(-0.85, 0, 0.55).applyAxisAngle(up, player.yaw)
      petFollower.group.position.set(player.position.x + petOffset.x, 0, player.position.z + petOffset.z)
    }
    // Companions start in formation with the player, not at their build-time
    // defaults, so the first doorway transition has a valid formation to keep.
    snapFollowers()

    // Pack 6 studio photo light (only meaningful in photo mode, Pack 6 F6.3).
    const studioLight = new THREE.PointLight(0xffffff, 0, 9, 1.6)
    scene.add(studioLight)

    // Ambient particles (footstep dust + seasonal fall) extracted in Pack 11.
    const ambientFx = new AmbientFx(scene)
    let lastTrendWeek = -1
    let lastLeafSeason = ''
    let nextFlashAt = 20
    let flashUntil = -1

    const input = emptyInput()
    inputRef.current = input
    // Sitting: E (via the HUD toggle signal) sits on the nearest seat;
    // any movement input stands back up.
    let sittingSeat: SeatSpot | null = null
    let seatNear: SeatSpot | null = null
    let lastSeatPrompt: string | null = null
    const sitDown = (seat: SeatSpot) => {
      sittingSeat = seat
      player.position.set(seat.x, 0, seat.z)
      player.yaw = seat.yaw
      player.pitch = 0
    }
    const standUp = () => {
      if (!sittingSeat) return
      const seat = sittingSeat
      sittingSeat = null
      player.position.x = seat.x - Math.sin(seat.yaw) * 0.65
      player.position.z = seat.z - Math.cos(seat.yaw) * 0.65
      player.yaw = seat.yaw
    }
    const reportSeat = () => onSeatChangeRef.current?.(
      sittingSeat ? { x: sittingSeat.x, z: sittingSeat.z, label: sittingSeat.label } : null,
    )
    // Resume sitting on the nearest seat to where the player left off.
    // (Inside a streamed venue the place resume below owns the spot.)
    if (!resumePlaceRef.current && resumeSeat && Number.isFinite(resumeSeat.x) && Number.isFinite(resumeSeat.z)) {
      let bestSeat: SeatSpot | null = null
      let bestSeatDistance = 1.6
      for (const seat of layout.seats) {
        const distance = Math.hypot(seat.x - resumeSeat.x, seat.z - resumeSeat.z)
        if (distance < bestSeatDistance) { bestSeat = seat; bestSeatDistance = distance }
      }
      if (bestSeat) sitDown(bestSeat)
    }
    reportSeat()
    seatActionRef.current = () => {
      if (sittingSeat) standUp()
      else if (seatNear) sitDown(seatNear)
      reportSeat()
    }
    carActionRef.current = () => {
      driving = !driving
      if (driving) standUp()
    }
    const nearestSeat = (): SeatSpot | null => {
      let best: SeatSpot | null = null
      let bestDist = 2.3
      for (const seat of layout.seats) {
        const d = Math.hypot(player.position.x - seat.x, player.position.z - seat.z)
        if (d < bestDist) { best = seat; bestDist = d }
      }
      if (activeVenue) {
        for (const seat of activeVenue.seats) {
          const d = Math.hypot(player.position.x - seat.x, player.position.z - seat.z)
          if (d < bestDist) { best = seat; bestDist = d }
        }
      }
      return best
    }
    // The Lane car: parked on the east side of the street, enterable with E.
    // Driving reuses the tested stepVehicle integrator (colliders + bounds);
    // the avatar hides inside while the car model follows the player state.
    const car: CarModel = createCarModel(0x7a2e3f)
    car.group.position.copy(layout.car)
    scene.add(car.group)
    const vehicle: VehicleState = createVehicleState()
    const vehicleScratch = new THREE.Vector3()
    let driving = false
    let carNear = false
    let autopilotOn = false
    let carParkX = layout.car.x
    let carParkZ = layout.car.z
    let carParkYaw = 0
    const reportVehicle = () => onVehicleChangeRef.current?.({
      driving,
      x: driving ? player.position.x : carParkX,
      z: driving ? player.position.z : carParkZ,
      yaw: driving ? player.yaw : carParkYaw,
    })
    // Restore the car + driving state on reload/resume, so a parked car stays
    // where the player left it and a driving session picks up mid-street.
    const resume = resumeVehicleRef.current
    if (resume && [resume.x, resume.z, resume.yaw].every(Number.isFinite)) {
      carParkX = resume.x
      carParkZ = resume.z
      carParkYaw = resume.yaw
      car.group.position.set(carParkX, 0, carParkZ)
      car.group.rotation.y = carParkYaw
      if (resume.driving) {
        driving = true
        player.position.set(carParkX, 0, carParkZ)
        player.yaw = carParkYaw
        player.pitch = 0
        avatarPresence.mesh.visible = false
        onDrivingChangeRef.current?.(true)
      }
    }
    reportVehicle()
    /**
     * Capture the state that must survive a streamed-cell swap. The player's
     * position/facing intentionally changes when walking through a door, but
     * the car, companions, Lane clock, camera mode, look pitch and seat state
     * belong to the player, not the cell.
     */
    const captureTransitionState = (destinationId: string | null): WorldSnapshot => captureWorldSnapshot({
      destinationId,
      player: { x: player.position.x, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
      cameraMode: cam.mode,
      vehicle: {
        driving,
        x: driving ? player.position.x : carParkX,
        z: driving ? player.position.z : carParkZ,
        yaw: driving ? player.yaw : carParkYaw,
      },
      companions: {
        luna: { x: luna.group.position.x, z: luna.group.position.z },
        pet: { x: petFollower.group.position.x, z: petFollower.group.position.z },
      },
      clockSeconds: elapsed,
      seatedAt: sittingSeat ? { x: sittingSeat.x, z: sittingSeat.z } : null,
    })
    /**
     * Verify continuity after the swap and publish it for the HUD and browser
     * tests. A dropped field is a real bug: the car/companion/clock/camera
     * should never reset just because the interior streamed in.
     */
    const recordTransition = (from: WorldSnapshot, to: WorldSnapshot): void => {
      const check = compareWorldSnapshots(from, to)
      const record = { from, to, ...check, at: performance.now() }
      ;(globalThis as unknown as { __oryTransition?: typeof record }).__oryTransition = record
      if (!check.continuous && import.meta.env.DEV) {
        console.warn('[ORVYNE] transition dropped world state:', check.lost.join(', '))
      }
    }
    const publishPlace = (destinationId: string | null): void => {
      if (import.meta.env.DEV) {
        ;(globalThis as unknown as { __oryPlace?: string | null }).__oryPlace = destinationId
      }
    }
    publishPlace(resumePlaceRef.current?.destinationId ?? null)
    /** Park the car wherever it stands and step out (shared by E and portal entry). */
    const parkCar = () => {
      driving = false
      autopilotOn = false
      onDrivingChangeRef.current?.(false)
      vehicle.speed = 0
      carParkX = player.position.x
      carParkZ = player.position.z
      carParkYaw = player.yaw
      car.group.position.set(carParkX, 0, carParkZ)
      car.group.rotation.y = carParkYaw
      // Step out to the right of the car.
      player.position.x = carParkX + Math.cos(carParkYaw) * 1.9
      player.position.z = carParkZ - Math.sin(carParkYaw) * 1.9
      avatarPresence.mesh.visible = true
      reportVehicle()
    }
    const toggleCar = () => {
      if (driving) {
        parkCar()
      } else if (carNear) {
        sittingSeat = null
        reportSeat()
        driving = true
        onDrivingChangeRef.current?.(true)
        player.position.set(carParkX, 0, carParkZ)
        player.yaw = carParkYaw
        player.pitch = 0
        avatarPresence.mesh.visible = false
      }
      reportVehicle()
    }
    carActionRef.current = toggleCar

    // Continuous city transitions: the nearest venue interior is built in
    // place at its real lot on approach (the street never hides), its
    // colliders/bounds union with the street's, and the player simply walks
    // through the aligned door gaps — facade gap → lobby → venue entrance
    // gap — with position/yaw/pitch/camera and companions untouched. Zone
    // (presence scope, HUD place) flips when the player crosses the venue
    // front-wall plane. Portal travel (Map "Visit") and resume still
    // teleport, because those are explicit fast-travel, not walking.
    const setPlayerInside = (inside: boolean) => {
      if (!activeVenue || playerInsideVenue === inside) return
      playerInsideVenue = inside
      if (inside) {
        publishPlace(activeVenue.site.destinationId)
        onPlaceRef.current?.({
          destinationId: activeVenue.site.destinationId,
          name: activeVenue.site.name,
          category: activeVenue.site.category,
          returnSpot: activeVenue.returnSpot,
        })
      } else {
        publishPlace(null)
        onPlaceRef.current?.(null)
      }
    }
    const evaluateVenueZone = () => {
      if (!activeVenue) return
      setPlayerInside(isInsideVenueRoom(activeVenue.site, activeVenue.size, player.position))
    }
    const disposeBuiltVenue = () => {
      if (!activeVenue) return
      venueLoadSeq += 1
      const portal = layout.districtPortals.get(activeVenue.site.destinationId)
      if (portal) portal.visible = true
      activeVenue.life.dispose(scene)
      activeVenue.build.dispose()
      scene.remove(activeVenue.build.group)
      activeVenue = null
      playerInsideVenue = false
      refreshWorldCollision()
    }
    /** Build one venue at its lot (no player move, no place publish). */
    const buildVenueAtSite = (
      site: DestinationSite,
      opts: { returnSpot?: { x: number; z: number; yaw: number } } = {},
    ): boolean => {
      const blueprint = getVenueBlueprint(site.destinationId)
      if (!blueprint) {
        // R2 B2 honesty: never silently swallow a door with no interior.
        onNoticeRef.current?.(`${site.name} isn't open just yet — that interior hasn't reached this build of the Lane.`)
        return false
      }
      const loadSeq = ++venueLoadSeq
      remoteObjectNonce.clear()
      const size = blueprint.size
      const placement = venuePlacement(site, size)
      const build = buildVenueScene(blueprint)
      build.group.position.set(placement.x, placement.y, placement.z)
      build.group.rotation.y = placement.yaw
      scene.add(build.group)
      const toWorld = (x: number, z: number) => localToWorld(site, size, { x, z })
      const collidersWorld = build.colliders.map(c => {
        const a = toWorld(c.ax, c.az)
        const b = toWorld(c.bx, c.bz)
        return { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: c.r }
      })
      const venueSeats: SeatSpot[] = build.interactives
        .filter(handle => handle.kind === 'bench' || handle.kind === 'furniture')
        .map(handle => {
          const world = toWorld(handle.object.position.x, handle.object.position.z)
          return {
            id: handle.key,
            label: handle.label,
            x: world.x,
            z: world.z,
            yaw: placement.yaw + yawFacing({ x: -handle.object.position.x, z: -handle.object.position.z }),
            surfaceY: 0.5,
          }
        })
      for (const handle of build.interactives) {
        const saved = interactiveState.get(handle.key)
        if (saved) handle.applyState(saved)
      }
      activeVenue = {
        site,
        size,
        build,
        colliders: collidersWorld,
        seats: venueSeats,
        life: new VenueLifeLayer(scene, site, blueprint, clockState(elapsed).hour),
        returnSpot: opts.returnSpot ?? site.returnSpot,
      }
      refreshWorldCollision()
      // The dark lobby panel only stands in while no room is built behind it.
      const portalPanel = layout.districtPortals.get(site.destinationId)
      if (portalPanel) portalPanel.visible = false
      // World continuity: the gateway is authoritative for each user's (now
      // shared, see world_objects) venue lights/climate/doors. Load them after
      // the interior is standing, then apply without disturbing any state the
      // player already changed in this session. Offline/in-flight failures
      // leave the local state intact.
      void listWorldObjects(site.destinationId)
        .then(rows => {
          if (loadSeq !== venueLoadSeq || !activeVenue || activeVenue.site.destinationId !== site.destinationId) return
          for (const [key, state] of savedVenueStates(rows, site.destinationId)) {
            if (interactiveState.has(key)) continue
            const handle = activeVenue.build.interactives.find(candidate => candidate.key === key)
            if (!handle) continue
            interactiveState.set(key, state)
            handle.applyState(state)
          }
        })
        .catch(() => undefined)
      return true
    }
    /** Stream the nearest venue in / far one out, with entrance-distance hysteresis. */
    const manageVenueStreaming = () => {
      if (driving || guidedMove) return
      const distTo = (site: DestinationSite) => Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z)
      if (!activeVenue) {
        const nearest = siteNearEntrance(player.position.x, player.position.z, VENUE_PREFETCH_RADIUS, layout.destinationSites)
        if (nearest) buildVenueAtSite(nearest)
        return
      }
      if (playerInsideVenue) return
      const builtDist = distTo(activeVenue.site)
      if (builtDist > VENUE_DISPOSE_RADIUS) {
        disposeBuiltVenue()
        return
      }
      const nearest = siteNearEntrance(player.position.x, player.position.z, VENUE_PREFETCH_RADIUS, layout.destinationSites)
      if (nearest && nearest.destinationId !== activeVenue.site.destinationId && distTo(nearest) < builtDist - 5) {
        disposeBuiltVenue()
        buildVenueAtSite(nearest)
      }
    }
    /** E at a door: glide through the centre line at walking pace (no teleport). */
    const guidedThroughDoor = (site: DestinationSite, outbound: boolean) => {
      if (transitioning || guidedMove || driving) return
      if (!activeVenue || activeVenue.site.destinationId !== site.destinationId) {
        disposeBuiltVenue()
        if (!buildVenueAtSite(site)) return
      }
      const size = activeVenue.size
      const doorCentre = { x: site.entrance.x, z: site.entrance.z }
      const insidePoint = localToWorld(site, size, { x: 0, z: size.depth / 2 - 2.4 })
      const points = outbound
        ? [doorCentre, { x: site.returnSpot.x, z: site.returnSpot.z }]
        : [doorCentre, insidePoint]
      if (sittingSeat) { standUp(); reportSeat() }
      guidedMove = {
        points: [{ x: player.position.x, z: player.position.z }, ...points],
        segment: 0,
        t: 0,
      }
      transitioning = true
    }
    const stepGuidedMove = (dt: number) => {
      if (!guidedMove) return
      const from = guidedMove.points[guidedMove.segment]
      const to = guidedMove.points[guidedMove.segment + 1]
      if (!from || !to) {
        guidedMove = null
        transitioning = false
        evaluateVenueZone()
        return
      }
      const segLen = Math.max(0.2, Math.hypot(to.x - from.x, to.z - from.z))
      guidedMove.t += dt / Math.max(0.22, segLen / 4.5)
      const t = Math.min(1, guidedMove.t)
      const eased = t * t * (3 - 2 * t)
      player.position.x = from.x + (to.x - from.x) * eased
      player.position.z = from.z + (to.z - from.z) * eased
      player.position.y = 0
      player.velocityY = 0
      player.onGround = true
      if (t >= 1) {
        guidedMove.segment += 1
        guidedMove.t = 0
        if (guidedMove.segment >= guidedMove.points.length - 1) {
          guidedMove = null
          transitioning = false
          evaluateVenueZone()
        }
      }
    }
    /** Fast-travel/teleport back to the street: drop the built room, publish street. */
    const backToStreet = (spot: { x: number; z: number; yaw: number }) => {
      const before = activeVenue ? captureTransitionState(activeVenue.site.destinationId) : null
      const previousPitch = player.pitch
      const wasInside = playerInsideVenue
      disposeBuiltVenue()
      if (sittingSeat) { sittingSeat = null; reportSeat() }
      player.position.set(spot.x, 0, spot.z)
      player.yaw = spot.yaw
      player.pitch = previousPitch
      snapFollowers()
      reportVenueNear(null)
      if (wasInside) {
        publishPlace(null)
        onPlaceRef.current?.(null)
      }
      if (before) recordTransition(before, captureTransitionState(null))
    }
    const enterDestination = (
      site: DestinationSite,
      opts: {
        approachYaw?: number | null
        target?: { x: number; z: number; yaw: number; pitch?: number | null }
        returnSpot?: { x: number; z: number; yaw: number }
      } = {},
    ) => {
      if (activeVenue?.site.destinationId === site.destinationId) return
      const before = captureTransitionState(activeVenue?.site.destinationId ?? null)
      const previousPitch = player.pitch
      if (driving) parkCar()
      const blueprint = getVenueBlueprint(site.destinationId)
      if (!blueprint) {
        // R2 B2 honesty: never silently swallow a door with no interior.
        onNoticeRef.current?.(`${site.name} isn't open just yet — that interior hasn't reached this build of the Lane.`)
        return
      }
      const loadSeq = ++venueLoadSeq
      const keepReturn = activeVenue?.returnSpot
      remoteObjectNonce.clear()
      disposeActiveVenue()
      if (sittingSeat) { standUp(); reportSeat() }
      const size = blueprint.size
      const placement = venuePlacement(site, size)
      const build = buildVenueScene(blueprint)
      build.group.position.set(placement.x, placement.y, placement.z)
      build.group.rotation.y = placement.yaw
      scene.add(build.group)
      const toWorld = (x: number, z: number) => localToWorld(site, size, { x, z })
      const collidersWorld = build.colliders.map(c => {
        const a = toWorld(c.ax, c.az)
        const b = toWorld(c.bx, c.bz)
        return { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: c.r }
      })
      const venueSeats: SeatSpot[] = build.interactives
        .filter(handle => handle.kind === 'bench' || handle.kind === 'furniture')
        .map(handle => {
          const world = toWorld(handle.object.position.x, handle.object.position.z)
          return {
            id: handle.key,
            label: handle.label,
            x: world.x,
            z: world.z,
            yaw: placement.yaw + yawFacing({ x: -handle.object.position.x, z: -handle.object.position.z }),
            surfaceY: 0.5,
          }
        })
      for (const handle of build.interactives) {
        const saved = interactiveState.get(handle.key)
        if (saved) handle.applyState(saved)
      }
      const returnSpot = opts.returnSpot ?? keepReturn ?? site.returnSpot
      activeVenue = {
        site,
        build,
        colliders: collidersWorld,
        seats: venueSeats,
        life: new VenueLifeLayer(scene, site, blueprint, clockState(elapsed).hour),
        returnSpot,
      }
      currentColliders = collidersWorld
      currentBounds = venueWorldBounds(site, size)
      setStreetVisibility(false)
      const activePortal = layout.districtPortals.get(site.destinationId)
      if (activePortal) activePortal.visible = false
      if (opts.target) {
        player.position.set(opts.target.x, 0, opts.target.z)
        player.yaw = opts.target.yaw
        if (typeof opts.target.pitch === 'number' && Number.isFinite(opts.target.pitch)) player.pitch = opts.target.pitch
      } else {
        const spawn = localToWorld(site, size, blueprint.spawn)
        player.position.set(spawn.x, 0, spawn.z)
        player.yaw = venueEntryYaw(blueprint, opts.approachYaw ?? null)
        // Carry the player's look angle through the door instead of snapping
        // it to the horizon.
        player.pitch = previousPitch
      }
      player.velocityY = 0
      snapFollowers()
      reportVenueNear(null)
      publishPlace(site.destinationId)
      onPlaceRef.current?.({
        destinationId: site.destinationId,
        name: site.name,
        category: site.category,
        returnSpot,
      })
      recordTransition(before, captureTransitionState(site.destinationId))
      // World continuity: the gateway is authoritative for each user's venue
      // lights/climate/doors. Load them after the interior is standing, then
      // apply without disturbing any state the player already changed in this
      // session. Offline/in-flight failures leave the local state intact.
      void listWorldObjects(site.destinationId)
        .then(rows => {
          if (loadSeq !== venueLoadSeq || !activeVenue || activeVenue.site.destinationId !== site.destinationId) return
          for (const [key, state] of savedVenueStates(rows, site.destinationId)) {
            if (interactiveState.has(key)) continue
            const handle = activeVenue.build.interactives.find(candidate => candidate.key === key)
            if (!handle) continue
            interactiveState.set(key, state)
            handle.applyState(state)
          }
        })
        .catch(() => undefined)
    }
    const exitActiveVenue = () => {
      if (!activeVenue) return
      backToStreet(activeVenue.returnSpot)
    }
    const portalTo = (fn: () => void) => {
      if (transitioning) return
      const reduce = typeof globalThis.matchMedia === 'function'
        && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches
      const timing = transitionTiming(reduce)
      if (totalTransitionMs(timing) === 0) { fn(); return }
      transitioning = true
      setPortalFade(true)
      // Fade to the occluding colour, swap the cell while it is hidden, hold
      // for a beat, then reveal the new interior. The world keeps rendering
      // throughout; only the swap itself is concealed.
      globalThis.setTimeout(() => {
        fn()
        globalThis.setTimeout(() => {
          setPortalFade(false)
          transitioning = false
        }, timing.holdMs)
      }, timing.fadeOutMs)
    }
    travelActionRef.current = destinationId => {
      const site = siteForDestination(destinationId)
      if (site) portalTo(() => enterDestination(site, {}))
    }
    const useVenueInteractive = (info: VenueNearInfo) => {
      // Street destination door (E at the facade): stream the interior in.
      if (info.kind === 'enter') {
        const site = siteForDestination(info.destinationId)
        if (site) portalTo(() => enterDestination(site, { approachYaw: player.yaw }))
        return
      }
      if (!activeVenue) return
      if (info.key === 'exit' || (info.kind === 'door' && info.key.includes('entrance'))) {
        portalTo(exitActiveVenue)
        return
      }
      if (info.kind === 'service') {
        onVenueInteractRef.current?.(info)
        return
      }
      if (info.kind === 'bench' || info.kind === 'furniture') {
        const seat = activeVenue.seats.find(candidate => candidate.id === info.key)
        if (seat) { sitDown(seat); reportSeat() }
        onVenueInteractRef.current?.(info)
        return
      }
      const handle = activeVenue.build.interactives.find(candidate => candidate.key === info.key)
      const prev = interactiveState.get(info.key) ?? {}
      let next: Record<string, unknown> = { ...prev }
      if (info.kind === 'streetlight') next = { on: prev.on === false ? true : false }
      else if (info.kind === 'environmental_control') {
        const presets = ['day', 'evening', 'night', 'rain', 'clear']
        const current = presets.indexOf(String(prev.preset ?? 'day'))
        next = { preset: presets[(current + 1) % presets.length] }
      } else if (info.kind === 'door') next = { open: prev.open !== true }
      interactiveState.set(info.key, next)
      handle?.applyState(next)
      onVenueInteractRef.current?.(info)
      // Persist the same transition server-side so it survives reload, travel
      // and device changes. The gateway's returned state wins once it arrives
      // (it also knows presets the local cycle does not, e.g. rain/clear).
      const request = venueInteractionRequest(activeVenue.site.destinationId, info.key, info.kind, prev)
      if (request) {
        const shared = next as Record<string, string | number | boolean | null>
        // Share the change with anyone standing in the same venue scope.
        onVenueObjectChangeRef.current?.(info.key, info.kind, shared)
        const siteId = activeVenue.site.destinationId
        void interactWorldObject(request)
          .then(row => {
            if (!activeVenue || activeVenue.site.destinationId !== siteId) return
            const target = activeVenue.build.interactives.find(candidate => candidate.key === info.key)
            interactiveState.set(info.key, { ...row.state })
            target?.applyState(row.state)
            onVenueObjectChangeRef.current?.(
              info.key,
              info.kind,
              row.state as Record<string, string | number | boolean | null>,
            )
          })
          .catch(() => undefined)
      }
    }

    // Walk-to-waypoint beacon (waypointBeacon.ts): ring + column for guidance.
    const waypointBeacon = new WaypointBeacon()
    scene.add(waypointBeacon.group)

    // Bump feedback: sustained input with almost no displacement = solid.
    let bumpTime = 0
    let lastBumpAt = -10
    let frame = 0
    let fpsFrames = 0
    let fpsStart = performance.now()
    let lodClock = 0
    // Resume the Lane clock where the player left off (world day, weather,
    // season and night all derive from this), clamped to a sane value.
    const resumeClock = resumeClockRef.current
    let elapsed = typeof resumeClock === 'number' && Number.isFinite(resumeClock) && resumeClock > 0
      ? resumeClock
      : 0
    let last = performance.now()
    let positionClock = 0
    let lastClockLabel = ''

    // Test/debug only: let browser tests seek the Lane clock (night/rain)
    // instead of waiting minutes of real time. `seconds` is loop elapsed
    // (0 = arrival morning; see laneClock.clockState). Installed in dev
    // builds, or in production only behind the same ?debug=1 gate as the
    // F9 debug overlay (which already exposes a time scrubber) — R2 A4:
    // production-preview spec runs need it, plain production does not get it.
    const debugQuery = typeof globalThis.location !== 'undefined' &&
      new URLSearchParams(globalThis.location.search).has('debug')
    if (import.meta.env.DEV || debugQuery) {
      ;(globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane =
        (seconds: number) => {
          if (Number.isFinite(seconds)) elapsed = Math.max(0, seconds)
        }
    }

    // Pack 4/11 camera controller: follow / first-person / photo + cinematic poses.
    const cam = new CameraController({
      camera,
      player,
      colliders: () => currentColliders,
      driving: () => driving,
      sittingSeat: () => sittingSeat,
      input: () => input,
      vehicleSpeed: () => vehicle.speed,
      baseFov: () => baseFovRef.current,
      photoFov: () => photoFovRef.current,
      onModeChange: mode => onCameraModeRef.current?.(mode),
    })
    photoActionRef.current = () => cam.togglePhoto()
    // Resume first-person only; photo mode is always a deliberate re-entry.
    if (resumeCameraMode === 'first') cam.setMode('first')
    cam.update(0.016, true)

    const TITLE_ELAPSED = 103 // ~18:40 dusk on day 0 under laneClock's mapping
    const TITLE_SPOT = new THREE.Vector3(-0.7, 0, 0.6) // pavement just outside the porch, clear of the parked car

    let debugAt = 0
    const triggerInteract = () => {
      if (cam.isPhoto) return
      if (venueNearInfo) { useVenueInteractive(venueNearInfo); return }
      if (streetSiteNear && !activeVenue && !driving) {
        const site = streetSiteNear
        portalTo(() => enterDestination(site, { approachYaw: player.yaw }))
        return
      }
      if (interactionRef.current) onInteractRef.current(interactionRef.current)
      else if (npcNearRef.current) {
        npcLayer.requestWave(npcNearRef.current)
        onTalkNpcRef.current?.()
      }
    }
    venueActionRef.current = () => triggerInteract()

    const inputController = new InputController({
      isPaused: () => pausedRef.current,
      isPlayMode: () => modeRef.current === 'play',
      isPhoto: () => cam.isPhoto,
      isDriving: () => driving,
      interactKey: () => interactKeyRef.current,
      bindings: () => keyBindingsRef.current,
      sensitivity: () => sensitivityRef.current,
      southpaw: () => southpawRef.current,
      onInteract: () => triggerInteract(),
      onResetLook: () => { player.yaw = 0; player.pitch = 0 },
      onToggleFirst: () => cam.toggleFirst(),
      onTogglePhoto: () => photoActionRef.current?.(),
      onToggleAutopilot: () => { autopilotOn = !autopilotOn },
      onEscapeCamera: () => { if (cam.mode !== 'follow') cam.setMode('follow') },
      onToggleDebug: () => setDebugOn(value => !value),
      onDragLook: (dx, dy) => applyLook(player, dx, dy, 0.0034 * sensitivityRef.current),
      onDragPhoto: (dx, dy) => cam.orbitBy(dx, dy),
      onPadLook: intent => {
        if (cam.isPhoto) cam.orbitByIntent(intent.yaw, intent.pitch)
        else applyLook(player, -intent.yaw / 0.0034, -intent.pitch / 0.0034, 0.0034 * sensitivityRef.current)
      },
      onWheelPhoto: deltaY => cam.zoomBy(deltaY),
    }, renderer.domElement, input)
    inputControllerRef.current = inputController


    const resize = () => {
      pipeline.resize(Math.max(1, host.clientWidth), Math.max(1, host.clientHeight))
    }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(host)

    // Pack 4 emote playback window + wind carried into next frame's rig call.
    let activeEmote: AvatarEmote = 'none'
    let emoteUntil = -1
    let windNow = 0
    let prevFootX = player.position.x
    let prevFootZ = player.position.z
    let stepAcc = 0
    teleportActionRef.current = (x, z, yaw) => {
      // Fast travel always lands on the streets: leave any streamed venue first.
      if (activeVenue) backToStreet(activeVenue.returnSpot)
      player.position.set(x, 0, z)
      player.yaw = yaw
      player.pitch = 0
      prevFootX = x
      prevFootZ = z
      snapFollowers()
    }
    // Priority 1 resume: back inside the streamed destination at the exact
    // spot (and pitch) where the player left it, street return intact.
    const resumePlace = resumePlaceRef.current
    if (resumePlace && Number.isFinite(resumePlace.x) && Number.isFinite(resumePlace.z) && Number.isFinite(resumePlace.yaw)) {
      const site = siteForDestination(resumePlace.destinationId)
      if (site) {
        const spot = resumePlace.returnSpot
          && [resumePlace.returnSpot.x, resumePlace.returnSpot.z, resumePlace.returnSpot.yaw].every(Number.isFinite)
          ? resumePlace.returnSpot
          : site.returnSpot
        const blueprint = getVenueBlueprint(site.destinationId)
        const bounds = blueprint ? venueWorldBounds(site, blueprint.size) : null
        // Older saves stored far-cell coordinates. If the spot is not inside
        // this venue's real lot, fall back to the threshold spawn rather than
        // stranding the player outside the room.
        const inside = !!bounds
          && resumePlace.x >= bounds.minX && resumePlace.x <= bounds.maxX
          && resumePlace.z >= bounds.minZ && resumePlace.z <= bounds.maxZ
        enterDestination(site, {
          returnSpot: spot,
          target: inside
            ? { x: resumePlace.x, z: resumePlace.z, yaw: resumePlace.yaw, pitch: resumePlace.pitch }
            : undefined,
        })
        prevFootX = player.position.x
        prevFootZ = player.position.z
      }
    }
    seekRef.current = seconds => { elapsed = Math.max(0, seconds) }
    emoteActionRef.current = emote => {
      const durations: Record<string, number> = { wave: 1.4, twirl: 0.9, pose: 1.8, dance: 4 }
      activeEmote = emote
      emoteUntil = elapsed + (durations[emote] ?? 1)
      if (emote === 'twirl' || emote === 'dance') petFollower.triggerSpin(elapsed)
    }

    const DRY_ROAD = new THREE.Color(0x323947)
    const WET_ROAD = new THREE.Color(0x222938)
    const animate = (now: number) => {
      frame = requestAnimationFrame(animate)
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      elapsed += dt
      furnitureClock = elapsed
      // Placed furniture grows in (construction reveal) after being put down.
      for (const child of furnitureGroup.children) {
        const born = furnitureBorn.get(String(child.userData.furnitureId)) ?? elapsed
        const grow = Math.min(1, Math.max(0, (elapsed - born) / 0.45))
        const eased = 1 - (1 - grow) * (1 - grow)
        child.scale.setScalar(Math.max(0.01, eased))
      }
      studioLight.intensity = photoStudio && cam.isPhoto ? 7 : 0
      if (studioLight.intensity > 0) studioLight.position.copy(camera.position)
      // Merge keyboard + touch + gamepad into InputState each frame.
      // Gamepad mapping reuses the tested lib/input helpers; with no pad
      // connected this is a no-op beyond the existing keyboard/touch sets.
      inputController.poll(dt)
      const wantsMove = input.forward || input.backward || input.left || input.right
      const photoActive = cam.isPhoto
      if (photoActive && !pausedRef.current) cam.panBy(dt)
      if (sittingSeat && wantsMove && !pausedRef.current && !photoActive) { standUp(); reportSeat() }
      if (!pausedRef.current && !transitioning && driving && !photoActive) {
        if (autopilotOn && waypointRef.current) {
          const auto = cruiserAutopilotInput(
            { x: player.position.x, z: player.position.z }, player.yaw, waypointRef.current, vehicle.speed,
          )
          input.forward = auto.forward
          input.backward = auto.backward
          input.left = auto.left
          input.right = auto.right
          input.sprint = auto.sprint
        }
        const beforeSpeed = vehicle.speed
        stepVehicle(player, vehicle, input, dt, currentColliders, vehicleScratch, CITY_BOUNDS)
        if (beforeSpeed > 7 && vehicle.speed === 0 && elapsed - lastBumpAt > 3.5) {
          lastBumpAt = elapsed
          onBumpRef.current?.()
        }
      } else if (!pausedRef.current && !transitioning && !sittingSeat && !photoActive) {
        const beforeX = player.position.x
        const beforeZ = player.position.z
        stepPlayer(player, input, dt, {
          canJump: true, canSprint: true, canCrouch: true, bounds: currentBounds,
          // Street platforms (crates/ledges/roof); venue interiors stay flat.
          groundHeight: activeVenue ? undefined : (x, z, y) => platformGroundAt(layout.platforms, x, z, y),
        }, currentColliders)
        if (wantsMove) {
          const moved = Math.hypot(player.position.x - beforeX, player.position.z - beforeZ)
          const expected = (input.sprint ? 7 : 4) * dt
          if (moved < expected * 0.3) bumpTime += dt
          else bumpTime = Math.max(0, bumpTime - dt * 2)
          if (bumpTime > 0.22 && elapsed - lastBumpAt > 3.5) {
            lastBumpAt = elapsed
            bumpTime = 0
            onBumpRef.current?.()
          }
        } else {
          bumpTime = 0
        }
      }
      const moving = !sittingSeat && !driving && wantsMove && !photoActive
      // Title scene: stage the avatar on the porch so she is in frame
      // (the player state itself stays at spawn, untouched).
      if (modeRef.current === 'title') avatarPresence.mesh.position.copy(TITLE_SPOT)
      else avatarPresence.mesh.position.copy(player.position)
      if (sittingSeat) avatarPresence.mesh.position.y = sittingSeat.surfaceY - 0.52
      // The parametric face sits at local +Z; player forward is
      // (-sin yaw, -cos yaw), so the mesh needs +PI to face travel
      // direction instead of the camera.
      // Avatar creator: slow turntable so form + outfit read from all sides.
      if (!driving) avatarPresence.mesh.visible = !cam.isFirst
      avatarPresence.mesh.rotation.y = modeRef.current === 'avatar' || modeRef.current === 'fitting' ? elapsed * 0.55
        : modeRef.current === 'title' ? elapsed * 0.3 + Math.PI : player.yaw + Math.PI
      // Pack 2: glance at the nearest neighbour when one is close.
      let playerLookYaw = 0
      let playerLookPitch = 0
      if (!driving) {
        const glance = npcLayer.nearest(player.position.x, player.position.z, 3)
        if (glance) {
          const angles = lookAngles(
            avatarPresence.mesh.rotation.y,
            player.position.x, player.position.z, 1.5,
            glance.x, glance.z, 1.5,
          )
          playerLookYaw = angles.yaw
          playerLookPitch = angles.pitch
        }
      }
      avatarPresence.animate(dt, {
        moving, speed: input.sprint ? 7 : 4, onGround: player.onGround,
        crouching: player.crouching && !driving, sitting: Boolean(sittingSeat),
        lookYaw: playerLookYaw, lookPitch: playerLookPitch,
        emote: elapsed < emoteUntil ? activeEmote : 'none',
        wind: windNow,
      })

      // Footstep dust + sound hook, every ~0.75 m of travel on foot.
      {
        const frameMoved = Math.hypot(player.position.x - prevFootX, player.position.z - prevFootZ)
        prevFootX = player.position.x
        prevFootZ = player.position.z
        if (moving && player.onGround && !driving) {
          stepAcc += frameMoved
          if (stepAcc >= 0.75) {
            stepAcc = 0
            const surface = surfaceAt(player.position.x, player.position.z)
            ambientFx.spawnDust(player.position.x, player.position.z, surface)
            onFootstepRef.current?.(surface)
          }
        } else {
          stepAcc = 0
        }
      }

      // Living Lane: sky, weather, lit windows and neighbour schedules.
      // Title scene sits at golden dusk; other screens use the live clock.
      const clock = modeRef.current === 'title' ? clockState(TITLE_ELAPSED) : clockState(elapsed)
      if (scene.background instanceof THREE.Color) {
        environment.update(clock.timeOfDay, clock.weather, dt, scene.background, {
          season: clock.season, wind: clock.wind,
        })
        if (scene.fog instanceof THREE.Fog) scene.fog.color.copy(scene.background)
      }
      layout.litWindowMaterial.emissiveIntensity = 0.12 + (1 - daylightFor(clock.timeOfDay)) * 1.35
      // Pack 2 lighting (F2.4): exposure follows daylight (mornings stop
      // reading dark), rain wets the road, raises puddles and tightens fog.
      windNow = clock.wind
      const daylight = daylightFor(clock.timeOfDay)
      const isRain = clock.weather === 'rain'
      const exposureTarget = exposureForDaylight(daylight, isRain)
      renderer.toneMappingExposure += (exposureTarget - renderer.toneMappingExposure) * Math.min(1, dt * 2)
      const wetK = Math.min(1, dt * 1.5)
      layout.roadMaterial.roughness += ((isRain ? 0.35 : 0.95) - layout.roadMaterial.roughness) * wetK
      layout.roadMaterial.metalness += ((isRain ? 0.12 : 0) - layout.roadMaterial.metalness) * wetK
      const SNOW_ROAD = new THREE.Color(0x8f9aa6)
      layout.roadMaterial.color.lerp(isRain ? WET_ROAD : clock.season === 'winter' ? SNOW_ROAD : DRY_ROAD, wetK)
      ambientFx.update(dt, elapsed, clock.season)
      // Waypoint beacon (walk guidance / drive autopilot target), hidden once
      // the player is basically standing on it or on non-play screens.
      waypointBeacon.update(modeRef.current === 'play', waypointRef.current, player.position, elapsed)
      if (clock.season !== lastLeafSeason) {
        lastLeafSeason = clock.season
        const leafTints: Record<string, number[]> = {
          spring: [0x4c7a5c, 0x5d8a6a, 0x43755a],
          summer: [0x3e6b55, 0x4c7a5c, 0x35604a],
          autumn: [0xc26a2e, 0xd9822b, 0xa85a28],
          winter: [0x8a9a8a, 0x96a894, 0x7d8f7d],
        }
        const tints = leafTints[clock.season]
        layout.leafMaterials.forEach((material, index) => material.color.setHex(tints[index % tints.length]))
      }
      const trendWeek = Math.floor(clock.dayIndex / 7)
      if (trendWeek !== lastTrendWeek) {
        lastTrendWeek = trendWeek
        const trend = trendForDay(clock.dayIndex)
        layout.displayMaterials.forEach((material, index) => {
          const tint = new THREE.Color(trend.accent)
          tint.offsetHSL(0, 0, (index - 1) * 0.07)
          material.color.copy(tint)
        })
      }
      layout.puddleMaterial.opacity += ((isRain ? 0.85 : 0) - layout.puddleMaterial.opacity) * wetK
      const isDawnFog = clock.hour >= 5.5 && clock.hour < 8.5 && !isRain
      if (scene.fog instanceof THREE.Fog) {
        scene.fog.near += ((isRain ? 20 : isDawnFog ? 12 : 36) - scene.fog.near) * wetK
        scene.fog.far += ((isRain ? 62 : isDawnFog ? 52 : 95) - scene.fog.far) * wetK
      }
      // Bonus weather events: festival bunting on festival days (every 14th),
      // and a photosensitivity-safe soft storm flash in rain (tiny, rare).
      layout.festival.visible = clock.dayIndex % 14 === 6 || finaleWindow(clock.dayIndex)
      layout.gardenFireflies.visible = clock.isNight
      if (isRain && elapsed > nextFlashAt) {
        nextFlashAt = elapsed + 14 + Math.random() * 14
        flashUntil = elapsed + 0.12
      }
      if (layout.houseLights.hemi) {
        const baseHemi = layout.houseLights.hemi.intensity
        layout.houseLights.hemi.intensity = elapsed < flashUntil ? baseHemi + 0.22 : baseHemi
      }
      if (driving) {
        car.group.position.copy(player.position)
        car.group.rotation.y = player.yaw
        car.update({
          speed: vehicle.speed,
          steer: (input.left ? 1 : 0) - (input.right ? 1 : 0),
          braking: input.backward || input.crouch,
          night: clock.isNight ? 1 : 0,
          dt,
        })
      }
      petFollower.update(dt, elapsed, player.position, player.yaw, moving, player.onGround)
      npcLayer.update(dt, clock.hour, player.position, clock.wind, qualityRef.current.tier, clock.dayIndex, clock.weather, lookRef.current?.items.some(item => item.slot === 'outer') ?? false)
      if (remotePlayersRef.current !== lastRemoteSync) {
        lastRemoteSync = remotePlayersRef.current
        remoteLayer.sync(lastRemoteSync)
      }
      remoteLayer.update(dt, elapsed, remoteEmotesRef.current, player.position, qualityRef.current.tier)
      // Shared venue objects: apply each peer's change once (lights, climate,
      // doors), so visitors see the same room state without a second protocol.
      for (const [key, update] of Object.entries(remoteObjectsRef.current)) {
        if ((remoteObjectNonce.get(key) ?? 0) >= update.nonce) continue
        remoteObjectNonce.set(key, update.nonce)
        if (!activeVenue) continue
        const handle = activeVenue.build.interactives.find(candidate => candidate.key === key)
        if (!handle) continue
        interactiveState.set(key, { ...update.state })
        handle.applyState(update.state)
      }
      trafficLayer.update(dt, player.position, clock.isNight)
      if (clock.label !== lastClockLabel) {
        lastClockLabel = clock.label
        onClockRef.current?.({
          hour: clock.hour, label: clock.label, weather: clock.weather,
          isNight: clock.isNight, dayIndex: clock.dayIndex, elapsed,
        })
      }
      luna.animate(dt, modeRef.current === 'title' ? TITLE_SPOT : player.position, elapsed, player.yaw, clock.hour)
      if (modeRef.current === 'play') cam.update(dt)
      else cam.updateCinematic(dt, modeRef.current, elapsed)
      positionClock += dt
      if (positionClock > 0.12) {
        positionClock = 0
        onPositionRef.current(player.position.x, player.position.z, player.yaw, player.pitch)
      }

      // Priority 1 portals + facade streaming LOD. Entry is walking through
      // the lobby (or E at the door); exit is walking out of the venue shell
      // entrance gap (or E on its door). The active cell is the only venue
      // interior loaded — everything else streams by distance.
      lodClock += dt
      if (lodClock > 0.3) {
        lodClock = 0
        const signDetailDist = lodRanges(qualityRef.current.tier).full
        for (const site of layout.destinationSites) {
          const facadeGroup = layout.districtSiteGroups.get(site.destinationId)
          if (!facadeGroup) continue
          const d = Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z)
          facadeGroup.visible = facadeVisible(d, qualityRef.current.tier)
          // R2 A2: distant signs use the plain face so their canvas textures
          // never upload (texture budget); near signs keep their lettering.
          const sign = layout.districtSigns.get(site.destinationId)
          if (sign) {
            const wanted = d <= signDetailDist ? sign.userData.texturedMat : sign.userData.plainMat
            if (wanted && sign.material !== wanted) sign.material = wanted
          }
        }
        for (const cull of layout.districtBackdropCulls) {
          const d = Math.hypot(player.position.x - cull.x, player.position.z - cull.z)
          cull.group.visible = backdropVisible(d, qualityRef.current.tier)
        }
        // Mirror Reflector re-renders the scene: only pay for it at the mirror.
        layout.mirrorGlass.visible = Math.hypot(
          player.position.x - layout.mirror.x, player.position.z - layout.mirror.z) < 3.2
      }
      if (!pausedRef.current && modeRef.current === 'play' && !transitioning && !cam.isPhoto) {
        if (!activeVenue) {
          streetSiteNear = driving ? null : siteNearEntrance(player.position.x, player.position.z, 2.8, layout.destinationSites)
          let entered = false
          if (!driving) {
            for (const site of layout.destinationSites) {
              if (insideLobby(site, player.position.x, player.position.z)) {
                portalTo(() => enterDestination(site, { approachYaw: player.yaw }))
                entered = true
                break
              }
            }
          }
          reportVenueNear(!driving && streetSiteNear && !entered
            ? { destinationId: streetSiteNear.destinationId, key: 'enter', kind: 'enter', label: `Enter ${streetSiteNear.name}` }
            : null)
        } else {
          streetSiteNear = null
          const blueprint = getVenueBlueprint(activeVenue.site.destinationId)
          const local = blueprint ? worldToLocal(activeVenue.site, blueprint.size, player.position) : { x: 0, z: -99 }
          const atExitGap = !!blueprint && local.z > blueprint.size.depth / 2 - 0.7 && Math.abs(local.x) < 1.8
          if (atExitGap && !driving) portalTo(exitActiveVenue)
          let best: VenueNearInfo | null = null
          let bestD = 2.3
          for (const handle of activeVenue.build.interactives) {
            if (!blueprint) break
            const world = localToWorld(activeVenue.site, blueprint.size, {
              x: handle.object.position.x,
              z: handle.object.position.z,
            })
            const wx = world.x
            const wz = world.z
            const d = Math.hypot(player.position.x - wx, player.position.z - wz)
            if (d < bestD) {
              bestD = d
              best = {
                destinationId: activeVenue.site.destinationId,
                key: handle.key,
                kind: handle.kind,
                label: handle.label,
                service: handle.service,
              }
            }
          }
          reportVenueNear(atExitGap
            ? { destinationId: activeVenue.site.destinationId, key: 'exit', kind: 'door', label: `Exit · ${activeVenue.site.name}` }
            : best)
          activeVenue.life.update(dt, elapsed, player.position)
        }
      } else {
        streetSiteNear = null
        reportVenueNear(null)
        if (activeVenue) activeVenue.life.update(dt, elapsed, player.position)
      }

      const mirrorDistance = player.position.distanceTo(layout.mirror)
      const studioDistance = player.position.distanceTo(layout.studio)
      const boutiqueDistance = player.position.distanceTo(layout.boutique)
      const trialDistance = player.position.distanceTo(layout.trial)
      const cafeDistance = layout.cafe ? player.position.distanceTo(layout.cafe) : Infinity
      const wardrobeDistance = player.position.distanceTo(layout.wardrobe)
      const secretDistance = player.position.distanceTo(layout.secret)
      const rooftopSecretDistance = player.position.distanceTo(layout.secretRooftop)
      const carDistance = driving ? 0 : Math.hypot(player.position.x - carParkX, player.position.z - carParkZ)
      carNear = !driving && carDistance < 3.2
      seatNear = sittingSeat ? null : nearestSeat()
      const next: NearTarget = sittingSeat
        ? 'seat'
        : driving
          ? 'car'
          : mirrorDistance < 2.6 ? 'mirror' : studioDistance < 5.8 ? 'studio'
            : trialDistance < 2.6 ? 'trial' : boutiqueDistance < 2.6 ? 'boutique'
              : cafeDistance < 2.6 ? 'cafe' : wardrobeDistance < 2.4 ? 'wardrobe' : rooftopSecretDistance < 2.8 ? 'rooftop-secret' : secretDistance < 2.8 ? 'secret'
                : (streetSiteNear || venueNearInfo?.kind === 'door') ? 'destination' : carDistance < 3.2 ? 'car'
                : seatNear ? 'seat' : null
      if (next !== interactionRef.current) {
        interactionRef.current = next
        onNearRef.current(next)
      }
      const seatPrompt = driving
        ? 'Park the car'
        : sittingSeat ? 'Stand up'
          : next === 'car' ? 'Drive the car'
            : seatNear && next === 'seat' ? `Sit · ${seatNear.label}` : null
      if (seatPrompt !== lastSeatPrompt) {
        lastSeatPrompt = seatPrompt
        onSeatPromptRef.current?.(seatPrompt)
      }

      // R2 B1: no ground-level talks from ledges/roof (nearest is XZ-only).
      const npcNear = player.position.y < 1.5
        ? npcLayer.nearest(player.position.x, player.position.z, 2.6)
        : null
      const npcId = npcNear?.npc.id ?? null
      if (npcId !== npcNearRef.current) {
        npcNearRef.current = npcId
        onNpcNearRef.current?.(npcNear ? {
          id: npcNear.npc.id,
          name: npcNear.npc.name,
          line: `${lineAt(npcNear.npc, clock.hour)} (${trendForDay(clock.dayIndex).label.toLowerCase()} is everywhere this week.)${lunaAppearanceRef.current?.accessory && lunaAppearanceRef.current.accessory !== 'none' ? ` (Luna's ${lunaAppearanceRef.current.accessory} caught their eye.)` : ''}${npcLayer.heardBond(npcNear.npc.id, player.position.x, player.position.z) ? ` ${npcLayer.heardBond(npcNear.npc.id, player.position.x, player.position.z)}` : ''}`,
          activity: segmentAt(npcNear.npc, clock.hour, clock.dayIndex).activity,
          x: npcNear.x,
          z: npcNear.z,
        } : null)
      }

      fpsFrames += 1
      if (now - fpsStart >= 700) {
        const fps = Math.round((fpsFrames * 1000) / (now - fpsStart))
        if (fpsRef.current) fpsRef.current.textContent = `${fps} fps`
        fpsFrames = 0
        fpsStart = now
      }
      pipeline.applyTier(qualityRef.current)
      renderer.info.reset()
      pipeline.render(dt)
      if (debugRef.current && now - debugAt > 500) {
        debugAt = now
        const info = renderer.info
        debugRef.current.textContent =
          `fps ${fpsRef.current?.textContent ?? '—'} · calls ${info.render.calls} · tris ${info.render.triangles} · geo ${info.memory.geometries} · tex ${info.memory.textures}`
      }
    }
    frame = requestAnimationFrame(animate)

    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      inputController.dispose()
      inputControllerRef.current = null
      renderer.domElement.remove()
      pipeline.dispose()
      npcLayer.dispose()
      remoteLayer.dispose()
      trafficLayer.dispose()
      waypointBeacon.dispose()
      environment.dispose()
      hdriTarget?.dispose()
      delete (globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer
      delete (globalThis as unknown as { __oryScene?: THREE.Scene }).__oryScene
      delete (globalThis as unknown as { __oryCamera?: THREE.Camera }).__oryCamera
      delete (globalThis as unknown as { __oryTHREE?: typeof THREE }).__oryTHREE
      delete (globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane
      avatarRef.current = null
      inputRef.current = null
      travelActionRef.current = null
      venueActionRef.current = null
      if (activeVenue) {
        activeVenue.life.dispose(scene)
        activeVenue.build.dispose()
        scene.remove(activeVenue.build.group)
        activeVenue = null
      }
      seatActionRef.current = null
      photoActionRef.current = null
      emoteActionRef.current = null
      furnitureRebuildRef.current = null
      lunaRebuildRef.current = null
      petRebuildRef.current = null
      teleportActionRef.current = null
      seekRef.current = null
      ambientFx.dispose()
      carActionRef.current = null
      car.dispose()
      avatarPresence.dispose()
    }
  }, [])

  useEffect(() => {
    avatarRef.current?.setAppearance(avatar, outfitPieces(look))
  }, [avatar, look])

  // Pack 6 paint / floors / lighting presets applied to the live house
  // (homeAppearance.ts; also paints a visited host's saved home).
  useEffect(() => {
    const layout = layoutRef.current
    if (!layout) return
    applyHomeAppearance(layout, { wallPaint, floorStyle, lightingPreset })
  }, [wallPaint, floorStyle, lightingPreset])

  // Touch-held movement lives in a set merged with keyboard + gamepad
  // every frame in the loop (previously touch wrote InputState directly,
  // which would fight the per-frame gamepad merge).
  const touch = (field: keyof InputState, down: boolean) => {
    inputControllerRef.current?.setTouch(field, down)
  }

  return (
    <div
      ref={hostRef}
      className="ory-world"
      aria-label="ORVYNE Lane 3D world"
      style={colourBlind !== 'none' ? { filter: `url(#ory-cb-${colourBlind})` } : undefined}
    >
      <span ref={fpsRef} className="ory-fps" aria-label="frames per second">— fps</span>
      <div className={`ory-portal-fade${portalFade ? ' is-on' : ''}`} aria-hidden />
      {debugOn && (
        <DebugOverlay
          statsRef={debugRef}
          onSeek={seconds => seekRef.current?.(seconds)}
          onTeleport={(x, z, yaw) => teleportActionRef.current?.(x, z, yaw)}
        />
      )}
      <TouchControls onTouch={touch} onInteractTap={() => onInteract(interactionRef.current)} />
    </div>
  )
}
