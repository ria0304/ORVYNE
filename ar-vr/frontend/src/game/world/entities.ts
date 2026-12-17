import * as THREE from 'three'
import { buildFurnitureMesh, buildPetMesh, planToWorld } from './props'
import type { HomeFurnitureItem, HomeFloor, HomeVerticalLink } from '../state/types'
import type { WallCollider } from '../../lib/collision'
import { floorSlabBoxes, furnitureFloorY, normalizeFloors, stairMeshSteps } from './homeFloors'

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

export interface HomeStructureInput {
  floors?: readonly HomeFloor[]
  verticalLinks?: readonly HomeVerticalLink[]
  rooms?: readonly { id: string; floor_id?: string }[]
}

const SLAB_MATERIAL = new THREE.MeshStandardMaterial({ color: 0x6b563e, roughness: 0.85 })
const STAIR_MATERIAL = new THREE.MeshStandardMaterial({ color: 0x8a6f4d, roughness: 0.8 })
const ELEVATOR_MATERIAL = new THREE.MeshStandardMaterial({ color: 0x9aa3ad, roughness: 0.45, metalness: 0.55 })

function structureBox(
  group: THREE.Group,
  name: string,
  cx: number, cy: number, cz: number,
  w: number, h: number, d: number,
  material: THREE.Material,
): void {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(Math.max(w, 0.02), Math.max(h, 0.02), Math.max(d, 0.02)), material)
  mesh.position.set(cx, cy, cz)
  mesh.name = name
  mesh.receiveShadow = true
  group.add(mesh)
}

/**
 * Rebuild placed furniture meshes + their tagged (r=0.31) colliders.
 * When the saved plan is multi-floor, the same rebuild also emits the
 * upper slabs (stair wells cut out), stair treads and elevator shafts
 * from the saved floors/links, and places each piece at its floor height
 * — an editor save is what changes the playable house.
 */
export function rebuildPlacedFurniture(
  group: THREE.Group,
  items: HomeFurnitureItem[],
  colliders: WallCollider[],
  born: Map<string, number>,
  clock: number,
  structure?: HomeStructureInput,
): void {
  clearGroup(group)
  for (let i = colliders.length - 1; i >= 0; i--) {
    if (colliders[i].r === 0.31) colliders.splice(i, 1)
  }
  const floors = normalizeFloors(structure?.floors)
  const multiFloor = floors.length > 1
  if (multiFloor) {
    for (const slab of floorSlabBoxes(floors, structure?.verticalLinks)) {
      structureBox(
        group, slab.id,
        (slab.minX + slab.maxX) / 2, slab.topY - 0.09, (slab.minZ + slab.maxZ) / 2,
        slab.maxX - slab.minX, 0.18, slab.maxZ - slab.minZ,
        SLAB_MATERIAL,
      )
    }
    for (const link of structure?.verticalLinks ?? []) {
      const from = floors.find(floor => floor.id === link.from_floor)
      const to = floors.find(floor => floor.id === link.to_floor)
      if (!from || !to) continue
      if (link.kind === 'stairs') {
        for (const [index, step] of stairMeshSteps(link, floors).entries()) {
          structureBox(
            group, `${link.id}-mesh-${index}`,
            (step.rect.minX + step.rect.maxX) / 2,
            (step.baseY + step.topY) / 2,
            (step.rect.minZ + step.rect.maxZ) / 2,
            step.rect.maxX - step.rect.minX,
            Math.max(step.topY - step.baseY, 0.02),
            step.rect.maxZ - step.rect.minZ,
            STAIR_MATERIAL,
          )
        }
      } else {
        const world = planToWorld(link.x, link.z)
        structureBox(
          group, `${link.id}-shaft`,
          world.x, (from.elevation + to.elevation) / 2, world.z,
          1.1, Math.max(to.elevation - from.elevation, 0.1), 1.1,
          ELEVATOR_MATERIAL,
        )
      }
    }
  }
  for (const item of items) {
    const mesh = buildFurnitureMesh(item.kind, item.color)
    const world = planToWorld(item.x, item.z)
    const scale = Math.max(0.5, Math.min(2, Number(item.scale ?? 1) || 1))
    const floorY = multiFloor ? furnitureFloorY(item, structure?.rooms, floors) : 0
    mesh.position.set(world.x, floorY + 0.03, world.z)
    mesh.rotation.y = (item.rotation * Math.PI) / 180
    // The grow-in animation in WorldCanvas multiplies this base scale.
    mesh.userData.furnitureScale = scale
    mesh.scale.setScalar(scale)
    mesh.userData.furnitureId = item.id
    if (!born.has(item.id)) born.set(item.id, clock)
    group.add(mesh)
    const collider: WallCollider = { ax: world.x - 0.45 * scale, az: world.z, bx: world.x + 0.45 * scale, bz: world.z, r: 0.31 }
    // Upper-floor pieces only block movers standing on that floor.
    if (floorY > 0) { collider.yMin = floorY - 0.45; collider.yMax = floorY + 2.6 }
    colliders.push(collider)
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
