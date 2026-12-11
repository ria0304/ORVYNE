import { describe, expect, it } from 'vitest'
import {
  LruAssetCache, assetKey, chunkPriority, distance, isInFrustum, selectLod, visibleItems,
  type StreamableItem,
} from './worldStreaming'

const item = (id: string, x: number, z: number, priority = 0): StreamableItem => ({
  id,
  bounds: { center: { x, y: 0, z }, radius: 1 },
  lodDistances: [5, 20, 60],
  priority,
})

describe('LOD and culling', () => {
  it('measures distance', () => {
    expect(distance({ x: 0, y: 0, z: 0 }, { x: 3, y: 4, z: 0 })).toBe(5)
  })

  it('selects coarser LODs farther away', () => {
    const camera = { x: 0, y: 0, z: 0 }
    expect(selectLod(item('near', 2, 0), camera)).toBe(0)
    expect(selectLod(item('mid', 10, 0), camera)).toBe(1)
    expect(selectLod(item('far', 100, 0), camera)).toBe(2)
  })

  it('keeps items in front of the camera and culls items behind it', () => {
    const camera = { position: { x: 0, y: 0, z: 0 }, forward: { x: 0, y: 0, z: -1 }, fov: 70, near: 0.1, far: 200 }
    expect(isInFrustum({ center: { x: 0, y: 0, z: -10 }, radius: 1 }, camera)).toBe(true)
    expect(isInFrustum({ center: { x: 0, y: 0, z: 10 }, radius: 1 }, camera)).toBe(false)
    expect(isInFrustum({ center: { x: 0, y: 0, z: -500 }, radius: 1 }, camera)).toBe(false)
  })

  it('returns visible items sorted by distance with LODs', () => {
    const camera = { position: { x: 0, y: 0, z: 0 }, forward: { x: 0, y: 0, z: -1 }, fov: 80, near: 0.1, far: 100 }
    const visible = visibleItems([item('a', 0, -20), item('b', 0, -5), item('c', 0, 20)], camera)
    expect(visible.map(entry => entry.id)).toEqual(['b', 'a'])
  })
})

describe('streaming priorities', () => {
  it('prefetches nearest chunks first and honours priority', () => {
    const chunks = [
      { id: 'far', center: { x: 0, y: 0, z: 100 }, radius: 10 },
      { id: 'near', center: { x: 0, y: 0, z: 5 }, radius: 10 },
      { id: 'boosted', center: { x: 0, y: 0, z: 40 }, radius: 10, priority: 10 },
    ]
    expect(chunkPriority(chunks, { x: 0, y: 0, z: 0 }, 2).map(chunk => chunk.id)).toEqual(['boosted', 'near'])
  })
})

describe('bounded asset cache', () => {
  it('evicts least recently used entries to stay within its budget', () => {
    const cache = new LruAssetCache<string>(10)
    cache.set('a', 'A', 4)
    cache.set('b', 'B', 4)
    expect(cache.get('a')).toBe('A')
    cache.set('c', 'C', 4)
    expect(cache.get('b')).toBeUndefined()
    expect(cache.get('a')).toBe('A')
    expect(cache.get('c')).toBe('C')
    expect(cache.bytes).toBeLessThanOrEqual(10)
  })

  it('refuses entries larger than the whole budget', () => {
    const cache = new LruAssetCache<string>(5)
    cache.set('huge', 'H', 6)
    expect(cache.size).toBe(0)
  })

  it('builds stable asset keys', () => {
    expect(assetKey('sofa-modern', 2)).toBe('sofa-modern:lod2')
    expect(assetKey('sofa-modern', -1)).toBe('sofa-modern:lod0')
  })
})
