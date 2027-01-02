import { describe, expect, it } from 'vitest'
import { creationSceneToFurniture } from './creatorApi'

describe('creationSceneToFurniture (Priority 6: ownership → home)', () => {
  it('maps known furniture assets to placed home pieces with colour and yaw', () => {
    const items = creationSceneToFurniture({
      objects: [
        { asset_id: 'furniture.sofa', position: { x: 2.5, z: 1.5 }, rotation: { y: Math.PI / 2 }, color: '#223344' },
        { asset_id: 'decor.floor-lamp', position: { x: 4, z: 3 }, rotation: { y: 0 } },
        { asset_id: 'furniture.desk', position: { x: 8, z: 6 }, rotation: { y: Math.PI } },
      ],
    }, 'creation-abcdef123456')
    expect(items).toHaveLength(3)
    expect(items[0]).toMatchObject({ kind: 'sofa', x: 2.5, z: 1.5, rotation: 90, color: '#223344' })
    expect(items[1].kind).toBe('lamp')
    expect(items[2]).toMatchObject({ kind: 'desk', rotation: 180 })
    // ids are stable + unique per creation
    expect(new Set(items.map(i => i.id)).size).toBe(3)
  })

  it('clamps authored positions into the 10x8 plan', () => {
    const items = creationSceneToFurniture({
      objects: [{ asset_id: 'table.round', position: { x: 40, z: -9 } }],
    }, 'c1')
    expect(items[0].x).toBeLessThanOrEqual(9.7)
    expect(items[0].z).toBeGreaterThanOrEqual(0.3)
  })

  it('skips assets with no home equivalent instead of inventing pieces', () => {
    const items = creationSceneToFurniture({
      objects: [
        { asset_id: 'vehicle.rocket', position: { x: 1, z: 1 } },
        { asset_id: 'character.knight', position: { x: 2, z: 2 } },
      ],
    }, 'c2')
    expect(items).toEqual([])
  })

  it('tolerates missing/empty scene data', () => {
    expect(creationSceneToFurniture(undefined, 'c3')).toEqual([])
    expect(creationSceneToFurniture(null, 'c3')).toEqual([])
    expect(creationSceneToFurniture({}, 'c3')).toEqual([])
  })
})
