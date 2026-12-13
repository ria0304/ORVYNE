import { useEffect, useRef, useState, type MutableRefObject } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { apiBlob } from '../lib/api'
import { createEnvironment, hourOf, type LunaExpression, type Season, type Weather } from '../lib/environment'
import { createDistrict, type DistrictNavigation, type DistrictVenue, CRUISER_DOCK_POSITION, venueIsInside } from '../lib/district'
import { createCity, daylightAt } from '../lib/city'
import { createMall, type MallShopfront } from '../lib/mall'
import { buildCityNetwork, createCityNetworkScene, findCityDestinationAt, nextCityWaypoint, CITY_ENTRANCE_RADIUS, CITY_PREFETCH_RADIUS, type CityRouteGuide } from '../lib/cityNetwork'
import { cruiserAutopilotInput } from '../lib/cruiserAutopilot'
import { worldPeriod } from '../lib/worldSimulation'
import { createAvatar, type AvatarOutfitPiece } from '../lib/avatar'
import { avatarBodyKey } from '../lib/avatarIdentity'
import type { PresencePlayer } from '../lib/presence'
import { createNpcLayer, type NpcLayer, type NpcNavigationSnapshot, type NpcPresence } from '../lib/npcs'
import type { AvatarProps } from './AvatarCustomisation'
import { placementCandidateFromPlayer, placementKey, type PlacementCandidate, type PlacementMode } from '../lib/building'
import { createFurniture, disposeFurniture, FURNITURE_SPECS, restingY, type FurnitureItem } from '../lib/furniture'
import { createResourceNodeMesh, updateResourceNodeMesh, type ResourceNode } from '../lib/crafting'
import { createLuna, type LunaAppearance, type LunaState } from '../lib/luna'
import { createPet } from '../lib/petModel'
import { createPetBehaviour, stepPetBehaviour, type PetBehaviourState } from '../lib/petBehaviour'
import { recoverySpot } from '../lib/lunaFollow'
import type { PetPresence } from '../lib/pets'
import { PLAYER_RADIUS, resolveCollisions, type WallCollider } from '../lib/collision'
import { detectPortalCrossing, type Portal, type SpatialRoom } from '../lib/portal'
import { createRealism, type Realism } from '../lib/realism'
import {
  DEFAULT_XR_COMFORT, recentreRig, teleportArc, vignetteStrength, xrFoveation, xrFramebufferScale,
  type LocomotionStyle, type XrComfortSettings,
} from '../lib/xrComfort'
import { createCarModel, type CarModel } from '../lib/vehicleModel'
import { chaseCameraPose, shakeAmplitude, speedFov, BASE_FOV } from '../lib/drive'
import { createEngineAudio, type EngineAudio } from '../lib/engineAudio'
import { applyLook, cameraPose, createVehicleState, dampVector, snapTurnStep, stepPlayer, stepVehicle, VEHICLE_RADIUS, xrFeetFromRig, xrMoveDelta, type InputState, type PlayerOptions, type PlayerState } from '../lib/player'
import { pickInteractive } from '../lib/picking'
import { visibleItems, type StreamableItem } from '../lib/worldStreaming'
import { disposeObject } from '../lib/scene'
import { countersFromInfo, formatStats, PerformanceMonitor } from '../lib/performance'

export const VIEWER_HEIGHT = 480

export interface ThreeViewerProps {
  model: THREE.Object3D | null
  /** Optional VELARIS glTF (URL or data URI) shown on a pedestal in the scene. */
  meshUrl?: string
  /** Fill the parent element instead of using the compact viewer height. */
  fill?: boolean
  furniture: FurnitureItem[]
  selectedFurnitureId: string | null
  mode: 'orbit' | 'walk'
  perspective: 'first' | 'third'
  playerRef: MutableRefObject<PlayerState>
  inputRef: MutableRefObject<InputState>
  options: PlayerOptions
  /** Absolute radians per pixel for mouse look. */
  lookSensitivity?: number
  /** Solid wall pieces the player cannot walk through. */
  colliders?: WallCollider[]
  /** Walkable door openings derived from BATISSE geometry. */
  portals?: Portal[]
  /** Persisted room-pair or room-id door availability used by NPC routing. */
  doorStates?: Record<string, boolean>
  /** Rooms used to validate placement boundaries. */
  rooms?: SpatialRoom[]
  /** Active placement/edit mode. */
  placementMode?: PlacementMode | null
  /** Yaw applied to the placement preview. */
  placementRotation?: number
  /** Reports the current snapped preview candidate. */
  onPlacementCandidate?: (candidate: PlacementCandidate) => void
  /** Fires once when the player physically crosses a portal. */
  onPortalCrossing?: (roomId: string, portal: Portal) => void
  weather: Weather
  initialTimeOfDay?: number
  season?: Season
  wind?: number
  lunaExpression: LunaExpression
  lunaFollowing: boolean
  /** Persisted cosmetic identity of the signed-in user's Luna. */
  lunaAppearance?: LunaAppearance
  /** Increment to summon Luna to the player ("come here"). */
  lunaSummonToken?: number
  /** The signed-in user's adopted pets, rendered as living companions in the home. */
  pets?: PetPresence[]
  /** Current battery level (0-100). */
  lunaBattery?: number
  /** Current Luna state, owned by the controller. */
  lunaState?: LunaState
  /** True while a modal or pause menu blocks input. */
  paused?: boolean
  uiOpen?: boolean
  /** Called with the robot's measured battery level, so the HUD follows the real robot. */
  onBatteryChange?: (level: number) => void
  /** Fires whenever the in-world hour changes. */
  onHourChange?: (hour: number) => void
  /** A wardrobe item (userData.wardrobeItemId) was clicked, or pointed at in VR; null = clicked elsewhere. */
  onPickWardrobe?: (itemId: string | null) => void
  /** A furniture item (userData.furnitureId) was pointed at in VR or clicked; null = clicked elsewhere. */
  onPickFurniture?: (itemId: string | null) => void
  /** Receives a synchronous PNG capture function once the renderer exists. */
  onCaptureReady?: (capture: (() => string | null) | null) => void
  /** Shares the live renderer and scene with an in-world venue host (null on teardown). */
  onRendererReady?: (renderer: THREE.WebGLRenderer | null, scene: THREE.Scene | null) => void
  /** Persistent avatar identity shown in third person. */
  avatar?: AvatarProps
  /** Garments currently represented on the avatar. */
  avatarOutfit?: AvatarOutfitPiece[]
  /** Other signed-in users currently in the shared neighbourhood. */
  remotePlayers?: PresencePlayer[]

  /** Optional central 3D mannequin displayed in the wardrobe scene. */
  mannequin?: THREE.Group | null
  /** Scheduled world inhabitants and their current targets. */
  npcs?: NpcPresence[]
  /** Persisted resource nodes available for collection. */
  resourceNodes?: ResourceNode[]
  /** A resource node was pointed at in VR or clicked; null = clicked elsewhere. */
  onPickResource?: (nodeId: string | null) => void
  onPickNpc?: (npcId: string | null) => void
  onNpcNavigation?: (snapshots: NpcNavigationSnapshot[]) => void
  activeNpcId?: string | null
  ridingCruiser?: boolean
  /** Written every frame with the cruiser's signed speed (m/s); 0 when not driving. Lets a HUD read it without re-rendering. */
  vehicleSpeedRef?: MutableRefObject<number>
  initialCruiserState?: { position: [number, number, number]; yaw: number; speed?: number } | null
  resetCruiserToken?: number
  onCruiserState?: (state: { position: [number, number, number]; yaw: number; speed: number; parked: boolean }) => void
  waypoint?: { x: number; z: number; label: string } | null
  onDistrictVenues?: (venues: DistrictVenue[]) => void
  /** Goods-shop doors inside the Galleria (stock, cart and checkout live in the shop panel). */
  onMallShops?: (shops: MallShopfront[]) => void
  onPickMallProduct?: (product: { productId: string; storeId: string } | null) => void
  /** Fires when the walking player enters, leaves or changes floor inside the Orvyne Galleria. */
  onMallPresence?: (presence: { inside: boolean; floor: number }) => void
  /** Fires when the walking player enters or leaves a street venue's interior. */
  onVenuePresence?: (venueId: string | null) => void
  /** Fires once when the player walks up to a catalogue destination's street entrance. */
  onCityDestinationArrive?: (destinationId: string) => void
  /** Fires when the player comes within prefetch range of an entrance (or leaves it), so its layout can stream in early. */
  onCityDestinationNear?: (destinationId: string | null) => void
  /** When set, the world draws a street-route guide toward this destination's entrance. */
  cityGuideDestinationId?: string | null
  /** Receives the live route guidance (next waypoint and remaining street distance). */
  onCityGuide?: (guide: CityRouteGuide | null) => void
  /** Persistent residential lot assignment for the signed-in user. */
  homeAssignment?: { lot_index: number; lot_count: number; address: string } | null
  /** User-facing quality/performance/audio settings. */
  settings?: {
    graphicsQuality?: 'high' | 'balanced' | 'low'
    reducedMotion?: boolean
    audioEnabled?: boolean
    masterVolume?: number
    ambientVolume?: number
  }
}

const DAY_LENGTH_SECONDS = 120

function furnitureColliders(items: readonly FurnitureItem[]): WallCollider[] {
  const out: WallCollider[] = []
  for (const item of items) {
    const spec = FURNITURE_SPECS[item.type]
    if (!spec || spec.shape === 'plane' || item.type === 'rug' || item.type === 'painting') continue
    const geometry = item.mesh.geometry
    if (!geometry.boundingBox) geometry.computeBoundingBox()
    const box = geometry.boundingBox
    if (!box) continue
    if (spec.shape === 'sphere') {
      const radius = Math.max(box.max.x - box.min.x, box.max.z - box.min.z) / 2
      out.push({ ax: item.mesh.position.x, az: item.mesh.position.z, bx: item.mesh.position.x, bz: item.mesh.position.z, r: radius, kind: 'furniture', furnitureId: item.id })
      continue
    }
    const cx = (box.min.x + box.max.x) / 2, cz = (box.min.z + box.max.z) / 2
    const hx = (box.max.x - box.min.x) / 2, hz = (box.max.z - box.min.z) / 2
    const c = Math.cos(item.mesh.rotation.y), s = Math.sin(item.mesh.rotation.y)
    const corners = [[-hx, -hz], [hx, -hz], [hx, hz], [-hx, hz]].map(([x, z]) => ({
      x: item.mesh.position.x + (cx + x) * c + (cz + z) * s,
      z: item.mesh.position.z - (cx + x) * s + (cz + z) * c,
    }))
    for (let i = 0; i < corners.length; i++) {
      const a = corners[i], b = corners[(i + 1) % corners.length]
      out.push({ ax: a.x, az: a.z, bx: b.x, bz: b.z, r: 0.08, kind: 'furniture', furnitureId: item.id })
    }
  }
  return out
}

function frameModel(camera: THREE.PerspectiveCamera, model: THREE.Object3D) {
  const box = new THREE.Box3().setFromObject(model)
  const center = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3())
  const size = box.isEmpty() ? new THREE.Vector3(4, 4, 4) : box.getSize(new THREE.Vector3())
  const dist = Math.max(size.x, size.z, 4) * 0.95 + size.y
  camera.position.set(center.x + dist, center.y + dist * 0.8, center.z + dist)
  camera.lookAt(center)
  return center
}

export function ThreeViewer(props: ThreeViewerProps) {
  const { model, meshUrl, furniture, selectedFurnitureId } = props
  const [vrSupported, setVrSupported] = useState(false)
  const [inVR, setInVR] = useState(false)
  const [vrStatus, setVrStatus] = useState<'idle' | 'starting' | 'error' | 'active'>('idle')
  const [vrError, setVrError] = useState('')
  const [comfort, setComfort] = useState<XrComfortSettings>(DEFAULT_XR_COMFORT)
  const comfortRef = useRef(comfort)
  comfortRef.current = comfort
  const [vignette, setVignette] = useState(0)
  const [pointerLocked, setPointerLocked] = useState(false)
  const [meshStatus, setMeshStatus] = useState<'idle' | 'loading' | 'error'>('idle')
  const [webglError, setWebglError] = useState('')
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null)
  const perfRef = useRef<HTMLDivElement | null>(null)
  const [syncedInitialHour, setSyncedInitialHour] = useState(false)

  // WebXR: offer VR only where a headset session is really available.
  useEffect(() => {
    const xr = (navigator as any).xr
    if (!xr?.isSessionSupported) return
    let alive = true
    xr.isSessionSupported('immersive-vr')
      .then((ok: boolean) => { if (alive) setVrSupported(!!ok) })
      .catch(() => {
        if (!alive) return
        setVrError('WebXR support could not be checked on this device.')
        setVrStatus('error')
      })
    return () => {
      alive = false
    }
  }, [])

  const enterVR = async () => {
    const renderer = rendererRef.current
    const xr = (navigator as any).xr
    if (!renderer || !xr) return
    let session: XRSession | null = null
    setVrStatus('starting')
    setVrError('')
    try {
      session = await xr.requestSession('immersive-vr', { optionalFeatures: ['local-floor', 'bounded-floor', 'hand-tracking'] })
      await renderer.xr.setSession(session)
    } catch (e) {
      try { await session?.end?.() } catch { void 0 }
      setVrError(`VR could not start: ${e instanceof Error ? e.message : String(e)}`)
      setVrStatus('error')
    }
  }
  const mountRef = useRef<HTMLDivElement>(null)
  const live = useRef(props)
  const furnitureGroup = useRef<THREE.Group | null>(null)
  const diegeticGroup = useRef<THREE.Group | null>(null)
  const resourceGroup = useRef<THREE.Group | null>(null)
  const resourceKeyRef = useRef('')
  const mallProductGroupRef = useRef<THREE.Group | null>(null)
  const previewGroup = useRef<THREE.Group | null>(null)
  const previewMesh = useRef<THREE.Mesh | null>(null)
  const previewKey = useRef('')
  const sceneRef = useRef<THREE.Scene | null>(null)
  const jewelleryRef = useRef<THREE.Object3D | null>(null)
  const npcLayerRef = useRef<NpcLayer | null>(null)
  const npcWorldContextRef = useRef<{ colliders: WallCollider[]; navigation?: DistrictNavigation }>({ colliders: [] })
  const vehicleCollidersRef = useRef<WallCollider[]>([])
  const cityCollidersRef = useRef<WallCollider[]>([])
  const vehicleStateRef = useRef(createVehicleState())
  const avatarRef = useRef<{ setAppearance: (props: AvatarProps, outfit?: AvatarOutfitPiece[]) => void } | null>(null)
  const [epoch, setEpoch] = useState(0)

  useEffect(() => {
    live.current = props
  })

  const disposeJewellery = () => {
    const current = jewelleryRef.current
    if (!current) return
    current.removeFromParent()
    disposeObject(current)
    jewelleryRef.current = null
  }

  useEffect(() => {
    if ((props.paused || props.uiOpen) && document.pointerLockElement) document.exitPointerLock()
  }, [props.paused, props.uiOpen])

  // Graphics quality applies live (pixel ratio + shadow mode) instead of only
  // at renderer creation, so the PauseMenu setting takes effect immediately.
  useEffect(() => {
    const renderer = rendererRef.current
    if (!renderer) return
    const quality = props.settings?.graphicsQuality ?? 'high'
    const dprCap = quality === 'high' ? 2 : quality === 'balanced' ? 1.5 : 1
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, dprCap))
    const shadowsEnabled = quality !== 'low'
    const shadowType = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    if (renderer.shadowMap.enabled !== shadowsEnabled || renderer.shadowMap.type !== shadowType) {
      renderer.shadowMap.enabled = shadowsEnabled
      renderer.shadowMap.type = shadowType
      sceneRef.current?.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh) {
          const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
          materials.forEach(material => { if (material) material.needsUpdate = true })
        }
      })
    }
  }, [props.settings?.graphicsQuality])

  useEffect(() => {
    const update = () => {
      const element = document.pointerLockElement as Node | null
      setPointerLocked(!!element && !!mountRef.current?.contains(element))
    }
    document.addEventListener('pointerlockchange', update)
    update()
    return () => document.removeEventListener('pointerlockchange', update)
  }, [])

  // Scene lifecycle: rebuilt only when the model changes.
  useEffect(() => {
    const mount = mountRef.current
    if (!mount || !model) return
    let width = mount.clientWidth || 600
    let height = mount.clientHeight || VIEWER_HEIGHT
    let renderer: THREE.WebGLRenderer
    let canvas: HTMLCanvasElement
    try {
      const quality = live.current.settings?.graphicsQuality ?? 'high'
      renderer = new THREE.WebGLRenderer({ antialias: quality !== 'low', powerPreference: quality === 'low' ? 'low-power' : 'high-performance' })
      renderer.info.autoReset = false
      renderer.shadowMap.enabled = quality !== 'low'
      renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
      renderer.setSize(width, height)
      const dprCap = quality === 'high' ? 2 : quality === 'balanced' ? 1.5 : 1
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, dprCap))
      canvas = renderer.domElement
      mount.appendChild(canvas)
      rendererRef.current = renderer
      setWebglError('')
    } catch (error) {
      console.error('WebGL could not start:', error)
      setWebglError('3D preview is unavailable because WebGL could not start in this browser.')
      live.current.onCaptureReady?.(null)
      return
    }

    const scene = new THREE.Scene()
    sceneRef.current = scene
    live.current.onRendererReady?.(renderer, scene)
    const background = new THREE.Color(0x0a0e17)
    scene.background = background

    const env = createEnvironment()
    scene.add(env.group)
    scene.add(model)

    const homeColliders = live.current.colliders ?? []
    const exteriorExit = live.current.portals?.find(portal => portal.externalNodeId === 'district:entry') ?? null
    const district = createDistrict(
      new THREE.Box3().setFromObject(model), homeColliders, exteriorExit,
      live.current.homeAssignment ?? undefined,
    )
    npcWorldContextRef.current = { colliders: district.navigationColliders, navigation: district.navigation }
    vehicleCollidersRef.current = [
      ...district.navigationColliders.filter(collider => collider.kind !== 'vehicle'),
      ...furnitureColliders(live.current.furniture ?? []),
    ]
    npcLayerRef.current?.updatePresences(live.current.npcs ?? [], [
      ...district.navigationColliders,
      ...furnitureColliders(live.current.furniture ?? []),
    ], live.current.rooms ?? [], live.current.portals ?? [], live.current.doorStates ?? {}, district.navigation)
    scene.add(district.group)
    const city = createCity(district.navigation.bounds.maxX)
    scene.add(city.group)
    const mall = createMall(city.plan.mall)
    scene.add(mall.group)
    const cityNetworkPlan = buildCityNetwork()
    const cityNetwork = createCityNetworkScene(cityNetworkPlan)
    scene.add(cityNetwork.group)
    if (mallProductGroupRef.current) {
      // product objects live in mall.group; keep ref for picking roots
      mallProductGroupRef.current = mall.group
    }
    live.current.onDistrictVenues?.([...district.venues, ...mall.venues, ...city.venues])
    live.current.onMallShops?.(mall.shopfronts)
    scene.fog = new THREE.Fog(background.getHex(), 70, 420)
    cityCollidersRef.current = [...city.colliders, ...city.carColliders, ...mall.colliders]
    // Swap the placeholder e-cruiser box for a full car model (same group, so docking and collisions are unchanged).
    district.cruiserMesh.children.slice().forEach(child => {
      district.cruiserMesh.remove(child)
      ;(child as THREE.Mesh).geometry?.dispose()
    })
    const carModel: CarModel = createCarModel()
    district.cruiserMesh.add(carModel.group)
    let engineAudio: EngineAudio | null = null
    // The cruiser may not drive through the Galleria entrance.
    const mallCarBarrier: WallCollider = { ax: mall.footprint.minX + 17.5, az: mall.footprint.minZ, bx: mall.footprint.maxX - 17.5, bz: mall.footprint.minZ, r: 0.6 }
    vehicleCollidersRef.current = [...vehicleCollidersRef.current, ...cityCollidersRef.current, mallCarBarrier]
    let lastMallPresence = ''
    let lastPlayerYaw: number | null = null
    let lastVenuePresence: string | null = null
    let lastCityDestination: string | null = null
    let entranceCandidate: { id: string; since: number } | null = null
    let lastNearCityDestination: string | null = null
    let lastCityGuide: CityRouteGuide | null = null
    let lastCityGuideKey = 'none'
    let lastCityGuideAt = -1
    let lastCruiserStateReport = ''
    let lastCruiserStateAt = 0
    let initialCruiserApplied = false
    let lastResetCruiserToken = live.current.resetCruiserToken ?? 0
    const resetCruiserToDock = () => {
      district.cruiserMesh.position.set(CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z)
      district.cruiserMesh.rotation.y = 0
      district.cruiserCollider.ax = district.cruiserMesh.position.x
      district.cruiserCollider.az = district.cruiserMesh.position.z
      district.cruiserCollider.bx = district.cruiserMesh.position.x
      district.cruiserCollider.bz = district.cruiserMesh.position.z
      vehicleStateRef.current.speed = 0
      cruiserStuckSeconds = 0
    }
    const applyInitialCruiserState = () => {
      const initialCruiser = live.current.initialCruiserState
      if (initialCruiserApplied || !initialCruiser || live.current.ridingCruiser) return false
      if (!Number.isFinite(initialCruiser.position?.[0]) || !Number.isFinite(initialCruiser.position?.[2])) return false
      district.cruiserMesh.position.set(initialCruiser.position[0], 0, initialCruiser.position[2])
      district.cruiserMesh.rotation.y = Number.isFinite(initialCruiser.yaw) ? initialCruiser.yaw : 0
      district.cruiserCollider.ax = district.cruiserMesh.position.x
      district.cruiserCollider.az = district.cruiserMesh.position.z
      district.cruiserCollider.bx = district.cruiserMesh.position.x
      district.cruiserCollider.bz = district.cruiserMesh.position.z
      vehicleStateRef.current.speed = 0
      initialCruiserApplied = true
      return true
    }
    applyInitialCruiserState()
    const cityReach = city.plan.extent + 4
    const cityBounds = { minX: -cityReach, maxX: cityReach, minZ: -cityReach, maxZ: cityReach }
    const walkOptions: PlayerOptions = { canJump: true, canSprint: true, canCrouch: true }
    const worldColliders = [...(live.current.colliders ?? []), ...district.colliders, ...cityCollidersRef.current]
    // Luna's navigation mesh is rebuilt only when furniture changes; walls are static per scene.
    let lunaColliderSource: FurnitureItem[] | null = null
    let lunaColliderCache: WallCollider[] = []
    const lunaNavigationColliders = () => {
      if (lunaColliderSource !== live.current.furniture) {
        lunaColliderSource = live.current.furniture
        lunaColliderCache = [...worldColliders, ...furnitureColliders(live.current.furniture)]
      }
      return lunaColliderCache
    }
    let wasRidingCruiser = false
    let cruiserStuckSeconds = 0

    const beaconGroup = new THREE.Group()
    beaconGroup.visible = false
    const beaconBeam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.18, 0.45, 10, 14, 1, true),
      new THREE.MeshBasicMaterial({ color: 0xfbbf24, transparent: true, opacity: 0.28, side: THREE.DoubleSide, depthWrite: false }),
    )
    beaconBeam.position.y = 5
    const beaconRing = new THREE.Mesh(
      new THREE.RingGeometry(0.65, 0.9, 24),
      new THREE.MeshBasicMaterial({ color: 0xfbbf24, transparent: true, opacity: 0.75, side: THREE.DoubleSide }),
    )
    beaconRing.rotation.x = -Math.PI / 2
    beaconRing.position.y = 0.04
    beaconGroup.add(beaconBeam, beaconRing)
    scene.add(beaconGroup)

    const lampPool = Array.from({ length: 4 }, () => {
      const light = new THREE.PointLight(0xffd28a, 0, 7, 1.5)
      light.visible = false
      scene.add(light)
      return light
    })

    const group = new THREE.Group()
    furnitureGroup.current = group
    scene.add(group)

    // ── Renderer streaming: frustum culling, distance LOD and shadow budgets ──
    // The policy lives in `worldStreaming`; this applies it to real scene
    // objects and only touches state when an object's LOD actually changes.
    interface StreamEntry { item: StreamableItem; object: THREE.Object3D; lastLod: number; maxDistance: number }
    const streamEntries = new Map<string, StreamEntry>()
    const streamForward = new THREE.Vector3()
    const streamCamera = {
      position: { x: 0, y: 0, z: 0 },
      forward: { x: 0, y: 0, z: -1 },
      fov: 60,
      aspect: 1,
      near: 0.1,
      far: 1000,
    }
    const registerStream = (object: THREE.Object3D, radius: number, lodDistances: number[], maxDistance: number, priority = 1): StreamEntry => {
      let entry = streamEntries.get(object.uuid)
      if (!entry) {
        entry = {
          item: { id: object.uuid, bounds: { center: { x: 0, y: 0, z: 0 }, radius }, lodDistances, priority },
          object,
          lastLod: -1,
          maxDistance,
        }
        streamEntries.set(object.uuid, entry)
      }
      entry.item.bounds.center.x = object.position.x
      entry.item.bounds.center.y = object.position.y
      entry.item.bounds.center.z = object.position.z
      return entry
    }
    const applyStreaming = () => {
      camera.getWorldDirection(streamForward)
      streamCamera.position.x = camera.position.x
      streamCamera.position.y = camera.position.y
      streamCamera.position.z = camera.position.z
      streamCamera.forward.x = streamForward.x
      streamCamera.forward.y = streamForward.y
      streamCamera.forward.z = streamForward.z
      streamCamera.fov = camera.fov
      streamCamera.aspect = camera.aspect
      const entries: StreamEntry[] = []
      for (const child of furnitureGroup.current?.children ?? []) entries.push(registerStream(child, 1.6, [10, 18, 30], 40, 2))
      for (const entry of remoteAvatars.values()) entries.push(registerStream(entry.avatar.mesh, 0.9, [16, 40, 70], 90, 3))
      for (const npc of npcLayerRef.current?.meshes() ?? []) entries.push(registerStream(npc.mesh, 0.9, [16, 40, 70], 90, 2))
      for (const [id, entry] of streamEntries) {
        if (!entry.object.parent) streamEntries.delete(id)
      }
      const visible = visibleItems(entries.map(entry => entry.item), streamCamera, 120)
      const byId = new Map(visible.map(item => [item.id, item]))
      for (const entry of entries) {
        const match = byId.get(entry.item.id)
        const culled = !match || match.distance - entry.item.bounds.radius > entry.maxDistance
        const lod = culled ? 3 : match.lod
        entry.object.visible = lod < 3
        if (lod === entry.lastLod) continue
        entry.lastLod = lod
        if (lod < 3) {
          entry.object.traverse(child => {
            const mesh = child as THREE.Mesh
            if (mesh.isMesh) mesh.castShadow = lod === 0
          })
        }
      }
    }

    const diegetic = new THREE.Group()
    diegeticGroup.current = diegetic
    scene.add(diegetic)

    const resourceNodes = new THREE.Group()
    resourceGroup.current = resourceNodes
    scene.add(resourceNodes)

    const mallProductGroup = new THREE.Group()
    mallProductGroupRef.current = mallProductGroup
    scene.add(mallProductGroup)

    const preview = new THREE.Group()
    previewGroup.current = preview
    scene.add(preview)

    const luna = createLuna(live.current.lunaAppearance)
    if (typeof live.current.lunaBattery === 'number' && Number.isFinite(live.current.lunaBattery)) {
      luna.setBattery(live.current.lunaBattery)
    }
    scene.add(luna.mesh)

    const avatar = createAvatar(live.current.avatar, live.current.avatarOutfit)
    avatarRef.current = avatar
    avatar.mesh.visible = false
    scene.add(avatar.mesh)

    const remoteLayer = new THREE.Group()
    remoteLayer.name = 'remote-players'
    scene.add(remoteLayer)
    const remoteAvatars = new Map<string, {
      avatar: ReturnType<typeof createAvatar>
      key: string
      targetX: number
      targetY: number
      targetZ: number
      targetYaw: number
      lastX: number
      lastZ: number
      hasLast: boolean
      companionKey: string
      companion: { mesh: THREE.Object3D; dispose(): void } | null
      petKey: string
      pets: Array<{ group: THREE.Group; dispose(): void }>
    }>()
    const syncRemotePlayers = (delta: number) => {
      const incoming = live.current.remotePlayers ?? []
      const seen = new Set<string>()
      for (const player of incoming) {
        if (seen.has(player.userId)) continue
        seen.add(player.userId)
        const key = `${player.avatar.type}:${player.avatar.primary}:${player.avatar.secondary}:${player.avatar.modelSpec?.fingerprint ?? ''}:${JSON.stringify(player.avatar.outfit ?? [])}`
        let entry = remoteAvatars.get(player.userId)
        if (!entry) {
          const remote = createAvatar({
            type: player.avatar.type,
            primary: player.avatar.primary,
            secondary: player.avatar.secondary,
            modelSpec: player.avatar.modelSpec ?? null,
          }, player.avatar.outfit ?? [])
          remote.mesh.name = `remote-avatar-${player.userId}`
          remote.mesh.position.set(player.position.x, player.position.y, player.position.z)
          remote.mesh.rotation.y = player.yaw
          remoteLayer.add(remote.mesh)
          entry = {
            avatar: remote, key,
            targetX: player.position.x, targetY: player.position.y, targetZ: player.position.z, targetYaw: player.yaw,
            lastX: player.position.x, lastZ: player.position.z, hasLast: false,
            companionKey: '', companion: null, petKey: '', pets: [],
          }
          remoteAvatars.set(player.userId, entry)
        } else if (entry.key !== key) {
          entry.avatar.setAppearance({
            type: player.avatar.type,
            primary: player.avatar.primary,
            secondary: player.avatar.secondary,
            modelSpec: player.avatar.modelSpec ?? null,
          }, player.avatar.outfit ?? [])
          entry.key = key
        }
        // Remote Luna and pets are server-sanitised state. Rebuild only when
        // their identity changes, then let them ride along with the avatar.
        const companionKey = player.companion ? `${player.companion.name}:${player.companion.mode}:${player.companion.accessory}` : ''
        if (companionKey !== entry.companionKey) {
          entry.companionKey = companionKey
          if (entry.companion) {
            entry.avatar.mesh.remove(entry.companion.mesh)
            entry.companion.dispose()
            entry.companion = null
          }
          if (player.companion) {
            const luna = createLuna({ accessory: player.companion.accessory })
            luna.mesh.scale.setScalar(0.75)
            const mode = player.companion.mode
            luna.mesh.position.set(mode === 'following' ? 0.62 : mode === 'waiting' ? -0.6 : 0, 0, 0.18)
            entry.avatar.mesh.add(luna.mesh)
            entry.companion = { mesh: luna.mesh, dispose: () => luna.dispose() }
          }
        }
        const petKey = player.pets.map(pet => `${pet.species}:${pet.coatColor}:${pet.accessory}`).join('|')
        if (petKey !== entry.petKey) {
          entry.petKey = petKey
          for (const pet of entry.pets) {
            entry.avatar.mesh.remove(pet.group)
            pet.dispose()
          }
          entry.pets = player.pets.map((pet, index) => {
            const model = createPet({ species: pet.species, coatColor: pet.coatColor, accessory: pet.accessory })
            model.group.scale.setScalar(0.8)
            model.group.position.set(-0.5 - index * 0.45, 0, 0.15)
            entry!.avatar.mesh.add(model.group)
            return { group: model.group, dispose: () => model.dispose() }
          })
        }
        entry.targetX = player.position.x
        entry.targetY = player.position.y
        entry.targetZ = player.position.z
        entry.targetYaw = player.yaw
        const remoteMesh = entry.avatar.mesh
        remoteMesh.visible = true
        // Smooth interpolation/reconciliation toward the latest authoritative snapshot.
        const alpha = 1 - Math.exp(-Math.min(delta, 0.1) * 12)
        remoteMesh.position.x += (entry.targetX - remoteMesh.position.x) * alpha
        remoteMesh.position.y += (entry.targetY - remoteMesh.position.y) * alpha
        remoteMesh.position.z += (entry.targetZ - remoteMesh.position.z) * alpha
        const yawDelta = Math.atan2(Math.sin(entry.targetYaw - remoteMesh.rotation.y), Math.cos(entry.targetYaw - remoteMesh.rotation.y))
        remoteMesh.rotation.y += yawDelta * alpha
        const moved = Math.hypot(entry.targetX - entry.lastX, entry.targetZ - entry.lastZ) > 0.002 || Math.hypot(entry.targetX - remoteMesh.position.x, entry.targetZ - remoteMesh.position.z) > 0.01
        // Animation LOD: distant remote avatars keep their authoritative pose
        // but skip skeletal animation work until they are near again.
        if (camera.position.distanceTo(remoteMesh.position) < 60) {
          entry.avatar.animate(delta, { speed: 0.6, moving: moved, onGround: true, turnRate: delta > 0 ? (yawDelta * alpha) / delta : 0 })
        }
        entry.lastX = remoteMesh.position.x
        entry.lastZ = remoteMesh.position.z
        entry.hasLast = true
      }
      for (const [userId, entry] of remoteAvatars) {
        if (seen.has(userId)) continue
        remoteLayer.remove(entry.avatar.mesh)
        entry.companion?.dispose()
        for (const pet of entry.pets) pet.dispose()
        entry.avatar.dispose()
        remoteAvatars.delete(userId)
      }
    }

    let walkTimer = 0

    const camera = new THREE.PerspectiveCamera(60, width / height, 0.1, 1000)
    const center = frameModel(camera, model)
    const sunLight = env.group.children.find((c): c is THREE.DirectionalLight => (c as THREE.DirectionalLight).isDirectionalLight === true && c.castShadow) ?? null
    const ambientLight = env.group.children.find((c): c is THREE.AmbientLight => (c as THREE.AmbientLight).isAmbientLight === true) ?? null
    const realism: Realism = createRealism({ renderer, scene, camera, width, height, sun: sunLight, ambient: ambientLight })
    const orbitPose = { position: camera.position.clone(), target: center.clone() }

    // ── Pet companions: local behaviour, AI-independent, one mesh per pet id ──
    const petLayer = new THREE.Group()
    petLayer.name = 'pet-companions'
    scene.add(petLayer)
    interface PetEntity { model: ReturnType<typeof createPet>; state: PetBehaviourState; key: string }
    const petEntities = new Map<string, PetEntity>()
    let lastPetLunaReaction = -10
    const syncPets = (dt: number, time: number, owner: THREE.Vector3) => {
      const incoming = live.current.pets ?? []
      const seen = new Set<string>()
      const colliders = lunaNavigationColliders()
      const restSpots = live.current.furniture
        .filter(item => item.type === 'pet bed' || item.type === 'bed' || item.type === 'armchair' || item.type === 'sofa')
        .map(item => ({ x: item.mesh.position.x, z: item.mesh.position.z }))
      for (const pet of incoming) {
        if (!pet || typeof pet.petId !== 'string' || seen.has(pet.petId)) continue
        seen.add(pet.petId)
        const key = `${pet.species}:${pet.coatColor}:${pet.accessory}`
        let entity = petEntities.get(pet.petId)
        if (!entity) {
          const model = createPet({ species: pet.species, coatColor: pet.coatColor, accessory: pet.accessory })
          const spawn = recoverySpot({ x: center.x, z: center.z }, colliders, 0.14, 0)
          model.group.position.set(spawn.x, 0, spawn.z)
          petLayer.add(model.group)
          entity = { model, state: createPetBehaviour(spawn.x, spawn.z), key }
          petEntities.set(pet.petId, entity)
        } else if (entity.key !== key) {
          entity.model.setAppearance({ species: pet.species, coatColor: pet.coatColor, accessory: pet.accessory })
          entity.key = key
        }
        const current = entity
        const nearestRest = restSpots.length
          ? restSpots.reduce((best, spot) => (
            Math.hypot(spot.x - current.state.x, spot.z - current.state.z)
              < Math.hypot(best.x - current.state.x, best.z - current.state.z) ? spot : best
          ))
          : null
        const result = stepPetBehaviour(pet.petId, current.state, {
          owner: { x: owner.x, z: owner.z },
          anchor: { x: center.x, z: center.z },
          colliders,
          dt,
          time,
          mood: pet.mood,
          restingSpot: pet.mood === 'sleepy' ? nearestRest : null,
        })
        current.state = result.state
        const group = current.model.group
        const beforeX = group.position.x
        const beforeZ = group.position.z
        group.position.x = result.state.x
        group.position.z = result.state.z
        const movedX = group.position.x - beforeX
        const movedZ = group.position.z - beforeZ
        if (Math.hypot(movedX, movedZ) > 1e-4) {
          const desiredYaw = Math.atan2(movedX, movedZ)
          group.rotation.y += Math.atan2(Math.sin(desiredYaw - group.rotation.y), Math.cos(desiredYaw - group.rotation.y)) * Math.min(1, 8 * dt)
        }
        current.model.animate(dt, { moving: result.moved > 1e-3, mood: pet.mood })
        if (time - lastPetLunaReaction > 8 && Math.hypot(group.position.x - luna.mesh.position.x, group.position.z - luna.mesh.position.z) < 1.6) {
          lastPetLunaReaction = time
          luna.doReaction()
        }
      }
      for (const [petId, entity] of petEntities) {
        if (seen.has(petId)) continue
        petLayer.remove(entity.model.group)
        entity.model.dispose()
        petEntities.delete(petId)
      }
    }

    live.current.onCaptureReady?.(() => {
      try {
        renderer.render(scene, camera)
        return canvas.toDataURL('image/png')
      } catch {
        return null
      }
    })
    const onContextLost = (event: Event) => {
      event.preventDefault()
      setWebglError('3D graphics context was lost. Reload the page or check graphics settings.')
    }
    const onContextRestored = () => setWebglError('')
    canvas.addEventListener('webglcontextlost', onContextLost)
    canvas.addEventListener('webglcontextrestored', onContextRestored)

    // ── WebXR: the camera rides on a rig we move; controllers point and pick ──
    renderer.xr.enabled = true
    renderer.xr.setReferenceSpaceType('local-floor')
    const rig = new THREE.Group()
    scene.add(rig)
    const raycaster = new THREE.Raycaster()
    const handlePick = (rc: THREE.Raycaster) => {
      const roots = [
        model,
        group,
        resourceNodes,
        npcLayerRef.current?.group,
        jewelleryRef.current,
        mallProductGroupRef.current,
      ].filter((root): root is THREE.Object3D => !!root)
      const pick = pickInteractive(rc, roots, [model])
      if (pick?.kind === 'wardrobe') {
        live.current.onPickWardrobe?.(pick.id)
        live.current.onPickFurniture?.(null)
        live.current.onPickResource?.(null)
        live.current.onPickNpc?.(null)
        live.current.onPickMallProduct?.(null)
      } else if (pick?.kind === 'furniture') {
        live.current.onPickWardrobe?.(null)
        live.current.onPickFurniture?.(pick.id)
        live.current.onPickResource?.(null)
        live.current.onPickNpc?.(null)
        live.current.onPickMallProduct?.(null)
      } else if (pick?.kind === 'resource') {
        live.current.onPickWardrobe?.(null)
        live.current.onPickFurniture?.(null)
        live.current.onPickResource?.(pick.id)
        live.current.onPickNpc?.(null)
        live.current.onPickMallProduct?.(null)
      } else if (pick?.kind === 'npc') {
        live.current.onPickWardrobe?.(null)
        live.current.onPickFurniture?.(null)
        live.current.onPickResource?.(null)
        live.current.onPickNpc?.(pick.id)
        live.current.onPickMallProduct?.(null)
      } else if (pick?.kind === 'mall-product') {
        const obj: any = pick.object as any
        const productId = pick.id
        const storeId = typeof obj?.userData?.mallStoreId === 'string' ? obj.userData.mallStoreId : null
        if (productId && storeId) live.current.onPickMallProduct?.({ productId, storeId })
        else live.current.onPickMallProduct?.(null)
      } else {
        live.current.onPickWardrobe?.(null)
        live.current.onPickFurniture?.(null)
        live.current.onPickResource?.(null)
        live.current.onPickNpc?.(null)
        live.current.onPickMallProduct?.(null)
      }
    }
    const controllerCleanups: Array<() => void> = []
    const controllers = [0, 1].map(i => {
      const c = renderer.xr.getController(i)
      const ray = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -1)]),
        new THREE.LineBasicMaterial({ color: 0x60a5fa }),
      )
      ray.scale.z = 3
      c.add(ray)
      const onSelectStart = () => {
        const m = new THREE.Matrix4().extractRotation(c.matrixWorld)
        raycaster.ray.origin.setFromMatrixPosition(c.matrixWorld)
        raycaster.ray.direction.set(0, 0, -1).applyMatrix4(m)
        handlePick(raycaster)
      }
      c.addEventListener('selectstart', onSelectStart)
      rig.add(c)
      controllerCleanups.push(() => {
        c.removeEventListener('selectstart', onSelectStart)
        ray.geometry.dispose()
        const material = ray.material
        if (Array.isArray(material)) material.forEach(item => item.dispose())
        else material.dispose()
      })
      return c
    })
    const scratchPose = { position: new THREE.Vector3(), target: new THREE.Vector3() }
    const scratchMove = new THREE.Vector3()
    const scratchForward = new THREE.Vector3()
    const scratchXrDelta = new THREE.Vector3()
    const scratchXrFeet = new THREE.Vector3()
    const onXrStart = () => {
      const p = live.current.playerRef.current
      scene.remove(camera)
      rig.add(camera)
      camera.position.set(0, 0, 0)
      camera.rotation.set(0, 0, 0)
      rig.position.set(p.position.x, p.position.y, p.position.z)
      rig.rotation.set(0, p.yaw, 0)
      setInVR(true)
      setVrStatus('active')
      setVrError('')
    }
    const onXrEnd = () => {
      rig.remove(camera)
      scene.add(camera)
      const pose = cameraPose(live.current.playerRef.current, live.current.perspective, scratchPose)
      orbitPose.position.copy(pose.position)
      orbitPose.target.copy(pose.target)
      camera.position.copy(pose.position)
      camera.lookAt(pose.target)
      transitionRemaining = 0
      setInVR(false)
      setVrStatus('idle')
    }
    renderer.xr.addEventListener('sessionstart', onXrStart)
    renderer.xr.addEventListener('sessionend', onXrEnd)
    let snapReady = true
    const xrLocomotion = (dt: number) => {
      const session = renderer.xr.getSession()
      if (!session) return
      const p = live.current.playerRef.current
      const forward = scratchForward.set(0, 0, 0)
      camera.getWorldDirection(forward)
      forward.y = 0
      if (forward.lengthSq() < 1e-6) return
      forward.normalize()
      const yaw = Math.atan2(forward.x, -forward.z)
      for (const src of session.inputSources) {
        const axes = src.gamepad?.axes
        if (!axes) continue
        const rawX = axes[2] ?? axes[0] ?? 0
        const x = Number.isFinite(rawX) ? Math.max(-1, Math.min(1, rawX)) : 0
        if (src.handedness === 'left') {
          const delta = xrMoveDelta(axes, yaw, dt, scratchXrDelta)
          if (delta.lengthSq() > 0) {
            const next = rig.position.clone().add(delta)
            resolveCollisions(next, live.current.colliders ?? [], PLAYER_RADIUS)
            rig.position.set(next.x, rig.position.y, next.z)
          }
        } else if (src.handedness === 'right') {
          const turn = snapTurnStep(x, snapReady)
          rig.rotation.y += turn.delta
          snapReady = turn.ready
        }
      }
      const feet = xrFeetFromRig(rig.position, camera.position, rig.rotation.y, scratchXrFeet)
      p.position.copy(feet)
      p.yaw = rig.rotation.y
    }

    const controls = new OrbitControls(camera, canvas)
    controls.target.copy(center)
    controls.update()

    const onResize = () => {
      width = mount.clientWidth || width
      height = mount.clientHeight || height
      renderer.setSize(width, height)
      realism.resize(width, height)
      camera.aspect = width / height

      camera.updateProjectionMatrix()
    }
    const resizeObserver = new ResizeObserver(onResize)
    resizeObserver.observe(mount)

    const onClickPick = (e: MouseEvent) => {
      // While a destination interior owns the shared canvas, clicks belong to
      // the venue — never pick city wardrobe objects behind it.
      if (live.current.paused || !live.current.onPickWardrobe || renderer.xr.isPresenting) return
      const rect = canvas.getBoundingClientRect()
      const ndc = document.pointerLockElement === canvas
        ? new THREE.Vector2(0, 0)
        : new THREE.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1)
      raycaster.setFromCamera(ndc, camera)
      handlePick(raycaster)
    }
    canvas.addEventListener('click', onClickPick)
    const onClick = () => {
      const view = live.current
      if (view.mode === 'walk' && !view.paused && !view.uiOpen && document.pointerLockElement !== canvas) {
        try {
          void (canvas.requestPointerLock() as unknown as Promise<void> | undefined)?.catch?.(() => {})
        } catch {
          /* pointer lock unavailable */
        }
      }
    }

    const onMouseMove = (e: MouseEvent) => {
      const view = live.current
      if (view.mode === 'walk' && !view.paused && !view.uiOpen && document.pointerLockElement === canvas) {
        applyLook(view.playerRef.current, e.movementX, e.movementY, view.lookSensitivity ?? 0.0022)
      }
    }
    canvas.addEventListener('click', onClick)
    document.addEventListener('mousemove', onMouseMove)

    // Touch look: pointer lock is unavailable on touch devices, so a drag on
    // the canvas rotates the view directly.
    let touchLook: { id: number; x: number; y: number } | null = null
    const onTouchPointerDown = (e: PointerEvent) => {
      if (e.pointerType !== 'touch') return
      const view = live.current
      if (view.mode !== 'walk' || view.paused || view.uiOpen) return
      touchLook = { id: e.pointerId, x: e.clientX, y: e.clientY }
      canvas.setPointerCapture(e.pointerId)
    }
    const onTouchPointerMove = (e: PointerEvent) => {
      if (!touchLook || e.pointerId !== touchLook.id) return
      const view = live.current
      if (view.mode !== 'walk' || view.paused || view.uiOpen) { touchLook = null; return }
      applyLook(view.playerRef.current, e.clientX - touchLook.x, e.clientY - touchLook.y, (view.lookSensitivity ?? 0.0022) * 1.6)
      touchLook.x = e.clientX
      touchLook.y = e.clientY
    }
    const onTouchPointerUp = (e: PointerEvent) => {
      if (touchLook?.id !== e.pointerId) return
      touchLook = null
      try { canvas.releasePointerCapture(e.pointerId) } catch { /* already released */ }
    }
    canvas.addEventListener('pointerdown', onTouchPointerDown)
    canvas.addEventListener('pointermove', onTouchPointerMove)
    canvas.addEventListener('pointerup', onTouchPointerUp)
    canvas.addEventListener('pointercancel', onTouchPointerUp)

    const clock = new THREE.Clock()
    const perfMonitor = new PerformanceMonitor()
    let perfFrame = 0
    const savedTime = Number(live.current.initialTimeOfDay)
    let elapsed = Number.isFinite(savedTime)
      ? Math.max(0, Math.min(DAY_LENGTH_SECONDS - 0.001, savedTime * DAY_LENGTH_SECONDS))
      : 0
    let npcSnapshotElapsed = -1
    let npcElapsed = 0
    // If initialTimeOfDay is provided and differs from the hard-coded default (0.35),
    // synchronise elapsed so the world starts at the persisted hour.
    if (Number.isFinite(savedTime) && !syncedInitialHour) {
      elapsed = Math.max(0, Math.min(DAY_LENGTH_SECONDS - 0.001, savedTime * DAY_LENGTH_SECONDS))
      setSyncedInitialHour(true)
    }
    let lastHour = -1
    let lastBatteryReport = 0
    let lastReportedBattery = Math.round(luna.getBattery())
    let lastSpeechText = ''
    let lastSpeechActive = false
    let lastLunaAppearanceKey = ''
    let lastSummonToken = live.current.lunaSummonToken ?? 0
    let lastMode: 'orbit' | 'walk' = live.current.mode
    let lastPerspective: 'first' | 'third' = live.current.perspective
    let isLooping = false
    let loopPreset: "hourly" | "daily" | "idle" = "hourly"
    let loopIteration = 0
    const loopPresets = ["hourly", "daily", "idle"]
    let transitionRemaining = 0
    const smoothPosition = camera.position.clone()
    const smoothTarget = controls.target.clone()
    const syncSmoothPose = () => {
      const forward = scratchForward.set(0, 0, 0)
      camera.getWorldDirection(forward)
      smoothPosition.copy(camera.position)
      smoothTarget.copy(camera.position).add(forward)
      transitionRemaining = 0.3
    }
    const portalSides = new Map<string, number>()
    const portalLastCrossed = new Map<string, number>()
    const animate = () => {
  // Only an explicit pause freezes the simulation. Open HUD panels block
  // player movement (see movementBlocked) but the world - NPCs included -
  // keeps running so live panels still update.
  if (live.current.paused) return
  const rawDt = clock.getDelta()
  const dt = Math.min(rawDt, 0.1)
  elapsed += dt
      const p = live.current
      if (typeof p.lunaBattery === 'number' && Number.isFinite(p.lunaBattery) && Math.abs(p.lunaBattery - lastReportedBattery) > 1) {
        luna.setBattery(p.lunaBattery)
        lastReportedBattery = Math.round(p.lunaBattery)
      }

      const timeOfDay = elapsed / DAY_LENGTH_SECONDS
      env.update(timeOfDay, p.weather, dt, background, { season: p.season, wind: p.wind })
      const hour = Math.floor(hourOf(timeOfDay))
      if (hour !== lastHour) {
        lastHour = hour
        p.onHourChange?.(hour)
      }

      if (p.mode !== lastMode) {
        if (p.mode === 'walk') {
          orbitPose.position.copy(camera.position)
          orbitPose.target.copy(controls.target)
          syncSmoothPose()
        } else {
          camera.position.copy(orbitPose.position)
          controls.target.copy(orbitPose.target)
          transitionRemaining = 0
          if (document.pointerLockElement === canvas) document.exitPointerLock()
        }
        lastMode = p.mode
      }
      if (p.perspective !== lastPerspective) {
        if (p.mode === 'walk') syncSmoothPose()
        lastPerspective = p.perspective
      }
      controls.enabled = p.mode === 'orbit'

      const player = p.playerRef.current
      const movementBlocked = !!p.paused || !!p.uiOpen
      if (renderer.xr.isPresenting) {
        if (!movementBlocked) xrLocomotion(dt)
        luna.animateIdle(dt, elapsed)
      } else if (p.mode === 'walk') {
        applyInitialCruiserState()
      const resetToken = p.resetCruiserToken ?? 0
      if (resetToken !== lastResetCruiserToken) {
        lastResetCruiserToken = resetToken
        resetCruiserToDock()
        if (p.ridingCruiser) {
          player.position.set(district.cruiserMesh.position.x, 0, district.cruiserMesh.position.z)
          player.yaw = district.cruiserMesh.rotation.y
        }
      }
      if (p.ridingCruiser && !wasRidingCruiser) {
          player.position.set(district.cruiserMesh.position.x, 0, district.cruiserMesh.position.z)
          player.yaw = district.cruiserMesh.rotation.y
          vehicleStateRef.current.speed = 0
        } else if (!p.ridingCruiser && wasRidingCruiser) {
          const exitPosition = player.position.clone().add(new THREE.Vector3(
            Math.cos(player.yaw) * (VEHICLE_RADIUS + PLAYER_RADIUS + 0.15),
            0,
            Math.sin(player.yaw) * (VEHICLE_RADIUS + PLAYER_RADIUS + 0.15),
          ))
          resolveCollisions(exitPosition, worldColliders, PLAYER_RADIUS)
          player.position.copy(exitPosition)
          vehicleStateRef.current.speed = 0
          live.current.onCruiserState?.({
            position: [Number(district.cruiserMesh.position.x.toFixed(3)), 0, Number(district.cruiserMesh.position.z.toFixed(3))],
            yaw: Number(district.cruiserMesh.rotation.y.toFixed(4)),
            speed: 0,
            parked: true,
          })
        }
        if (!!p.ridingCruiser !== wasRidingCruiser) {
          syncSmoothPose()
          if (p.ridingCruiser) {
            const audioEnabled = p.settings?.audioEnabled !== false
            const volume = (p.settings?.masterVolume ?? 0.7) * (p.settings?.ambientVolume ?? 0.35)
            engineAudio = createEngineAudio(!audioEnabled || volume <= 0)
          } else { engineAudio?.stop(); engineAudio = null }
        }
        wasRidingCruiser = !!p.ridingCruiser
        if (p.cityGuideDestinationId) {
          if (elapsed - lastCityGuideAt > 0.2) {
            lastCityGuideAt = elapsed
            lastCityGuide = nextCityWaypoint(
              { x: player.position.x, z: player.position.z },
              p.cityGuideDestinationId,
              cityNetworkPlan,
            )
            const key = lastCityGuide
              ? `${Math.round(lastCityGuide.next.x)}:${Math.round(lastCityGuide.next.z)}:${Math.round(lastCityGuide.remaining / 5)}`
              : 'none'
            if (key !== lastCityGuideKey) {
              lastCityGuideKey = key
              p.onCityGuide?.(lastCityGuide)
            }
          }
        } else if (lastCityGuideKey !== 'none') {
          lastCityGuide = null
          lastCityGuideKey = 'none'
          p.onCityGuide?.(null)
        }
        if (!movementBlocked) {
          const npcColliders = (npcLayerRef.current?.snapshots() ?? []).map(snapshot => ({
            ax: snapshot.position[0], az: snapshot.position[2], bx: snapshot.position[0], bz: snapshot.position[2], r: 0.25,
          }))
          if (p.ridingCruiser) {
            const before = player.position.clone()
            const driveInput = lastCityGuide
              ? cruiserAutopilotInput(
                { x: player.position.x, z: player.position.z },
                player.yaw,
                lastCityGuide.next,
                vehicleStateRef.current.speed,
              )
              : p.inputRef.current
            stepVehicle(player, vehicleStateRef.current, driveInput, dt, [...vehicleCollidersRef.current, ...npcColliders], scratchMove, cityBounds)
            const moved = player.position.distanceTo(before)
            const tryingToMove = driveInput.forward || driveInput.backward
            cruiserStuckSeconds = tryingToMove && moved < 0.01 ? cruiserStuckSeconds + dt : 0
            if (cruiserStuckSeconds > 2.5) {
              player.position.set(district.cruiserMesh.position.x, 0, district.cruiserMesh.position.z)
              vehicleStateRef.current.speed = 0
              cruiserStuckSeconds = 0
            }
            if (p.vehicleSpeedRef) p.vehicleSpeedRef.current = vehicleStateRef.current.speed
          } else {
            stepPlayer(player, p.inputRef.current, dt, Object.assign(walkOptions, p.options, { worldLimit: cityReach - 1, groundHeight: mall.groundHeight }), [...(p.colliders ?? []), ...worldColliders.slice((live.current.colliders ?? []).length), ...npcColliders], scratchMove)
            if (p.vehicleSpeedRef) p.vehicleSpeedRef.current = 0
          }
          const portals = p.portals ?? []
          for (const portal of portals) {
            if (!portal.walkable || !portal.transitional) continue
            const dx = player.position.x - portal.center.x
            const dz = player.position.z - portal.center.z
            portalSides.set(portal.id, dx * portal.normal.x + dz * portal.normal.z)
          }
          const crossing = detectPortalCrossing(player.position, portals, portalSides, Date.now(), portalLastCrossed)
          if (crossing) p.onPortalCrossing?.(crossing.enteredRoomId, crossing.portal)
        }
        const chasing = !!p.ridingCruiser && p.perspective === 'third'
        const pose = chasing
          ? chaseCameraPose(player.position, player.yaw, vehicleStateRef.current.speed, scratchPose)
          : cameraPose(player, p.perspective, scratchPose)
        if (chasing && transitionRemaining <= 0) {
          dampVector(smoothPosition, pose.position, 7, dt)
          dampVector(smoothTarget, pose.target, 12, dt)
          camera.position.copy(smoothPosition)
          const shake = p.settings?.reducedMotion ? 0 : shakeAmplitude(vehicleStateRef.current.speed)
          if (shake > 0) camera.position.set(
            camera.position.x + Math.sin(elapsed * 61) * shake,
            camera.position.y + Math.sin(elapsed * 47) * shake,
            camera.position.z,
          )
          camera.lookAt(smoothTarget)
        } else if (transitionRemaining > 0) {
          dampVector(smoothPosition, pose.position, 14, dt)
          dampVector(smoothTarget, pose.target, 14, dt)
          transitionRemaining = Math.max(0, transitionRemaining - dt)
          camera.position.copy(smoothPosition)
          camera.lookAt(smoothTarget)
        } else {
          camera.position.copy(pose.position)
          camera.lookAt(pose.target)
          smoothPosition.copy(camera.position)
          smoothTarget.copy(pose.target)
        }

      } else {
        controls.update()
        luna.animateIdle(dt, elapsed)
      }

      avatar.mesh.visible = p.mode === 'walk' && p.perspective === 'third' && !p.ridingCruiser
      avatar.mesh.position.set(player.position.x, player.position.y, player.position.z)
      avatar.mesh.rotation.y = player.yaw
      const motionInput = p.inputRef.current
      const avatarMoving = p.mode === 'walk' && !movementBlocked && (motionInput.forward || motionInput.backward || motionInput.left || motionInput.right)
      const avatarSpeed = motionInput.sprint ? 1.3 : motionInput.crouch ? 0.5 : 0.85
      const turnRate = lastPlayerYaw !== null && dt > 0
        ? Math.atan2(Math.sin(player.yaw - lastPlayerYaw), Math.cos(player.yaw - lastPlayerYaw)) / dt
        : 0
      lastPlayerYaw = player.yaw
      avatar.animate(dt, { speed: avatarSpeed, moving: avatarMoving, crouching: player.crouching, onGround: player.onGround, turnRate })
      syncRemotePlayers(dt)
      // NPC navigation is time-based. Headless/software-rendered clients can
      // drop to a fraction of a frame per second, so advance inhabitants in
      // small fixed substeps that cover the real elapsed time rather than the
      // renderer's clamped simulation delta.
      const npcDelta = Math.min(Math.max(rawDt, 0), 10)
      npcElapsed += npcDelta
      if (npcLayerRef.current) {
        let remaining = npcDelta
        let offset = 0
        const cruiser = live.current.ridingCruiser
          ? [{ ax: player.position.x, az: player.position.z, bx: player.position.x, bz: player.position.z, r: 0.9, kind: 'vehicle' as const }]
          : []
        const dynamic = [
          ...cruiser,
          { ax: player.position.x, az: player.position.z, bx: player.position.x, bz: player.position.z, r: PLAYER_RADIUS },
        ]
        while (remaining > 1e-4) {
          const chunk = Math.min(remaining, 1 / 60)
          npcLayerRef.current.update(chunk, npcElapsed - remaining + offset + chunk, dynamic, { x: player.position.x, z: player.position.z }, live.current.activeNpcId ?? null)
          remaining -= chunk
          offset += chunk
        }
      }
      if (npcElapsed - npcSnapshotElapsed >= 0.25) {
        npcSnapshotElapsed = npcElapsed
        live.current.onNpcNavigation?.(npcLayerRef.current?.snapshots() ?? [])
      }
      if (p.ridingCruiser) {
        district.cruiserMesh.position.set(player.position.x, 0, player.position.z)
        district.cruiserMesh.rotation.y = player.yaw
        district.cruiserCollider.ax = player.position.x
        district.cruiserCollider.az = player.position.z
        district.cruiserCollider.bx = player.position.x
        district.cruiserCollider.bz = player.position.z
      }
      {
        const parked = !p.ridingCruiser && Math.abs(vehicleStateRef.current.speed) < 0.25
        const state = {
          position: [Number(district.cruiserMesh.position.x.toFixed(3)), 0, Number(district.cruiserMesh.position.z.toFixed(3))] as [number, number, number],
          yaw: Number(district.cruiserMesh.rotation.y.toFixed(4)),
          speed: Number(vehicleStateRef.current.speed.toFixed(3)),
          parked,
        }
        const key = `${state.position[0]},${state.position[2]},${state.yaw},${state.parked ? 1 : 0}`
        if (key !== lastCruiserStateReport && (parked || elapsed - lastCruiserStateAt > 2.5)) {
          lastCruiserStateReport = key
          lastCruiserStateAt = elapsed
          live.current.onCruiserState?.(state)
        }
      }
      const guideWaypoint = lastCityGuide
        ? { x: lastCityGuide.next.x, z: lastCityGuide.next.z, label: 'Destination' }
        : null
      const activeWaypoint = p.waypoint ?? guideWaypoint
      if (activeWaypoint) {
        beaconGroup.visible = true
        beaconGroup.position.set(activeWaypoint.x, 0, activeWaypoint.z)
        beaconRing.scale.setScalar(1 + Math.sin(elapsed * 4) * 0.14)
      } else {
        beaconGroup.visible = false
      }
      if (diegeticGroup.current) {
        for (const child of diegeticGroup.current.children) {
          if (child.userData.spin) child.rotation.y += dt * 0.9
        }
      }

      if (p.placementMode && previewMesh.current) {
        const candidate = placementCandidateFromPlayer(
          player,
          p.placementMode,
          p.placementRotation ?? 0,
          p.rooms ?? [],
          p.colliders ?? [],
          p.portals ?? [],
          p.furniture,
        )
        previewMesh.current.visible = true
        previewMesh.current.position.set(...candidate.position)
        previewMesh.current.rotation.y = candidate.rotationY
        const previewMaterial = previewMesh.current.material as THREE.MeshStandardMaterial
        const tint = candidate.valid ? 0x22c55e : 0xef4444
        previewMaterial.color.setHex(tint)
        previewMaterial.emissive.setHex(tint)
        const key = placementKey(candidate)
        if (key !== previewKey.current) {
          previewKey.current = key
          p.onPlacementCandidate?.(candidate)
        }
      } else if (previewMesh.current) {
        previewMesh.current.visible = false
        previewKey.current = ''
      }

      luna.setExpression(p.lunaState?.currentExpression ?? p.lunaExpression)
      const appearanceKey = `${p.lunaAppearance?.shellColor ?? ''}|${p.lunaAppearance?.eyeColor ?? ''}|${p.lunaAppearance?.accentColor ?? ''}|${p.lunaAppearance?.accessory ?? ''}`
      if (appearanceKey !== lastLunaAppearanceKey) {
        lastLunaAppearanceKey = appearanceKey
        luna.setAppearance(p.lunaAppearance)
      }
      const summonToken = p.lunaSummonToken ?? 0
      if (summonToken !== lastSummonToken) {
        lastSummonToken = summonToken
        luna.summon()
      }
      const dock = p.furniture.find(item => item.type === 'luna dock')
      if (p.lunaFollowing || luna.isSummoned()) {
        const follow = luna.follow(player, dt, elapsed, lunaNavigationColliders())
        if (follow.moved > 1e-3) {
          walkTimer += dt * 4
          luna.animateWalking(dt, Math.min(1, follow.moved / Math.max(dt, 1e-4) / 4), walkTimer)
        } else {
          luna.animateIdle(dt, elapsed)
          if (Math.abs(player.yaw - luna.mesh.rotation.y) > 0.02) {
            luna.animateTurn(dt, luna.mesh.rotation.y, player.yaw, elapsed)
          }
        }
      } else if (dock) {
        const dx = dock.mesh.position.x - luna.mesh.position.x
        const dz = dock.mesh.position.z - luna.mesh.position.z
        const dist = Math.hypot(dx, dz)
        if (dist > 0.15) {
          const step = Math.min(dist, dt * 1.4)
          luna.mesh.position.x += (dx / dist) * step
          luna.mesh.position.z += (dz / dist) * step
        } else {
          luna.setBattery(Math.min(100, luna.getBattery() + dt * 2))
        }
        luna.animateIdle(dt, elapsed)
      } else {
        luna.animateIdle(dt, elapsed)
      }

      // Warm interior lamp glow based on time of day & weather
      const period = worldPeriod(timeOfDay)
      const warmth = period === 'night' || period === 'evening' || p.weather === 'rain' ? 1.15 : 0.25
      const lampTintHex: Record<string, number> = {
        amber: 0xffc278,
        rose: 0xf9a8d4,
        cool: 0x93c5fd,
        emerald: 0x6ee7b7,
      }
      const lamps = p.furniture.filter(item => item.type === 'lamp')
      for (let i = 0; i < lampPool.length; i++) {
        const light = lampPool[i]
        const lamp = lamps[i]
        if (!lamp) {
          light.visible = false
          continue
        }
        const tintKey = String(lamp.worldState?.tint ?? 'amber')
        const tint = lampTintHex[tintKey] ?? 0xffc278
        light.color.setHex(tint)
        light.position.set(lamp.mesh.position.x, lamp.mesh.position.y + 0.75, lamp.mesh.position.z)
        light.intensity = warmth
        light.visible = true
      }
      const speechText = p.lunaState?.speechText ?? ''
      const speechActive = p.lunaState?.speechActive ?? false
      if (speechText !== lastSpeechText || speechActive !== lastSpeechActive) {
        if (speechActive || speechText) luna.doReaction()
        luna.setSpeech(speechActive, speechText)
        lastSpeechText = speechText
        lastSpeechActive = speechActive
      }
      luna.animateReaction(dt)

      // Battery simulation - drains slowly when active, then reported to the HUD.
      if (luna.getBatteryDecayRate() > 0) {
        luna.setBattery(luna.getBattery() - luna.getBatteryDecayRate() * dt)
      }
      if (p.onBatteryChange && elapsed - lastBatteryReport > 5) {
        lastBatteryReport = elapsed
        lastReportedBattery = Math.round(luna.getBattery())
        p.onBatteryChange(lastReportedBattery)
      }

      syncPets(dt, elapsed, player.position)
      city.update({ timeOfDay, weather: p.weather, season: p.season ?? 'spring', dt, elapsed, player: { x: player.position.x, z: player.position.z }, npcs: (npcLayerRef.current?.snapshots() ?? []).map(n => ({ x: n.position[0], z: n.position[2] })) })
      mall.update({ elapsed, daylight: daylightAt(timeOfDay) })
      if (p.mode === 'walk' && !renderer.xr.isPresenting) {
        const inside = !p.ridingCruiser && mall.contains(player.position.x, player.position.z)
        const floor = inside ? mall.floorAt(player.position.y) : 0
        const key = `${inside}:${floor}`
        if (key !== lastMallPresence) {
          lastMallPresence = key
          live.current.onMallPresence?.({ inside, floor })
        }
        const insideVenue = district.venues.find(venue => venueIsInside(venue, player.position))?.id ?? null
        if (insideVenue !== lastVenuePresence) {
          lastVenuePresence = insideVenue
          live.current.onVenuePresence?.(insideVenue)
        }
        const destinationAtEntrance = p.onCityDestinationArrive
          ? findCityDestinationAt({ x: player.position.x, z: player.position.z }, CITY_ENTRANCE_RADIUS, cityNetworkPlan)
          : null
        // Hand off only after dwelling at the entrance briefly, so walking
        // or driving past a doorway never captures the player into a venue.
        const candidateId = destinationAtEntrance?.destinationId ?? null
        if (candidateId !== entranceCandidate?.id) {
          entranceCandidate = candidateId ? { id: candidateId, since: elapsed } : null
        }
        const arrivedId = candidateId && entranceCandidate && elapsed - entranceCandidate.since >= 0.75
          ? candidateId
          : null
        if (arrivedId !== lastCityDestination) {
          lastCityDestination = arrivedId
          if (arrivedId) live.current.onCityDestinationArrive?.(arrivedId)
        }
        const nearId = p.onCityDestinationNear
          ? findCityDestinationAt({ x: player.position.x, z: player.position.z }, CITY_PREFETCH_RADIUS, cityNetworkPlan)?.destinationId ?? null
          : null
        if (nearId !== lastNearCityDestination) {
          lastNearCityDestination = nearId
          live.current.onCityDestinationNear?.(nearId)
        }
      }
      if (p.mode === 'walk' && !renderer.xr.isPresenting) {
        const targetFov = p.ridingCruiser && !p.settings?.reducedMotion ? speedFov(vehicleStateRef.current.speed, 32) : BASE_FOV
        if (Math.abs(camera.fov - targetFov) > 0.05) {
          camera.fov += (targetFov - camera.fov) * Math.min(1, dt * 5)
          camera.updateProjectionMatrix()
        }
      }
      const driveInput = p.inputRef.current
      const carSpeed = p.ridingCruiser ? vehicleStateRef.current.speed : 0
      carModel.update({
        speed: carSpeed,
        steer: p.ridingCruiser ? Number(driveInput.left) - Number(driveInput.right) : 0,
        braking: !!p.ridingCruiser && ((driveInput.backward && carSpeed > 0.5) || (driveInput.crouch && Math.abs(carSpeed) > 1)),
        night: p.ridingCruiser ? 1 - realism.daylight : 0,
        dt,
      })
      engineAudio?.update(carSpeed, !!p.ridingCruiser && driveInput.forward)
      realism.update({ timeOfDay, weather: p.weather, dt, focus: { x: player.position.x, z: player.position.z }, speed: carSpeed })
      if (scene.fog) scene.fog.color.copy(realism.horizon)
      applyStreaming()
      renderer.info.reset()
      realism.render(rawDt)
      perfMonitor.frame(rawDt * 1000, countersFromInfo(renderer.info) ?? undefined)
      perfFrame += 1
      if (perfFrame % 30 === 0) {
        const stats = perfMonitor.stats()
        ;(window as unknown as { __ORVYNE_WORLD_STATS__?: unknown }).__ORVYNE_WORLD_STATS__ = stats
        const node = perfRef.current
        if (node) {
          node.textContent = formatStats(stats)
          node.dataset.fps = String(stats.fps)
          node.dataset.frameMs = String(stats.averageFrameMs)
          node.dataset.p95Ms = String(stats.p95FrameMs)
          node.dataset.drawCalls = String(stats.counters?.drawCalls ?? '')
          node.dataset.heapBytes = String(stats.heapBytes ?? '')
        }
      }
    }
    renderer.setAnimationLoop(animate)
    setEpoch(e => e + 1)

    return () => {
      renderer.setAnimationLoop(null)
      engineAudio?.stop()
      realism.dispose()
      carModel.dispose()
      vehicleCollidersRef.current = []
      cityCollidersRef.current = []
      renderer.xr.getSession()?.end().catch(() => undefined)
      renderer.xr.removeEventListener('sessionstart', onXrStart)
      renderer.xr.removeEventListener('sessionend', onXrEnd)
      canvas.removeEventListener('click', onClickPick)
      canvas.removeEventListener('webglcontextlost', onContextLost)
      canvas.removeEventListener('webglcontextrestored', onContextRestored)
      controllerCleanups.forEach(dispose => dispose())
      controllers.forEach(c => rig.remove(c))
      scene.remove(rig)
      live.current.onCaptureReady?.(null)
      rendererRef.current = null
      resizeObserver.disconnect()
      canvas.removeEventListener('click', onClick)
      document.removeEventListener('mousemove', onMouseMove)
      if (document.pointerLockElement === canvas) document.exitPointerLock()
      controls.dispose()
      previewMesh.current?.removeFromParent()
      previewMesh.current = null
      previewGroup.current = null
      previewKey.current = ''
      furnitureGroup.current = null
      disposeObject(resourceNodes)
      resourceGroup.current = null
      scene.remove(model) // the model is owned by the caller; don't dispose it
      disposeJewellery()
      sceneRef.current = null
      env.dispose()
      district.dispose()
      scene.remove(city.group)
      city.dispose()
      scene.remove(mall.group)
      mall.dispose()
      scene.fog = null
      disposeObject(beaconGroup)
      for (const entity of petEntities.values()) {
        petLayer.remove(entity.model.group)
        entity.model.dispose()
      }
      petEntities.clear()
      scene.remove(petLayer)
      luna.dispose()
      for (const entry of remoteAvatars.values()) entry.avatar.dispose()
      remoteAvatars.clear()
      scene.remove(remoteLayer)
      avatar.dispose()
      avatarRef.current = null
      live.current.onRendererReady?.(null, null)
      renderer.dispose()
      renderer.forceContextLoss()
      if (canvas.parentNode === mount) mount.removeChild(canvas)
    }
  }, [model])

  useEffect(() => {
    if (props.avatar) avatarRef.current?.setAppearance(props.avatar, props.avatarOutfit ?? [])
  }, [props.avatar, props.avatarOutfit, epoch])

  useEffect(() => {
    const scene = sceneRef.current
    if (!scene) return
    npcLayerRef.current?.dispose()
    npcLayerRef.current = null
    const context = npcWorldContextRef.current
    const baseColliders = context.colliders.length ? context.colliders : props.colliders ?? []
    const layer = createNpcLayer(props.npcs ?? [], [...baseColliders, ...furnitureColliders(props.furniture)], props.rooms ?? [], props.portals ?? [], props.doorStates ?? {}, context.navigation)
    npcLayerRef.current = layer
    scene.add(layer.group)
    return () => {
      scene.remove(layer.group)
      layer.dispose()
      if (npcLayerRef.current === layer) npcLayerRef.current = null
    }
  }, [epoch])

  useEffect(() => {
    const context = npcWorldContextRef.current
    const colliders = context.colliders.length ? context.colliders : props.colliders ?? []
    vehicleCollidersRef.current = [
      ...colliders.filter(collider => collider.kind !== 'vehicle'),
      ...furnitureColliders(props.furniture),
      ...cityCollidersRef.current,
    ]
    npcLayerRef.current?.updatePresences(props.npcs ?? [], [...colliders, ...furnitureColliders(props.furniture)], props.rooms ?? [], props.portals ?? [], props.doorStates ?? {}, context.navigation)
  }, [props.npcs, props.colliders, props.rooms, props.portals, props.doorStates, props.furniture, epoch])

  useEffect(() => {
    const scene = sceneRef.current
    if (!scene) return
    let cancelled = false
    disposeJewellery()
    if (!meshUrl) {
      setMeshStatus('idle')
      return
    }
    setMeshStatus('loading')
    new GLTFLoader().load(
      meshUrl,
      gltf => {
        if (cancelled || sceneRef.current !== scene) return disposeObject(gltf.scene)
        jewelleryRef.current = gltf.scene
        gltf.scene.userData.jewellery = true
        const box = new THREE.Box3().setFromObject(gltf.scene)
        const size = box.getSize(new THREE.Vector3())
        const max = Math.max(size.x, size.y, size.z)
        if (max > 0) gltf.scene.scale.multiplyScalar(0.8 / max)
        gltf.scene.position.set(0, 1.4, 0)
        scene.add(gltf.scene)
        setMeshStatus('idle')
      },
      undefined,
      error => {
        if (cancelled) return
        setMeshStatus('error')
        console.error('Failed to load VELARIS mesh:', error)
      },
    )
    return () => {
      cancelled = true
      disposeJewellery()
    }
  }, [meshUrl, model])

  // Furniture meshes (owned by the page) are mirrored into the scene.
  useEffect(() => {
    const group = furnitureGroup.current
    if (!group) return
    furniture.forEach(f => group.add(f.mesh))
    return () => {
      furniture.forEach(f => group.remove(f.mesh))
    }
  }, [furniture, epoch])

  useEffect(() => {
    const group = resourceGroup.current
    if (!group) return
    const nodes = props.resourceNodes ?? []
    const key = nodes.map(node => `${node.node_id}:${node.resource_id}`).join('|')
    if (resourceKeyRef.current !== key) {
      for (const child of [...group.children]) {
        child.removeFromParent()
        disposeObject(child)
      }
      for (const node of nodes) group.add(createResourceNodeMesh(node))
      resourceKeyRef.current = key
    } else {
      for (const [index, node] of nodes.entries()) {
        const child = group.children[index]
        if (child instanceof THREE.Group) updateResourceNodeMesh(child, node)
      }
    }
  }, [props.resourceNodes, epoch])

  useEffect(() => {
    const group = previewGroup.current
    const current = previewMesh.current
    if (current) {
      current.removeFromParent()
      disposeFurniture([{ id: 'preview', type: props.placementMode?.type ?? 'lamp', mesh: current, roomId: 'preview', rotatable: false }])
      previewMesh.current = null
    }
    previewKey.current = ''
    const mode = props.placementMode
    if (!group || !mode) return
    const ghost = createFurniture(mode.type, [0, restingY(mode.type), 0], 'preview', 'preview')
    const material = ghost.mesh.material as THREE.MeshStandardMaterial
    material.transparent = true
    material.opacity = 0.45
    material.depthWrite = false
    material.emissive.setHex(0x22c55e)
    material.emissiveIntensity = 0.35
    ghost.mesh.visible = false
    group.add(ghost.mesh)
    previewMesh.current = ghost.mesh
    return () => {
      ghost.mesh.removeFromParent()
      disposeFurniture([ghost])
      if (previewMesh.current === ghost.mesh) previewMesh.current = null
      previewKey.current = ''
    }
  }, [props.placementMode?.kind, props.placementMode?.itemId, props.placementMode?.type, epoch])

  // Highlight the furniture selected for rotation.
  useEffect(() => {
    for (const f of furniture) {
      const m = f.mesh.material as THREE.MeshStandardMaterial
      if (f.id === selectedFurnitureId) {
        m.emissive.setHex(0x3b82f6)
        m.emissiveIntensity = 0.6
      } else if (f.type === 'lamp') {
        m.emissive.setHex(0xffb74d)
        m.emissiveIntensity = 0.35
      } else {
        m.emissive.setHex(0x000000)
        m.emissiveIntensity = 0
      }
    }
  }, [furniture, selectedFurnitureId])

  // Load saved gallery capture textures onto framed memory furniture.
  useEffect(() => {
    const frames = furniture.filter(
      item => item.type === 'framed memory' && typeof item.worldState?.capture_id === 'string' && item.worldState.capture_id,
    )
    if (!frames.length) return
    let alive = true
    const textures: THREE.Texture[] = []
    const urls: string[] = []

    void Promise.all(frames.map(async frame => {
      const captureId = String(frame.worldState?.capture_id ?? '')
      try {
        const blob = await apiBlob(`/api/captures/${encodeURIComponent(captureId)}/image`)
        if (!alive) return
        const url = URL.createObjectURL(blob)
        urls.push(url)
        const texture = await new Promise<THREE.Texture>((resolve, reject) => {
          new THREE.TextureLoader().load(url, resolve, undefined, reject)
        })
        if (!alive) {
          texture.dispose()
          return
        }
        textures.push(texture)
        const mat = frame.mesh.material as THREE.MeshStandardMaterial
        mat.map = texture
        mat.color.setHex(0xffffff)
        mat.needsUpdate = true
      } catch {
        return
      }
    }))

    return () => {
      alive = false
      textures.forEach(tex => tex.dispose())
      urls.forEach(url => URL.revokeObjectURL(url))
    }
  }, [furniture, epoch])

  // Render diegetic 3D overlays for bound outfit mannequins and atelier pedestals.
  useEffect(() => {
    const group = diegeticGroup.current
    if (!group) return
    const metalColor = (metal: unknown): number => {
      const m = String(metal ?? '').toLowerCase()
      if (m.includes('silver') || m.includes('platinum') || m.includes('white')) return 0xe2e8f0
      if (m.includes('rose')) return 0xf4a29e
      return 0xf5c542
    }
    const gemColor = (gem: unknown): number => {
      const g = String(gem ?? '').toLowerCase()
      if (g.includes('emerald')) return 0x10b981
      if (g.includes('ruby')) return 0xef4444
      if (g.includes('sapphire')) return 0x3b82f6
      if (g.includes('amethyst')) return 0xa855f7
      return 0xe0f2fe
    }
    const namedColor = (raw: unknown): number => {
      const s = String(raw ?? '').trim().toLowerCase()
      if (s.startsWith('#') && s.length === 7) {
        const n = Number.parseInt(s.slice(1), 16)
        if (Number.isFinite(n)) return n
      }
      if (s.includes('red') || s.includes('burgundy')) return 0xc0392b
      if (s.includes('blue') || s.includes('navy')) return 0x2563eb
      if (s.includes('green') || s.includes('emerald')) return 0x16a34a
      if (s.includes('gold')) return 0xd4af37
      if (s.includes('black')) return 0x1e293b
      if (s.includes('white') || s.includes('ivory')) return 0xf1f5f9
      return 0xa855f7
    }

    for (const item of furniture) {
      if (item.type === 'atelier pedestal' && item.worldState?.design_params) {
        const params = item.worldState.design_params as Record<string, unknown>
        const holder = new THREE.Group()
        holder.position.set(item.mesh.position.x, item.mesh.position.y + 0.78, item.mesh.position.z)
        holder.userData.spin = true
        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(0.14, 0.03, 10, 24),
          new THREE.MeshStandardMaterial({ color: metalColor(params.metal), metalness: 0.85, roughness: 0.2 }),
        )
        const gem = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.08, 0),
          new THREE.MeshStandardMaterial({
            color: gemColor(params.gemstone),
            emissive: gemColor(params.gemstone),
            emissiveIntensity: 0.35,
            roughness: 0.15,
            metalness: 0.2,
          }),
        )
        gem.position.y = 0.16
        holder.add(ring, gem)
        group.add(holder)
      } else if (item.type === 'outfit mannequin' && item.worldState?.look_id) {
        const holder = new THREE.Group()
        holder.position.set(item.mesh.position.x, item.mesh.position.y, item.mesh.position.z)
        holder.rotation.y = item.mesh.rotation.y
        const garmentMat = new THREE.MeshStandardMaterial({ color: namedColor(item.worldState.look_color), roughness: 0.7 })
        const head = new THREE.Mesh(
          new THREE.SphereGeometry(0.14, 12, 10),
          new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.5 }),
        )
        head.position.y = 1.05
        const bodice = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.16, 0.55, 12), garmentMat)
        bodice.position.y = 0.65
        const skirt = new THREE.Mesh(new THREE.ConeGeometry(0.28, 0.55, 12), garmentMat)
        skirt.position.y = 0.15
        holder.add(head, bodice, skirt)
        group.add(holder)
      }
    }

    return () => {
      for (const child of [...group.children]) {
        child.removeFromParent()
        disposeObject(child)
      }
    }
  }, [furniture, epoch])

  return (
    <div
      className={props.fill ? 'ory-viewer-fill' : undefined}
      data-avatar-body={props.avatar ? avatarBodyKey(props.avatar) : undefined}
      style={{ position: 'relative', height: props.fill ? '100%' : undefined }}
    >
      <div ref={perfRef} data-testid="world-performance" role="status" aria-label="World performance" style={{ display: 'none' }} />
      <div
        ref={mountRef}
        style={{
          width: '100%',
          height: props.fill ? '100%' : 'clamp(320px, 60vh, 480px)',
          borderRadius: props.fill ? 0 : 8,
          overflow: 'hidden',
        }}
      />
      {webglError && (
        <div role="alert" aria-label="3D preview status" style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', padding: 24, borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-danger)', color: 'var(--ory-danger)', textAlign: 'center' }}>
          {webglError}
        </div>
      )}
      {meshStatus === 'loading' && (
        <div role="status" aria-label="3D mesh status" style={{ position: 'absolute', top: 12, left: '50%', transform: 'translateX(-50%)', padding: '0.35rem 0.8rem', borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', color: 'var(--ory-text)', fontSize: '0.8rem', pointerEvents: 'none' }}>
          Loading 3D jewellery…
        </div>
      )}
      {meshStatus === 'error' && (
        <div role="alert" aria-label="3D mesh status" style={{ position: 'absolute', top: 12, left: '50%', transform: 'translateX(-50%)', padding: '0.35rem 0.8rem', borderRadius: 8, background: 'rgba(226,144,143,0.14)', border: '1px solid var(--ory-danger)', color: 'var(--ory-danger)', fontSize: '0.8rem', pointerEvents: 'none' }}>
          3D jewellery preview unavailable
        </div>
      )}
      {props.placementMode && (
        <div role="status" aria-label="Building preview" style={{ position: 'absolute', top: 12, left: 12, padding: '0.35rem 0.8rem', borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', color: 'var(--ory-text)', fontSize: '0.75rem', pointerEvents: 'none' }}>
          {props.placementMode.kind === 'move' ? 'Moving' : 'Placing'} {props.placementMode.type} · R rotate · F confirm · Esc cancel
        </div>
      )}
      {props.mode === 'walk' && !props.paused && !props.uiOpen && !inVR && !pointerLocked && (
        <div role="status" aria-label="Look controls" style={{ position: 'absolute', bottom: 12, left: '50%', transform: 'translateX(-50%)', padding: '0.35rem 0.8rem', borderRadius: 999, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', color: 'var(--ory-text)', fontSize: '0.75rem', pointerEvents: 'none' }}>
          {'ontouchstart' in window ? 'Drag to look · touch pad to move' : 'Click to look around · Esc releases the cursor'}
        </div>
      )}
      {props.mode === 'walk' && props.perspective === 'first' && pointerLocked && !props.paused && !props.uiOpen && !inVR && (
        <div aria-hidden="true" style={{ position: 'absolute', top: '50%', left: '50%', width: 8, height: 8, transform: 'translate(-50%, -50%)', borderRadius: '50%', border: '1px solid var(--ory-text)', boxShadow: '0 0 0 1px var(--ory-glass-strong), 0 0 8px rgba(216,185,138,0.8)', pointerEvents: 'none' }} />
      )}
      {vrSupported && (
        <div role="status" aria-label="VR status" aria-live="polite" style={{ position: 'absolute', top: 12, right: 12, padding: '0.3rem 0.7rem', borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', color: 'var(--ory-text)', fontSize: '0.72rem', pointerEvents: 'none' }}>
          VR {inVR ? 'active' : 'not active'}
        </div>
      )}
      {vrStatus === 'error' && (
        <div role="alert" aria-label="VR error" style={{ position: 'absolute', right: 12, bottom: 56, maxWidth: 320, padding: '0.5rem 0.7rem', borderRadius: 8, background: 'rgba(226,144,143,0.14)', border: '1px solid var(--ory-danger)', color: 'var(--ory-danger)', fontSize: '0.75rem' }}>
          {vrError}
          <button type="button" onClick={() => void enterVR()} aria-label="Retry VR" style={{ marginLeft: 8, padding: '0.2rem 0.5rem', borderRadius: 6, border: '1px solid var(--ory-danger)', background: 'rgba(226,144,143,0.18)', color: 'var(--ory-ivory)', cursor: 'pointer' }}>
            Retry
          </button>
        </div>
      )}
      {vrSupported && !inVR && (
        <button
          onClick={() => void enterVR()}
          disabled={vrStatus === 'starting'}
          aria-busy={vrStatus === 'starting'}
          aria-label="Enter VR"
          className={props.fill ? 'ory-vr-fab' : undefined}
          style={{ position: 'absolute', right: props.fill ? undefined : 12, bottom: 12, padding: '0.6rem 1.1rem', borderRadius: 8, border: '1px solid var(--ory-gold)', background: 'rgba(216,185,138,0.22)', color: 'var(--ory-ivory)', fontWeight: 600, cursor: vrStatus === 'starting' ? 'wait' : 'pointer', opacity: vrStatus === 'starting' ? 0.7 : 1 }}
        >
          {vrStatus === 'starting' ? 'Starting VR…' : 'Enter VR'}
        </button>
      )}
      {vrSupported && inVR && (
        <button
          onClick={() => void rendererRef.current?.xr.getSession()?.end().catch(() => undefined)}
          aria-label="Exit VR"
          className={props.fill ? 'ory-vr-fab' : undefined}
          style={{ position: 'absolute', right: props.fill ? undefined : 12, bottom: 12, padding: '0.6rem 1.1rem', borderRadius: 8, border: '1px solid var(--ory-gold)', background: 'rgba(216,185,138,0.22)', color: 'var(--ory-ivory)', fontWeight: 600, cursor: 'pointer' }}
        >
          Exit VR
        </button>
      )}
    </div>
  )
}
