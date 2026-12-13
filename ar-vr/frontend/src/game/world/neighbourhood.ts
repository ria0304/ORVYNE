import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'

/**
 * The neighbourhood that flanks ORVYNE Lane (Pack 1).
 *
 * Procedural only — no third-party assets (see ar-vr/ASSETS.md). Buildings
 * get parapets, cornices, front doors, shopfronts, awnings and a window
 * grid; roughly half the windows share one emissive "lit" material whose
 * intensity WorldCanvas raises at night, so the Lane empties into warm
 * windows after dark instead of staying noon-bright boxes.
 */

export interface NeighbourhoodResult {
  /** Shared window material; raise emissiveIntensity at night. */
  litWindowMaterial: THREE.MeshStandardMaterial
  /** Bench spots the player can sit on (shape mirrors scene.SeatSpot). */
  seats: { id: string; label: string; x: number; z: number; yaw: number; surfaceY: number }[]
}

const mat = (color: number, roughness = 0.85, metalness = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness })

function box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

/** Deterministic 0..1 hash (same family as laneClock.dayHash). */
function hash(n: number): number {
  let x = (Math.floor(n) + 1) * 2654435761
  x = (x ^ (x >>> 15)) >>> 0
  x = (x * 2246822519) >>> 0
  x = (x ^ (x >>> 13)) >>> 0
  return x / 4294967296
}

interface Lot { z: number; depth: number; cafe?: boolean }

const LOTS: Lot[] = [
  { z: 8, depth: 8 },
  { z: -2, depth: 9 },
  { z: -12, depth: 8 },
  { z: -22, depth: 9 },
]

const WALL_COLORS = [0x4a4356, 0x584a44, 0x3f4f46, 0x56443c, 0x434a5e, 0x51465e, 0x4a5042, 0x5c4740]
export const FRONT_X = 8.7
const CENTRE_X = 11.3
const WIDTH = 5.2

export function buildNeighbourhood(scene: THREE.Scene, colliders: WallCollider[]): NeighbourhoodResult {
  const litWindowMaterial = new THREE.MeshStandardMaterial({
    color: 0xffd79b, emissive: 0xffb45e, emissiveIntensity: 0.12, roughness: 0.4,
  })
  const darkGlass = mat(0x141e28, 0.25, 0.4)
  const trim = mat(0x8a6f4d, 0.6, 0.3)
  const doorMat = mat(0x1d1a20, 0.7)

  let lotIndex = 0
  for (const side of [-1, 1] as const) {
    for (const lot of LOTS) {
      const isCafe = side === 1 && lot.z === -12
      const height = 5 + hash(lotIndex * 7 + (side > 0 ? 3 : 0)) * 5
      const wall = mat(WALL_COLORS[lotIndex % WALL_COLORS.length], 0.92)
      const cx = side * CENTRE_X
      const frontX = side * FRONT_X
      const windowX = side * (FRONT_X - 0.06)

      scene.add(box(WIDTH, height, lot.depth, wall, cx, height / 2, lot.z))
      // Parapet cap and a cornice line above the ground floor.
      scene.add(box(WIDTH + 0.5, 0.35, lot.depth + 0.5, trim, cx, height + 0.17, lot.z))
      scene.add(box(0.18, 0.22, lot.depth, trim, frontX - side * 0.08, 3.1, lot.z))

      // Front door with a step, offset along the lot.
      const doorZ = lot.z + lot.depth / 2 - 1.4
      scene.add(box(0.14, 2.3, 1.05, doorMat, windowX, 1.15, doorZ))
      scene.add(box(0.9, 0.16, 1.4, trim, frontX - side * 0.5, 0.08, doorZ))

      // Window grid on the Lane face. Cafe lot gets a shopfront instead.
      const floors = Math.max(1, Math.floor((height - 3.2) / 2.1))
      for (let floor = 0; floor < floors; floor++) {
        const y = 4.1 + floor * 2.1
        if (y > height - 0.9) break
        for (let col = 0; col < 3; col++) {
          const z = lot.z - lot.depth / 2 + 1.6 + col * ((lot.depth - 3.2) / 2)
          const lit = hash(lotIndex * 131 + floor * 17 + col * 7 + (side > 0 ? 1 : 0)) < 0.45
          scene.add(box(0.08, 1.25, 0.95, lit ? litWindowMaterial : darkGlass, windowX, y, z))
        }
      }

      if (isCafe) {
        // Lane café shopfront: wide glass, burgundy awning, gold sign.
        const shopZ = lot.z - 0.8
        scene.add(box(0.1, 2.1, 4.6, litWindowMaterial, windowX, 1.35, shopZ))
        const awning = box(1.5, 0.1, 4.8, mat(0x8d3f3a, 0.8), frontX - side * 0.75, 2.75, shopZ)
        awning.rotation.z = side * 0.3
        scene.add(awning)
        scene.add(box(0.16, 0.55, 3.2, trim, frontX - side * 0.12, 3.35, shopZ))
      } else if (hash(lotIndex * 3 + 9) < 0.5) {
        // Ground-floor shop window with a small awning.
        const shopZ = lot.z - lot.depth / 2 + 2
        scene.add(box(0.1, 1.7, 2.4, darkGlass, windowX, 1.25, shopZ))
        const awning = box(1.1, 0.08, 2.6, mat(0x4a3b52, 0.85), frontX - side * 0.55, 2.3, shopZ)
        awning.rotation.z = side * 0.28
        scene.add(awning)
      }

      // Keep the player on the Lane: collide with the whole front face.
      colliders.push({
        ax: side * (FRONT_X - 0.15), az: lot.z - lot.depth / 2,
        bx: side * (FRONT_X - 0.15), bz: lot.z + lot.depth / 2,
        r: 0.16,
      })
      lotIndex++
    }
  }

  // Street trees and planters in the gaps between lots.
  const trunk = mat(0x4a3428, 0.95)
  const leaf = mat(0x3e6b55, 0.95)
  for (const [x, z] of [[-7.7, 3.2], [7.7, -7], [-7.7, -17], [7.7, -27], [-7.7, -27]] as const) {
    colliders.push({ ax: x - 0.3, az: z, bx: x + 0.3, bz: z, r: 0.16 })
    scene.add(box(0.34, 2.4, 0.34, trunk, x, 1.2, z))
    const crown = new THREE.Mesh(new THREE.SphereGeometry(1.25, 14, 10), leaf)
    crown.position.set(x, 3.15, z)
    crown.castShadow = true
    scene.add(crown)
    scene.add(box(1.1, 0.5, 1.1, mat(0x3d3034, 0.9), x, 0.25, z))
  }
  // Theo's planters at the north Lane.
  for (let i = 0; i < 3; i++) {
    const z = -16.4 - i * 1.6
    colliders.push({ ax: -7.25, az: z, bx: -6.55, bz: z, r: 0.16 })
    scene.add(box(0.7, 0.55, 1.2, mat(0x5a4133, 0.95), -6.9, 0.28, z))
    const bush = new THREE.Mesh(new THREE.SphereGeometry(0.55, 12, 9), leaf)
    bush.position.set(-6.9, 0.85, z)
    bush.castShadow = true
    scene.add(bush)
  }
  // Benches facing the Lane — solid, and sittable.
  colliders.push({ ax: 7.5, az: -16.9, bx: 7.5, bz: -15.1, r: 0.16 })
  colliders.push({ ax: -7.5, az: -6.9, bx: -7.5, bz: -5.1, r: 0.16 })
  for (const [x, z] of [[7.8, -16], [-7.8, -6]] as const) {
    scene.add(box(0.55, 0.12, 1.9, mat(0x6b4a33, 0.85), x, 0.48, z))
    scene.add(box(0.12, 0.7, 1.9, mat(0x6b4a33, 0.85), x + (x > 0 ? 0.28 : -0.28), 0.85, z))
    scene.add(box(0.45, 0.45, 0.16, mat(0x2b2e37, 0.7, 0.3), x, 0.22, z - 0.8))
    scene.add(box(0.45, 0.45, 0.16, mat(0x2b2e37, 0.7, 0.3), x, 0.22, z + 0.8))
  }

  return {
    litWindowMaterial,
    seats: [
      { id: 'bench-east', label: 'Lane bench', x: 7.8, z: -16, yaw: Math.PI / 2, surfaceY: 0.5 },
      { id: 'bench-west', label: 'Lane bench', x: -7.8, z: -6, yaw: -Math.PI / 2, surfaceY: 0.5 },
    ],
  }
}
