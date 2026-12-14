import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { applyHomeAppearance, type HomeAppearanceLayout } from './homeAppearance'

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
