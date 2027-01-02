/**
 * WorldCanvas — thin React host composing the world systems:
 *   WorldRenderer (scene/camera/pipeline) · LaneEnvironment (clock/weather)
 *   PlayerController (player+avatar+seats) · VehicleController (the Lane car)
 *   WorldStreaming (continuous venue streaming + guided doors)
 *   NpcSimulation (neighbours/remote/traffic) · InteractionSystem (proximity)
 * plus the already-extracted Camera/Input controllers. This file owns only
 * React refs/effects wiring and the per-frame loop that delegates to them.
 */
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { emptyInput, type InputState } from '../../lib/player'
import type { AvatarEmote } from '../../lib/avatar'
import { InputController } from './inputController'
import type { AvatarProps } from '../avatar/types'
import type { HomeFloor, HomeFurnitureItem, HomeVerticalLink, Look } from '../state/types'
import { homeFloorPlatforms } from './homeFloors'
import { buildLuna, buildWorld, type LunaAppearanceSpec } from './scene'
import { PetFollower, rebuildPlacedFurniture } from './entities'
import { AmbientFx } from './ambientFx'
import { WaypointBeacon } from './waypointBeacon'
import type { PresencePlayer } from '../../lib/presence'
import { CameraController } from './cameraController'
import { resolveQuality, type EffectiveTier, type ResolvedQuality } from './quality'
import { platformGroundAt, type PlatformBox } from './platforms'
import { DebugOverlay } from './DebugOverlay'
import { TouchControls } from './TouchControls'
import { cullTinyPropShadows } from './renderSetup'
import { applyHomeAppearance } from './homeAppearance'
import { dynamicSites, worldToLocal } from './destinations'
import type { KeyBindings } from '../settings'
import { WorldRenderer } from './systems/WorldRenderer'
import { LaneEnvironment } from './systems/LaneEnvironment'
import { NpcSimulation } from './systems/NpcSimulation'
import { PlayerController, outfitPieces } from './systems/PlayerController'
import { VehicleController } from './systems/VehicleController'
import { WorldStreaming, type WorldObjectPort } from './systems/WorldStreaming'
import {
  lunaBehaviourFactsFromWorld,
  lunaTargetForFacts,
  lunaModeWithContext,
  resolveLunaMode,
} from './lunaBehaviour'
import type { LunaAutonomyContextInput, LunaAutonomyContextResponse } from '../net/npcDepthApi'
import { proactiveAllowed } from '../luna/lunaAutonomy'
import { InteractionSystem, craftingNearFor, resolveInteract } from './systems/InteractionSystem'
import { EchoLayer, type EchoView } from './echoes'
import { createResourceNodeMesh, type CraftingStation, type ResourceNode } from '../../lib/crafting'
import { clearGroup } from './entities'
import type { StationNearInfo } from './worldTypes'

const DEFAULT_BINDINGS: KeyBindings = {
  forward: 'w', back: 's', left: 'a', right: 'd',
  jump: ' ', sprint: 'shift', crouch: 'c',
  photo: 'p', firstPerson: 'v', autopilot: 't', resetLook: 'r',
}

export type { LaneTimeInfo, NearTarget, NpcNear, PlaceInfo, VenueNearInfo } from './worldTypes'
export type { WorldObjectPort } from './systems/WorldStreaming'
import type { NearTarget } from './worldTypes'

/** The defined interface between the game shell (UI+gateway) and the 3D loop. */
export interface WorldCanvasProps {
  avatar: AvatarProps
  look: Look | null
  paused: boolean
  onNear: (target: NearTarget) => void
  onInteract: (target: NearTarget) => void
  onPosition: (x: number, z: number, yaw: number, pitch: number) => void
  onClock?: (info: import('./worldTypes').LaneTimeInfo) => void
  onNpcNear?: (near: import('./worldTypes').NpcNear | null) => void
  onTalkNpc?: () => void
  onSeatPrompt?: (label: string | null) => void
  onBump?: () => void
  seatToggle?: number
  carToggle?: number
  quality?: ResolvedQuality
  onQualityEffective?: (tier: EffectiveTier) => void
  mode?: 'play' | 'title' | 'avatar' | 'arrive' | 'reveal' | 'fitting'
  photoFov?: number
  photoToggle?: number
  onCameraMode?: (mode: 'follow' | 'first' | 'photo') => void
  emoteRequest?: { emote: Exclude<AvatarEmote, 'none'>; nonce: number } | null
  onFootstep?: (surface: import('./footsteps').FootstepSurface) => void
  furniture?: HomeFurnitureItem[]
  /** Multi-floor home structure (gateway plan): slabs/stairs/elevator rebuild with furniture. */
  homeFloors?: HomeFloor[]
  homeVerticalLinks?: HomeVerticalLink[]
  homeRooms?: { id: string; floor_id?: string }[]
  wallPaint?: Record<string, string>
  floorStyle?: string
  lightingPreset?: string
  /** Per-room lighting overrides (room id -> preset). */
  roomLighting?: Record<string, string>
  photoStudio?: boolean
  lunaAppearance?: LunaAppearanceSpec
  pet?: { species: string; name: string; coat_color?: string; accessory?: string } | null
  waypoint?: { x: number; z: number } | null
  onDrivingChange?: (driving: boolean) => void
  baseFov?: number
  lookSensitivity?: number
  interactKey?: string
  keyBindings?: KeyBindings
  southpaw?: boolean
  teleportRequest?: { x: number; z: number; yaw: number; nonce: number } | null
  resumeVehicle?: { driving: boolean; x: number; z: number; yaw: number } | null
  resumeClockSeconds?: number | null
  resumeCameraMode?: 'follow' | 'first' | 'photo' | null
  resumePitch?: number | null
  resumeSeat?: { x: number; z: number } | null
  resumePlace?: import('../settings').ResumePlace | null
  travelRequest?: { destinationId: string; nonce: number } | null
  onPlace?: (info: import('./worldTypes').PlaceInfo | null) => void
  onNotice?: (message: string) => void
  onVenueNear?: (info: import('./worldTypes').VenueNearInfo | null) => void
  onVenueInteract?: (info: import('./worldTypes').VenueNearInfo) => void
  onVenueObjectChange?: (objectKey: string, kind: string, state: Record<string, string | number | boolean | null>, version?: number) => void
  remoteObjects?: Record<string, { state: Record<string, string | number | boolean | null>; userId: string; nonce: number; version?: number }>
  venueToggle?: number
  onSeatChange?: (seat: { x: number; z: number; label: string } | null) => void
  onVehicleChange?: (state: { driving: boolean; x: number; z: number; yaw: number }) => void
  colourBlind?: 'none' | 'protan' | 'deutan' | 'tritan'
  remotePlayers?: PresencePlayer[]
  remoteEmotes?: Record<string, { emote: string; nonce: number }>
  worldEventHandlerRef?: { current: ((notice: unknown) => void) | null }
  /** Gateway venue-object persistence port (runtime-owned when provided). */
  worldObjectPort: WorldObjectPort
  /** Server vehicle driver-session port (cross-device cruiser state). */
  vehiclePort?: {
    getSession(): Promise<{ parked?: boolean; position?: [number, number, number] | null; yaw?: number } | null>
    postSession(action: 'enter' | 'exit' | 'heartbeat' | 'release', snap: { x: number; z: number; yaw: number }): Promise<unknown>
  } | null
  /** Venue NPC snapshot load/save port (server-persisted inhabitants). */
  venueNpcPort?: {
    load(): Promise<Record<string, unknown> | null>
    save(snapshot: Record<string, unknown>): Promise<void>
  } | null
  /** Server game-clock anchor port (display day sync on mount). */
  clockPort?: { anchor(): Promise<{ day_index?: number | null }> } | null
  /** Server Luna autonomy context port (A4): behaviour + speech. */
  lunaAutonomyPort?: { context(input: LunaAutonomyContextInput): Promise<LunaAutonomyContextResponse> } | null | null
  /** Luna speech hook (renders the autonomy context speech). */
  onLunaSpeech?: (line: string) => void
  /** Crafting resource nodes/stations (server state) for prompts + meshes. */
  craftingNodes?: ResourceNode[]
  craftingStations?: CraftingStation[]
  onStationNear?: (info: StationNearInfo | null) => void
  /** Anonymised echoes to render near the player. */
  echoes?: EchoView[]
  /** Honour reduced-motion: echoes stop replaying and hold a still pose. */
  echoReducedMotion?: boolean
  /** Disable lightning/strobe-like flashes. */
  reduceFlash?: boolean
  /** Server NPC-depth state keyed by npc_id (mood/energy/relationship/shop state). */
  npcDepth?: Record<string, import('../net/npcDepthApi').NpcDepthState>
  onEchoNear?: (echo: EchoView | null) => void
  onEchoInspect?: (echo: EchoView) => void
}

type Props = WorldCanvasProps

export function WorldCanvas({ avatar, look, paused, onNear, onInteract, onPosition, onClock, onNpcNear, onTalkNpc, onSeatPrompt, onBump, seatToggle = 0, carToggle = 0, quality, onQualityEffective, mode = 'play', photoFov = 55, photoToggle = 0, onCameraMode, emoteRequest = null, onFootstep, furniture = [], homeFloors = [], homeVerticalLinks = [], homeRooms = [], wallPaint, floorStyle, lightingPreset, roomLighting, photoStudio = false, lunaAppearance, pet = null, waypoint = null, onDrivingChange, baseFov = 58, lookSensitivity = 1, interactKey = 'e', keyBindings, southpaw = false, teleportRequest = null, resumeVehicle = null, resumeClockSeconds = null, resumeCameraMode = null, resumePitch = null, resumeSeat = null, resumePlace = null, travelRequest = null, onPlace, onNotice, onVenueNear, onVenueInteract, onVenueObjectChange, remoteObjects = {}, venueToggle = 0, onSeatChange, onVehicleChange, colourBlind = 'none', remotePlayers = [], remoteEmotes = {}, worldEventHandlerRef, worldObjectPort, vehiclePort = null, venueNpcPort = null, clockPort = null, lunaAutonomyPort = null, onLunaSpeech,   craftingNodes = [], craftingStations = [], onStationNear, echoes = [], echoReducedMotion = false, onEchoNear, onEchoInspect, npcDepth = {} }: Props) {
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
  const homeStructureRef = useRef<{ floors: HomeFloor[]; verticalLinks: HomeVerticalLink[]; rooms: { id: string; floor_id?: string }[] }>({ floors: homeFloors, verticalLinks: homeVerticalLinks, rooms: homeRooms })
  const homePlatformsRef = useRef<PlatformBox[]>([])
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
  const echoNearRef = useRef<EchoView | null>(null)
  const echoNearIdRef = useRef<string | null>(null)
  const echoRef = useRef<EchoView[]>(echoes)
  const onEchoNearRef = useRef(onEchoNear)
  const onEchoInspectRef = useRef(onEchoInspect)
  const echoReducedMotionRef = useRef(echoReducedMotion)
  const npcDepthRef = useRef<Record<string, import('../net/npcDepthApi').NpcDepthState>>(npcDepth)
  const craftingNodesRef = useRef<ResourceNode[]>(craftingNodes)
  const craftingStationsRef = useRef<CraftingStation[]>(craftingStations)
  const craftingRebuildRef = useRef<(() => void) | null>(null)
  const onStationNearRef = useRef(onStationNear)
  const lunaAutonomyPortRef = useRef(lunaAutonomyPort)
  const onLunaSpeechRef = useRef(onLunaSpeech)
  const lunaAutonomyModeRef = useRef<string | null>(null)
  const lunaAutonomyPollClock = useRef(0)
  const lunaProactiveCooldown = useRef(Date.now() - 570_000)
  const lunaAutonomyPlaceKey = useRef<string | null | undefined>(undefined)
  const inputControllerRef = useRef<InputController | null>(null)
  const avatarPresenceRef = useRef<ReturnType<typeof import('../../lib/avatar').createAvatar> | null>(null)
  const layoutRef = useRef<ReturnType<typeof buildWorld> | null>(null)
  const inputRef = useRef<InputState | null>(null)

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
  homeStructureRef.current = { floors: homeFloors, verticalLinks: homeVerticalLinks, rooms: homeRooms }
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
  echoRef.current = echoes
  onEchoNearRef.current = onEchoNear
  onEchoInspectRef.current = onEchoInspect
  echoReducedMotionRef.current = echoReducedMotion
  npcDepthRef.current = npcDepth
  craftingNodesRef.current = craftingNodes
  craftingStationsRef.current = craftingStations
  onStationNearRef.current = onStationNear
  lunaAutonomyPortRef.current = lunaAutonomyPort
  onLunaSpeechRef.current = onLunaSpeech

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
  }, [furniture, homeFloors, homeVerticalLinks, homeRooms])

  useEffect(() => {
    craftingRebuildRef.current?.()
  }, [craftingNodes])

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
    const worldRenderer = new WorldRenderer(host, {
      onQualityEffective: tier => onQualityEffectiveRef.current?.(tier),
    })
    const { scene, camera, renderer } = worldRenderer
    const layout = buildWorld(scene)
    layoutRef.current = layout
    cullTinyPropShadows(scene)
    const laneEnv = new LaneEnvironment(scene)
    const npcSim = new NpcSimulation(scene, (name, line) => onNoticeRef.current?.(`${name}: “${line}”`))
    const playerController = new PlayerController(scene, {
      spawn: layout.spawn,
      avatar,
      look,
      seats: layout.seats,
      resumePitch,
      resumeSeat,
      resumeInVenue: Boolean(resumePlaceRef.current),
      onSeatChange: seat => onSeatChangeRef.current?.(seat),
      onBump: () => onBumpRef.current?.(),
    })
    const player = playerController.player
    avatarPresenceRef.current = playerController.avatar
    ;(globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer = player
    ;(globalThis as unknown as { __oryScene?: THREE.Scene }).__oryScene = scene
    ;(globalThis as unknown as { __oryCamera?: THREE.Camera }).__oryCamera = camera
    ;(globalThis as unknown as { __oryTHREE?: typeof THREE }).__oryTHREE = THREE
    // Perf harness hook — draw calls/geometries/textures per frame.
    ;(globalThis as unknown as { __oryPerfStats?: () => ReturnType<WorldRenderer['stats']> }).__oryPerfStats = () => worldRenderer.stats()

    let luna = buildLuna(lunaAppearanceRef.current)
    luna.group.position.set(1.2, 1.4, 8)
    luna.group.scale.setScalar(0.62)
    scene.add(luna.group)
    lunaRebuildRef.current = () => {
      const previous = luna
      scene.remove(previous.group)
      // buildLuna creates fresh geometries/materials per rebuild: dispose the
      // old group or every appearance change leaks GPU memory.
      clearGroup(previous.group)
      luna = buildLuna(lunaAppearanceRef.current)
      luna.group.position.copy(previous.group.position)
      luna.group.scale.copy(previous.group.scale)
      scene.add(luna.group)
    }

    // Pack 6 placed furniture with a grow-in animation per piece.
    const furnitureGroup = new THREE.Group()
    furnitureGroup.name = 'placed-furniture'
    scene.add(furnitureGroup)
    const furnitureBorn = new Map<string, number>()
    let furnitureClock = 0
    const rebuildFurniture = () =>
      rebuildPlacedFurniture(furnitureGroup, furnitureRef.current, layout.colliders, furnitureBorn, furnitureClock, homeStructureRef.current)
      homePlatformsRef.current = homeFloorPlatforms(homeStructureRef.current.floors, homeStructureRef.current.verticalLinks)
    furnitureRebuildRef.current = rebuildFurniture
    rebuildFurniture()

    const petFollower = new PetFollower(scene)
    petRebuildRef.current = () => petFollower.rebuild(petRef.current)
    petFollower.rebuild(petRef.current)

    // Crafting resource nodes (server-synced positions; meshes rebuild when
    // the shell reloads crafting state, e.g. after a collect).
    const craftingGroup = new THREE.Group()
    craftingGroup.name = 'crafting-nodes'
    scene.add(craftingGroup)
    const rebuildCraftingNodes = () => {
      clearGroup(craftingGroup)
      for (const node of craftingNodesRef.current) {
        craftingGroup.add(createResourceNodeMesh(node))
      }
    }
    craftingRebuildRef.current = rebuildCraftingNodes
    rebuildCraftingNodes()

    const snapFollowers = () => playerController.snapFollowers(luna.group, petFollower.group)
    snapFollowers()

    const studioLight = new THREE.PointLight(0xffffff, 0, 9, 1.6)
    scene.add(studioLight)
    const ambientFx = new AmbientFx(scene)
    const waypointBeacon = new WaypointBeacon()
    scene.add(waypointBeacon.group)
    const echoLayer = new EchoLayer()
    scene.add(echoLayer.group)

    const resumeClock = resumeClockRef.current
    let elapsed = typeof resumeClock === 'number' && Number.isFinite(resumeClock) && resumeClock > 0 ? resumeClock : 0
    // Display-clock sync: jump the local clock forward to the server-anchored
    // day (preserving the within-day fraction) so HUD/season match rewards.
    if (clockPort) {
      void clockPort.anchor()
        .then(result => {
          const serverDay = result?.day_index
          if (typeof serverDay !== 'number' || !Number.isFinite(serverDay)) return
          const total = elapsed + 84
          const targetElapsed = serverDay * 240 + (total % 240) - 84
          if (targetElapsed > elapsed) elapsed = targetElapsed
        })
        .catch(() => undefined)
    }
    let last = performance.now()
    let frame = 0
    let fpsFrames = 0
    let fpsStart = performance.now()
    let debugAt = 0
    let positionClock = 0
    let lastSentYaw = 0
    let lastYawDispatchAt = -1
    let lastClockLabel = ''
    let windNow = 0
    const TITLE_SPOT = new THREE.Vector3(-0.7, 0, 0.6)

    const vehicleController = new VehicleController(scene, layout.car, player, {
      onDrivingChange: driving => onDrivingChangeRef.current?.(driving),
      onVehicleChange: state => onVehicleChangeRef.current?.(state),
      onBump: () => onBumpRef.current?.(),
      setAvatarVisible: visible => { playerController.avatar.mesh.visible = visible },
      resume: resumeVehicleRef.current,
      vehiclePort: vehiclePort ? { postSession: (action, snap) => vehiclePort.postSession(action, snap) } : undefined,
    })
    if (vehiclePort) {
      void vehiclePort.getSession()
        .then(session => { if (session) vehicleController.hydrateFromServer(session) })
        .catch(() => undefined)
    }
    carActionRef.current = () => vehicleController.toggle(() => playerController.clearSeat())

    const interaction = new InteractionSystem({
      onNear: target => { interactionRef.current = target; onNearRef.current(target) },
      onVenueNear: info => onVenueNearRef.current?.(info),
      onSeatPrompt: prompt => onSeatPromptRef.current?.(prompt),
      onNpcNear: info => onNpcNearRef.current?.(info),
      onStationNear: info => onStationNearRef.current?.(info),
    })

    let cam: CameraController | null = null
    const streaming = new WorldStreaming({
      scene,
      layout,
      player,
      worldObjects: worldObjectPort,
      onPlace: info => onPlaceRef.current?.(info),
      onNotice: message => onNoticeRef.current?.(message),
      onVenueInteract: info => onVenueInteractRef.current?.(info),
      onVenueObjectChange: (key, kind, state, version) => onVenueObjectChangeRef.current?.(key, kind, state, version),
      onVenueNearCleared: () => interaction.reportVenueNear(null),
      onPortalFade: fade => setPortalFade(fade),
      isDriving: () => vehicleController.driving,
      parkCarIfDriving: () => { if (vehicleController.driving) vehicleController.parkCar() },
      sitOnSeat: seat => { playerController.sitDown(seat); playerController.reportSeat() },
      standUpIfSeated: () => {
        if (playerController.sittingSeat) { playerController.standUp(); playerController.reportSeat() }
      },
      clearSeat: () => playerController.clearSeat(),
      snapFollowers,
      getElapsed: () => elapsed,
      getCameraMode: () => cam?.mode ?? 'follow',
      getVehicleSnapshot: () => vehicleController.snapshot(),
      getCompanionPositions: () => ({
        luna: { x: luna.group.position.x, z: luna.group.position.z },
        pet: { x: petFollower.group.position.x, z: petFollower.group.position.z },
      }),
      getSeated: () => playerController.sittingSeat
        ? { x: playerController.sittingSeat.x, z: playerController.sittingSeat.z }
        : null,
      onVenueNpcSnapshot: snapshot => {
        if (!venueNpcPort) return
        void venueNpcPort.save(snapshot as Record<string, unknown>).catch(() => undefined)
      },
    })
    if (venueNpcPort) {
      void venueNpcPort.load()
        .then(state => { if (state) streaming.hydrateVenueNpcAgents(state) })
        .catch(() => undefined)
    }

    streaming.startCityBuildings()
    if (worldEventHandlerRef) {
      worldEventHandlerRef.current = notice => streaming.handleCityWorldEvent(notice)
    }

    travelActionRef.current = destinationId => streaming.travelTo(destinationId)

    const input = emptyInput()
    inputRef.current = input

    cam = new CameraController({
      camera,
      player,
      colliders: () => streaming.colliders,
      driving: () => vehicleController.driving,
      sittingSeat: () => playerController.sittingSeat,
      input: () => input,
      vehicleSpeed: () => vehicleController.vehicle.speed,
      baseFov: () => baseFovRef.current,
      photoFov: () => photoFovRef.current,
      onModeChange: mode => onCameraModeRef.current?.(mode),
    })
    photoActionRef.current = () => cam?.togglePhoto()
    if (resumeCameraMode === 'first') cam.setMode('first')
    cam.update(0.016, true)

    const triggerInteract = () => {
      if (!cam) return
      const action = resolveInteract({
        isPhoto: cam.isPhoto,
        venueNear: interaction.venueNearInfo,
        streetSiteNear: interaction.streetSiteNear,
        playerInsideVenue: streaming.playerInsideVenue,
        driving: vehicleController.driving,
        near: interaction.near,
        npcNearId: interaction.npcNearId,
      })
      // Echoes are ambient: they only claim E when no explicit interaction
      // (mirror, station, venue, NPC, vehicle, …) is selected for this frame,
      // so the HUD prompt and the key handler always agree.
      if (action.type === 'none' && echoNearRef.current && !vehicleController.driving && modeRef.current === 'play') {
        onEchoInspectRef.current?.(echoNearRef.current)
        return
      }
      if (action.type === 'target' && action.target === 'car') {
        vehicleController.toggle(() => playerController.clearSeat())
        return
      }
      switch (action.type) {
        case 'venue':
          if (interaction.venueNearInfo) streaming.useVenueInteractive(interaction.venueNearInfo)
          break
        case 'enter-site':
          streaming.guidedThroughDoor(action.site, false)
          break
        case 'target':
          onInteractRef.current(action.target)
          break
        case 'npc':
          if (interaction.npcNearSource === 'venue') {
            streaming.rememberVenueNpc(action.npcId, interaction.npcNearInfo?.line ?? '')
          } else {
            npcSim.requestWave(action.npcId)
          }
          onTalkNpcRef.current?.()
          break
        default:
          break
      }
    }
    venueActionRef.current = () => triggerInteract()
    seatActionRef.current = () => playerController.toggleSeat()

    const inputController = new InputController({
      isPaused: () => pausedRef.current,
      isPlayMode: () => modeRef.current === 'play',
      isPhoto: () => cam?.isPhoto ?? false,
      isDriving: () => vehicleController.driving,
      interactKey: () => interactKeyRef.current,
      bindings: () => keyBindingsRef.current,
      sensitivity: () => sensitivityRef.current,
      southpaw: () => southpawRef.current,
      onInteract: () => triggerInteract(),
      onResetLook: () => playerController.resetLook(),
      onToggleFirst: () => cam?.toggleFirst(),
      onTogglePhoto: () => photoActionRef.current?.(),
      onToggleAutopilot: () => vehicleController.toggleAutopilot(),
      onEscapeCamera: () => { if (cam && cam.mode !== 'follow') cam.setMode('follow') },
      onToggleDebug: () => setDebugOn(value => !value),
      onDragLook: (dx, dy) => playerController.applyLook(dx, dy, 0.0034 * sensitivityRef.current),
      onDragPhoto: (dx, dy) => cam?.orbitBy(dx, dy),
      onPadLook: intent => {
        if (cam?.isPhoto) cam.orbitByIntent(intent.yaw, intent.pitch)
        else playerController.applyLook(-intent.yaw / 0.0034, -intent.pitch / 0.0034, 0.0034 * sensitivityRef.current)
      },
      onWheelPhoto: deltaY => cam?.zoomBy(deltaY),
    }, renderer.domElement, input)
    inputControllerRef.current = inputController

    worldRenderer.applyTier(qualityRef.current)

    teleportActionRef.current = (x, z, yaw) => {
      if (streaming.activeVenue) streaming.backToStreet(streaming.activeVenue.returnSpot)
      playerController.teleport(x, z, yaw)
      snapFollowers()
    }
    emoteActionRef.current = emote =>
      playerController.triggerEmote(emote, elapsed, () => petFollower.triggerSpin(elapsed))
    seekRef.current = seconds => { elapsed = Math.max(0, seconds) }

    const debugQuery = typeof globalThis.location !== 'undefined'
      && new URLSearchParams(globalThis.location.search).has('debug')
    if (import.meta.env.DEV || debugQuery) {
      ;(globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane =
        (seconds: number) => { if (Number.isFinite(seconds)) elapsed = Math.max(0, seconds) }
    }

    if (resumePlaceRef.current) streaming.resumeFromSave(resumePlaceRef.current)

    const animate = (now: number) => {
      frame = requestAnimationFrame(animate)
      const frameDt = Math.max(0, (now - last) / 1000)
      const dt = Math.min(0.05, frameDt)
      last = now
      elapsed += dt
      furnitureClock = elapsed
      for (const child of furnitureGroup.children) {
        // Cache the string id on the child: this loop runs every frame.
        const furnitureId = (child.userData.furnitureKey as string | undefined)
          ?? (child.userData.furnitureKey = String(child.userData.furnitureId))
        const born = furnitureBorn.get(furnitureId) ?? elapsed
        const grow = Math.min(1, Math.max(0, (elapsed - born) / 0.45))
        const eased = 1 - (1 - grow) * (1 - grow)
        child.scale.setScalar(Math.max(0.01, eased) * (Number(child.userData.furnitureScale) || 1))
      }
      studioLight.intensity = photoStudio && cam?.isPhoto ? 7 : 0
      if (studioLight.intensity > 0) studioLight.position.copy(camera.position)
      inputController.poll(dt)
      const wantsMove = input.forward || input.backward || input.left || input.right
      const photoActive = cam?.isPhoto ?? false
      if (photoActive && !pausedRef.current) cam?.panBy(dt)
      if (playerController.sittingSeat && wantsMove && !pausedRef.current && !photoActive) {
        playerController.standUp()
        playerController.reportSeat()
      }
      if (!pausedRef.current && streaming.guidedActive && !photoActive) {
        streaming.stepGuidedMove(Math.min(5, frameDt))
      } else if (!pausedRef.current && !streaming.transitioning && vehicleController.driving && !photoActive) {
        vehicleController.step(dt, input, streaming.vehicleColliders, waypointRef.current, elapsed, npcSim.pedestrianPositions())
      } else if (!pausedRef.current && !streaming.transitioning && !playerController.sittingSeat && !photoActive) {
        playerController.stepOnFoot(input, Math.min(0.5, frameDt), {
          elapsed,
          colliders: streaming.colliders,
          bounds: streaming.bounds,
          groundHeight: streaming.playerInsideVenue ? undefined : (x, z, y) => Math.max(
            platformGroundAt(layout.platforms, x, z, y),
            platformGroundAt(homePlatformsRef.current, x, z, y),
          ),
          wantsMove,
        })
      }
      const moving = !playerController.sittingSeat && !vehicleController.driving && (wantsMove || streaming.guidedActive) && !photoActive
      playerController.pose({
        dt,
        elapsed,
        mode: modeRef.current,
        titleSpot: TITLE_SPOT,
        driving: vehicleController.driving,
        firstPerson: cam?.isFirst ?? false,
        sitting: playerController.sittingSeat,
        moving,
        sprint: input.sprint,
        wind: windNow,
        glance: vehicleController.driving
          ? null
          : (streaming.playerInsideVenue
            ? streaming.nearestVenueNpc(player.position.x, player.position.z, 3)
            : npcSim.nearest(player.position.x, player.position.z, 3)),
      })
      playerController.updateFootsteps(moving, vehicleController.driving, ambientFx, surface => onFootstepRef.current?.(surface))

      const clock = laneEnv.update(dt, elapsed, modeRef.current, layout, renderer, scene)
      windNow = clock.wind
      ambientFx.update(dt, elapsed, clock.season)
      waypointBeacon.update(modeRef.current === 'play', waypointRef.current, player.position, elapsed)
      vehicleController.updateVisual(input, dt, clock.isNight)
      petFollower.update(dt, elapsed, player.position, player.yaw, moving, player.onGround)
      echoLayer.sync(echoRef.current)
      echoLayer.update(dt, elapsed, player.position, qualityRef.current.tier, echoReducedMotionRef.current)
      {
        const nearEcho = modeRef.current === 'play' && !vehicleController.driving
          ? echoLayer.nearest(player.position)
          : null
        const nextId = nearEcho?.echo_id ?? null
        if (nextId !== echoNearIdRef.current) {
          echoNearIdRef.current = nextId
          echoNearRef.current = nearEcho
          onEchoNearRef.current?.(nearEcho)
        }
      }
      npcSim.update({
        dt,
        elapsed,
        hour: clock.hour,
        playerPosition: player.position,
        wind: clock.wind,
        tier: qualityRef.current.tier,
        dayIndex: clock.dayIndex,
        weather: clock.weather,
        playerHasOuter: lookRef.current?.items.some(item => item.slot === 'outer') ?? false,
        remotePlayers: remotePlayersRef.current,
        remoteEmotes: remoteEmotesRef.current,
        isNight: clock.isNight,
        colliders: streaming.colliders,
        npcDepth: npcDepthRef.current,
      })
      streaming.applyRemoteObjects(remoteObjectsRef.current)
      if (clock.label !== lastClockLabel) {
        lastClockLabel = clock.label
        onClockRef.current?.({
          hour: clock.hour, label: clock.label, weather: clock.weather,
          isNight: clock.isNight, dayIndex: clock.dayIndex, elapsed,
        })
      }
      // A4: Luna's behaviour (follow / approach / ride / wait / stay) comes
      // from the live world facts plus the server autonomy context endpoint.
      // The mode drives real movement: ride = stay with the vehicle, approach
      // = close the gap to the player, follow = walk beside, wait/stay = hold.
      // Luna follows through doors and into interiors instead of freezing at
      // a threshold — the scene lerp + stuck recovery carry her across.
      const homeNow = player.position.x >= -5 && player.position.x <= 5
        && player.position.z >= 2 && player.position.z <= 20
      const lunaFacts = lunaBehaviourFactsFromWorld({
        driving: vehicleController.driving,
        playerInsideVenue: streaming.playerInsideVenue,
        player: { x: player.position.x, z: player.position.z },
        luna: { x: luna.group.position.x, z: luna.group.position.z },
        home: homeNow,
      })
      const placeKey = streaming.activeVenue?.site.destinationId ?? null
      if (lunaAutonomyPlaceKey.current !== undefined && lunaAutonomyPlaceKey.current !== placeKey) {
        lunaProactiveCooldown.current = Date.now()
      }
      lunaAutonomyPlaceKey.current = placeKey
      if (lunaAutonomyPortRef.current) {
        if (Date.now() - lunaAutonomyPollClock.current > 1000) {
          lunaAutonomyPollClock.current = Date.now()
          // A venue can be streamed in while the player is still on the street.
          const placeName = streaming.playerInsideVenue && streaming.activeVenue
            ? streaming.activeVenue.site.name
            : null
          void lunaAutonomyPortRef.current.context({
            activity: lunaFacts.activity,
            location: placeName ?? 'lane',
            place_name: placeName,
            weather: clock.weather,
            hour: clock.hour,
            distance: lunaFacts.distance,
            same_place: lunaFacts.samePlace,
          }).then(response => {
            if (response?.behaviour?.mode) lunaAutonomyModeRef.current = response.behaviour.mode
            // Only speak proactively when allowed (not muted/quiet, cooldown
            // respected) — the autonomy context describes behaviour, but the
            // companion actually executes it in the world via movement below.
            if (typeof response?.speech === 'string' && response.speech
              && proactiveAllowed({
                enabled: true,
                quietMode: false,
                lastSentEpoch: lunaProactiveCooldown.current,
                nowEpoch: Date.now(),
                cooldownSeconds: 600,
              })) {
              lunaProactiveCooldown.current = Date.now()
              onLunaSpeechRef.current?.(response.speech)
            }
          }).catch(() => undefined)
        }
      }
      const lunaCtxMode = lunaModeWithContext(lunaFacts, lunaFacts.waitingAtThresholdSeconds ?? 0)
      const mode = lunaCtxMode.mode ?? resolveLunaMode(lunaFacts)
      const shouldEncourageFollow = lunaCtxMode.shouldEncourageFollow
      // Ride mode: when driving, Luna stays near the cruiser; when not
      // driving but told to ride, she heads toward the parked car so the
      // player can get in together.
let lunaTarget: THREE.Vector3
      if (mode === 'ride' && !vehicleController.driving) {
        lunaTarget = new THREE.Vector3(layout.car.x, 0, layout.car.z)
      } else {
        const target2d = lunaTargetForFacts(lunaFacts, {
          x: luna.group.position.x, z: luna.group.position.z,
        }, { x: player.position.x, z: player.position.z }, player.yaw)
        lunaTarget = new THREE.Vector3(target2d.x, 0, target2d.z)
      }
      // Approach mode: close the gap faster by stepping ahead of the player.
      if (mode === 'approach') {
        const ahead = player.position.clone()
        ahead.x -= Math.sin(player.yaw) * 1.5
        ahead.z -= Math.cos(player.yaw) * 1.5
        lunaTarget = new THREE.Vector3(ahead.x, 0, ahead.z)
      }
      // Wait/stay modes: hold position instead of following (target = where
      // she already is, so the lerp keeps her put while she still faces the player).
      const holding = mode === 'wait' || mode === 'stay'
      if (holding) {
        lunaTarget = new THREE.Vector3(luna.group.position.x, 0, luna.group.position.z)
      }
      // If we should encourage follow (Luna waited too long at threshold), nudge
      // toward the player rather than holding position.
      if (shouldEncourageFollow && mode !== 'follow') {
        lunaTarget = new THREE.Vector3(player.position.x, 0, player.position.z)
      }
      // Nearby NPC for Luna to acknowledge (react to other inhabitants).
      const nearbyNpc = npcSim.nearest(player.position.x, player.position.z, 3)
      luna.animate(dt, lunaTarget, elapsed, player.yaw, clock.hour, {
        colliders: streaming.colliders,
        nearbyNpcId: nearbyNpc ? nearbyNpc.npc.id : null,
      })
      if (cam) {
        if (modeRef.current === 'play') cam.update(dt)
        else cam.updateCinematic(dt, modeRef.current, elapsed)
      }
      positionClock += dt
      // Dispatch on the 120 ms cadence, but also promptly (throttled to
      // 300 ms) when yaw has swung materially since the last send: at low
      // frame rates the dt-capped cadence can lag ~0.5 s behind a turn,
      // which would make yaw-dependent gameplay (e.g. climbing grips read
      // store yaw) judge a turn that has already happened as not happened.
      let yawDelta = Math.abs(player.yaw - lastSentYaw) % (Math.PI * 2)
      if (yawDelta > Math.PI) yawDelta = Math.PI * 2 - yawDelta
      const yawJump = yawDelta > 0.5 && elapsed - lastYawDispatchAt > 0.3
      if (positionClock > 0.12 || yawJump) {
        positionClock = 0
        lastSentYaw = player.yaw
        lastYawDispatchAt = elapsed
        onPositionRef.current(player.position.x, player.position.z, player.yaw, player.pitch)
      }

      streaming.updateLod(dt, player.position, qualityRef.current.tier)
      if (!pausedRef.current && modeRef.current === 'play' && !streaming.transitioning && !cam?.isPhoto) {
        streaming.manageVenueStreaming()
        streaming.evaluateVenueZone()
      }
      playerController.seatNear = playerController.sittingSeat
        ? null
        : playerController.nearestSeat(streaming.activeVenue?.seats ?? [])
      vehicleController.updateCarNear()
      const av = streaming.activeVenue
      let insideVenue = null as Parameters<InteractionSystem['update']>[0]['insideVenue']
      if (av && streaming.playerInsideVenue) {
        const local = worldToLocal(av.site, av.size, player.position)
        insideVenue = {
          site: av.site,
          size: av.size,
          interactives: av.build.interactives,
          atExitGap: local.z > av.size.depth / 2 - 0.7 && Math.abs(local.x) < 1.8,
        }
      }
      const vehicleSnap = vehicleController.snapshot()
      interaction.update({
        paused: pausedRef.current,
        isPlayMode: modeRef.current === 'play',
        transitioning: streaming.transitioning,
        isPhoto: cam?.isPhoto ?? false,
        driving: vehicleController.driving,
        playerInsideVenue: streaming.playerInsideVenue,
        player: { x: player.position.x, y: player.position.y, z: player.position.z },
        destinationSites: [...layout.destinationSites, ...dynamicSites()],
        carDistance: vehicleController.driving ? 0 : Math.hypot(player.position.x - vehicleSnap.x, player.position.z - vehicleSnap.z),
        sitting: playerController.sittingSeat,
        seatNear: playerController.seatNear,
        distances: {
          mirror: player.position.distanceTo(layout.mirror),
          studio: player.position.distanceTo(layout.studio),
          trial: player.position.distanceTo(layout.trial),
          boutique: player.position.distanceTo(layout.boutique),
          cafe: layout.cafe ? player.position.distanceTo(layout.cafe) : Infinity,
          wardrobe: player.position.distanceTo(layout.wardrobe),
          secret: player.position.distanceTo(layout.secret),
          rooftopSecret: player.position.distanceTo(layout.secretRooftop),
        },
        insideVenue,
        craftingNear: craftingNearFor(player.position, craftingNodesRef.current, craftingStationsRef.current),
        npcNear: npcSim.nearest(player.position.x, player.position.z, 2.6),
        venueNpcNear: (() => {
          const venueNpc = streaming.nearestVenueNpc(player.position.x, player.position.z, 2.6)
          if (!venueNpc) return null
          return {
            id: venueNpc.npcId,
            name: venueNpc.name,
            line: venueNpc.line,
            activity: venueNpc.activity,
            x: venueNpc.x,
            z: venueNpc.z,
            source: 'venue',
          }
        })(),
        clock,
        lunaAccessory: lunaAppearanceRef.current?.accessory,
        heardBond: npcId => npcSim.heardBond(npcId, player.position.x, player.position.z),
      })
      streaming.updateLife(dt, elapsed, player.position)

      fpsFrames += 1
      if (now - fpsStart >= 700) {
        const fps = Math.round((fpsFrames * 1000) / (now - fpsStart))
        if (fpsRef.current) fpsRef.current.textContent = `${fps} fps`
        fpsFrames = 0
        fpsStart = now
      }
      worldRenderer.applyTier(qualityRef.current)
      worldRenderer.render(dt)
      if (debugRef.current && now - debugAt > 500) {
        debugAt = now
        const stats = worldRenderer.stats()
        debugRef.current.textContent =
          `fps ${fpsRef.current?.textContent ?? '—'} · calls ${stats.calls} · tris ${stats.triangles} · geo ${stats.geometries} · tex ${stats.textures}`
      }
    }
    frame = requestAnimationFrame(animate)

    return () => {
      cancelAnimationFrame(frame)
      inputController.dispose()
      inputControllerRef.current = null
      worldRenderer.dispose()
      npcSim.dispose()
      echoLayer.dispose()
      waypointBeacon.dispose()
      laneEnv.dispose()
      delete (globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer
      delete (globalThis as unknown as { __oryScene?: THREE.Scene }).__oryScene
      delete (globalThis as unknown as { __oryCamera?: THREE.Camera }).__oryCamera
      delete (globalThis as unknown as { __oryTHREE?: typeof THREE }).__oryTHREE
      delete (globalThis as unknown as { __oryPerfStats?: unknown }).__oryPerfStats
      delete (globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane
      avatarPresenceRef.current = null
      inputRef.current = null
      travelActionRef.current = null
      venueActionRef.current = null
      if (worldEventHandlerRef) worldEventHandlerRef.current = null
      streaming.dispose()
      seatActionRef.current = null
      photoActionRef.current = null
      emoteActionRef.current = null
      furnitureRebuildRef.current = null
      lunaRebuildRef.current = null
      petRebuildRef.current = null
      craftingRebuildRef.current = null
      clearGroup(craftingGroup)
      teleportActionRef.current = null
      seekRef.current = null
      ambientFx.dispose()
      carActionRef.current = null
      vehicleController.dispose()
      playerController.dispose()
    }
    // Mount once: systems read live props through refs above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    avatarPresenceRef.current?.setAppearance(avatar, outfitPieces(look))
  }, [avatar, look])

  useEffect(() => {
    const layout = layoutRef.current
    if (!layout) return
    applyHomeAppearance(layout, { wallPaint, floorStyle, lightingPreset, roomLighting })
  }, [wallPaint, floorStyle, lightingPreset, roomLighting])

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
      <TouchControls onTouch={touch} onInteractTap={() => venueActionRef.current?.()} />
    </div>
  )
}

