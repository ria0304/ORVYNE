import { describe, expect, it } from 'vitest'
import { extractPhotoTags } from './photoMatchMath'

function image(width: number, height: number, paint: (x: number, y: number) => [number, number, number]) {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4
      const [r, g, b] = paint(x, y)
      data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = 255
    }
  }
  return { data, width, height }
}

describe('on-device photo tags (R2 D7)', () => {
  it('extracts dominant colours, bands and luminance shares', () => {
    // Top third coral, middle cream, bottom navy.
    const img = image(12, 12, (_x, y) => y < 4 ? [255, 127, 107] : y < 8 ? [240, 230, 200] : [27, 42, 74])
    const tags = extractPhotoTags(img)
    expect(tags.bands.upper).toBe('#FF7F6B')
    expect(tags.bands.lower).toBe('#1B2A4A')
    expect(tags.colours).toHaveLength(3)
    expect(tags.colours[0].share).toBeGreaterThan(30)
    expect(tags.contrast).toBe('high')
    expect(tags.dark_share).toBeGreaterThan(20)
    expect(tags.mean_luminance).toBeGreaterThan(60)
  })

  it('handles a flat image as one colour with soft contrast', () => {
    const tags = extractPhotoTags(image(4, 4, () => [128, 128, 128]))
    expect(tags.colours).toEqual([{ hex: '#808080', share: 100 }])
    expect(tags.contrast).toBe('soft')
    expect(tags.bands.upper).toBe('#808080')
  })
})
