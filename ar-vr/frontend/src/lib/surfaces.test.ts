import { afterEach, describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { applySurface, approachWetness, disposeSurfaceTextures, getSurfaceWetness, setSurfaceWetness, surfaceTexture, wetnessTarget } from './surfaces'

afterEach(() => { setSurfaceWetness(0); disposeSurfaceTextures() })

describe('surfaces', () => {
  it('builds deterministic, non-flat textures without a DOM canvas', () => {
    const tex = surfaceTexture('asphalt', 64)
    const data = tex.image.data as Uint8Array
    expect(data.length).toBe(64 * 64 * 4)
    const reds = new Set<number>()
    for (let i = 0; i < data.length; i += 4) reds.add(data[i])
    expect(reds.size).toBeGreaterThan(20)
    disposeSurfaceTextures()
    const again = surfaceTexture('asphalt', 64).image.data as Uint8Array
    expect(Array.from(again.slice(0, 64))).toEqual(Array.from(data.slice(0, 64)))
  })

  it('tiles seamlessly: opposite edges are continuous in the low-frequency channels', () => {
    const size = 64
    const data = surfaceTexture('concrete', size).image.data as Uint8Array
    const px = (x: number, y: number, c: number) => data[(y * size + x) * 4 + c]
    // Puddle mask (blue) is smooth noise; neighbouring wrap texels must be close.
    for (let y = 0; y < size; y += 8) expect(Math.abs(px(0, y, 2) - px(size - 1, y, 2))).toBeLessThan(40)
  })

  it('clamps and sanitises wetness', () => {
    setSurfaceWetness(5); expect(getSurfaceWetness()).toBe(1)
    setSurfaceWetness(-1); expect(getSurfaceWetness()).toBe(0)
    setSurfaceWetness(Number.NaN); expect(getSurfaceWetness()).toBe(0)
  })

  it('soaks faster than it dries and only rain fully wets', () => {
    expect(wetnessTarget('rain')).toBe(1)
    expect(wetnessTarget('clear')).toBe(0)
    const soak = approachWetness(0, 1, 1)
    const dry = 1 - approachWetness(1, 0, 1)
    expect(soak).toBeGreaterThan(dry)
    expect(approachWetness(0.5, 0.5, 1)).toBeCloseTo(0.5)
  })

  it('patches the shader for world-space sampling and keeps the material usable', () => {
    const mat = applySurface(new THREE.MeshStandardMaterial({ color: 0x333333 }), 'asphalt')
    const shader = {
      uniforms: {} as Record<string, { value: unknown }>,
      vertexShader: '#include <common>\n#include <begin_vertex>',
      fragmentShader: '#include <common>\n#include <map_fragment>\n#include <roughnessmap_fragment>',
    }
    mat.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, undefined as never)
    expect(shader.vertexShader).toContain('vSurfaceXZ')
    expect(shader.vertexShader).toContain('instanceMatrix')
    expect(shader.fragmentShader).toContain('uSurfaceTex')
    expect(shader.fragmentShader).toContain('surfaceWet')
    expect(shader.uniforms.uWet).toBeDefined()
  })
})
