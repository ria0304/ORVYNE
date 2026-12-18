import * as THREE from 'three'

/**
 * Venue asset factory: the shared procedural prop library used by venues,
 * the World Creation Studio and the home editor. Extracted from venues3d so
 * the blueprint catalogue and the shell builder stay independent of it.
 */

export const material = (color: number, options: THREE.MeshStandardMaterialParameters = {}) =>
  new THREE.MeshStandardMaterial({ color, roughness: 0.78, metalness: 0.04, ...options })

export function boxMesh(width: number, height: number, depth: number, mat: THREE.Material, x = 0, y = 0, z = 0): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), mat)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

export function cylinderMesh(radius: number, height: number, mat: THREE.Material, x = 0, y = 0, z = 0, segments = 16): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, height, segments), mat)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  return mesh
}

export function sphereMesh(radius: number, mat: THREE.Material, x = 0, y = 0, z = 0, detail = 16): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, detail, detail), mat)
  mesh.position.set(x, y, z)
  return mesh
}

/** Footprint radius used for walk collision. */
export const ASSET_COLLISION_RADIUS: Record<string, number> = {
  'sofa-modern': 0.9, 'armchair-linen': 0.5, 'dining-table-oak': 0.9, 'bed-platform': 1.1,
  'lamp-floor': 0.25, 'lamp-pendant': 0, 'rug-wool': 0, 'plant-palm': 0.4, 'plant-fern': 0.35,
  'wall-art-frame': 0, 'shelf-books': 0.5, 'counter-marble': 0.8, 'window-tall': 0, 'door-oak': 0,
  'fountain-stone': 1.1, 'bench-park': 0.6, 'column-marble': 0.5, 'pedestal-marble': 0.4,
  'sculpture-orb': 0, 'planter-tall': 0.5, 'reception-desk': 1.0, 'velvet-rope': 0.5,
  'pool-water': 0, 'lounger': 0.7, 'candle-cluster': 0.3, 'workbench-atelier': 0.9,
  'fabric-roll': 0.4, 'stool-round': 0.3, 'screen-display': 0.4, 'kiosk-display': 0.4,
  'display-vitrine': 0.5, 'book-stack': 0.25, 'arcade-cabinet': 0.5, 'glasshouse-bed': 1.0,
  'harbor-boat': 1.0, 'fireplace-stone': 1.1, 'tech-terminal': 0.4, 'market-stall': 1.0,
  'beach-umbrella': 0.3, 'carousel-horse': 0.5, 'gym-equipment': 0.8, 'piano-grand': 1.1,
  'theatre-stage': 2.2, 'festival-lantern': 0.25,
}

/** Build one ORVYNE asset from primitive geometry. Unknown ids get a labelled stand-in. */
export function createAssetMesh(assetId: string): THREE.Object3D {
  const group = new THREE.Group()
  group.name = assetId
  switch (assetId) {
    case 'sofa-modern': {
      const fabric = material(0x6f7f8f)
      group.add(boxMesh(2.2, 0.35, 0.9, fabric, 0, 0.28, 0))
      group.add(boxMesh(2.2, 0.45, 0.22, fabric, 0, 0.55, -0.36))
      group.add(boxMesh(0.22, 0.45, 0.9, fabric, -1.0, 0.45, 0))
      group.add(boxMesh(0.22, 0.45, 0.9, fabric, 1.0, 0.45, 0))
      group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), -0.5, 0.5, 0.02))
      group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), 0.5, 0.5, 0.02))
      break
    }
    case 'armchair-linen': {
      const linen = material(0xcbb9a0)
      group.add(boxMesh(0.85, 0.3, 0.8, linen, 0, 0.32, 0))
      group.add(boxMesh(0.85, 0.55, 0.16, linen, 0, 0.62, -0.32))
      group.add(boxMesh(0.14, 0.4, 0.8, linen, -0.36, 0.45, 0))
      group.add(boxMesh(0.14, 0.4, 0.8, linen, 0.36, 0.45, 0))
      break
    }
    case 'dining-table-oak': {
      const oak = material(0x8a5a2b)
      group.add(boxMesh(1.6, 0.09, 0.9, oak, 0, 0.75, 0))
      for (const x of [-0.68, 0.68]) for (const z of [-0.34, 0.34]) group.add(boxMesh(0.09, 0.72, 0.09, oak, x, 0.36, z))
      break
    }
    case 'bed-platform': {
      group.add(boxMesh(1.8, 0.3, 2.1, material(0x6d5b4b), 0, 0.2, 0))
      group.add(boxMesh(1.7, 0.22, 2.0, material(0xd8d4cc), 0, 0.46, 0))
      group.add(boxMesh(1.7, 0.12, 1.3, material(0x7f8fa6), 0, 0.6, 0.3))
      group.add(boxMesh(1.8, 0.75, 0.12, material(0x6d5b4b), 0, 0.6, -1.0))
      break
    }
    case 'lamp-floor': {
      const metal = material(0x9c8a6a, { metalness: 0.5, roughness: 0.4 })
      group.add(cylinderMesh(0.22, 0.05, metal, 0, 0.03, 0))
      group.add(cylinderMesh(0.035, 1.6, metal, 0, 0.82, 0))
      const shade = new THREE.Mesh(new THREE.ConeGeometry(0.3, 0.35, 20, 1, true), material(0xf0e0b8, { emissive: 0xffdda0, emissiveIntensity: 0.6, side: THREE.DoubleSide }))
      shade.position.set(0, 1.68, 0)
      group.add(shade)
      break
    }
    case 'lamp-pendant': {
      group.add(cylinderMesh(0.02, 0.8, material(0x3a3a3a), 0, 2.4, 0))
      const shade = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.32, 20, 1, true), material(0xf6e7c8, { emissive: 0xffdda0, emissiveIntensity: 0.7, side: THREE.DoubleSide }))
      shade.position.set(0, 1.95, 0)
      group.add(shade)
      break
    }
    case 'rug-wool': {
      const rug = new THREE.Mesh(new THREE.PlaneGeometry(3, 2.2), material(0x9b7e6a, { roughness: 1 }))
      rug.rotation.x = -Math.PI / 2
      rug.position.y = 0.012
      group.add(rug)
      break
    }
    case 'plant-palm': {
      group.add(cylinderMesh(0.3, 0.5, material(0x8a6f52), 0, 0.25, 0))
      for (let i = 0; i < 6; i += 1) {
        const leaf = boxMesh(0.1, 1.1, 0.36, material(0x4f7a45), 0, 1.0, 0)
        leaf.rotation.z = Math.PI / 3.2
        leaf.rotation.y = (i / 6) * Math.PI * 2
        group.add(leaf)
      }
      break
    }
    case 'plant-fern': {
      group.add(cylinderMesh(0.24, 0.35, material(0x8a6f52), 0, 0.17, 0))
      for (let i = 0; i < 7; i += 1) {
        const leaf = boxMesh(0.08, 0.55, 0.22, material(0x5d8a4f), 0, 0.55, 0)
        leaf.rotation.z = Math.PI / 3.4
        leaf.rotation.y = (i / 7) * Math.PI * 2
        group.add(leaf)
      }
      break
    }
    case 'wall-art-frame': {
      const frame = boxMesh(1.5, 1.0, 0.08, material(0x6b4f32), 0, 1.7, 0)
      group.add(frame)
      group.add(boxMesh(1.3, 0.82, 0.02, material(0x7d8fa1), 0, 1.7, 0.05))
      group.add(boxMesh(0.5, 0.3, 0.015, material(0xd8b98a), -0.2, 1.7, 0.07))
      break
    }
    case 'shelf-books': {
      const wood = material(0x6b4f32)
      group.add(boxMesh(1.4, 2.0, 0.35, wood, 0, 1.0, 0))
      for (let i = 0; i < 4; i += 1) group.add(boxMesh(1.24, 0.36, 0.3, material([0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63][i]), 0, 0.3 + i * 0.46, 0.04))
      break
    }
    case 'counter-marble': {
      group.add(boxMesh(2.0, 0.9, 0.6, material(0x7a6a58), 0, 0.45, 0))
      group.add(boxMesh(2.1, 0.08, 0.7, material(0xe4e2dc, { roughness: 0.3 }), 0, 0.94, 0))
      break
    }
    case 'window-tall': {
      group.add(boxMesh(1.2, 2.4, 0.08, material(0xcfd8dc, { transparent: true, opacity: 0.45 }), 0, 1.3, 0))
      group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 2.55, 0))
      group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 0.1, 0))
      break
    }
    case 'door-oak': {
      const pivot = new THREE.Group()
      pivot.name = 'door-pivot'
      const panel = boxMesh(1.5, 2.4, 0.1, material(0x7a5433), 0.75, 1.2, 0)
      pivot.add(panel)
      pivot.add(sphereMesh(0.05, material(0xd4af37, { metalness: 0.8, roughness: 0.2 }), 1.32, 1.15, 0.08))
      group.add(boxMesh(1.9, 2.6, 0.18, material(0x5c4028), 0, 1.3, -0.05))
      group.add(pivot)
      break
    }
    case 'fountain-stone': {
      const stone = material(0x9a9a94, { roughness: 0.95 })
      group.add(cylinderMesh(1.0, 0.35, stone, 0, 0.17, 0, 24))
      group.add(cylinderMesh(0.16, 0.9, stone, 0, 0.6, 0))
      group.add(sphereMesh(0.3, material(0x6fa8b8, { transparent: true, opacity: 0.7 }), 0, 1.1, 0))
      break
    }
    case 'bench-park': {
      const wood = material(0x7a5a3a)
      group.add(boxMesh(1.6, 0.08, 0.42, wood, 0, 0.45, 0))
      group.add(boxMesh(1.6, 0.38, 0.06, wood, 0, 0.72, -0.18))
      group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), -0.65, 0.22, 0))
      group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), 0.65, 0.22, 0))
      break
    }
    case 'column-marble': {
      const marble = material(0xe6e1d6, { roughness: 0.4 })
      group.add(cylinderMesh(0.42, 4.6, marble, 0, 2.3, 0, 20))
      group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 0.1, 0))
      group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 4.7, 0))
      break
    }
    case 'pedestal-marble': {
      group.add(boxMesh(0.6, 1.1, 0.6, material(0xded9cf, { roughness: 0.45 }), 0, 0.55, 0))
      break
    }
    case 'sculpture-orb': {
      group.add(sphereMesh(0.3, material(0xb08d57, { metalness: 0.7, roughness: 0.25 }), 0, 1.35, 0, 24))
      break
    }
    case 'planter-tall': {
      group.add(cylinderMesh(0.4, 0.7, material(0x6d6a62), 0, 0.35, 0))
      group.add(sphereMesh(0.5, material(0x4f7a45), 0, 1.15, 0))
      group.add(sphereMesh(0.34, material(0x5d8a4f), 0.2, 1.5, 0.1))
      break
    }
    case 'reception-desk': {
      group.add(boxMesh(2.4, 1.0, 0.8, material(0x5a4a3a), 0, 0.5, 0))
      group.add(boxMesh(2.5, 0.08, 0.9, material(0xe4e2dc, { roughness: 0.3 }), 0, 1.04, 0))
      group.add(boxMesh(0.4, 0.3, 0.05, material(0x8ab8c8, { emissive: 0x224455 }), 0.6, 0.7, 0.43))
      break
    }
    case 'velvet-rope': {
      group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, { metalness: 0.8, roughness: 0.2 }), -0.6, 0.5, 0))
      group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, { metalness: 0.8, roughness: 0.2 }), 0.6, 0.5, 0))
      const rope = new THREE.Mesh(new THREE.TorusGeometry(0.6, 0.025, 8, 24, Math.PI), material(0x6a1f2a))
      rope.rotation.z = Math.PI
      rope.position.y = 0.95
      group.add(rope)
      break
    }
    case 'pool-water': {
      const water = new THREE.Mesh(new THREE.PlaneGeometry(7, 5, 1, 1), material(0x3f7f8f, { transparent: true, opacity: 0.72, roughness: 0.15, metalness: 0.25 }))
      water.rotation.x = -Math.PI / 2
      water.position.y = 0.06
      group.add(water)
      group.add(boxMesh(7.4, 0.18, 5.4, material(0x8f8a80), 0, 0.02, 0))
      break
    }
    case 'lounger': {
      group.add(boxMesh(0.7, 0.12, 1.8, material(0xd8d4cc), 0, 0.35, 0))
      group.add(boxMesh(0.7, 0.5, 0.1, material(0xd8d4cc), 0, 0.6, -0.82))
      for (const x of [-0.28, 0.28]) for (const z of [-0.7, 0.7]) group.add(boxMesh(0.05, 0.32, 0.05, material(0x6b5a42), x, 0.16, z))
      break
    }
    case 'candle-cluster': {
      for (const [x, z, h] of [[0, 0, 0.5], [0.18, 0.12, 0.34], [-0.16, 0.1, 0.42]] as const) {
        group.add(cylinderMesh(0.05, h, material(0xf1e6cf), x, h / 2, z))
        group.add(sphereMesh(0.035, material(0xffb84d, { emissive: 0xff9a2d, emissiveIntensity: 1.2 }), x, h + 0.04, z, 8))
      }
      break
    }
    case 'workbench-atelier': {
      group.add(boxMesh(2.2, 0.12, 0.9, material(0x6b4a2b), 0, 0.95, 0))
      for (const x of [-0.95, 0.95]) for (const z of [-0.35, 0.35]) group.add(boxMesh(0.1, 0.9, 0.1, material(0x5a3f26), x, 0.45, z))
      group.add(boxMesh(0.4, 0.08, 0.3, material(0x9aa0a6, { metalness: 0.5 }), -0.5, 1.05, 0))
      break
    }
    case 'fabric-roll': {
      const colors = [0x9b6a4f, 0x5f7a63, 0x7d6a8a]
      colors.forEach((color, index) => {
        group.add(cylinderMesh(0.12, 0.8, material(color), index * 0.26 - 0.26, 0.4, 0, 12))
      })
      break
    }
    case 'stool-round': {
      group.add(cylinderMesh(0.28, 0.07, material(0x8a5a2b), 0, 0.55, 0))
      group.add(cylinderMesh(0.05, 0.55, material(0x5a3f26), 0, 0.28, 0))
      group.add(cylinderMesh(0.2, 0.04, material(0x5a3f26), 0, 0.02, 0))
      break
    }
    case 'screen-display': {
      group.add(boxMesh(1.8, 0.9, 0.08, material(0x1d2733), 0, 1.6, 0))
      group.add(boxMesh(1.7, 0.8, 0.02, material(0x3f7f8f, { emissive: 0x1f5f6f, emissiveIntensity: 0.8 }), 0, 1.6, 0.06))
      group.add(boxMesh(0.12, 1.2, 0.12, material(0x333333), 0, 0.7, 0))
      break
    }
    case 'kiosk-display': {
      group.add(boxMesh(0.6, 1.1, 0.45, material(0x3a3f45), 0, 0.55, 0))
      group.add(boxMesh(0.54, 0.4, 0.02, material(0x9ad1e0, { emissive: 0x2f6f7f, emissiveIntensity: 0.9 }), 0, 1.05, 0.24))
      break
    }
    case 'display-vitrine': {
      group.add(boxMesh(0.9, 1.0, 0.5, material(0x3a332c), 0, 0.5, 0))
      group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0, 1.25, 0.24))
      group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0, 1.25, -0.24))
      group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), -0.4, 1.25, 0))
      group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0.4, 1.25, 0))
      group.add(sphereMesh(0.1, material(0xd8b98a, { metalness: 0.8, roughness: 0.2 }), 0, 1.2, 0, 12))
      break
    }
    case 'book-stack': {
      const colors = [0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63]
      colors.forEach((color, index) => group.add(boxMesh(0.44 - index * 0.03, 0.1, 0.32, material(color), 0, 0.06 + index * 0.11, 0)))
      break
    }
    case 'arcade-cabinet': {
      group.add(boxMesh(0.8, 1.8, 0.6, material(0x2b2536), 0, 0.9, 0))
      group.add(boxMesh(0.66, 0.5, 0.04, material(0x8f7bff, { emissive: 0x5f3fdf, emissiveIntensity: 1.0 }), 0, 1.35, 0.32))
      group.add(boxMesh(0.66, 0.16, 0.3, material(0x1d1926), 0, 0.95, 0.36))
      group.add(sphereMesh(0.05, material(0xff5f8f), -0.12, 0.99, 0.46, 8))
      group.add(sphereMesh(0.05, material(0x5fffd0), 0.12, 0.99, 0.46, 8))
      break
    }
    case 'glasshouse-bed': {
      group.add(boxMesh(2.2, 0.35, 1.2, material(0x6d6a62), 0, 0.18, 0))
      for (let i = 0; i < 5; i += 1) {
        const plant = createAssetMesh(i % 2 ? 'plant-fern' : 'plant-palm')
        plant.position.set(-0.8 + i * 0.4, 0.3, (i % 2 ? 0.2 : -0.2))
        plant.scale.setScalar(0.55)
        group.add(plant)
      }
      break
    }
    case 'harbor-boat': {
      const hull = material(0x7a4a2b)
      group.add(boxMesh(2.4, 0.5, 0.9, hull, 0, 0.35, 0))
      group.add(boxMesh(2.0, 0.22, 0.7, material(0xcfc6b0), 0, 0.62, 0))
      group.add(cylinderMesh(0.06, 2.2, material(0x6b4a2b), 0, 1.6, 0))
      const sail = new THREE.Mesh(new THREE.PlaneGeometry(1.4, 1.6), material(0xf0ece0, { side: THREE.DoubleSide }))
      sail.position.set(0.55, 1.9, 0)
      sail.rotation.y = Math.PI / 2
      group.add(sail)
      break
    }
    case 'fireplace-stone': {
      const stone = material(0x8a8580, { roughness: 0.95 })
      group.add(boxMesh(2.2, 0.9, 0.6, stone, 0, 0.45, 0))
      group.add(boxMesh(2.4, 0.12, 0.7, material(0x6d6862), 0, 0.94, 0))
      group.add(boxMesh(1.4, 2.4, 0.5, stone, 0, 2.0, 0))
      group.add(boxMesh(1.1, 0.5, 0.2, material(0x2a1f18, { emissive: 0xff7a2d, emissiveIntensity: 1.1 }), 0, 0.35, 0.24))
      break
    }
    case 'tech-terminal': {
      group.add(boxMesh(0.8, 1.0, 0.4, material(0x22262e), 0, 0.5, 0))
      group.add(boxMesh(0.72, 0.5, 0.03, material(0x2f6f8f, { emissive: 0x2fb8d8, emissiveIntensity: 1.0 }), 0, 1.15, 0.2))
      group.add(boxMesh(0.5, 0.05, 0.24, material(0x3a3f45), 0, 0.98, 0.24))
      group.add(sphereMesh(0.03, material(0xff5f8f, { emissive: 0xff2f6f }), -0.15, 0.94, 0.3, 8))
      group.add(sphereMesh(0.03, material(0x5fffd0, { emissive: 0x2fd8a8 }), 0.15, 0.94, 0.3, 8))
      break
    }
    case 'market-stall': {
      group.add(boxMesh(2.0, 0.9, 0.8, material(0x8a5a2b), 0, 0.45, 0))
      for (const x of [-0.85, 0.85]) group.add(cylinderMesh(0.04, 2.0, material(0x6b4a2b), x, 1.9, -0.3))
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.7, 0.7, 4), material(0xc0503a))
      canopy.position.set(0, 2.4, 0)
      canopy.rotation.y = Math.PI / 4
      group.add(canopy)
      group.add(boxMesh(0.4, 0.3, 0.3, material(0xd8b98a), -0.55, 1.05, 0))
      group.add(sphereMesh(0.16, material(0xc0503a), 0.2, 1.06, 0))
      group.add(sphereMesh(0.16, material(0xe0a030), 0.55, 1.06, 0))
      break
    }
    case 'beach-umbrella': {
      group.add(cylinderMesh(0.05, 2.2, material(0xe8e2d4), 0, 1.1, 0))
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.5, 0.6, 10, 1, true), material(0xe86a5a, { side: THREE.DoubleSide }))
      canopy.position.set(0, 2.2, 0)
      group.add(canopy)
      group.add(cylinderMesh(0.3, 0.14, material(0xcfc6b0), 0, 0.07, 0, 12))
      break
    }
    case 'carousel-horse': {
      group.add(cylinderMesh(0.05, 2.6, material(0xd8b98a, { metalness: 0.6 }), 0, 1.3, 0))
      group.add(boxMesh(0.7, 0.4, 0.3, material(0xf0e6d8), 0, 1.05, 0))
      group.add(boxMesh(0.3, 0.5, 0.24, material(0xf0e6d8), 0.45, 1.35, 0))
      group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), -0.3, 0.7, 0.08))
      group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), 0.2, 0.7, -0.08))
      group.add(boxMesh(0.4, 0.1, 0.28, material(0xc0503a), 0, 1.2, 0))
      break
    }
    case 'gym-equipment': {
      const metal = material(0x3a3f45, { metalness: 0.6, roughness: 0.35 })
      for (const x of [-0.6, 0.6]) group.add(cylinderMesh(0.05, 2.0, metal, x, 1.0, 0))
      group.add(cylinderMesh(0.05, 1.4, metal, 0, 2.0, 0))
      group.add(boxMesh(1.2, 0.1, 0.3, material(0x2a2d33), 0, 0.45, 0.5))
      for (const x of [-0.5, 0.5]) group.add(cylinderMesh(0.18, 0.1, material(0x22262e), x, 1.95, 0))
      break
    }
    case 'piano-grand': {
      const black = material(0x141414, { roughness: 0.25, metalness: 0.2 })
      group.add(boxMesh(1.8, 0.28, 1.0, black, 0, 0.8, 0))
      group.add(boxMesh(1.7, 0.06, 0.9, material(0xf2f0ea), 0, 0.95, 0))
      const lid = boxMesh(1.7, 0.04, 0.9, black, 0, 1.02, -0.1)
      lid.rotation.x = -0.28
      group.add(lid)
      group.add(boxMesh(1.5, 0.08, 0.24, material(0xf2f0ea), 0, 0.86, 0.62))
      for (const [x, z] of [[-0.7, -0.35], [0.7, -0.35], [0, 0.4]] as const) group.add(cylinderMesh(0.05, 0.7, black, x, 0.35, z))
      break
    }
    case 'theatre-stage': {
      group.add(boxMesh(6, 0.6, 3, material(0x5a3a2a), 0, 0.3, 0))
      group.add(boxMesh(6, 0.08, 3, material(0x7a5433), 0, 0.64, 0))
      const curtain = boxMesh(6, 3.4, 0.1, material(0x6a1f2a), 0, 2.3, -1.4)
      group.add(curtain)
      for (const x of [-2.7, 2.7]) group.add(boxMesh(0.6, 3.4, 0.2, material(0x561822), x, 2.3, -1.3))
      group.add(boxMesh(6.4, 0.3, 0.3, material(0xd8b98a, { metalness: 0.5 }), 0, 4.1, -1.3))
      break
    }
    case 'festival-lantern': {
      group.add(cylinderMesh(0.05, 3.0, material(0x6b4a2b), 0, 1.5, 0))
      for (const [y, color] of [[2.8, 0xe86a5a], [2.2, 0xe0a030], [1.6, 0x7d5fff]] as const) {
        const lantern = sphereMesh(0.26, material(color, { emissive: color, emissiveIntensity: 0.9 }), 0.3, y, 0, 12)
        lantern.scale.y = 1.2
        group.add(lantern)
        group.add(boxMesh(0.4, 0.03, 0.03, material(0x3a2a1a), 0.15, y + 0.28, 0))
      }
      break
    }
    default: {
      const stand = boxMesh(0.7, 0.7, 0.7, material(0x8a8f98), 0, 0.35, 0)
      group.add(stand)
      break
    }
  }
  group.traverse(child => {
    if ((child as THREE.Mesh).isMesh) {
      child.castShadow = true
      child.receiveShadow = true
    }
  })
  return group
}

