import { describe, expect, it } from 'vitest'
import { dominantColoursFromPixels, roomAtPoint } from './buildMath'

describe('mood-board colour extraction (Pack 6, local-only)', () => {
  it('buckets pixels and returns dominant hex colours first', () => {
    const px = new Uint8ClampedArray([
      255, 0, 0, 255, 254, 10, 10, 255, // reds
      0, 0, 255, 255, // blue
      0, 0, 255, 0, // transparent ignored
    ])
    const colours = dominantColoursFromPixels(px, 5)
    expect(colours[0]).toMatch(/^#f[0-9a-f]{5}$/i)
    expect(colours.length).toBe(2)
  })

  it('returns empty for empty input', () => {
    expect(dominantColoursFromPixels([])).toEqual([])
  })
})

describe('plan geometry', () => {
  const rooms = [
    { id: 'living', x: 0, z: 0, w: 10, d: 4 },
    { id: 'bed', x: 0, z: 4, w: 5, d: 4 },
  ]
  it('finds the containing room', () => {
    expect(roomAtPoint(rooms, 5, 2)).toBe('living')
    expect(roomAtPoint(rooms, 2, 6)).toBe('bed')
    expect(roomAtPoint(rooms, 8, 6)).toBeNull()
  })
})
