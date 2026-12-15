import * as THREE from 'three'
import { buildFurnitureMesh, buildPetMesh, planToWorld } from './props'
import type { HomeFurnitureItem } from '../state/types'
import type { WallCollider } from '../../lib/collision'

/**
 * Placed-furniture + pet entity management (extracted from WorldCanvas in
 * Pack 11): rebuild/dispose of build-mode furniture with tagged colliders,
 * and the pet follower (rebuild on appearance change, ground follow with
 * heading easing and trick spins). Pure three.js sceneGraph work — the
 * canvas effect only calls rebuild/update at the right moments.
 */

export function clearGroup(group: THREE.Group): void {
  for (const child of [...group.children]) {
    group.remove(child)
    child.traverse(obj => {
      const mesh = obj as THREE.Mesh
      mesh.geometry?.dispose()
      const material = mesh.material as THREE.Material | THREE.Material[] | undefined
      if (Array.isArray(material)) material.forEach(m => m.dispose())
      else material?.dispose()
    })
  }
}

/** Rebuild placed furniture meshes + their tagged (r=0.31) colliders. */
export function rebuildPlacedFurniture(
  group: THREE.Group,
  items: HomeFurnitureItem[],
  colliders: WallCollider[],
  born: Map<string, number>,
  clock: number,
): void {
  clearGroup(group)
  for (let i = colliders.length - 1; i >= 0; i--) {
    if (colliders[i].r === 0.31) colliders.splice(i, 1)
  }
  for (const item of items) {
    const mesh = buildFurnitureMesh(item.kind, item.color)
    const world = planToWorld(item.x, item.z)
    const scale = Math.max(0.5, Math.min(2, Number(item.scale ?? 1) || 1))
    mesh.position.set(world.x, 0.03, world.z)
    mesh.rotation.y = (item.rotation * Math.PI) / 180
    // The grow-in animation in WorldCanvas multiplies this base scale.
    mesh.userData.furnitureScale = scale
    mesh.scale.setScalar(scale)
    mesh.userData.furnitureId = item.id
    if (!born.has(item.id)) born.set(item.id, clock)
    group.add(mesh)
    colliders.push({ ax: world.x - 0.45 * scale, az: world.z, bx: world.x + 0.45 * scale, bz: world.z, r: 0.31 })
  }
}

export interface PetLike {
  species: string
  name: string
  coat_color?: string
  accessory?: string
}

/** Ground-level pet companion: rebuild on appearance change, follow + tricks per frame. */
export class PetFollower {
  readonly group = new THREE.Group()
  private heading = 0
  private spinStart = -10

  constructor(scene: THREE.Scene) {
    this.group.name = 'player-pet'
    scene.add(this.group)
  }

  rebuild(pet: PetLike | null): void {
    clearGroup(this.group)
    if (pet) {
      const petMesh = buildPetMesh(pet.species, pet.coat_color ?? '#c9a96e', pet.accessory ?? 'none')
      // R2 A2: the pet's shadow is not worth ~15 shadow-pass casters.
      petMesh.traverse(obj => {
        const mesh = obj as THREE.Mesh
        if (mesh.isMesh) mesh.castShadow = false
      })
      this.group.add(petMesh)
    }
    this.group.visible = Boolean(pet)
  }

  triggerSpin(elapsed: number): void {
    this.spinStart = elapsed
  }

  update(
    dt: number,
    elapsed: number,
    playerPos: { x: number; z: number },
    playerYaw: number,
    moving: boolean,
    onGround: boolean,
  ): void {
    if (!this.group.visible) return
    const offset = new THREE.Vector3(-0.85, 0, 0.55).applyAxisAngle(new THREE.Vector3(0, 1, 0), playerYaw)
    const target = new THREE.Vector3(
      playerPos.x + offset.x,
      moving && onGround ? Math.abs(Math.sin(elapsed * 9)) * 0.05 : Math.sin(elapsed * 2) * 0.012,
      playerPos.z + offset.z,
    )
    this.group.position.lerp(target, Math.min(1, dt * 6))
    const pdx = playerPos.x - this.group.position.x
    const pdz = playerPos.z - this.group.position.z
    if (Math.hypot(pdx, pdz) > 0.05 && moving) {
      const desired = Math.atan2(pdx, pdz)
      let diff = desired - this.heading
      while (diff > Math.PI) diff -= Math.PI * 2
      while (diff < -Math.PI) diff += Math.PI * 2
      this.heading += diff * Math.min(1, dt * 8)
    }
    const spinAge = elapsed - this.spinStart
    this.group.rotation.y = this.heading + (spinAge >= 0 && spinAge < 0.9 ? (spinAge / 0.9) * Math.PI * 2 : 0)
  }
}
