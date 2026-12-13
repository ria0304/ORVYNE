import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { applyLook, createPlayer, createVehicleState, emptyInput, stepPlayer, stepVehicle, type InputState, type VehicleState } from '../../lib/player'
import { createCarModel, type CarModel } from '../../lib/vehicleModel'
import { createAvatar, type AvatarEmote, type AvatarOutfitPiece, type AvatarPresence } from '../../lib/avatar'
import { surfaceAt, SURFACE_DUST_COLOR, type FootstepSurface } from './footsteps'
import { garmentKind } from '../../lib/garment'
import { createEnvironment } from '../../lib/environment'
import { currentGamepadState, gamepadButtonPressed, gamepadFirstPersonIntent } from '../../lib/input'
import type { AvatarProps } from '../avatar/types'
import type { Look } from '../state/types'
import { buildLuna, buildWorld, type SeatSpot } from './scene'
import { clockState, daylightFor, SEASON } from './laneClock'
import { LaneNpcLayer } from './laneNpcs'
import { lineAt, segmentAt } from './npcSchedule'
import { lookAngles } from './characterLife'
import { dampFactor, firstPersonPose, followPose, fovForSpeed, photoPose, segmentHitT } from './cameraRig'
import { exposureForDaylight, resolveQuality, type EffectiveTier, type ResolvedQuality } from './quality'
import { RenderPipeline } from './rendererPipeline'

export type NearTarget = 'mirror' | 'studio' | 'seat' | 'boutique' | 'trial' | 'cafe' | 'car' | 'wardrobe' | null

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
}

function outfitPieces(look: Look | null): AvatarOutfitPiece[] {
  if (!look) return []
  return look.items.map(item => ({
    kind: garmentKind(item.category),
    slot: item.slot,
    color: item.color,
    name: item.name,
  }))
}

export function WorldCanvas({ avatar, look, paused, onNear, onInteract, onPosition, onClock, onNpcNear, onTalkNpc, onSeatPrompt, onBump, seatToggle = 0, carToggle = 0, quality, onQualityEffective, mode = 'play', photoFov = 55, photoToggle = 0, onCameraMode, emoteRequest = null, onFootstep }: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const fpsRef = useRef<HTMLSpanElement>(null)
  const pausedRef = useRef(paused)
  const onNearRef = useRef(onNear)
  const onInteractRef = useRef(onInteract)
  const onPositionRef = useRef(onPosition)
  const onClockRef = useRef(onClock)
  const onNpcNearRef = useRef(onNpcNear)
  const onTalkNpcRef = useRef(onTalkNpc)
  const onSeatPromptRef = useRef(onSeatPrompt)
  const onBumpRef = useRef(onBump)
  const qualityRef = useRef<ResolvedQuality>(quality ?? resolveQuality('auto', 1, false))
  const onQualityEffectiveRef = useRef(onQualityEffective)
  const modeRef = useRef(mode)
  const cameraModeRef = useRef<'follow' | 'first' | 'photo'>('follow')
  const photoFovRef = useRef(photoFov)
  const onCameraModeRef = useRef(onCameraMode)
  const photoActionRef = useRef<(() => void) | null>(null)
  const photoToggleSeenRef = useRef(photoToggle)
  const emoteActionRef = useRef<((emote: Exclude<AvatarEmote, 'none'>) => void) | null>(null)
  const emoteSeenRef = useRef(0)
  const onFootstepRef = useRef(onFootstep)
  const seatActionRef = useRef<(() => void) | null>(null)
  const seatToggleSeenRef = useRef(seatToggle)
  const carActionRef = useRef<(() => void) | null>(null)
  const carToggleSeenRef = useRef(carToggle)
  const interactionRef = useRef<NearTarget>(null)
  const npcNearRef = useRef<string | null>(null)
  const avatarRef = useRef<AvatarPresence | null>(null)
  const inputRef = useRef<InputState | null>(null)
  const touchPressedRef = useRef(new Set<keyof InputState>())
  pausedRef.current = paused
  onNearRef.current = onNear
  onInteractRef.current = onInteract
  onPositionRef.current = onPosition
  onClockRef.current = onClock
  onNpcNearRef.current = onNpcNear
  onTalkNpcRef.current = onTalkNpc
  onSeatPromptRef.current = onSeatPrompt
  onBumpRef.current = onBump
  qualityRef.current = quality ?? qualityRef.current
  onQualityEffectiveRef.current = onQualityEffective
  modeRef.current = mode
  photoFovRef.current = photoFov
  onCameraModeRef.current = onCameraMode
  onFootstepRef.current = onFootstep

  useEffect(() => {
    if (seatToggleSeenRef.current === seatToggle) return
    seatToggleSeenRef.current = seatToggle
    seatActionRef.current?.()
  }, [seatToggle])

  useEffect(() => {
    if (photoToggleSeenRef.current === photoToggle) return
    photoToggleSeenRef.current = photoToggle
    photoActionRef.current?.()
  }, [photoToggle])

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
    // Day/night sky, sun/moon and rain from the tested environment module.
    const environment = createEnvironment()
    scene.add(environment.group)
    const npcLayer = new LaneNpcLayer(clockState(0).hour)
    scene.add(npcLayer.group)
    const camera = new THREE.PerspectiveCamera(58, 1, 0.1, 120)
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2))
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.5
    host.appendChild(renderer.domElement)
    // Pack 2 graphics tiers: composer behind direct-render fallback.
    const pipeline = new RenderPipeline(renderer, scene, camera, tier => onQualityEffectiveRef.current?.(tier))
    pipeline.resize(Math.max(1, host.clientWidth), Math.max(1, host.clientHeight))
    pipeline.applyTier(qualityRef.current)

    const player = createPlayer(layout.spawn)
    ;(globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer = player
    const avatarPresence = createAvatar(avatar, outfitPieces(look))
    avatarRef.current = avatarPresence
    scene.add(avatarPresence.mesh)
    const luna = buildLuna()
    luna.group.position.set(1.2, 1.4, 8)
    luna.group.scale.setScalar(0.62)
    scene.add(luna.group)

    // Pack 4 footstep dust: a small recycled Points pool at the feet.
    const DUST_N = 90
    const dustPos = new Float32Array(DUST_N * 3).fill(-10)
    const dustVel = new Float32Array(DUST_N * 3)
    const dustLife = new Float32Array(DUST_N)
    let dustCursor = 0
    const dustGeo = new THREE.BufferGeometry()
    dustGeo.setAttribute('position', new THREE.BufferAttribute(dustPos, 3))
    const dustMat = new THREE.PointsMaterial({
      color: SURFACE_DUST_COLOR.pavement, size: 0.09, transparent: true, opacity: 0.5,
      depthWrite: false, sizeAttenuation: true,
    })
    const dust = new THREE.Points(dustGeo, dustMat)
    dust.frustumCulled = false
    scene.add(dust)
    const spawnDust = (x: number, z: number, surface: FootstepSurface) => {
      dustMat.color.setHex(SURFACE_DUST_COLOR[surface])
      for (let n = 0; n < 2; n++) {
        const i = dustCursor
        dustCursor = (dustCursor + 1) % DUST_N
        dustPos[i * 3] = x + (Math.random() - 0.5) * 0.22
        dustPos[i * 3 + 1] = 0.06
        dustPos[i * 3 + 2] = z + (Math.random() - 0.5) * 0.22
        dustVel[i * 3] = (Math.random() - 0.5) * 0.35
        dustVel[i * 3 + 1] = 0.35 + Math.random() * 0.3
        dustVel[i * 3 + 2] = (Math.random() - 0.5) * 0.35
        dustLife[i] = 0.55
      }
    }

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
    seatActionRef.current = () => {
      if (sittingSeat) standUp()
      else if (seatNear) sitDown(seatNear)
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
    let carParkX = layout.car.x
    let carParkZ = layout.car.z
    let carParkYaw = 0
    const toggleCar = () => {
      if (driving) {
        driving = false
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
        driving = true
        player.position.set(carParkX, 0, carParkZ)
        player.yaw = carParkYaw
        player.pitch = 0
        avatarPresence.mesh.visible = false
      }
    }
    carActionRef.current = toggleCar

    // Bump feedback: sustained input with almost no displacement = solid.
    let bumpTime = 0
    let lastBumpAt = -10
    const pressed = new Set<string>()
    let dragging = false
    let dragMoved = false
    let lastX = 0
    let lastY = 0
    let frame = 0
    let fpsFrames = 0
    let fpsStart = performance.now()
    let elapsed = 0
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

    // Pack 4 camera modes: follow (smoothed) / first-person / photo free-cam.
    let bobPhase = 0
    let photoYaw = player.yaw
    let photoPitch = 0.18
    let photoDist = 5
    const photoFocus = new THREE.Vector3(player.position.x, 1.3, player.position.z)
    const smoothedLook = new THREE.Vector3(player.position.x, 1.25, player.position.z)
    const camTmp = new THREE.Vector3()
    const setCameraMode = (next: 'follow' | 'first' | 'photo') => {
      if (cameraModeRef.current === next) return
      cameraModeRef.current = next
      if (next === 'photo') {
        photoFocus.set(player.position.x, 1.3, player.position.z)
        photoYaw = player.yaw
        photoPitch = 0.18
      }
      onCameraModeRef.current?.(next)
    }
    photoActionRef.current = () =>
      setCameraMode(cameraModeRef.current === 'photo' ? 'follow' : 'photo')

    const updateCamera = (dt = 0.016, snap = false) => {
      const cm = cameraModeRef.current
      const movingNow = !driving && (input.forward || input.backward || input.left || input.right)
      let pose
      let fovTarget: number
      if (cm === 'photo') {
        pose = photoPose(photoFocus, photoYaw, photoPitch, photoDist)
        // Photo cameras clamp against walls too (indoor framing stays usable).
        const hitT = segmentHitT(photoFocus, pose.position, layout.colliders)
        if (hitT < 1) {
          const k = Math.max(0.12, hitT * 0.9)
          pose = {
            position: {
              x: photoFocus.x + (pose.position.x - photoFocus.x) * k,
              y: photoFocus.y + (pose.position.y - photoFocus.y) * k,
              z: photoFocus.z + (pose.position.z - photoFocus.z) * k,
            },
            look: pose.look,
          }
        }
        fovTarget = photoFovRef.current
      } else if (cm === 'first' && !driving) {
        if (movingNow && player.onGround) bobPhase += dt * (input.sprint ? 2.8 : 1.9)
        pose = firstPersonPose(
          { x: player.position.x, y: player.position.y, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
          bobPhase, movingNow,
        )
        fovTarget = 68
      } else {
        pose = followPose({
          player: { x: player.position.x, y: player.position.y, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
          driving,
          sitting: Boolean(sittingSeat),
          seatYaw: sittingSeat?.yaw ?? player.yaw,
          colliders: layout.colliders,
        })
        fovTarget = fovForSpeed(driving ? Math.abs(vehicle.speed) : movingNow ? (input.sprint ? 7 : 4) : 0, driving)
      }
      const posK = snap ? 1 : dampFactor(dt, 14)
      camera.position.lerp(camTmp.set(pose.position.x, pose.position.y, pose.position.z), posK)
      smoothedLook.lerp(camTmp.set(pose.look.x, pose.look.y, pose.look.z), snap ? 1 : dampFactor(dt, 12))
      camera.lookAt(smoothedLook)
      const newFov = camera.fov + (fovTarget - camera.fov) * (snap ? 1 : dampFactor(dt, 4))
      if (Math.abs(newFov - camera.fov) > 0.01) {
        camera.fov = newFov
        camera.updateProjectionMatrix()
      }
    }
    updateCamera(0.016, true)

    // Pack 2 cinematic cameras for the living title/avatar/arrival scenes.
    // Same renderer + scene; only the camera (and, on title, the clock)
    // differs. Motion is damped so screen changes glide instead of cutting.
    const TITLE_ELAPSED = 103 // ~18:40 dusk on day 0 under laneClock's mapping
    const TITLE_SPOT = new THREE.Vector3(-0.7, 0, 0.6) // pavement just outside the porch, clear of the parked car
    const cineTarget = new THREE.Vector3(0, 1.2, -10)
    const cinePos = new THREE.Vector3()
    const cineLook = new THREE.Vector3()
    const updateCinematicCamera = (dt: number) => {
      const mode = modeRef.current
      if (mode === 'avatar' || mode === 'reveal') {
        // Reveal: slow push-in orbit while the judge's stars land.
        const reveal = mode === 'reveal'
        const angle = elapsed * (reveal ? 0.3 : 0.45)
        const radius = reveal ? 2.1 : 2.7
        cinePos.set(
          player.position.x + Math.sin(angle) * radius,
          reveal ? 1.45 : 1.55,
          player.position.z + Math.cos(angle) * radius,
        )
        cineLook.set(player.position.x, reveal ? 1.2 : 1.15, player.position.z)
      } else if (mode === 'arrive') {
        cinePos.set(2.2, 2.0, 4.2)
        cineLook.set(player.position.x, 1.2, player.position.z)
      } else {
        // title: dusk wide down the Lane from the street outside the house,
        // with the avatar + Luna staged on the porch pavement below.
        cinePos.set(3.0, 2.3, 0.6)
        cineLook.set(-0.8, 1.2, -17)
      }
      const k = Math.min(1, Math.max(0, dt) * 2.5)
      camera.position.lerp(cinePos, k)
      cineTarget.lerp(cineLook, k)
      camera.lookAt(cineTarget)
    }

    let prevPadButtons: boolean[] = []
    const triggerInteract = () => {
      if (cameraModeRef.current === 'photo') return
      if (interactionRef.current) onInteractRef.current(interactionRef.current)
      else if (npcNearRef.current) {
        npcLayer.requestWave(npcNearRef.current)
        onTalkNpcRef.current?.()
      }
    }

    const key = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return
      const k = event.key.toLowerCase()
      if (['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', ' '].includes(k)) {
        event.preventDefault()
      }
      if (event.type === 'keydown') {
        pressed.add(k)
        if (k === 'e' && !pausedRef.current) triggerInteract()
        if (k === 'r' && !pausedRef.current) {
          player.yaw = 0
          player.pitch = 0
        }
        if (k === 'v' && !pausedRef.current && modeRef.current === 'play' && !driving) {
          setCameraMode(cameraModeRef.current === 'first' ? 'follow' : 'first')
        }
        if (k === 'p' && !pausedRef.current && modeRef.current === 'play') {
          photoActionRef.current?.()
        }
        if (k === 'escape' && cameraModeRef.current !== 'follow') {
          setCameraMode('follow')
        }
      } else {
        pressed.delete(k)
      }
      input.forward = pressed.has('w') || pressed.has('arrowup')
      input.backward = pressed.has('s') || pressed.has('arrowdown')
      input.left = pressed.has('a') || pressed.has('arrowleft')
      input.right = pressed.has('d') || pressed.has('arrowright')
      input.sprint = pressed.has('shift')
      input.jump = pressed.has(' ')
    }
    const down = (event: PointerEvent) => {
      if (event.button !== 0) return
      dragging = true
      dragMoved = false
      lastX = event.clientX
      lastY = event.clientY
      ;(event.target as HTMLElement).setPointerCapture?.(event.pointerId)
    }
    const move = (event: PointerEvent) => {
      if (!dragging) return
      const dx = event.clientX - lastX
      const dy = event.clientY - lastY
      if (Math.abs(dx) + Math.abs(dy) > 2) dragMoved = true
      if (dragMoved && modeRef.current === 'play') {
        if (cameraModeRef.current === 'photo') {
          photoYaw -= dx * 0.005
          photoPitch = Math.max(-1.2, Math.min(1.2, photoPitch + dy * 0.005))
        } else {
          applyLook(player, dx, dy, 0.0034)
        }
      }
      lastX = event.clientX
      lastY = event.clientY
    }
    const up = () => { dragging = false; dragMoved = false }
    const onWheel = (event: WheelEvent) => {
      if (cameraModeRef.current !== 'photo') return
      photoDist = Math.max(1.5, Math.min(14, photoDist * (1 + event.deltaY * 0.001)))
    }

    globalThis.addEventListener('keydown', key)
    globalThis.addEventListener('keyup', key)
    renderer.domElement.addEventListener('pointerdown', down)
    renderer.domElement.addEventListener('pointermove', move)
    renderer.domElement.addEventListener('pointerup', up)
    renderer.domElement.addEventListener('pointercancel', up)
    renderer.domElement.addEventListener('wheel', onWheel)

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
    emoteActionRef.current = emote => {
      const durations: Record<string, number> = { wave: 1.4, twirl: 0.9, pose: 1.8, dance: 4 }
      activeEmote = emote
      emoteUntil = elapsed + (durations[emote] ?? 1)
    }

    const DRY_ROAD = new THREE.Color(0x323947)
    const WET_ROAD = new THREE.Color(0x222938)
    const animate = (now: number) => {
      frame = requestAnimationFrame(animate)
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      elapsed += dt
      // Merge keyboard + touch + gamepad into InputState each frame.
      // Gamepad mapping reuses the tested lib/input helpers; with no pad
      // connected this is a no-op beyond the existing keyboard/touch sets.
      const pad = currentGamepadState()
      if (pad.connected && !pausedRef.current) {
        const intent = gamepadFirstPersonIntent(pad, dt)
        if (cameraModeRef.current === 'photo') {
          photoYaw -= intent.yaw
          photoPitch = Math.max(-1.2, Math.min(1.2, photoPitch - intent.pitch))
        } else {
          applyLook(player, -intent.yaw / 0.0034, -intent.pitch / 0.0034, 0.0034)
        }
        if (gamepadButtonPressed(pad, 0, prevPadButtons)) triggerInteract()
      }
      prevPadButtons = pad.buttons
      const touchHeld = touchPressedRef.current
      const padMove = pad.connected ? pad.move : null
      input.forward = pressed.has('w') || pressed.has('arrowup') || touchHeld.has('forward') || (padMove !== null && padMove.y < -0.25)
      input.backward = pressed.has('s') || pressed.has('arrowdown') || touchHeld.has('backward') || (padMove !== null && padMove.y > 0.25)
      input.left = pressed.has('a') || pressed.has('arrowleft') || touchHeld.has('left') || (padMove !== null && padMove.x < -0.25)
      input.right = pressed.has('d') || pressed.has('arrowright') || touchHeld.has('right') || (padMove !== null && padMove.x > 0.25)
      input.sprint = pressed.has('shift') || touchHeld.has('sprint') || (pad.connected && pad.triggers.right > 0.2)
      input.jump = pressed.has(' ')
      input.crouch = pressed.has('c') || touchHeld.has('crouch')
      const wantsMove = input.forward || input.backward || input.left || input.right
      const photoActive = cameraModeRef.current === 'photo'
      if (photoActive && !pausedRef.current) {
        // Photo free-cam pan: WASD relative to camera, Space up, C down.
        const pan = (input.sprint ? 12 : 6) * dt
        const s = Math.sin(photoYaw)
        const c = Math.cos(photoYaw)
        const fwdAmt = (input.forward ? 1 : 0) - (input.backward ? 1 : 0)
        const rightAmt = (input.right ? 1 : 0) - (input.left ? 1 : 0)
        photoFocus.x = Math.max(-35, Math.min(35, photoFocus.x + (-s * fwdAmt + c * rightAmt) * pan))
        photoFocus.z = Math.max(-45, Math.min(35, photoFocus.z + (-c * fwdAmt - s * rightAmt) * pan))
        photoFocus.y = Math.max(0.2, Math.min(10, photoFocus.y + ((input.jump ? 1 : 0) - (input.crouch ? 1 : 0)) * 3 * dt))
      }
      if (sittingSeat && wantsMove && !pausedRef.current && !photoActive) standUp()
      if (!pausedRef.current && driving && !photoActive) {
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
      if (!driving) avatarPresence.mesh.visible = cameraModeRef.current !== 'first'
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
            spawnDust(player.position.x, player.position.z, surface)
            onFootstepRef.current?.(surface)
          }
        } else {
          stepAcc = 0
        }
        for (let i = 0; i < DUST_N; i++) {
          if (dustLife[i] <= 0) continue
          dustLife[i] -= dt
          if (dustLife[i] <= 0) { dustPos[i * 3 + 1] = -5; continue }
          dustPos[i * 3] += dustVel[i * 3] * dt
          dustPos[i * 3 + 1] += dustVel[i * 3 + 1] * dt
          dustPos[i * 3 + 2] += dustVel[i * 3 + 2] * dt
          dustVel[i * 3 + 1] -= 0.25 * dt
        }
        dustGeo.getAttribute('position').needsUpdate = true
      }

      // Living Lane: sky, weather, lit windows and neighbour schedules.
      // Title scene sits at golden dusk; other screens use the live clock.
      const clock = modeRef.current === 'title' ? clockState(TITLE_ELAPSED) : clockState(elapsed)
      if (scene.background instanceof THREE.Color) {
        environment.update(clock.timeOfDay, clock.weather, dt, scene.background, {
          season: SEASON, wind: clock.wind,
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
      layout.roadMaterial.color.lerp(isRain ? WET_ROAD : DRY_ROAD, wetK)
      layout.puddleMaterial.opacity += ((isRain ? 0.85 : 0) - layout.puddleMaterial.opacity) * wetK
      if (scene.fog instanceof THREE.Fog) {
        scene.fog.near += ((isRain ? 20 : 36) - scene.fog.near) * wetK
        scene.fog.far += ((isRain ? 62 : 95) - scene.fog.far) * wetK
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
      npcLayer.update(dt, clock.hour, player.position, clock.wind)
      if (clock.label !== lastClockLabel) {
        lastClockLabel = clock.label
        onClockRef.current?.({
          hour: clock.hour, label: clock.label, weather: clock.weather,
          isNight: clock.isNight, dayIndex: clock.dayIndex,
        })
      }
      luna.animate(dt, modeRef.current === 'title' ? TITLE_SPOT : player.position, elapsed, player.yaw, clock.hour)
      if (modeRef.current === 'play') updateCamera(dt)
      else updateCinematicCamera(dt)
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
      const carDistance = driving ? 0 : Math.hypot(player.position.x - carParkX, player.position.z - carParkZ)
      carNear = !driving && carDistance < 3.2
      seatNear = sittingSeat ? null : nearestSeat()
      const next: NearTarget = sittingSeat
        ? 'seat'
        : driving
          ? 'car'
          : mirrorDistance < 2.6 ? 'mirror' : studioDistance < 5.8 ? 'studio'
            : trialDistance < 2.6 ? 'trial' : boutiqueDistance < 2.6 ? 'boutique'
              : cafeDistance < 2.6 ? 'cafe' : wardrobeDistance < 2.4 ? 'wardrobe' : carDistance < 3.2 ? 'car'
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
          line: lineAt(npcNear.npc, clock.hour),
          activity: segmentAt(npcNear.npc, clock.hour).activity,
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
      pipeline.render(dt)
    }
    frame = requestAnimationFrame(animate)

    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      globalThis.removeEventListener('keydown', key)
      globalThis.removeEventListener('keyup', key)
      renderer.domElement.removeEventListener('pointerdown', down)
      renderer.domElement.removeEventListener('pointermove', move)
      renderer.domElement.removeEventListener('pointerup', up)
      renderer.domElement.removeEventListener('pointercancel', up)
      renderer.domElement.removeEventListener('wheel', onWheel)
      renderer.domElement.remove()
      pipeline.dispose()
      npcLayer.dispose()
      environment.dispose()
      delete (globalThis as unknown as { __oryPlayer?: typeof player }).__oryPlayer
      delete (globalThis as unknown as { __orySeekLane?: (seconds: number) => void }).__orySeekLane
      avatarRef.current = null
      inputRef.current = null
      seatActionRef.current = null
      photoActionRef.current = null
      emoteActionRef.current = null
      dustGeo.dispose()
      dustMat.dispose()
      carActionRef.current = null
      car.dispose()
      avatarPresence.dispose()
    }
  }, [])

  useEffect(() => {
    avatarRef.current?.setAppearance(avatar, outfitPieces(look))
  }, [avatar, look])

  // Touch-held movement lives in a set merged with keyboard + gamepad
  // every frame in the loop (previously touch wrote InputState directly,
  // which would fight the per-frame gamepad merge).
  const touch = (field: keyof InputState, down: boolean) => {
    if (down) touchPressedRef.current.add(field)
    else touchPressedRef.current.delete(field)
  }

  return (
    <div ref={hostRef} className="ory-world" aria-label="ORVYNE Lane 3D world">
      <span ref={fpsRef} className="ory-fps" aria-label="frames per second">— fps</span>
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
