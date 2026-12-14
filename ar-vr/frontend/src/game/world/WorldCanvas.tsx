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
import { LaneNpcLayer } from './laneNpcs'
import { RemotePlayerLayer } from './remotePlayers'
import type { PresencePlayer } from '../../lib/presence'
import { lineAt, segmentAt } from './npcSchedule'
import { lookAngles } from './characterLife'
import { CameraController } from './cameraController'
import { exposureForDaylight, resolveQuality, type EffectiveTier, type ResolvedQuality } from './quality'
import { RenderPipeline } from './rendererPipeline'

export type NearTarget = 'mirror' | 'studio' | 'seat' | 'boutique' | 'trial' | 'cafe' | 'car' | 'wardrobe' | 'secret' | null

export interface NpcNear {
  id: string
  name: string
  line: string
  activity?: string
  x: number
  z: number
}

export interface LaneTimeInfo {
  hour: number
  label: string
  weather: string
  isNight: boolean
  dayIndex: number
  /** Raw seconds on the Lane clock (for resume/continuity). */
  elapsed: number
}

interface Props {
  avatar: AvatarProps
  look: Look | null
  paused: boolean
  onNear: (target: NearTarget) => void
  onInteract: (target: NearTarget) => void
  onPosition: (x: number, z: number, yaw: number) => void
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
  mode?: 'play' | 'title' | 'avatar' | 'arrive' | 'reveal'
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
  }))
}

export function WorldCanvas({ avatar, look, paused, onNear, onInteract, onPosition, onClock, onNpcNear, onTalkNpc, onSeatPrompt, onBump, seatToggle = 0, carToggle = 0, quality, onQualityEffective, mode = 'play', photoFov = 55, photoToggle = 0, onCameraMode, emoteRequest = null, onFootstep, furniture = [], wallPaint, floorStyle, lightingPreset, photoStudio = false, lunaAppearance, pet = null, waypoint = null, onDrivingChange, baseFov = 58, lookSensitivity = 1, interactKey = 'e', southpaw = false, teleportRequest = null, resumeVehicle = null, resumeClockSeconds = null, resumeCameraMode = null, resumePitch = null, resumeSeat = null, onSeatChange, onVehicleChange, colourBlind = 'none', remotePlayers = [], remoteEmotes = {} }: Props) {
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
  const southpawRef = useRef(southpaw)
  const remotePlayersRef = useRef<PresencePlayer[]>(remotePlayers)
  const remoteEmotesRef = useRef(remoteEmotes)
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
  onVehicleChangeRef.current = onVehicleChange
  baseFovRef.current = baseFov
  sensitivityRef.current = lookSensitivity
  interactKeyRef.current = interactKey
  southpawRef.current = southpaw
  remotePlayersRef.current = remotePlayers
  remoteEmotesRef.current = remoteEmotes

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
    const host = hostRef.current
    if (!host) return
    const scene = new THREE.Scene()
    const layout = buildWorld(scene)
    layoutRef.current = layout
    // Perf: tiny props (<0.35m) do not cast shadows — big call saving in the
    // shadow pass for near-zero visual difference at Lane scale.
    scene.traverse(obj => {
      const mesh = obj as THREE.Mesh
      if (!mesh.isMesh || !mesh.geometry) return
      mesh.geometry.computeBoundingSphere()
      const radius = mesh.geometry.boundingSphere?.radius ?? 0
      const scaleY = Math.abs(mesh.scale.y) || 1
      if (radius * scaleY < 0.35) mesh.castShadow = false
    })
    // Day/night sky, sun/moon and rain from the tested environment module.
    const environment = createEnvironment()
    scene.add(environment.group)
    const npcLayer = new LaneNpcLayer(clockState(0).hour)
    scene.add(npcLayer.group)
    // Priority 4: remote visitors (presence socket) as rigged avatars.
    const remoteLayer = new RemotePlayerLayer()
    scene.add(remoteLayer.group)
    let lastRemoteSync: PresencePlayer[] | null = null
    const camera = new THREE.PerspectiveCamera(58, 1, 0.1, 120)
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

    const player = createPlayer(layout.spawn)
    if (Number.isFinite(resumePitch)) player.pitch = Math.max(-1.2, Math.min(1.2, resumePitch as number))
    ;(globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer = player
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
    if (resumeSeat && Number.isFinite(resumeSeat.x) && Number.isFinite(resumeSeat.z)) {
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
    const toggleCar = () => {
      if (driving) {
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

    // Walk-to-waypoint beacon: a soft gold ring + light column so "Guide me"
    // points at an actual spot in the world rather than only narrating it.
    const waypointMarker = new THREE.Group()
    waypointMarker.name = 'waypoint-beacon'
    const beaconRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.85, 0.06, 8, 40),
      new THREE.MeshBasicMaterial({ color: 0xd8b98a, transparent: true, opacity: 0.85, depthWrite: false }),
    )
    beaconRing.rotation.x = -Math.PI / 2
    const beaconBeam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.05, 0.05, 4.4, 8, 1, true),
      new THREE.MeshBasicMaterial({ color: 0xd8b98a, transparent: true, opacity: 0.32, depthWrite: false }),
    )
    beaconBeam.position.y = 2.2
    waypointMarker.add(beaconRing, beaconBeam)
    waypointMarker.visible = false
    scene.add(waypointMarker)

    // Bump feedback: sustained input with almost no displacement = solid.
    let bumpTime = 0
    let lastBumpAt = -10
    let frame = 0
    let fpsFrames = 0
    let fpsStart = performance.now()
    // Resume the Lane clock where the player left off (world day, weather,
    // season and night all derive from this), clamped to a sane value.
    const resumeClock = resumeClockRef.current
    let elapsed = typeof resumeClock === 'number' && Number.isFinite(resumeClock) && resumeClock > 0
      ? resumeClock
      : 0
    let last = performance.now()
    let positionClock = 0
    let lastClockLabel = ''

    // Dev/test only: let browser tests seek the Lane clock (night/rain)
    // instead of waiting minutes of real time. `seconds` is loop elapsed
    // (0 = arrival morning; see laneClock.clockState). Never installed in
    // production builds.
    if (import.meta.env.DEV) {
      ;(globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane =
        (seconds: number) => {
          if (Number.isFinite(seconds)) elapsed = Math.max(0, seconds)
        }
    }

    // Pack 4/11 camera controller: follow / first-person / photo + cinematic poses.
    const cam = new CameraController({
      camera,
      player,
      colliders: () => layout.colliders,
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
      if (interactionRef.current) onInteractRef.current(interactionRef.current)
      else if (npcNearRef.current) {
        npcLayer.requestWave(npcNearRef.current)
        onTalkNpcRef.current?.()
      }
    }

    const inputController = new InputController({
      isPaused: () => pausedRef.current,
      isPlayMode: () => modeRef.current === 'play',
      isPhoto: () => cam.isPhoto,
      isDriving: () => driving,
      interactKey: () => interactKeyRef.current,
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
      player.position.set(x, 0, z)
      player.yaw = yaw
      player.pitch = 0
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
      if (!pausedRef.current && driving && !photoActive) {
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
        stepVehicle(player, vehicle, input, dt, layout.colliders, vehicleScratch, { minX: -7.3, maxX: 7.3, minZ: -25.4, maxZ: 8 })
        if (beforeSpeed > 7 && vehicle.speed === 0 && elapsed - lastBumpAt > 3.5) {
          lastBumpAt = elapsed
          onBumpRef.current?.()
        }
      } else if (!pausedRef.current && !sittingSeat && !photoActive) {
        const beforeX = player.position.x
        const beforeZ = player.position.z
        stepPlayer(player, input, dt, { canJump: true, canSprint: true, canCrouch: true }, layout.colliders)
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
      avatarPresence.mesh.rotation.y = modeRef.current === 'avatar' ? elapsed * 0.55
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
      const beaconTarget = waypointRef.current
      if (beaconTarget && modeRef.current === 'play') {
        const beaconDistance = Math.hypot(player.position.x - beaconTarget.x, player.position.z - beaconTarget.z)
        waypointMarker.visible = beaconDistance > 2.2
        waypointMarker.position.set(beaconTarget.x, 0.06, beaconTarget.z)
        const pulse = 1 + Math.sin(elapsed * 2.4) * 0.08
        beaconRing.scale.setScalar(pulse)
        ;(beaconBeam.material as THREE.MeshBasicMaterial).opacity = 0.22 + (Math.sin(elapsed * 2.4) * 0.5 + 0.5) * 0.18
      } else {
        waypointMarker.visible = false
      }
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
      layout.festival.visible = clock.dayIndex % 14 === 6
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
      npcLayer.update(dt, clock.hour, player.position, clock.wind, qualityRef.current.tier, clock.dayIndex)
      if (remotePlayersRef.current !== lastRemoteSync) {
        lastRemoteSync = remotePlayersRef.current
        remoteLayer.sync(lastRemoteSync)
      }
      remoteLayer.update(dt, elapsed, remoteEmotesRef.current)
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
        onPositionRef.current(player.position.x, player.position.z, player.yaw)
      }

      const mirrorDistance = player.position.distanceTo(layout.mirror)
      const studioDistance = player.position.distanceTo(layout.studio)
      const boutiqueDistance = player.position.distanceTo(layout.boutique)
      const trialDistance = player.position.distanceTo(layout.trial)
      const cafeDistance = layout.cafe ? player.position.distanceTo(layout.cafe) : Infinity
      const wardrobeDistance = player.position.distanceTo(layout.wardrobe)
      const secretDistance = player.position.distanceTo(layout.secret)
      const carDistance = driving ? 0 : Math.hypot(player.position.x - carParkX, player.position.z - carParkZ)
      carNear = !driving && carDistance < 3.2
      seatNear = sittingSeat ? null : nearestSeat()
      const next: NearTarget = sittingSeat
        ? 'seat'
        : driving
          ? 'car'
          : mirrorDistance < 2.6 ? 'mirror' : studioDistance < 5.8 ? 'studio'
            : trialDistance < 2.6 ? 'trial' : boutiqueDistance < 2.6 ? 'boutique'
              : cafeDistance < 2.6 ? 'cafe' : wardrobeDistance < 2.4 ? 'wardrobe' : secretDistance < 2.8 ? 'secret' : carDistance < 3.2 ? 'car'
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

      const npcNear = npcLayer.nearest(player.position.x, player.position.z, 2.6)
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
      environment.dispose()
      delete (globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer
      delete (globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane
      avatarRef.current = null
      inputRef.current = null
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

  // Pack 6 paint / floors / lighting presets applied to the live house.
  useEffect(() => {
    const layout = layoutRef.current
    if (!layout) return
    const zones = layout.zoneMaterials
    const paint = (key: string, color: string | undefined) => {
      if (color && zones[key as keyof typeof zones]) zones[key as keyof typeof zones].color.set(color)
    }
    paint('living', wallPaint?.living)
    paint('bedroom', wallPaint?.bedroom)
    paint('kitchen', wallPaint?.kitchen)
    paint('bath', wallPaint?.bath)
    const floorColors: Record<string, number> = { wood: 0x54402f, tile: 0x8a939e, carpet: 0x6e3c34 }
    if (floorStyle && floorColors[floorStyle] !== undefined) layout.floorMaterial.color.setHex(floorColors[floorStyle])
    const presets: Record<string, { hemi: number; hemiColor: number; mirror: number; mirrorColor: number }> = {
      warm: { hemi: 0.95, hemiColor: 0xcfe0f2, mirror: 10, mirrorColor: 0xffc98a },
      bright: { hemi: 1.3, hemiColor: 0xffffff, mirror: 14, mirrorColor: 0xfff6e0 },
      romantic: { hemi: 0.65, hemiColor: 0xffc98a, mirror: 7, mirrorColor: 0xff9db0 },
      studio: { hemi: 1.15, hemiColor: 0xe8f0ff, mirror: 13, mirrorColor: 0xffffff },
    }
    const preset = presets[lightingPreset ?? 'warm'] ?? presets.warm
    layout.houseLights.hemi.intensity = preset.hemi
    layout.houseLights.hemi.color.setHex(preset.hemiColor)
    layout.houseLights.mirror.intensity = preset.mirror
    layout.houseLights.mirror.color.setHex(preset.mirrorColor)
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
      {debugOn && (
        <div className="ory-debug-overlay" role="status">
          <span ref={debugRef}>measuring…</span>
          <label>
            Lane time scrub
            <input
              type="range" min={0} max={480} step={5} defaultValue={0} aria-label="Debug time scrubber"
              onChange={event => seekRef.current?.(Number(event.target.value))}
            />
          </label>
          <span className="ory-row">
            <button type="button" onClick={() => teleportActionRef.current?.(0, 9, 0)}>Home</button>
            <button type="button" onClick={() => teleportActionRef.current?.(0, -20, 0)}>Studio</button>
            <button type="button" onClick={() => teleportActionRef.current?.(5.4, -12, 0)}>Café</button>
          </span>
        </div>
      )}
      <div className="ory-touch-move" aria-label="Touch movement">
        <button type="button" onPointerDown={() => touch('forward', true)} onPointerUp={() => touch('forward', false)} onPointerLeave={() => touch('forward', false)} aria-label="Move forward">▲</button>
        <div>
          <button type="button" onPointerDown={() => touch('left', true)} onPointerUp={() => touch('left', false)} onPointerLeave={() => touch('left', false)} aria-label="Move left">◀</button>
          <button type="button" onClick={() => onInteract(interactionRef.current)} aria-label="Interact">E</button>
          <button type="button" onPointerDown={() => touch('right', true)} onPointerUp={() => touch('right', false)} onPointerLeave={() => touch('right', false)} aria-label="Move right">▶</button>
        </div>
        <button type="button" onPointerDown={() => touch('backward', true)} onPointerUp={() => touch('backward', false)} onPointerLeave={() => touch('backward', false)} aria-label="Move backward">▼</button>
      </div>
    </div>
  )
}
