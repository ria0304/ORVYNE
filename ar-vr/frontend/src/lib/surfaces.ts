import * as THREE from 'three'

/**
 * Procedural, world-space PBR surface detail (asphalt, paving, grass) with rain-driven wetness.
 *
 * Roads and slabs are unit boxes scaled by instance matrices, so mesh UVs are useless for tiling. The shader samples a
 * small noise texture by world XZ instead, which keeps texel density constant across the whole city.
 * Channels: R = albedo grain, G = roughness variation, B = low-frequency puddle mask.
 */

export type SurfaceKind = 'asphalt' | 'concrete' | 'grass'

interface SurfaceSpec {
  /** World metres covered by one texture tile. */
  tile: number
  grain: number
  /** How strongly this surface turns glossy when wet (0..1). */
  wetGain: number
}

const SPECS: Record<SurfaceKind, SurfaceSpec> = {
  asphalt: { tile: 9, grain: 0.34, wetGain: 1 },
  concrete: { tile: 6, grain: 0.2, wetGain: 0.65 },
  grass: { tile: 5, grain: 0.45, wetGain: 0.15 },
}

/** Shared by every surface material so a single write re-wets the whole city. */
const wetnessUniform = { value: 0 }

export function setSurfaceWetness(value: number): void {
  wetnessUniform.value = Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0
}

export function getSurfaceWetness(): number {
  return wetnessUniform.value
}

/** Rain target wetness for a weather state. */
export function wetnessTarget(weather: 'clear' | 'cloudy' | 'rain'): number {
  return weather === 'rain' ? 1 : weather === 'cloudy' ? 0.12 : 0
}

/** Exponential approach so roads dry and soak over seconds, not instantly. */
export function approachWetness(current: number, target: number, dt: number): number {
  const rate = target > current ? 0.35 : 0.06
  const alpha = 1 - Math.exp(-rate * Math.min(Math.max(dt, 0), 0.5))
  return current + (target - current) * alpha
}

function hash(x: number, y: number, seed: number): number {
  let h = (x * 374761393 + y * 668265263 + seed * 2147483647) | 0
  h = (h ^ (h >>> 13)) * 1274126177
  h ^= h >>> 16
  return (h >>> 0) / 4294967295
}

/** Tileable value noise, `period` cells across the texture. */
function tileNoise(u: number, v: number, period: number, seed: number): number {
  const x = u * period
  const y = v * period
  const x0 = Math.floor(x)
  const y0 = Math.floor(y)
  const fx = x - x0
  const fy = y - y0
  const sx = fx * fx * (3 - 2 * fx)
  const sy = fy * fy * (3 - 2 * fy)
  const wrap = (n: number) => ((n % period) + period) % period
  const a = hash(wrap(x0), wrap(y0), seed)
  const b = hash(wrap(x0 + 1), wrap(y0), seed)
  const c = hash(wrap(x0), wrap(y0 + 1), seed)
  const d = hash(wrap(x0 + 1), wrap(y0 + 1), seed)
  return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy
}

const textureCache = new Map<SurfaceKind, THREE.DataTexture>()

/** Pure-data texture so it works without a DOM canvas and is deterministic. */
export function surfaceTexture(kind: SurfaceKind, size = 256): THREE.DataTexture {
  const cached = textureCache.get(kind)
  if (cached) return cached
  const data = new Uint8Array(size * size * 4)
  const seed = kind === 'asphalt' ? 11 : kind === 'concrete' ? 23 : 37
  const { grain } = SPECS[kind]
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      const u = px / size
      const v = py / size
      const fine = hash(px, py, seed)
      const mid = tileNoise(u, v, 32, seed + 1)
      const coarse = tileNoise(u, v, 6, seed + 2)
      let albedo = 0.62 + (fine - 0.5) * grain + (mid - 0.5) * grain * 0.9 + (coarse - 0.5) * 0.18
      let rough = 0.5 + (fine - 0.5) * 0.5 + (mid - 0.5) * 0.4
      if (kind === 'concrete') {
        // Paving joints every quarter tile.
        const jx = Math.abs(((u * 4) % 1) - 0.5) > 0.47
        const jy = Math.abs(((v * 4) % 1) - 0.5) > 0.47
        if (jx || jy) { albedo *= 0.62; rough = Math.min(1, rough + 0.2) }
      }
      if (kind === 'asphalt') {
        // Sparse bright aggregate flecks.
        if (fine > 0.985) { albedo += 0.3; rough -= 0.1 }
      }
      const puddle = Math.min(1, Math.max(0, (tileNoise(u, v, 4, seed + 3) - 0.38) * 3.2))
      const i = (py * size + px) * 4
      data[i] = Math.round(Math.min(1, Math.max(0, albedo)) * 255)
      data[i + 1] = Math.round(Math.min(1, Math.max(0, rough)) * 255)
      data[i + 2] = Math.round(puddle * 255)
      data[i + 3] = 255
    }
  }
  const texture = new THREE.DataTexture(data, size, size, THREE.RGBAFormat)
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping
  texture.magFilter = THREE.LinearFilter
  texture.minFilter = THREE.LinearMipmapLinearFilter
  texture.generateMipmaps = true
  texture.anisotropy = 8
  texture.colorSpace = THREE.NoColorSpace
  texture.needsUpdate = true
  textureCache.set(kind, texture)
  return texture
}

/**
 * Adds world-space detail and wetness to an existing standard material. The base `color`/`roughness` stay the
 * artistic target; the texture modulates around them.
 */
export function applySurface<T extends THREE.MeshStandardMaterial>(material: T, kind: SurfaceKind): T {
  const spec = SPECS[kind]
  const texture = surfaceTexture(kind)
  material.userData.surfaceKind = kind
  material.onBeforeCompile = shader => {
    shader.uniforms.uSurfaceTex = { value: texture }
    shader.uniforms.uSurfaceTile = { value: spec.tile }
    shader.uniforms.uWetGain = { value: spec.wetGain }
    shader.uniforms.uWet = wetnessUniform
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec2 vSurfaceXZ;')
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        vec4 surfaceWorld = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          surfaceWorld = instanceMatrix * surfaceWorld;
        #endif
        surfaceWorld = modelMatrix * surfaceWorld;
        vSurfaceXZ = surfaceWorld.xz;`)
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
        varying vec2 vSurfaceXZ;
        uniform sampler2D uSurfaceTex;
        uniform float uSurfaceTile;
        uniform float uWetGain;
        uniform float uWet;`)
      .replace('#include <map_fragment>', `#include <map_fragment>
        vec3 surfaceTex = texture2D(uSurfaceTex, vSurfaceXZ / uSurfaceTile).rgb;
        float surfaceWet = uWet * uWetGain * smoothstep(0.15, 0.75, surfaceTex.b + uWet * 0.35);
        diffuseColor.rgb *= (0.55 + 0.9 * surfaceTex.r) * (1.0 - 0.42 * surfaceWet);`)
      .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
        roughnessFactor = clamp(roughnessFactor * (0.7 + 0.6 * surfaceTex.g), 0.04, 1.0);
        roughnessFactor = mix(roughnessFactor, 0.07, surfaceWet);`)
  }
  material.customProgramCacheKey = () => `surface-${kind}`
  material.needsUpdate = true
  return material
}

/** Test seam: drop cached textures. */
export function disposeSurfaceTextures(): void {
  textureCache.forEach(t => t.dispose())
  textureCache.clear()
}
