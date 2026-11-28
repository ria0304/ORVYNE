import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import {
  STATION_DEFINITIONS,
  createFurniture,
  nearestStation,
  stationForFurniture,
  type FurnitureType,
} from './furniture'

function furniture(type: FurnitureType, x: number, z: number) {
  return createFurniture(type, [x, 1, z])
}

describe('station furniture mapping', () => {
  it('maps the three station furniture types to their labels', () => {
    expect(stationForFurniture(furniture('wardrobe', 0, 0))).toEqual(STATION_DEFINITIONS.wardrobe)
    expect(stationForFurniture(furniture('fitting-room', 0, 0))).toEqual(STATION_DEFINITIONS['fitting-room'])
    expect(stationForFurniture(furniture('display case', 0, 0))).toEqual(STATION_DEFINITIONS['display case'])
  })

  it('does not treat ordinary furniture as a station', () => {
    expect(stationForFurniture(furniture('lamp', 0, 0))).toBeNull()
    expect(stationForFurniture(furniture('sofa', 0, 0))).toBeNull()
  })
})

describe('nearestStation', () => {
  it('finds the closest station within the interaction range', () => {
    const items = [
      furniture('wardrobe', 0, 0),
      furniture('fitting-room', 8, 0),
      furniture('display case', 0, 8),
    ]
    const target = nearestStation(new THREE.Vector3(2, 1, 0), items)
    expect(target?.station).toEqual(STATION_DEFINITIONS.wardrobe)
    expect(target?.distance).toBeCloseTo(2)
  })

  it('ignores non-station furniture while choosing a station', () => {
    const lamp = furniture('lamp', 0.25, 0)
    const wardrobe = furniture('wardrobe', 2, 0)
    const target = nearestStation(new THREE.Vector3(0, 1, 0), [lamp, wardrobe])
    expect(target?.item.id).toBe(wardrobe.id)
    expect(target?.station.kind).toBe('wardrobe')
  })

  it('returns null outside the interaction range', () => {
    const target = nearestStation(new THREE.Vector3(3.1, 1, 0), [furniture('wardrobe', 0, 0)])
    expect(target).toBeNull()
  })
})
