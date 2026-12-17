import * as THREE from 'three'

export const WALL_COLOR = 0xf5f4f0
export const WALL_EDGE_COLOR = 0x1c1c1a
export const FLOOR_COLOR = 0xfbfaf7
export const OPENING_COLOR = 0xe2ecf1
export const SLAB_COLOR = 0xe8e6de

export interface SurfaceFinish {
  color: number
  roughness: number
  metalness: number
}

/**
 * Named surface finishes shared by walls and floors. The editor stores a
 * free-text material name on each wall/room, so this table turns it into a
 * consistent look instead of one flat default.
 */
export const WALL_FINISHES: Record<string, SurfaceFinish> = {
  paint: { color: 0xf5f4f0, roughness: 0.85, metalness: 0.05 },
  plaster: { color: 0xefeadf, roughness: 0.95, metalness: 0.0 },
  brick: { color: 0x9a5a44, roughness: 0.98, metalness: 0.0 },
  wood: { color: 0x8a6a4a, roughness: 0.7, metalness: 0.02 },
  concrete: { color: 0xb8b6ad, roughness: 0.9, metalness: 0.03 },
  marble: { color: 0xe8e6e1, roughness: 0.35, metalness: 0.05 },
}

export const FLOOR_FINISHES: Record<string, SurfaceFinish> = {
  wood: { color: 0xc9a87c, roughness: 0.7, metalness: 0.02 },
  tile: { color: 0xd8d8d2, roughness: 0.4, metalness: 0.03 },
  carpet: { color: 0x9d8f7e, roughness: 1.0, metalness: 0.0 },
  marble: { color: 0xe8e6e1, roughness: 0.3, metalness: 0.06 },
  concrete: { color: 0xb8b6ad, roughness: 0.9, metalness: 0.02 },
}

/** Case-insensitive lookup with a safe default. */
export function finishFor(
  table: Record<string, SurfaceFinish>,
  name: string | null | undefined,
  fallback: SurfaceFinish,
): SurfaceFinish {
  const key = String(name ?? '').trim().toLowerCase()
  return table[key] ?? fallback
}

export function wallMaterial(color?: string | null, material?: string | null) {
  const finish = finishFor(WALL_FINISHES, material, WALL_FINISHES.paint)
  return new THREE.MeshStandardMaterial({
    color: color ? color : finish.color,
    roughness: finish.roughness,
    metalness: finish.metalness,
  })
}

export function floorMaterial(color?: string | null, material?: string | null) {
  const finish = finishFor(FLOOR_FINISHES, material, FLOOR_FINISHES.wood)
  return new THREE.MeshStandardMaterial({
    color: color ? color : finish.color,
    roughness: finish.roughness,
    metalness: finish.metalness,
    side: THREE.DoubleSide,
  })
}

export function openingMaterial() {
  return new THREE.MeshStandardMaterial({
    color: OPENING_COLOR,
    roughness: 0.9,
    metalness: 0.0,
    transparent: true,
    opacity: 0.6,
    side: THREE.DoubleSide,
  })
}

export function slabMaterial() {
  return new THREE.MeshStandardMaterial({
    color: SLAB_COLOR,
    roughness: 0.8,
    metalness: 0.0,
  })
}

/** Subtle per-face variation so large surfaces don't read as flat plastic. */
export function withSurfaceVariation(material: THREE.MeshStandardMaterial, amount = 0.06): THREE.MeshStandardMaterial {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <dithering_fragment>',
      `#include <dithering_fragment>
      float grain = fract(sin(dot(floor(vViewPosition.xy * 48.0), vec2(12.9898, 78.233))) * 43758.5453);
      gl_FragColor.rgb *= 1.0 - ${amount.toFixed(3)} * grain;`,
    )
  }
  return material
}

export function gridMaterial() {
  return new THREE.MeshStandardMaterial({
    color: 0xdcd9cf,
    transparent: true,
    opacity: 0.4,
  })
}

export function edgeMaterial() {
  return new THREE.LineBasicMaterial({ color: WALL_EDGE_COLOR, linewidth: 1 })
}
