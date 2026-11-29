import * as THREE from 'three'
import type { AvatarProps } from '../components/AvatarCustomisation'
import { colorFromName, garmentKind, type GarmentKind } from './wardrobe3d'

export interface AvatarOutfitPiece {
  kind: GarmentKind
  color?: string
  name?: string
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

function disposeContents(group: THREE.Group) {
  const geometries = new Set<THREE.BufferGeometry>()
  const materials = new Set<THREE.Material>()
  group.traverse(object => {
    if (object === group) return
    const item = object as THREE.Mesh
    if (item.geometry) geometries.add(item.geometry)
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => materials.add(value))
    else if (material) materials.add(material)
  })
  geometries.forEach(geometry => geometry.dispose())
  materials.forEach(material => material.dispose())
  group.clear()
}

function createLimb(material: THREE.Material, radius: number, length: number, x: number, y: number) {
  const pivot = new THREE.Group()
  pivot.position.set(x, y, 0)
  pivot.add(mesh(new THREE.CapsuleGeometry(radius, length, 4, 8), material, 0, -length / 2 - radius, 0))
  return pivot
}

export function createAvatar(initial: AvatarProps = DEFAULT_PROPS, initialOutfit: AvatarOutfitPiece[] = []): AvatarPresence {
  const meshRoot = new THREE.Group()
  meshRoot.name = 'player-avatar'
  const body = new THREE.Group()
  const accessories = new THREE.Group()
  const outfitGroup = new THREE.Group()
  body.add(accessories, outfitGroup)
  meshRoot.add(body)

  const skin = new THREE.MeshStandardMaterial({ color: 0xe8b899, roughness: 0.85 })
  const primary = new THREE.MeshStandardMaterial({ color: initial.primary, roughness: 0.7 })
  const secondary = new THREE.MeshStandardMaterial({ color: initial.secondary, roughness: 0.65 })
  const dark = new THREE.MeshStandardMaterial({ color: 0x23283a, roughness: 0.85 })

  const torso = mesh(new THREE.CapsuleGeometry(0.19, 0.42, 4, 12), primary, 0, 0.95, 0)
  torso.name = 'avatar-torso'
  const head = mesh(new THREE.SphereGeometry(0.17, 16, 12), skin, 0, 1.48, 0)
  head.name = 'avatar-head'
  body.add(torso, head)
  const arms = [-1, 1].map((side, index) => {
    const arm = createLimb(skin, 0.055, 0.42, side * 0.27, 1.25)
    arm.name = index === 0 ? 'avatar-arm-left' : 'avatar-arm-right'
    body.add(arm)
    return arm
  })
  const legs = [-1, 1].map((side, index) => {
    const leg = createLimb(dark, 0.075, 0.48, side * 0.1, 0.7)
    leg.name = index === 0 ? 'avatar-leg-left' : 'avatar-leg-right'
    body.add(leg)
    return leg
  })

  let phase = 0

  const setAppearance = (props: AvatarProps, outfit: AvatarOutfitPiece[] = initialOutfit) => {
    skin.color.setHex(0xe8b899)
    primary.color.setHex(props.primary)
    secondary.color.setHex(props.secondary)
    dark.color.setHex(0x23283a)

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

    disposeContents(outfitGroup)
    for (const piece of outfit.slice(0, 4)) {
      const kind = piece.kind || garmentKind(String(piece.name ?? ''))
      const material = new THREE.MeshStandardMaterial({ color: colorFromName(piece.color), roughness: 0.88 })
      if (kind === 'shoes') {
        for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.BoxGeometry(0.14, 0.09, 0.24), material.clone(), side * 0.1, 0.06, 0.04))
      } else if (kind === 'bottom' || kind === 'skirt') {
        outfitGroup.add(mesh(
          kind === 'skirt' ? new THREE.CylinderGeometry(0.19, 0.3, 0.36, 14) : new THREE.BoxGeometry(0.36, 0.38, 0.22),
          material.clone(),
          0,
          0.55,
          0,
        ))
      } else if (kind === 'bag') {
        outfitGroup.add(mesh(new THREE.BoxGeometry(0.22, 0.22, 0.12), material.clone(), 0.3, 0.92, 0))
      } else if (kind === 'accessory') {
        outfitGroup.add(mesh(new THREE.TorusGeometry(0.08, 0.014, 8, 20), material.clone(), 0, 1.42, 0.12))
      } else {
        outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.21, 0.4, 4, 14), material.clone(), 0, 0.96, 0))
        if (kind === 'outer' || kind === 'dress') {
          for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.07, 0.38, 4, 8), material.clone(), side * 0.27, 1.02, 0))
        }
      }
      material.dispose()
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
  }

  setAppearance(initial, initialOutfit)
  return {
    mesh: meshRoot,
    setAppearance,
    animate,
    dispose: () => {
      const geometries = new Set<THREE.BufferGeometry>()
      const materials = new Set<THREE.Material>([skin, primary, secondary, dark])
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
