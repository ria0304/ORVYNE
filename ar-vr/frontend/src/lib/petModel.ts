import * as THREE from 'three'
import type { PetAccessory, PetMood, PetSpecies } from './pets'

/**
 * Procedural low-poly pet for the 3D home. No external assets are loaded, so
 * it stays cheap and works offline. Animation is state-driven (moving, mood)
 * and purely cosmetic.
 */

export interface PetModelOptions {
  species: PetSpecies
  coatColor: string
  accessory: PetAccessory
}

export interface PetAnimationState {
  moving: boolean
  mood: PetMood
}

export interface PetModel {
  group: THREE.Group
  animate(dt: number, state: PetAnimationState): void
  setAppearance(options: Partial<PetModelOptions>): void
  dispose(): void
}

const HEIGHT: Record<PetSpecies, number> = { dog: 0.62, cat: 0.5, bird: 0.36 }

function makeMaterial(color: string | number, roughness = 0.75): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({ color, roughness, metalness: 0.05 })
}

export function createPet(options: PetModelOptions): PetModel {
  const group = new THREE.Group()
  group.name = `pet-${options.species}`

  let species = options.species
  let coatColor = options.coatColor
  let accessory = options.accessory

  const coat = makeMaterial(coatColor)
  const belly = makeMaterial(0xf1e6cf)
  const dark = makeMaterial(0x2b2430, 0.4)
  const eye = new THREE.MeshStandardMaterial({ color: 0x101014, roughness: 0.25 })
  const accent = makeMaterial(0xd8b98a, 0.35)
  const hatMaterial = makeMaterial(0x334155)

  const body = new THREE.Mesh(new THREE.SphereGeometry(0.24, 14, 12), coat)
  body.position.y = 0.3
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 12), coat)
  head.position.set(0, 0.47, 0.18)
  const muzzle = new THREE.Mesh(new THREE.SphereGeometry(0.07, 10, 8), belly)
  muzzle.position.set(0, 0.42, 0.32)
  const nose = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 8), dark)
  nose.position.set(0, 0.43, 0.38)
  const leftEye = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 8), eye)
  leftEye.position.set(-0.06, 0.51, 0.31)
  const rightEye = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 8), eye)
  rightEye.position.set(0.06, 0.51, 0.31)

  const legs: THREE.Mesh[] = []
  const legGeometry = new THREE.CapsuleGeometry(0.035, 0.16, 3, 8)
  for (const [x, z] of [[-0.11, 0.1], [0.11, 0.1], [-0.11, -0.1], [0.11, -0.1]]) {
    const leg = new THREE.Mesh(legGeometry, coat)
    leg.position.set(x, 0.15, z)
    legs.push(leg)
  }

  const tail = new THREE.Mesh(new THREE.CapsuleGeometry(0.03, 0.16, 3, 8), coat)
  tail.position.set(0, 0.36, -0.22)
  tail.rotation.x = -0.6

  const earGeometry = new THREE.ConeGeometry(0.06, 0.12, 4)
  const leftEar = new THREE.Mesh(earGeometry, coat)
  leftEar.position.set(-0.1, 0.6, 0.16)
  const rightEar = new THREE.Mesh(earGeometry, coat)
  rightEar.position.set(0.1, 0.6, 0.16)

  const wings: THREE.Mesh[] = []
  const wingGeometry = new THREE.ConeGeometry(0.09, 0.22, 4)
  for (const side of [-1, 1]) {
    const wing = new THREE.Mesh(wingGeometry, coat)
    wing.position.set(side * 0.2, 0.34, 0)
    wing.rotation.z = side * 0.9
    wings.push(wing)
  }
  const beak = new THREE.Mesh(new THREE.ConeGeometry(0.04, 0.1, 4), accent)
  beak.position.set(0, 0.45, 0.34)
  beak.rotation.x = Math.PI / 2

  const collar = new THREE.Mesh(new THREE.TorusGeometry(0.13, 0.022, 8, 18), accent)
  collar.position.set(0, 0.4, 0.13)
  collar.rotation.x = Math.PI / 2
  const bandana = new THREE.Mesh(new THREE.ConeGeometry(0.1, 0.16, 4), accent)
  bandana.position.set(0, 0.33, 0.18)
  bandana.rotation.x = Math.PI
  const hatBrim = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.14, 0.02, 14), hatMaterial)
  const hatTop = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.09, 0.12, 14), hatMaterial)
  hatBrim.position.set(0, 0.61, 0.18)
  hatTop.position.set(0, 0.67, 0.18)

  group.add(body, head, muzzle, nose, leftEye, rightEye, tail, leftEar, rightEar, collar, bandana, hatBrim, hatTop, ...legs, ...wings)

  function rebuildSpecies(next: PetSpecies) {
    species = next
    const bird = next === 'bird'
    body.visible = true
    legs.forEach(leg => { leg.visible = !bird })
    wings.forEach(wing => { wing.visible = bird })
    beak.visible = bird
    muzzle.visible = !bird
    leftEar.visible = !bird
    rightEar.visible = !bird
    tail.visible = !bird
    body.scale.set(
      next === 'dog' ? 1.15 : next === 'cat' ? 0.95 : 0.75,
      next === 'dog' ? 0.85 : next === 'cat' ? 0.7 : 0.8,
      next === 'dog' ? 1.25 : next === 'cat' ? 1.1 : 0.9,
    )
    const scale = HEIGHT[next] / HEIGHT.dog
    group.scale.setScalar(scale)
  }

  function applyAccessory() {
    collar.visible = accessory === 'collar'
    bandana.visible = accessory === 'bandana'
    hatBrim.visible = accessory === 'hat'
    hatTop.visible = accessory === 'hat'
  }

  rebuildSpecies(species)
  applyAccessory()

  let phase = 0
  let wag = 0
  let blinkTimer = 0
  const baseY = 0

  return {
    group,
    animate(dt, state) {
      const step = Math.min(Math.max(dt, 0), 0.1)
      phase += step * (state.moving ? 9 : 1.4)
      const swinging = state.moving ? 0.55 : 0
      legs.forEach((leg, index) => {
        leg.rotation.x = Math.sin(phase + (index % 2 ? Math.PI : 0)) * swinging
      })
      wings.forEach((wing, index) => {
        wing.rotation.z = (index ? 1 : -1) * (state.moving ? 0.5 + Math.sin(phase * 2) * 0.4 : 0.9)
      })
      wag += step * (state.mood === 'happy' ? 10 : state.mood === 'sad' ? 1.5 : 4)
      tail.rotation.y = Math.sin(wag) * (state.mood === 'happy' ? 0.6 : 0.25)
      tail.rotation.x = state.mood === 'sleepy' ? 0.5 : -0.6

      const bob = state.moving ? Math.abs(Math.sin(phase)) * 0.03 : Math.sin(phase) * 0.008
      group.position.y = baseY + bob
      head.position.y = 0.47 + (state.mood === 'sleepy' ? -0.04 : 0)

      blinkTimer += step
      const blink = blinkTimer % 4 > 3.85
      leftEye.scale.y = blink ? 0.15 : 1
      rightEye.scale.y = blink ? 0.15 : 1
    },
    setAppearance(next) {
      if (next.coatColor) {
        coatColor = next.coatColor
        coat.color.set(coatColor)
      }
      if (next.accessory) {
        accessory = next.accessory
        applyAccessory()
      }
      if (next.species && next.species !== species) rebuildSpecies(next.species)
    },
    dispose() {
      group.traverse(child => {
        const mesh = child as THREE.Mesh
        mesh.geometry?.dispose()
        const material = mesh.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(material)) material.forEach(item => item.dispose())
        else material?.dispose()
      })
    },
  }
}
