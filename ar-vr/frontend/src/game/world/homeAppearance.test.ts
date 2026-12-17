import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { applyHomeAppearance, lightingForTimeOfDay, type HomeAppearanceLayout } from './homeAppearance'

function fakeLayout(): HomeAppearanceLayout {
  const zone = () => new THREE.MeshStandardMaterial({ color: 0x000000 })
  return {
    zoneMaterials: { living: zone(), bedroom: zone(), kitchen: zone(), bath: zone() },
    floorMaterial: new THREE.MeshStandardMaterial({ color: 0x000000 }),
    houseLights: {
      hemi: new THREE.HemisphereLight(0xffffff, 0x000000, 0),
      mirror: new THREE.PointLight(0xffffff, 0),
    },
  }
}

describe('applyHomeAppearance', () => {
  it('paints zones, floor and lighting exactly as saved (host home on a visit)', () => {
    const layout = fakeLayout()
    applyHomeAppearance(layout, {
      wallPaint: { living: '#7a1f2b', bedroom: '#224466' },
      floorStyle: 'tile',
      lightingPreset: 'romantic',
    })
    expect(layout.zoneMaterials.living.color.getHexString()).toBe('7a1f2b')
    expect(layout.zoneMaterials.bedroom.color.getHexString()).toBe('224466')
    expect(layout.floorMaterial.color.getHexString()).toBe('8a939e')
    expect(layout.houseLights.mirror.intensity).toBe(7)
    expect(layout.houseLights.mirror.color.getHexString()).toBe('ff9db0')
  })

  it('falls back to warm lighting and leaves unknown floors untouched', () => {
    const layout = fakeLayout()
    layout.floorMaterial.color.setHex(0x112233)
    applyHomeAppearance(layout, { floorStyle: 'marble', lightingPreset: 'disco' })
    expect(layout.floorMaterial.color.getHexString()).toBe('112233')
    expect(layout.houseLights.mirror.intensity).toBe(10) // warm preset
  })

  it('leaves zones unpainted when no colour is supplied', () => {
    const layout = fakeLayout()
    layout.zoneMaterials.kitchen.color.setHex(0x445566)
    applyHomeAppearance(layout, {})
    expect(layout.zoneMaterials.kitchen.color.getHexString()).toBe('445566')
  })
})

describe('per-room lighting and time-of-day', () => {
  it('scales each room zone by its own lighting factor', () => {
    const layout = fakeLayout()
    applyHomeAppearance(layout, { lightingPreset: 'warm', roomLighting: { living: 'off', bedroom: 'bright' } })
    expect(layout.zoneMaterials.living.emissiveIntensity).toBe(0)
    expect(layout.zoneMaterials.bedroom.emissiveIntensity).toBeGreaterThan(0.06)
    // Rooms without an override keep the neutral factor.
    expect(layout.zoneMaterials.kitchen.emissiveIntensity).toBeCloseTo(0.06, 6)
  })

  it('maps day phases to readable lighting presets', () => {
    expect(lightingForTimeOfDay('day')).toBe('bright')
    expect(lightingForTimeOfDay('dusk')).toBe('warm')
    expect(lightingForTimeOfDay('night')).toBe('romantic')
  })
})
