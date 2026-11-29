import * as THREE from 'three'
import type { AvatarProps } from '../components/AvatarCustomisation'
import { colorFromName, garmentKind, type GarmentKind } from './wardrobe3d'

export interface AvatarOutfitPiece {
  kind: GarmentKind
  color?: string
  name?: string
}

export interface AvatarPresence {
  mesh: THREE.Group
  setAppearance(props: AvatarProps, outfit?: AvatarOutfitPiece[]): void
  dispose(): void
}

const DEFAULT_PROPS: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }

function mesh(geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number) {
  const item = new THREE.Mesh(geometry, material)
  item.position.set(x, y, z)
  item.castShadow = true
  return item
}

function disposeTree(group: THREE.Group) {
  group.traverse(object => {
    const item = object as THREE.Mesh
    item.geometry?.dispose?.()
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => value.dispose())
    else material?.dispose?.()
  })
}

export function createAvatar(initial: AvatarProps = DEFAULT_PROPS, initialOutfit: AvatarOutfitPiece[] = []): AvatarPresence {
  const meshRoot = new THREE.Group()
  meshRoot.name = 'player-avatar'
  const body = new THREE.Group()
  const outfitGroup = new THREE.Group()
  meshRoot.add(body, outfitGroup)

  const setAppearance = (props: AvatarProps, outfit: AvatarOutfitPiece[] = initialOutfit) => {
    disposeTree(body)
    disposeTree(outfitGroup)
    body.clear()
    outfitGroup.clear()
    const skin = new THREE.MeshStandardMaterial({ color: 0xe8b899, roughness: 0.85 })
    const primary = new THREE.MeshStandardMaterial({ color: props.primary, roughness: 0.7 })
    const secondary = new THREE.MeshStandardMaterial({ color: props.secondary, roughness: 0.65 })
    const dark = new THREE.MeshStandardMaterial({ color: 0x23283a, roughness: 0.85 })

    body.add(mesh(new THREE.CapsuleGeometry(0.19, 0.42, 4, 12), primary, 0, 0.95, 0))
    body.add(mesh(new THREE.SphereGeometry(0.17, 16, 12), skin, 0, 1.48, 0))
    for (const side of [-1, 1]) {
      body.add(mesh(new THREE.CapsuleGeometry(0.055, 0.42, 4, 8), skin, side * 0.27, 1.02, 0))
      body.add(mesh(new THREE.CapsuleGeometry(0.075, 0.48, 4, 8), dark, side * 0.1, 0.36, 0))
    }
    if (props.type === 'elf') {
      for (const side of [-1, 1]) {
        const ear = mesh(new THREE.ConeGeometry(0.055, 0.19, 6), skin, side * 0.17, 1.55, 0)
        ear.rotation.z = -side * 0.55
        body.add(ear)
      }
    }
    if (props.type === 'cat' || props.type === 'dog') {
      for (const side of [-1, 1]) {
        body.add(mesh(new THREE.ConeGeometry(0.06, 0.16, 5), secondary, side * 0.11, 1.67, 0))
      }
      const tail = mesh(new THREE.CapsuleGeometry(0.035, 0.32, 4, 8), secondary, 0, 0.9, -0.25)
      tail.rotation.x = 0.9
      body.add(tail)
    }

    for (const piece of outfit.slice(0, 4)) {
      const kind = piece.kind || garmentKind(String(piece.name ?? ''))
      const material = new THREE.MeshStandardMaterial({ color: colorFromName(piece.color), roughness: 0.88 })
      if (kind === 'shoes') {
        for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.BoxGeometry(0.14, 0.09, 0.24), material, side * 0.1, 0.06, 0.04))
      } else if (kind === 'bottom' || kind === 'skirt') {
        outfitGroup.add(mesh(
          kind === 'skirt' ? new THREE.CylinderGeometry(0.19, 0.30, 0.36, 14) : new THREE.BoxGeometry(0.36, 0.38, 0.22),
          material, 0, 0.55, 0,
        ))
      } else if (kind === 'bag') {
        outfitGroup.add(mesh(new THREE.BoxGeometry(0.22, 0.22, 0.12), material, 0.3, 0.92, 0))
      } else if (kind === 'accessory') {
        outfitGroup.add(mesh(new THREE.TorusGeometry(0.08, 0.014, 8, 20), material, 0, 1.42, 0.12))
      } else {
        outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.21, 0.40, 4, 14), material, 0, 0.96, 0))
        if (kind === 'outer' || kind === 'dress') {
          for (const side of [-1, 1]) outfitGroup.add(mesh(new THREE.CapsuleGeometry(0.07, 0.38, 4, 8), material, side * 0.27, 1.02, 0))
        }
      }
    }
  }

  setAppearance(initial)
  return {
    mesh: meshRoot,
    setAppearance,
    dispose: () => {
      disposeTree(body)
      disposeTree(outfitGroup)
    },
  }
}
