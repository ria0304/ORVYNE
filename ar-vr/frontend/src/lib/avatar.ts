import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { AvatarProps } from '../components/AvatarCustomisation'
import { colorFromName, garmentKind, type GarmentKind } from './wardrobe3d'
import type { AvatarModelSpec } from './avatarModel'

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
  color?: string
  name?: string
  /** Optional URL to a garment image (from TryOn upload or WYA catalog). */
  image_url?: string
  /** Optional URL to a 3D garment asset (GLB/GLTF). */
  asset_url?: string
}

export interface AvatarMotion {
  speed?: number
  moving?: boolean
  crouching?: boolean
  onGround?: boolean
}

export interface AvatarPresence {
  mesh: THREE.Group
  setAppearance(props: AvatarProps, outfit?: AvatarOutfitPiece[]): void
  animate(dt: number, motion: AvatarMotion): void
  dispose(): void
}

const DEFAULT_PROPS: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }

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
      const texture = (material as any)[key] as THREE.Texture | null | undefined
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
  pivot.add(mesh(new THREE.CapsuleGeometry(radius, length, 6, 10), material, 0, -length / 2 - radius, 0))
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
  outfitGroup.name = 'avatar-outfit'
  body.add(accessories, faceGroup, hairGroup, outfitGroup)
  meshRoot.add(body)

  const spec = initial.modelSpec ?? null
  const skin = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.palette.skin, 0xe8b899), roughness: 0.85 })
  const primary = new THREE.MeshStandardMaterial({ color: initial.primary, roughness: 0.7 })
  const secondary = new THREE.MeshStandardMaterial({ color: initial.secondary, roughness: 0.65 })
  const dark = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.palette.bottom, 0x23283a), roughness: 0.85 })
  const hairMat = new THREE.MeshStandardMaterial({ color: hexToNumber(spec?.hair.color, 0x2f2620), roughness: 0.9 })
  const eyeMat = new THREE.MeshStandardMaterial({ color: 0x12151d, roughness: 0.35, metalness: 0.05 })
  const shoeMat = new THREE.MeshStandardMaterial({ color: 0x1b1f2a, roughness: 0.8 })

  const torso = mesh(new THREE.CapsuleGeometry(0.19, 0.42, 6, 14), primary, 0, 0.95, 0)
  torso.name = 'avatar-torso'
  const head = mesh(new THREE.SphereGeometry(0.17, 20, 16), skin, 0, 1.48, 0)
  head.name = 'avatar-head'
  body.add(torso, head)

  const arms = [-1, 1].map((side, index) => {
    const arm = createLimb(skin, 0.055, 0.42, side * 0.27, 1.25)
    arm.name = index === 0 ? 'avatar-arm-left' : 'avatar-arm-right'
    arm.add(mesh(new THREE.SphereGeometry(0.06, 10, 8), skin, 0, -0.5, 0))
    body.add(arm)
    return arm
  })
  const legs = [-1, 1].map((side, index) => {
    const leg = createLimb(dark, 0.075, 0.48, side * 0.1, 0.7)
    leg.name = index === 0 ? 'avatar-leg-left' : 'avatar-leg-right'
    const foot = mesh(new THREE.BoxGeometry(0.14, 0.08, 0.25), shoeMat, 0, -0.55, 0.05)
    leg.add(foot)
    body.add(leg)
    return leg
  })

  let outfitGeneration = 0
  let phase = 0

  const buildFace = () => {
    disposeContents(faceGroup)
    const eyeGeometry = new THREE.SphereGeometry(0.024, 8, 8)
    for (const side of [-1, 1]) {
      const eye = mesh(eyeGeometry.clone(), eyeMat.clone(), side * 0.058, 1.505, 0.148)
      eye.name = side < 0 ? 'avatar-eye-left' : 'avatar-eye-right'
      faceGroup.add(eye)
    }
    const nose = mesh(new THREE.ConeGeometry(0.026, 0.06, 6), skin.clone(), 0, 1.468, 0.172)
    nose.rotation.x = Math.PI / 2
    faceGroup.add(nose)
  }

  const buildHair = () => {
    disposeContents(hairGroup)
    const style = spec?.hair.style ?? 'short'
    const capGeometry = new THREE.SphereGeometry(0.181, 18, 14, 0, Math.PI * 2, 0, Math.PI * 0.62)
    const cap = mesh(capGeometry, hairMat.clone(), 0, 1.492, -0.006)
    cap.name = 'avatar-hair'
    hairGroup.add(cap)
    if (style === 'medium' || style === 'long') {
      for (const side of [-1, 1]) {
        const length = style === 'long' ? 0.42 : 0.24
        const panel = mesh(new THREE.CapsuleGeometry(0.055, length, 4, 8), hairMat.clone(), side * 0.155, 1.33 - length / 2, -0.04)
        hairGroup.add(panel)
      }
    }
    if (style === 'long') {
      const back = mesh(new THREE.CapsuleGeometry(0.11, 0.45, 4, 10), hairMat.clone(), 0, 1.24, -0.12)
      hairGroup.add(back)
    }
  }

  const setAppearance = (props: AvatarProps, outfit: AvatarOutfitPiece[] = initialOutfit) => {
    const nextSpec: AvatarModelSpec | null = props.modelSpec ?? null
    skin.color.setHex(hexToNumber(nextSpec?.palette.skin, 0xe8b899))
    primary.color.setHex(props.primary)
    secondary.color.setHex(props.secondary)
    dark.color.setHex(hexToNumber(nextSpec?.palette.bottom, 0x23283a))
    hairMat.color.setHex(hexToNumber(nextSpec?.hair.color, 0x2f2620))

    const height = nextSpec ? nextSpec.body.height_m / 1.72 : 1
    const build = nextSpec ? nextSpec.body.build : 1
    const shoulder = nextSpec ? nextSpec.body.shoulder_width : 1
    const headScale = nextSpec ? nextSpec.body.head_scale : 1
    const legScale = nextSpec ? nextSpec.body.leg_length : 1
    body.scale.set(shoulder, height, build)
    head.scale.setScalar(headScale)
    for (const [index, arm] of arms.entries()) {
      arm.position.x = (index === 0 ? -1 : 1) * 0.27 * shoulder
    }
    for (const [index, leg] of legs.entries()) {
      leg.position.x = (index === 0 ? -1 : 1) * 0.1 * build
      leg.scale.y = legScale
    }

    disposeContents(accessories)
    const accessoryMaterial = new THREE.MeshStandardMaterial({ color: props.secondary, roughness: 0.65 })
    if (props.type === 'elf') {
      for (const side of [-1, 1]) {
        const ear = mesh(new THREE.ConeGeometry(0.055, 0.19, 6), accessoryMaterial.clone(), side * 0.17, 1.55, 0)
        ear.rotation.z = -side * 0.55
        accessories.add(ear)
      }
    }
    if (props.type === 'cat' || props.type === 'dog') {
      for (const side of [-1, 1]) {
        accessories.add(mesh(new THREE.ConeGeometry(0.06, 0.16, 5), accessoryMaterial.clone(), side * 0.11, 1.67, 0))
      }
      const tail = mesh(new THREE.CapsuleGeometry(0.035, 0.32, 4, 8), accessoryMaterial.clone(), 0, 0.9, -0.25)
      tail.rotation.x = 0.9
      accessories.add(tail)
    }
    accessoryMaterial.dispose()

    buildFace()
    buildHair()

    disposeContents(outfitGroup)
    const generation = ++outfitGeneration
    for (const piece of outfit.slice(0, 4)) {
      const kind = piece.kind || garmentKind(String(piece.name ?? ''))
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
          // of flattening it to a single primitive.
          const scaleFac = kind === 'shoes' ? 0.025 : kind === 'bottom' || kind === 'skirt' ? 0.03 : kind === 'bag' ? 0.02 : kind === 'accessory' ? 0.015 : 0.025
          sceneRoot.scale.multiplyScalar(scaleFac)
          const offsetY = kind === 'shoes' ? 0.06 : kind === 'bottom' || kind === 'skirt' ? 0.55 : kind === 'bag' ? 0.92 : kind === 'accessory' ? 1.42 : 0.96
          sceneRoot.position.set(kind === 'bag' ? 0.32 : 0, offsetY, kind === 'accessory' ? 0.12 : 0)
          sceneRoot.traverse(object => {
            const item = object as THREE.Mesh
            if (!item.isMesh) return
            item.castShadow = true
            item.receiveShadow = true
          })
          outfitGroup.add(sceneRoot)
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
          if (kind === 'shoes') {
            for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.BoxGeometry(0.16, 0.1, 0.26), texMaterial.clone(), side * 0.1, 0.06, 0.05))
          } else if (kind === 'bottom' || kind === 'skirt') {
            outfitGroup.add(mesh(
              kind === 'skirt' ? new THREE.CylinderGeometry(0.19, 0.32, 0.38, 14) : new THREE.BoxGeometry(0.38, 0.4, 0.24),
              texMaterial.clone(),
              0,
              0.55,
              0,
            ))
          } else if (kind === 'bag') {
            outfitGroup.add(mesh(new THREE.BoxGeometry(0.22, 0.22, 0.12), texMaterial.clone(), 0.32, 0.92, 0))
          } else if (kind === 'accessory') {
            outfitGroup.add(mesh(new THREE.TorusGeometry(0.08, 0.014, 8, 20), texMaterial.clone(), 0, 1.42, 0.12))
          } else {
            outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.21, 0.4, 6, 16), texMaterial.clone(), 0, 0.96, 0))
            if (kind === 'outer' || kind === 'dress') {
              for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.07, 0.38, 4, 8), texMaterial.clone(), side * 0.27, 1.02, 0))
            }
          }
        })
      } else {
        // No image or asset: use kind-based geometry with solid color
        if (kind === 'shoes') {
          for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.BoxGeometry(0.16, 0.1, 0.26), material.clone(), side * 0.1, 0.06, 0.05))
        } else if (kind === 'bottom' || kind === 'skirt') {
          outfitGroup.add(mesh(
            kind === 'skirt' ? new THREE.CylinderGeometry(0.19, 0.32, 0.38, 14) : new THREE.BoxGeometry(0.38, 0.4, 0.24),
            material.clone(),
            0,
            0.55,
            0,
          ))
        } else if (kind === 'bag') {
          outfitGroup.add(mesh(new THREE.BoxGeometry(0.22, 0.22, 0.12), material.clone(), 0.32, 0.92, 0))
        } else if (kind === 'accessory') {
          outfitGroup.add(mesh(new THREE.TorusGeometry(0.08, 0.014, 8, 20), material.clone(), 0, 1.42, 0.12))
        } else {
          outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.21, 0.4, 6, 16), material.clone(), 0, 0.96, 0))
          if (kind === 'outer' || kind === 'dress') {
            for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.07, 0.38, 4, 8), material.clone(), side * 0.27, 1.02, 0))
          }
        }
      }
    }
  }

  const animate = (dt: number, motion: AvatarMotion) => {
    const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
    const speed = Math.max(0, Math.min(1.5, Number.isFinite(motion.speed) ? Number(motion.speed) : 0))
    const moving = !!motion.moving
    const onGround = motion.onGround !== false
    if (moving && onGround) phase += safeDt * (5.5 + speed * 4)
    const swing = moving && onGround ? Math.sin(phase) * 0.55 * Math.min(1, 0.4 + speed) : 0
    arms[0].rotation.x = onGround ? swing : -0.45
    arms[1].rotation.x = onGround ? -swing : -0.45
    legs[0].rotation.x = onGround ? -swing : 0.35
    legs[1].rotation.x = onGround ? swing : -0.2
    body.position.y = motion.crouching ? -0.18 : moving && onGround ? Math.abs(Math.sin(phase)) * 0.025 * Math.min(1, speed + 0.4) : 0
    body.rotation.z = moving && onGround ? Math.sin(phase * 0.5) * 0.015 : 0
    hairGroup.rotation.z = Math.sin(phase * 0.5) * 0.02
  }

  setAppearance(initial, initialOutfit)
  return {
    mesh: meshRoot,
    setAppearance,
    animate,
    dispose: () => {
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
