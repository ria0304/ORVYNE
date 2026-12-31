import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { AvatarProps } from '../game/avatar/types'
import { colorFromName, garmentKind, type GarmentKind } from './wardrobe3d'
import type { AvatarModelSpec } from './avatarModel'
import { resolveAvatarAssetUrl } from './avatarModel'
import { clothBudgetFor, capsuleCollision, compositeCollision, ellipseCollision, type ClothCollider, inertiaFromMotion, relaxCloth, shouldRunClothFrame } from './clothSimulation'
import { isJewellerySlot, JEWELLERY_ATTACHMENTS } from './jewelleryFit'
import { clothPositionsHealthy, compositeBodyCollision, buildGarmentMeshes, layerIndexFor, motionDrapeFor, separateLayeredCloth, skirtCollision, visiblePieces, type AttachPoint, LAYER_THICKNESS } from './garmentFit'

export interface GarmentGlbPlacement {
  attach: AttachPoint
  /** Centre of the fitted garment, in attach-parent space (metres, pivot-relative where applicable). */
  centre: THREE.Vector3
  /** Target longest dimension in metres. */
  targetSize: number
}

/** Where a GLB garment belongs: same joint + spot as its parametric equivalent. */
export function garmentGlbPlacement(kind: GarmentKind, slot?: string): GarmentGlbPlacement {
  if (kind === 'accessory') {
    if (slot === 'ring') return { attach: 'arm-right', centre: new THREE.Vector3(0, -0.5, 0), targetSize: 0.05 }
    if (slot === 'bracelet') return { attach: 'arm-right', centre: new THREE.Vector3(0, -0.4, 0), targetSize: 0.15 }
    if (slot === 'watch') return { attach: 'arm-right', centre: new THREE.Vector3(0, -0.33, 0), targetSize: 0.09 }
    if (slot === 'earrings') return { attach: 'head', centre: new THREE.Vector3(0.172, -0.03, 0), targetSize: 0.055 }
    return { attach: 'head', centre: new THREE.Vector3(0, -0.06, 0.1), targetSize: 0.22 }
  }
  if (kind === 'bag') return { attach: 'arm-right', centre: new THREE.Vector3(0.06, -0.6, 0), targetSize: 0.27 }
  if (kind === 'shoes') return { attach: 'body', centre: new THREE.Vector3(0, 0.06, 0.05), targetSize: 0.34 }
  if (kind === 'bottom' || kind === 'skirt') return { attach: 'body', centre: new THREE.Vector3(0, 0.55, 0), targetSize: 0.5 }
  return { attach: 'body', centre: new THREE.Vector3(0, 0.96, 0), targetSize: 0.64 }
}

/**
 * Scale a loaded garment GLB by bounding box to its target size and centre
 * it on its parametric spot, whatever units it was authored in (VELARIS
 * meshes, WYA representations, TryOn assets all differ). Sets userData.attach.
 */
export function fitGarmentGlb(root: THREE.Object3D, kind: GarmentKind, slot?: string): GarmentGlbPlacement {
  const placement = garmentGlbPlacement(kind, slot)
  root.updateWorldMatrix(true, true)
  const box = new THREE.Box3().setFromObject(root)
  const size = box.getSize(new THREE.Vector3())
  const longest = Math.max(size.x, size.y, size.z, 0.001)
  root.scale.multiplyScalar(placement.targetSize / longest)
  root.updateWorldMatrix(true, true)
  const fitted = new THREE.Box3().setFromObject(root)
  const centre = fitted.getCenter(new THREE.Vector3())
  root.position.add(placement.centre.clone().sub(centre))
  root.userData.attach = placement.attach
  return placement
}
import { captureRestPose, fitGlbToHeight, isSafeGlbUrl, poseSkinnedRig, verifyRig, type RigReport } from './avatarRig'
import { resolvePose } from '../game/avatar/animationState'
import { easeForBuild, presetById } from '../game/avatar/bodyPresets'
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js'

const MAX_TEXTURE_BYTES = 10 * 1024 * 1024
const MAX_TEXTURE_ATTEMPTS = 3

type TextureLoadResult = {
  success: boolean
  texture?: THREE.Texture
  error?: string
}

type GLTALoadResult = {
  success: boolean
  scene?: THREE.Group
  mesh?: THREE.Mesh
  error?: string
}

// In-flight loads are deduplicated by URL. A settled load is removed so a later
// appearance change can request a fresh texture/asset with its own lifetime.
const pendingTextureLoads = new Map<string, Promise<TextureLoadResult>>()
const pendingGlbLoads = new Map<string, Promise<GLTALoadResult>>()

export interface AvatarOutfitPiece {
  kind: GarmentKind
  /** Outfit slot, so jewellery lands on the right joint (ring/bracelet on the hand). */
  slot?: string
  color?: string
  name?: string
  /** Optional URL to a garment image (from TryOn upload or WYA catalog). */
  image_url?: string
  /** Optional URL to a 3D garment asset (GLB/GLTF). */
  asset_url?: string
  /** Priority 3 fitting: classified fabric + fit-report ease (metres). */
  fabric?: string
  easeMetres?: number
}

export interface AvatarMotion {
  speed?: number
  moving?: boolean
  crouching?: boolean
  /** Seated pose: thighs forward, body lowered onto the seat surface. */
  sitting?: boolean
  onGround?: boolean
  /** Heading change in radians/second; positive turns one way, negative the other. */
  turnRate?: number
  /** Facial expression; happy widens the smile (worn/fitted previews, wins). */
  expression?: 'neutral' | 'happy'
  /** Pack 2: head look-at targets in radians (yaw +right, pitch +up), clamped by the rig. */
  lookYaw?: number
  lookPitch?: number
  /** Pack 4: one-shot emotes (durations owned by the rig). */
  emote?: AvatarEmote
  /** Pack 4: wind strength 0..1 — hair sway + cloth flutter. */
  wind?: number
  /** Idle-only lateral sway (mood-driven): subtle body drift when standing still. */
  idleSway?: number
  /** LOD gate (Priority 1 streaming): false freezes cloth relaxation for far/reduced rigs. */
  cloth?: boolean
  /** Vehicle seating pose — driver hands-forward, passenger relaxed seated. */
  drivePose?: 'driver' | 'passenger' | false
}

export type AvatarEmote = 'wave' | 'twirl' | 'pose' | 'dance' | 'none'

/** Which body is drawn and whether its skeleton passed verification. */
export interface AvatarRigStatus {
  source: 'parametric' | 'glb'
  ok: boolean
  reason: string | null
  report: RigReport
  /** True when a requested GLB failed and the honest parametric placeholder is shown. */
  placeholder?: boolean
}

export interface AvatarPresence {
  mesh: THREE.Group
  /** Current rig status. A GLB with an unusable skeleton falls back to the parametric body with a reason. */
  rigStatus(): AvatarRigStatus
  setAppearance(props: AvatarProps, outfit?: AvatarOutfitPiece[]): void
  animate(dt: number, motion: AvatarMotion): void
  dispose(): void
}

const DEFAULT_PROPS: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }

/**
 * Shared geometries across every avatar instance (R2 A2): 10 rigged figures
 * (player + 9 Lane neighbours) each used to allocate identical spheres,
 * capsules and cones, inflating renderer.info.memory.geometries past budget.
 * Keyed by constructor arguments; disposeObject() on rebuild releases the GPU
 * copy, which Three re-uploads on next render, so sharing stays safe.
 */
const geoCache = new Map<string, THREE.BufferGeometry>()
function cachedGeo<T extends THREE.BufferGeometry>(key: string, make: () => T): T {
  const hit = geoCache.get(key) as T | undefined
  if (hit) return hit
  const geo = make()
  geoCache.set(key, geo)
  return geo
}
const geoSphere = (r: number, w: number, h: number, ps = 0, pl = Math.PI * 2, ts = 0, tl = Math.PI) =>
  cachedGeo(`s:${r},${w},${h},${ps},${pl},${ts},${tl}`, () => new THREE.SphereGeometry(r, w, h, ps, pl, ts, tl))
const geoCapsule = (r: number, len: number, cap: number, rad: number) =>
  cachedGeo(`c:${r},${len},${cap},${rad}`, () => new THREE.CapsuleGeometry(r, len, cap, rad))
const geoCone = (r: number, h: number, seg: number) =>
  cachedGeo(`k:${r},${h},${seg}`, () => new THREE.ConeGeometry(r, h, seg))
const geoBox = (w: number, h: number, d: number) =>
  cachedGeo(`b:${w},${h},${d}`, () => new THREE.BoxGeometry(w, h, d))
function mesh(geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number) {
  const item = new THREE.Mesh(geometry, material)
  item.position.set(x, y, z)
  item.castShadow = true
  item.receiveShadow = true
  return item
}

const MATERIAL_TEXTURE_KEYS = [
  'map', 'alphaMap', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap', 'aoMap',
] as const

function disposeObject(root: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>()
  const materials = new Set<THREE.Material>()
  const textures = new Set<THREE.Texture>()
  root.traverse(object => {
    const item = object as THREE.Mesh
    if (item.geometry) geometries.add(item.geometry)
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => materials.add(value))
    else if (material) materials.add(material)
  })
  materials.forEach(material => {
    for (const key of MATERIAL_TEXTURE_KEYS) {
      const texture = (material as THREE.Material & Record<string, THREE.Texture | null | undefined>)[key]
      if (texture) textures.add(texture)
    }
  })
  geometries.forEach(geometry => geometry.dispose())
  textures.forEach(texture => texture.dispose())
  materials.forEach(material => material.dispose())
}

function disposeContents(group: THREE.Group) {
  disposeObject(group)
  group.clear()
}

function createLimb(material: THREE.Material, radius: number, length: number, x: number, y: number) {
  const pivot = new THREE.Group()
  pivot.position.set(x, y, 0)
  pivot.add(mesh(geoCapsule(radius, length, 6, 10), material, 0, -length / 2 - radius, 0))
  return pivot
}

const hexToNumber = (value: string | undefined, fallback: number): number => {
  if (!value) return fallback
  const parsed = Number.parseInt(value.replace('#', ''), 16)
  return Number.isFinite(parsed) ? parsed : fallback
}

function loadTexture(url: string): Promise<TextureLoadResult> {
  if (!url || url.trim().length === 0) {
    return Promise.resolve({ success: false, error: 'Empty texture URL' })
  }
  const existing = pendingTextureLoads.get(url)
  if (existing) return existing

  const promise = new Promise<TextureLoadResult>((resolve) => {
    let settled = false
    const finish = (result: TextureLoadResult) => {
      if (settled) return
      settled = true
      pendingTextureLoads.delete(url)
      resolve(result)
    }
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => {
      try {
        const texture = new THREE.Texture(img as HTMLImageElement)
        texture.colorSpace = THREE.SRGBColorSpace
        texture.needsUpdate = true
        finish({ success: true, texture })
      } catch (e) {
        finish({ success: false, error: `Texture creation failed: ${String(e)}` })
      }
    }
    img.onerror = () => finish({ success: false, error: 'Failed to load texture from URL' })
    img.onabort = () => finish({ success: false, error: 'Texture loading aborted' })
    try {
      img.src = url
    } catch (e) {
      finish({ success: false, error: `Texture load failed: ${String(e)}` })
    }
  })
  pendingTextureLoads.set(url, promise)
  return promise
}

function loadGLB(url: string): Promise<GLTALoadResult> {
  if (!url || url.trim().length === 0) {
    return Promise.resolve({ success: false, error: 'Empty GLB URL' })
  }
  const existing = pendingGlbLoads.get(url)
  if (existing) return existing

  const promise = new Promise<GLTALoadResult>((resolve) => {
    let settled = false
    const finish = (result: GLTALoadResult) => {
      if (settled) return
      settled = true
      pendingGlbLoads.delete(url)
      resolve(result)
    }
    try {
      const loader = new GLTFLoader()
      loader.load(
        url,
        (gltf: any) => {
          try {
            const scene = gltf.scene as THREE.Group | undefined
            const mesh = scene?.children?.find((child: any) => child.isMesh) as THREE.Mesh | undefined
            finish({ success: true, scene, mesh })
          } catch (e) {
            finish({ success: false, error: `GLB parsing failed: ${String(e)}` })
          }
        },
        undefined,
        (error: any) => finish({ success: false, error: `GLB load failed: ${String(error)}` }),
      )
    } catch (e) {
      finish({ success: false, error: `GLB loader failed: ${String(e)}` })
    }
  })
  pendingGlbLoads.set(url, promise)
  return promise
}

/**
 * Build a genuine rigged stylised-humanoid mesh.
 *
 * When a photo-derived model spec is present, colour, hair and body
 * proportions come from that spec. The result is geometry (head, hair, eyes,
 * torso, articulated arms/hands and legs/feet), not a photograph on a plane.
 * Unseen sides are plausible procedural geometry, not a biometric scan.
 */
export function createAvatar(initial: AvatarProps = DEFAULT_PROPS, initialOutfit: AvatarOutfitPiece[] = []): AvatarPresence {
  const meshRoot = new THREE.Group()
  meshRoot.name = 'player-avatar'
  const body = new THREE.Group()
  const accessories = new THREE.Group()
  const faceGroup = new THREE.Group()
  const hairGroup = new THREE.Group()
  const outfitGroup = new THREE.Group()
  // Pack 2: the head pivots at the neck (0, 1.48, 0) for look-at turns.
  // Priority 2: face/hair/head-gear children are pivot-relative (head centre
  // at the pivot origin), so scaling the groups by head_scale scales the
  // features WITH the head sphere instead of leaving them floating inside
  // or outside a resized head.
  const headPivot = new THREE.Group()
  headPivot.name = 'avatar-head-pivot'
  headPivot.position.set(0, 1.48, 0)
  const headGear = new THREE.Group()
  headPivot.add(faceGroup, hairGroup, headGear)
  outfitGroup.name = 'avatar-outfit'
  body.name = 'avatar-body'
  body.add(accessories, headPivot, outfitGroup)
  meshRoot.add(body)

  const spec = initial.modelSpec ?? null
  const skin = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.palette.skin, 0xe8b899), roughness: 0.85 })
  const primary = new THREE.MeshStandardMaterial({ color: initial.primary, roughness: 0.7 })
  const secondary = new THREE.MeshStandardMaterial({ color: initial.secondary, roughness: 0.65 })
  const dark = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.palette.bottom, 0x23283a), roughness: 0.85 })
  const hairMat = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.hair.color, 0x2f2620), roughness: 0.9 })
  const eyeMat = new THREE.MeshStandardMaterial({ color: 0x12151d, roughness: 0.35, metalness: 0.05 })
  const shoeMat = new THREE.MeshStandardMaterial({ color: 0x1b1f2a, roughness: 0.8 })

  // Honest placeholder marker — shown only when a requested
  // GLB body failed verification/load, so a missing model never reads as an
  // empty scene; the parametric body underneath stays fully visible.
  const placeholderGroup = new THREE.Group()
  placeholderGroup.name = 'avatar-placeholder'
  placeholderGroup.visible = false
  const placeholderDisc = mesh(geoSphere(0.42, 20, 8, 0, Math.PI * 2, Math.PI * 0.5, Math.PI * 0.5), new THREE.MeshStandardMaterial({ color: 0x8a93a6, roughness: 0.9, transparent: true, opacity: 0.55 }), 0, 0.02, 0)
  placeholderDisc.name = 'avatar-placeholder-disc'
  placeholderGroup.add(placeholderDisc)
  meshRoot.add(placeholderGroup)

  const torso = mesh(geoCapsule(0.19, 0.42, 6, 14), primary, 0, 0.95, 0)
  torso.name = 'avatar-torso'
  const head = mesh(geoSphere(0.17, 20, 16), skin, 0, 0, 0)
  head.name = 'avatar-head'
  body.add(torso)
  headPivot.add(head)

  const arms = [-1, 1].map((side, index) => {
    const arm = createLimb(skin, 0.055, 0.42, side * 0.27, 1.25)
    arm.name = index === 0 ? 'avatar-arm-left' : 'avatar-arm-right'
    arm.add(mesh(geoSphere(0.06, 10, 8), skin, 0, -0.5, 0))
    body.add(arm)
    return arm
  })
  const legs = [-1, 1].map((side, index) => {
    const leg = createLimb(dark, 0.075, 0.48, side * 0.1, 0.7)
    leg.name = index === 0 ? 'avatar-leg-left' : 'avatar-leg-right'
    const foot = mesh(geoBox(0.14, 0.08, 0.25), shoeMat, 0, -0.55, 0.05)
    leg.add(foot)
    body.add(leg)
    return leg
  })

  let outfitGeneration = 0
  let phase = 0
  // Previous swing angle and the cloth inertia it produced, so the solver feels
  // the avatar's real acceleration instead of only gravity.
  let previousSwing = 0
  let previousAngularVelocity = 0
  // Smoothed sideways lean while turning, so a sharp heading change reads as
  // weight shifting rather than a rigid pivot.
  let turnLean = 0
  // Blinking: a short lid-close every few seconds. Purely cosmetic life —
  // the parametric face has no eyelid meshes, so the eyes scale flat briefly.
  let blinkTimer = 0
  // Pack 2 life: idle breathing, smoothed head look-at, one-shot wave.
  let breathPhase = 0
  let lookYawCurrent = 0
  let lookPitchCurrent = 0
  let waveRemaining = 0
  let waveAge = 0
  let twirlRemaining = 0
  let twirlAge = 0
  let poseRemaining = 0
  let poseAge = 0
  let danceRemaining = 0
  let danceAge = 0
  let clothInertia = { x: 0, y: 0, z: 0 }

  // Garment parts ride on the joint named in userData.attach so they follow the animation.
  const attachParent = (point: AttachPoint): THREE.Object3D =>
    point === 'arm-left' ? arms[0] : point === 'arm-right' ? arms[1] : point === 'leg-left' ? legs[0] : point === 'leg-right' ? legs[1] : point === 'head' ? headGear : outfitGroup
  const attachedParts: THREE.Object3D[] = []
  const clothParts: THREE.Mesh[] = []
  const clearAttached = () => {
    for (const part of attachedParts) { part.removeFromParent(); disposeObject(part) }
    attachedParts.length = 0
    clothParts.length = 0
  }
  // Layer separation: an outer garment (layer 1) is pushed outside the base
  // garment (layer 0) so layered pieces never interpenetrate.
  const separateLayeredClothMeshes = () => {
    const meshList: THREE.Mesh[] = []
    meshRoot.traverse(object => {
      if ((object as THREE.Mesh).isMesh) meshList.push(object as THREE.Mesh)
    })
    const withCloth = meshList.filter(m => {
      const hasCloth = Boolean(m.userData.clothTorso || m.userData.clothSkirt)
      if (!hasCloth && typeof m.userData.layer !== 'number') return false
      return (m as THREE.Mesh).geometry != null
    })
      for (let i = withCloth.length - 1; i >= 0; i--) {
        for (let j = 0; j < i; j++) {
          const upper = withCloth[i]
          const lower = withCloth[j]
          const upperLayer = upper.userData.layer as number | undefined
          const lowerLayer = lower.userData.layer as number | undefined
          if (typeof upperLayer !== 'number' || typeof lowerLayer !== 'number' || upperLayer <= lowerLayer) continue
          const upperFabric = (upper.userData.cloth && (upper.userData.cloth as Record<string, unknown>).fabric) as string | undefined
          const lowerFabric = (lower.userData.cloth && (lower.userData.cloth as Record<string, unknown>).fabric) as string | undefined
          const fabric = upperFabric || lowerFabric
          separateLayeredCloth(upper.geometry, lower.geometry, (upperLayer - lowerLayer) * LAYER_THICKNESS, fabric)
        }
      }
    }

  const addOutfitPart = (part: THREE.Object3D) => {
    const parent = attachParent((part.userData.attach as AttachPoint) ?? 'body')
    parent.add(part)
    if (parent !== outfitGroup) attachedParts.push(part)
    if ((part as THREE.Mesh).isMesh && (part.userData.clothTorso || part.userData.clothSkirt)) clothParts.push(part as THREE.Mesh)
  }

  // Optional uploaded GLB body. Drawn only when its skeleton verifies; otherwise the parametric body stays.
  let glbUrl: string | null = null
  let glbRoot: THREE.Object3D | null = null
  let glbReport: RigReport | null = null
  let glbRest = new Map<THREE.Object3D, THREE.Euler>()
  let glbRejected: string | null = null
  let glbBaseY = 0
  let glbGeneration = 0
  let wornOutfitKinds = new Set<string>()
  const currentWornKinds = () => wornOutfitKinds
  const setProceduralBodyVisible = (visible: boolean) => {
    const walk = (node: THREE.Object3D) => {
      if (node === outfitGroup || node === accessories || node === glbRoot || node === placeholderGroup || node.name.startsWith('garment-')) return
      if ((node as THREE.Mesh).isMesh) node.visible = visible
      node.children.forEach(walk)
    }
    walk(meshRoot)
  }
  const dropGlb = () => {
    if (glbRoot) { glbRoot.removeFromParent(); disposeObject(glbRoot) }
    glbRoot = null; glbReport = null; glbRest = new Map(); glbBaseY = 0
    setProceduralBodyVisible(true)
  }
  const applyPhotoOutfitVisibility = (worn: Set<string>) => {
    if (!glbRoot) return
    glbRoot.traverse(object => {
      const name = object.name.toLowerCase()
      if (name.includes('photo-outfit-top')) object.visible = !worn.has('top')
      else if (name.includes('photo-outfit-bottom') || name.includes('photo-outfit-skirt')) object.visible = !worn.has('bottom') && !worn.has('skirt')
      else if (name.includes('photo-outfit-shoes')) object.visible = !worn.has('shoes')
    })
  }
  const syncGlb = (nextSpec: AvatarModelSpec | null) => {
    const rawWanted = nextSpec?.glb_url && isSafeGlbUrl(nextSpec.glb_url) ? nextSpec.glb_url.trim() : null
    const wanted = rawWanted ? resolveAvatarAssetUrl(rawWanted) : null
    if (wanted === glbUrl) return
    glbUrl = wanted
    glbRejected = null
    placeholderGroup.visible = false
    dropGlb()
    const generation = ++glbGeneration
    if (!wanted) return
    void loadGLB(wanted).then(result => {
      if (generation !== glbGeneration || !result.scene) {
        if (!result.scene && generation === glbGeneration) {
          glbRejected = result.error ?? 'The GLB could not be loaded.'
          placeholderGroup.visible = true
        }
        return
      }
      const candidate = cloneSkinned(result.scene) as THREE.Object3D
      const report = verifyRig(candidate)
      if (!report.ok) { glbRejected = report.reason; placeholderGroup.visible = true; disposeObject(candidate); return }
      placeholderGroup.visible = false
      fitGlbToHeight(candidate, nextSpec?.body.height_m ?? 1.72)
      candidate.name = 'avatar-glb-body'
      candidate.traverse(object => {
        const item = object as THREE.Mesh
        if (item.isMesh) { item.castShadow = true; item.receiveShadow = true }
      })
      meshRoot.add(candidate)
      glbRoot = candidate
      glbReport = report
      glbBaseY = candidate.position.y
      glbRest = captureRestPose(report.joints)
      applyPhotoOutfitVisibility(currentWornKinds())
      setProceduralBodyVisible(false)
    })
  }

  // Live eye/mouth meshes for blinking and expression; refreshed on rebuild.
  let eyeMeshes: THREE.Mesh[] = []
  let mouthMesh: THREE.Mesh | null = null
  let smile = 0

  const buildFace = (faceSpec: AvatarModelSpec['face'] | undefined) => {
    disposeContents(faceGroup)
    eyeMeshes = []
    mouthMesh = null
    const brow = faceSpec?.brow ?? 'soft'
    const noseScale = Number.isFinite(faceSpec?.nose_scale) ? Math.max(0.8, Math.min(1.3, faceSpec!.nose_scale)) : 1
    const mouthStyle = faceSpec?.mouth ?? 'soft'
    const eyeHex = faceSpec?.eye_color ? hexToNumber(faceSpec.eye_color, 0x2b2119) : 0x2b2119
    // Pivot-relative Y (head centre at pivot origin): eyes +0.025, nose -0.012, mouth -0.06.
    const eyeGeometry = geoSphere(0.024, 8, 8)
    for (const side of [-1, 1]) {
      const material = eyeMat.clone()
      material.color.setHex(eyeHex)
      const eye = mesh(eyeGeometry.clone(), material, side * 0.058, 0.025, 0.148)
      eye.name = side < 0 ? 'avatar-eye-left' : 'avatar-eye-right'
      faceGroup.add(eye)
      eyeMeshes.push(eye)
      // Brows: thin boxes whose weight/angle follow the saved brow style.
      const browGeometry = geoBox(brow === 'strong' ? 0.068 : 0.056, brow === 'strong' ? 0.02 : 0.012, 0.012)
      const browMesh = mesh(browGeometry, material.clone(), side * 0.058, 0.062, 0.15)
      browMesh.name = side < 0 ? 'avatar-brow-left' : 'avatar-brow-right'
      browMesh.rotation.z = side * (brow === 'arched' ? -0.32 : brow === 'strong' ? 0.14 : 0.05)
      faceGroup.add(browMesh)
    }
    const nose = mesh(geoCone(0.026 * noseScale, 0.06 * (0.75 + noseScale * 0.35), 6), skin.clone(), 0, -0.012, 0.172)
    nose.rotation.x = Math.PI / 2
    nose.name = 'avatar-nose'
    faceGroup.add(nose)
    // Cheeks: subtle blobs lateral to the nose that follow the chosen skin tone
    // unless the avatar carries an explicit cheek tint.
    const skinHex = skin.color.getHex()
    const cheekMat = skin.clone()
    cheekMat.color.setHex(hexToNumber(faceSpec?.cheek_color, skinHex))
    for (const side of [-1, 1]) {
      const cheek = mesh(geoSphere(0.035, 10, 8), cheekMat.clone(), side * 0.085, -0.02, 0.165)
      cheek.name = side < 0 ? 'avatar-cheek-left' : 'avatar-cheek-right'
      faceGroup.add(cheek)
    }
    const mouthWidth = mouthStyle === 'wide' ? 0.072 : mouthStyle === 'full' ? 0.056 : 0.05
    const mouthHeight = mouthStyle === 'full' ? 0.02 : 0.012
    const mouthMat = eyeMat.clone()
    if (mouthStyle === 'full') mouthMat.color.setHex(0xa8525a)
    else mouthMat.color.setHex(eyeHex)
    const mouth = mesh(geoBox(mouthWidth, mouthHeight, 0.012), mouthMat, 0, -0.06, 0.158)
    mouth.name = 'avatar-mouth'
    faceGroup.add(mouth)
    mouthMesh = mouth
    if (faceSpec?.blush) {
      const blushMat = new THREE.MeshStandardMaterial({ color: 0xe08a8a, roughness: 0.9, transparent: true, opacity: 0.5 })
      for (const side of [-1, 1]) {
        const blush = mesh(geoSphere(0.032, 10, 8), blushMat.clone(), side * 0.098, -0.038, 0.122)
        blush.scale.set(1, 0.7, 0.35)
        blush.name = side < 0 ? 'avatar-blush-left' : 'avatar-blush-right'
        faceGroup.add(blush)
      }
      blushMat.dispose()
    }
    // Add jaw definition: subtle side planes
    if (faceSpec?.jaw_definition) {
      const jawMat = skin.clone()
      jawMat.color.setHex(hexToNumber(faceSpec.jaw_color, skinHex))
      for (const side of [-1, 1]) {
        const jawGeo = geoBox(0.04, 0.015, 0.025)
        const jaw = mesh(jawGeo, jawMat.clone(), side * 0.06, -0.02, 0.18)
        jaw.name = side < 0 ? 'avatar-jaw-left' : 'avatar-jaw-right'
        faceGroup.add(jaw)
      }
    }
  }

  const buildHair = (hairSpec: AvatarModelSpec['hair'] | undefined) => {
    disposeContents(hairGroup)
    const style = hairSpec?.style ?? 'short'
    const capGeometry = geoSphere(0.181, 18, 14, 0, Math.PI * 2, 0, Math.PI * 0.62)
    const cap = mesh(capGeometry, hairMat.clone(), 0, 0.012, -0.006)
    cap.name = 'avatar-hair'
    hairGroup.add(cap)
    if (style === 'medium' || style === 'long') {
      for (const side of [-1, 1]) {
        const length = style === 'long' ? 0.42 : 0.24
        const panel = mesh(geoCapsule(0.055, length, 4, 8), hairMat.clone(), side * 0.155, -0.15 - length / 2, -0.04)
        hairGroup.add(panel)
      }
    }
    if (style === 'long') {
      const back = mesh(geoCapsule(0.11, 0.45, 4, 10), hairMat.clone(), 0, -0.24, -0.12)
      hairGroup.add(back)
    }
    // Add hair strands for richer detail
    if (style === 'long') {
      for (let i = 0; i < 8; i++) {
        const strandLen = 0.5 + Math.random() * 0.3
        const strand = mesh(geoCapsule(0.015, strandLen, 3, 4), hairMat.clone(), 
          (Math.random() - 0.5) * 0.2, -0.3 - strandLen, -0.1 + Math.random() * 0.2)
        hairGroup.add(strand)
      }
    }
    if (style === 'medium') {
      for (let i = 0; i < 4; i++) {
        const strandLen = 0.3 + Math.random() * 0.2
        const strand = mesh(geoCapsule(0.012, strandLen, 3, 4), hairMat.clone(), 
          (Math.random() - 0.5) * 0.15, -0.2 - strandLen, -0.05 + Math.random() * 0.1)
        hairGroup.add(strand)
      }
    }
  }

  const setAppearance = (props: AvatarProps, outfit: AvatarOutfitPiece[] = initialOutfit) => {
    const nextSpec: AvatarModelSpec | null = props.modelSpec ?? null
    skin.color.setHex(hexToNumber(nextSpec?.palette.skin, 0xe8b899))
    primary.color.setHex(props.primary)
    secondary.color.setHex(props.secondary)
    dark.color.setHex(hexToNumber(nextSpec?.palette.bottom, 0x23283a))
    hairMat.color.setHex(hexToNumber(nextSpec?.hair.color, 0x2f2620))

    // Pack 2 preview scale (device-local sliders) multiplies the spec scale.
    const previewH = Number.isFinite(props.heightScale) ? Math.max(0.9, Math.min(1.1, props.heightScale as number)) : 1
    const previewB = Number.isFinite(props.buildScale) ? Math.max(0.85, Math.min(1.25, props.buildScale as number)) : 1
    // A named preset fills proportions only when no saved spec
    // exists; a spec always wins so photo-derived/manual bodies stay identical
    // in every context.
    const preset = nextSpec ? null : presetById(props.bodyPreset)
    const height = (nextSpec ? nextSpec.body.height_m / 1.72 : preset ? preset.heightM / 1.72 : 1) * previewH
    const build = (nextSpec ? nextSpec.body.build : preset ? preset.build : 1) * previewB
    const shoulder = (nextSpec ? nextSpec.body.shoulder_width : preset ? preset.shoulderWidth : 1) * previewB
    const headScale = nextSpec ? nextSpec.body.head_scale : preset ? preset.headScale : 1
    const legScale = nextSpec ? nextSpec.body.leg_length : preset ? preset.legLength : 1
    body.scale.set(shoulder, height, build)
    head.scale.setScalar(headScale)
    // Face/hair/head-gear scale WITH the head sphere (pivot-relative children).
    faceGroup.scale.setScalar(headScale)
    hairGroup.scale.setScalar(headScale)
    headGear.scale.setScalar(headScale)
    for (const [index, arm] of arms.entries()) {
      arm.position.x = (index === 0 ? -1 : 1) * 0.27 * shoulder
    }
    for (const [index, leg] of legs.entries()) {
      leg.position.x = (index === 0 ? -1 : 1) * 0.1 * build
      leg.scale.y = legScale
    }

    disposeContents(accessories)
    disposeContents(headGear)
    const accessoryMaterial = new THREE.MeshStandardMaterial({ color: props.secondary, roughness: 0.65 })
    if (props.type === 'elf') {
      for (const side of [-1, 1]) {
        const ear = mesh(geoCone(0.055, 0.19, 6), accessoryMaterial.clone(), side * 0.17, 0.07, 0)
        ear.rotation.z = -side * 0.55
        headGear.add(ear)
      }
    }
    if (props.type === 'cat' || props.type === 'dog') {
      for (const side of [-1, 1]) {
        headGear.add(mesh(geoCone(0.06, 0.16, 5), accessoryMaterial.clone(), side * 0.11, 0.19, 0))
      }
      const tail = mesh(geoCapsule(0.035, 0.32, 4, 8), accessoryMaterial.clone(), 0, 0.9, -0.25)
      tail.rotation.x = 0.9
      accessories.add(tail)
    }
    accessoryMaterial.dispose()

    buildFace(nextSpec?.face)
    buildHair(nextSpec?.hair)

    syncGlb(nextSpec)
    clearAttached()
    disposeContents(outfitGroup)
    const generation = ++outfitGeneration
    const layered = visiblePieces(outfit.slice(0, 10).map(piece => ({ ...piece, kind: piece.kind || garmentKind(String(piece.name ?? '')) })))
    wornOutfitKinds = new Set(layered.map(piece => piece.kind))
    applyPhotoOutfitVisibility(wornOutfitKinds)
    for (const piece of layered) {
      const kind = piece.kind
      const layer = layerIndexFor(kind)
      const hasImage = !!piece.image_url && piece.image_url.trim().length > 0
      const hasAsset = !!piece.asset_url && piece.asset_url.trim().length > 0
      const baseColor = piece.color ? colorFromName(piece.color) : new THREE.Color(0xffffff)
      const material = new THREE.MeshStandardMaterial({ color: baseColor, roughness: 0.88, transparent: hasImage || hasAsset, opacity: hasImage ? 0.9 : 1 })
      if (hasAsset) {
        void loadGLB(piece.asset_url!).then((glbResult) => {
          const sceneRoot = glbResult.scene
          if (!sceneRoot) return
          if (generation !== outfitGeneration) {
            disposeObject(sceneRoot)
            return
          }
          // Preserve the loaded glTF hierarchy, transforms and materials instead
          // of flattening it to a single primitive. Fit by bounding box to the
          // parametric garment's size/spot (Priority 2), whatever units the
          // asset was authored in, and attach to the same joint.
          sceneRoot.name = `garment-${kind}`
          fitGarmentGlb(sceneRoot, kind, piece.slot)
          sceneRoot.traverse(object => {
            const item = object as THREE.Mesh
            if (!item.isMesh) return
            item.castShadow = true
            item.receiveShadow = true
            // Stamp the garment layer so layered GLB pieces join the same
            // separation pass as parametric ones (they previously arrived
            // after the synchronous pass and clipped into lower layers).
            item.userData.layer = layer
          })
          addOutfitPart(sceneRoot)
          separateLayeredClothMeshes()
        })
      } else if (hasImage) {
        void loadTexture(piece.image_url!).then((textureResult) => {
          const texture = textureResult.success ? textureResult.texture : undefined
          if (!texture) return
          if (generation !== outfitGeneration) {
            texture.dispose()
            return
          }
          const texMaterial = new THREE.MeshStandardMaterial({ color: baseColor, roughness: 0.88, transparent: true, opacity: 0.9 })
          texMaterial.map = texture
          texMaterial.needsUpdate = true
          for (const part of buildGarmentMeshes(kind, texMaterial, layer, piece.slot, { fabric: piece.fabric, easeMetres: (piece.easeMetres ?? 0) + easeForBuild(build) })) addOutfitPart(part)
          separateLayeredClothMeshes()
        })
      } else {
        // No image or asset: layer-aware kind-based geometry with solid colour.
        for (const part of buildGarmentMeshes(kind, material, layer, piece.slot, { fabric: piece.fabric, easeMetres: (piece.easeMetres ?? 0) + easeForBuild(build) })) addOutfitPart(part)
      }
    }
    separateLayeredClothMeshes()
  }

  const animate = (dt: number, motion: AvatarMotion) => {
    const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
    const motionDrape = motionDrapeFor(motion)
    const speed = Math.max(0, Math.min(1.5, Number.isFinite(motion.speed) ? Number(motion.speed) : 0))
    const moving = !!motion.moving
    const onGround = motion.onGround !== false
    // Unified animation state — driver/passenger poses and
    // speed-matched stride come from game/avatar/animationState.
    const animPose = resolvePose({ speed, moving, sitting: motion.sitting, airborne: !onGround && moving, emote: motion.emote, drivePose: motion.drivePose })
    if (moving && onGround && animPose.strideFreqHz > 0) phase += safeDt * animPose.strideFreqHz * 4
    else if (moving && onGround) phase += safeDt * (5.5 + speed * 4)
    const sitting = !!motion.sitting
    const swing = moving && onGround && !sitting && !motion.drivePose ? Math.sin(phase) * 0.55 * Math.min(1, 0.4 + speed) : 0
    if (motion.drivePose) {
      arms[0].rotation.x = animPose.armForwardRad
      arms[1].rotation.x = animPose.armForwardRad
      arms[0].rotation.z = animPose.armSideRad
      arms[1].rotation.z = -animPose.armSideRad
      legs[0].rotation.x = -1.35
      legs[1].rotation.x = -1.35
    } else if (sitting) {
      arms[0].rotation.x = -0.3
      arms[1].rotation.x = -0.3
      legs[0].rotation.x = -1.35
      legs[1].rotation.x = -1.35
    } else {
      arms[0].rotation.x = onGround ? swing : -0.45
      arms[1].rotation.x = onGround ? -swing : -0.45
      legs[0].rotation.x = onGround ? -swing : 0.35
      legs[1].rotation.x = onGround ? swing : -0.2
    }
    // Pack 2 wave: right arm raised, forearm sway, eased in/out over ~1.4 s.
    arms[0].rotation.z = 0
    arms[1].rotation.z = 0
    if (motion.emote === 'wave' && waveRemaining <= 0) { waveRemaining = 1.4; waveAge = 0 }
    if (waveRemaining > 0) {
      waveRemaining = Math.max(0, waveRemaining - safeDt)
      waveAge += safeDt
      const envelope = Math.sin(Math.PI * Math.min(1, waveAge / 1.4))
      arms[1].rotation.z = envelope * (2.35 + Math.sin(waveAge * 9) * 0.3)
      arms[1].rotation.x = -0.3 * envelope + arms[1].rotation.x * (1 - envelope)
    }
    // Pack 4 emotes: twirl (one spin), pose (held attitude), dance (bounce + sway).
    let danceBounce = 0
    body.rotation.y = 0
    headPivot.rotation.z = 0
    if (motion.emote === 'twirl' && twirlRemaining <= 0) { twirlRemaining = 0.9; twirlAge = 0 }
    if (motion.emote === 'pose' && poseRemaining <= 0) { poseRemaining = 1.8; poseAge = 0 }
    if (motion.emote === 'dance' && danceRemaining <= 0) { danceRemaining = 4; danceAge = 0 }
    if (twirlRemaining > 0) {
      twirlRemaining = Math.max(0, twirlRemaining - safeDt)
      twirlAge += safeDt
      const p = Math.min(1, twirlAge / 0.9)
      const eased = p * p * (3 - 2 * p)
      body.rotation.y = eased * Math.PI * 2
      arms[1].rotation.z = Math.sin(Math.PI * p) * 1.2
    }
    if (poseRemaining > 0) {
      poseRemaining = Math.max(0, poseRemaining - safeDt)
      poseAge += safeDt
      const envelope = Math.sin(Math.PI * Math.min(1, poseAge / 1.8))
      arms[0].rotation.x = arms[0].rotation.x * (1 - envelope) - 0.9 * envelope
      arms[0].rotation.z = 0.7 * envelope
      arms[1].rotation.x = arms[1].rotation.x * (1 - envelope) - 2.1 * envelope
      arms[1].rotation.z = -0.4 * envelope
      headPivot.rotation.z = 0.18 * envelope
      body.rotation.y = 0.3 * envelope
    }
    if (danceRemaining > 0) {
      danceRemaining = Math.max(0, danceRemaining - safeDt)
      danceAge += safeDt
      const envelope = Math.min(1, danceAge * 2) * Math.min(1, Math.max(0, danceRemaining))
      const beat = Math.sin(danceAge * 5)
      arms[0].rotation.x = beat * 0.9 * envelope
      arms[1].rotation.x = -beat * 0.9 * envelope
      arms[0].rotation.z = 0.5 * envelope
      arms[1].rotation.z = -0.5 * envelope
      danceBounce = Math.abs(Math.sin(danceAge * 10)) * 0.07 * envelope
      headPivot.rotation.z = beat * 0.1 * envelope
    }
    // Live avatar motion feeds the cloth solver: differentiate the swing angle
    // into a tangential velocity and convert its change into inertia.
    const angularVelocity = safeDt > 0 ? (swing - previousSwing) / safeDt : 0
    previousSwing = swing
    const rawInertia = inertiaFromMotion({
      velocity: { x: angularVelocity, y: 0, z: angularVelocity * 0.35 },
      previousVelocity: { x: previousAngularVelocity, y: 0, z: previousAngularVelocity * 0.35 },
      dt: safeDt,
      gain: 0.05,
    })
    previousAngularVelocity = angularVelocity
    // Clamp so a large animation step cannot fling the fabric.
    const maxInertia = 8
    clothInertia = {
      x: Math.max(-maxInertia, Math.min(maxInertia, rawInertia.x)),
      y: Math.max(-maxInertia, Math.min(maxInertia, rawInertia.y)),
      z: Math.max(-maxInertia, Math.min(maxInertia, rawInertia.z)),
    }
    // Body locomotion inertia: feed forward velocity from avatar motion so
    // cloth responds to walking/running/jumping, not just arm swing and turning.
    const bodyForward = Number.isFinite(motion.speed) ? Math.max(-1, Math.min(1, Number(motion.speed ?? 0))) : 0
    const bodyLateral = Number.isFinite(motion.turnRate) ? Math.max(-1, Math.min(1, Number(motion.turnRate ?? 0))) : 0
    const locomotionInertia = 0.3 * bodyForward
    clothInertia.x += locomotionInertia
    clothInertia.z += locomotionInertia * 0.35
    // Wind flutter rides on the same inertia channel as locomotion cloth.
    const windStrength = Number.isFinite(motion.wind) ? Math.max(0, Math.min(1, motion.wind as number)) : 0
    if (windStrength > 0) {
      clothInertia.x += Math.sin(breathPhase * 3.1) * windStrength * 1.6
      clothInertia.z += Math.cos(breathPhase * 2.3) * windStrength * 0.8
    }
    // Turning (live yaw rate, or the creator/fitting turntable) swings the
    // hem/lining tangentially — the same channel locomotion uses, so a spin
    // in the fitting room visibly moves the cloth instead of freezing it.
    const turnRate = Number.isFinite(motion.turnRate) ? Math.max(-3, Math.min(3, motion.turnRate as number)) : 0
    if (turnRate !== 0) {
      const turnInertia = Math.max(-8, Math.min(8, turnRate * 1.6))
      clothInertia.x += turnInertia
      clothInertia.z += turnInertia * 0.35
    }
    // Build limb capsule colliders from the animated arm/leg world positions,
    // so sleeves and trouser legs collide with the limbs they wrap instead of
    // clipping through them. Capsule radii scale with the avatar's saved
    // proportions (height/build) so a larger avatar's limbs stay collidable.
    const bodySx = Math.max(0.5, body.scale.x)
    const bodySy = Math.max(0.5, body.scale.y)
    const bodySz = Math.max(0.5, body.scale.z)
    const limbRadius = 0.08 * Math.sqrt(bodySy * bodySz)
    const limbColliders: ClothCollider[] = []
    for (let side = 0; side < 2; side++) {
      const arm = arms[side]
      const hand = arm.children[1] as THREE.Mesh | undefined
      if (hand) {
        const armStart = new THREE.Vector3()
        const armEnd = new THREE.Vector3()
        arm.getWorldPosition(armStart)
        hand.getWorldPosition(armEnd)
        // Arm capsule: shoulder pivot -> hand, radius grows with build/height.
        limbColliders.push(capsuleCollision(armStart, armEnd, limbRadius))
        // Elbow estimate: halfway down the arm capsule, slightly tighter radius
        // so sleeves pinch at the elbow instead of passing through it.
        const elbow = new THREE.Vector3().lerpVectors(armStart, armEnd, 0.5)
        limbColliders.push(capsuleCollision(armStart, elbow, limbRadius * 0.85))
        limbColliders.push(capsuleCollision(elbow, armEnd, limbRadius * 0.85))
      }
      const leg = legs[side]
      const foot = leg.children[1] as THREE.Mesh | undefined
      if (foot) {
        const legStart = new THREE.Vector3()
        const legEnd = new THREE.Vector3()
        leg.getWorldPosition(legStart)
        foot.getWorldPosition(legEnd)
        limbColliders.push(capsuleCollision(legStart, legEnd, limbRadius * 1.25))
        // Knee estimate: halfway down the leg capsule.
        const knee = new THREE.Vector3().lerpVectors(legStart, legEnd, 0.5)
        limbColliders.push(capsuleCollision(legStart, knee, limbRadius * 1.1))
        limbColliders.push(capsuleCollision(knee, legEnd, limbRadius * 1.1))
      }
      // Shoulder collider: torso-to-arm junction so sleeve caps don't clip
      // through the torso cross-section when the arm lifts.
      const shoulderY = 1.25 * bodySy
      const shoulderZ = -0.05 * bodySz
      const shoulderX = (side === 0 ? -1 : 1) * 0.26 * bodySx
      const shoulderPos = new THREE.Vector3(shoulderX, shoulderY, shoulderZ)
      shoulderPos.applyMatrix4(body.matrixWorld)
      limbColliders.push(capsuleCollision(shoulderPos, shoulderPos, limbRadius * 0.9))
      // Hip collider: torso-to-leg junction so trouser hems don't clip the
      // pelvis when the leg swings forward.
      const hipY = 0.72 * bodySy
      const hipZ = -0.02 * bodySz
      const hipX = (side === 0 ? -1 : 1) * 0.10 * bodySz
      const hipPos = new THREE.Vector3(hipX, hipY, hipZ)
      hipPos.applyMatrix4(body.matrixWorld)
      limbColliders.push(capsuleCollision(hipPos, hipPos, limbRadius * 1.05))
    }

    // Performance budget: large cloth sets downgrade quality and frame-skip
    // on weak hardware, so the live drape stays cheap on low-end devices.
    let clothVertexCount = 0
    for (const mesh of clothParts) {
      const posAttr = mesh.geometry?.getAttribute?.('position')
      if (posAttr) clothVertexCount += posAttr.count
    }
    const clothBudget = clothBudgetFor({ vertexCount: clothVertexCount })
    let clothFrame = 0
    // Solve every cloth garment, collecting draped results so layered pieces can
    // be separated against each other after the solve (dynamic layer separation,
    // not just the one-time build-time pass).
    const solved: Array<{ mesh: THREE.Mesh; position: Float32Array }> = []
    for (const mesh of clothParts) {
      const position = mesh.geometry?.getAttribute?.('position')
      if (!position) continue
      const runFrame = shouldRunClothFrame(clothFrame, clothBudget)
      clothFrame += 1
      if (motion.cloth === false) break
      if (!runFrame) continue
      const rest = mesh.userData.clothRest as Float32Array | undefined
      if (!rest || rest.length !== position.array.length) {
        mesh.userData.clothRest = Float32Array.from(position.array as ArrayLike<number>)
        continue
      }
      const cloth = (mesh.userData.cloth ?? {}) as {
        kind?: string
        torsoRadius?: number
        topRadius?: number
        hemRadius?: number
        halfHeight?: number
        bendingStiffness?: number
        anisotropy?: number
        damping?: number
        friction?: number
      }
      const isSkirt = cloth.kind === 'skirt' && typeof cloth.topRadius === 'number'
      // Fabric presets already set bendingStiffness/anisotropy/damping/friction;
      // vary solver steps/iterations by fabric weight so denim/leather hold shape
      // while silk/chiffon drape fluidly. Steps scale with stiffness so stiff
      // fabrics resist stretch without exploding, fluid fabrics take more
      // substeps for smooth motion.
      const stiffness = cloth.bendingStiffness ?? 0.12
      const solverSteps = stiffness > 0.4 ? 10 : stiffness > 0.25 ? 8 : 6
      const solverIters = stiffness > 0.4 ? 4 : stiffness > 0.25 ? 3 : 2
      const previousDrape = mesh.userData.clothPrev as Float32Array | undefined
      const start = previousDrape && previousDrape.length === rest.length ? previousDrape : rest
      const bodyCollider = compositeBodyCollision(
        isSkirt
          ? skirtCollision(cloth.topRadius!, cloth.hemRadius ?? cloth.topRadius!, cloth.halfHeight ?? 0.19)
          : ellipseCollision(cloth.torsoRadius ?? 0.21, (cloth.torsoRadius ?? 0.21) * 0.62),
        limbColliders,
      )
      const friction = (cloth.friction ?? 0.4)
      const draped = relaxCloth(start, mesh.geometry.getIndex()?.array ?? [], {
        restVertices: rest,
        isPinned: (_index, point) => isSkirt
          ? point.y > (cloth.halfHeight ?? 0.19) - 0.03
          : point.y > 0.18,
        collide: bodyCollider,
        quality: 'low',
        steps: solverSteps,
        iterations: solverIters,
        damping: cloth.damping !== undefined ? Math.min(0.95, cloth.damping * motionDrape.dampingScale) : undefined,
        bendingStiffness: stiffness,
        anisotropy: cloth.anisotropy ?? 0.2,
        selfCollision: true,
        selfCollisionDistance: 0.012,
        selfCollisionStiffness: motionDrape.selfCollisionStiffness,
        inertia: clothInertia,
        friction: Math.max(friction, motionDrape.friction * 0.5),
        gravity: motionDrape.gravity,
        spin: { rate: turnRate * safeDt, centerX: 0, centerZ: 0 },
      })
      // Recovery: an exploded/NaN solve under extreme motion falls back to
      // the rest pose instead of poisoning the warm-start cache.
      const recovered = clothPositionsHealthy(draped, rest) ? draped : Float32Array.from(rest)
      solved.push({ mesh, position: recovered as Float32Array })
      // Write the draped result to the geometry immediately so layer separation
      // below operates on the current frame's positions, not stale ones.
      const posAttr = mesh.geometry.getAttribute('position')
      if (posAttr) { (posAttr.array as Float32Array).set(recovered); posAttr.needsUpdate = true }
    }
    // Dynamic layer separation: push every upper-layer garment out of the layer
    // beneath it so coats, shirts, dresses and skirts never interpenetrate
    // during movement. Run after every solve so separation tracks live motion.
    for (let i = solved.length - 1; i >= 0; i--) {
      for (let j = 0; j < i; j++) {
        const upper = solved[i].mesh
        const lower = solved[j].mesh
        const upperLayer = upper.userData.layer as number | undefined
        const lowerLayer = lower.userData.layer as number | undefined
        if (typeof upperLayer !== 'number' || typeof lowerLayer !== 'number' || upperLayer <= lowerLayer) continue
        const upperFabric = (upper.userData.cloth && (upper.userData.cloth as Record<string, unknown>).fabric) as string | undefined
        const lowerFabric = (lower.userData.cloth && (lower.userData.cloth as Record<string, unknown>).fabric) as string | undefined
        const fabric = upperFabric || lowerFabric
        separateLayeredCloth(upper.geometry, lower.geometry, (upperLayer - lowerLayer) * LAYER_THICKNESS, fabric)
      }
    }
    // Write final (possibly separated) positions and warm-start the next frame.
    // separateLayeredCloth modified the geometry arrays in place, so read them
    // back rather than re-writing the pre-separation drape.
    for (const { mesh } of solved) {
      const posAttr = mesh.geometry.getAttribute('position')
      if (posAttr) {
        mesh.userData.clothPrev = Float32Array.from(posAttr.array)
        posAttr.needsUpdate = true
      }
      mesh.geometry.computeVertexNormals()
      mesh.geometry.computeBoundingSphere()
    }
    const targetLean = Math.max(-0.22, Math.min(0.22, turnRate * 0.055)) * (onGround ? 1 : 0.4)
    turnLean += (targetLean - turnLean) * (1 - Math.exp(-Math.max(0, safeDt) * 10))
    // Breathing: a slow idle bob (full at rest, damped while moving/sitting).
    breathPhase += safeDt
    const breath = Math.sin(breathPhase * 1.7) * 0.01 * (sitting ? 0.3 : moving ? 0.4 : 1)
    // Mood-driven idle sway: a subtle lateral drift when standing still, scaled
    // by idleSway (0 = none, higher = livelier). Higher mood = bigger sway.
    const idleSway = Number.isFinite(motion.idleSway) ? Math.max(0, Math.min(1, motion.idleSway as number)) : 0
    const swayX = idleSway > 0 && !moving ? Math.sin(breathPhase * 2.1) * idleSway * 0.02 : 0
    const swayZ = idleSway > 0 && !moving ? Math.cos(breathPhase * 1.7) * idleSway * 0.02 : 0
    body.position.y = (motion.drivePose ? animPose.bodyDropM : sitting ? -0.38 : motion.crouching ? -0.18 : moving && onGround ? Math.abs(Math.sin(phase)) * 0.025 * Math.min(1, speed + 0.4) : 0) + breath + danceBounce
    if (!moving && idleSway > 0) {
      body.position.x = swayX
      body.position.z = swayZ
    }
    body.rotation.z = (moving && onGround ? Math.sin(phase * 0.5) * 0.015 : 0) + turnLean + (danceRemaining > 0 ? Math.sin(danceAge * 5) * 0.07 : 0)
    hairGroup.rotation.z = Math.sin(phase * 0.5) * 0.02
    hairGroup.rotation.x = windStrength * 0.3 * Math.sin(breathPhase * 2.6)
    // Pack 2 look-at: ease the neck pivot toward the clamped target angles.
    const lookEase = 1 - Math.exp(-Math.max(0, safeDt) * 8)
    const clampLook = (value: number | undefined, limit: number) =>
      Number.isFinite(value) ? Math.max(-limit, Math.min(limit, value as number)) : 0
    lookYawCurrent += (clampLook(motion.lookYaw, 0.61) - lookYawCurrent) * lookEase
    lookPitchCurrent += (clampLook(motion.lookPitch, 0.35) - lookPitchCurrent) * lookEase
    headPivot.rotation.y = lookYawCurrent
    headPivot.rotation.x = -lookPitchCurrent
    blinkTimer += safeDt
    const blinkPhase = blinkTimer % 3.4
    const eyeScaleY = blinkPhase < 0.12 ? 0.12 : 1
    for (const eye of eyeMeshes) eye.scale.y = eyeScaleY
    // Expression eases toward its target so smiles arrive, not snap.
    const smileTarget = motion.expression === 'happy' ? 1 : 0
    smile += (smileTarget - smile) * (1 - Math.exp(-Math.max(0, safeDt) * 6))
    if (mouthMesh) mouthMesh.scale.set(1 + smile * 0.5, 0.5 + smile * 1.1, 1)
    if (glbRoot && glbReport) {
      poseSkinnedRig(glbReport.joints, glbRest, swing, !onGround)
      glbRoot.position.y = glbBaseY + body.position.y
      glbRoot.rotation.z = turnLean
    }
  }

  const rigStatus = (): AvatarRigStatus => {
    if (glbRoot && glbReport) return { source: 'glb', ok: true, reason: null, report: glbReport, placeholder: false }
    const report = verifyRig(meshRoot)
    return { source: 'parametric', ok: report.ok, reason: glbRejected ?? report.reason, report, placeholder: placeholderGroup.visible }
  }

  setAppearance(initial, initialOutfit)
  return {
    mesh: meshRoot,
    rigStatus,
    setAppearance,
    animate,
    dispose: () => {
      glbGeneration += 1
      clearAttached()
      if (glbRoot) disposeObject(glbRoot)
      const geometries = new Set<THREE.BufferGeometry>()
      const materials = new Set<THREE.Material>([skin, primary, secondary, dark, hairMat, eyeMat, shoeMat])
      meshRoot.traverse(object => {
        const item = object as THREE.Mesh
        if (item.geometry) geometries.add(item.geometry)
        const material = item.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(material)) material.forEach(value => materials.add(value))
        else if (material) materials.add(material)
      })
      geometries.forEach(geometry => geometry.dispose())
      materials.forEach(material => material.dispose())
    },
  }
}
