/**
 * On-device photo colour extraction (R2 D7): quantise a downscaled bitmap
 * into dominant colours, horizontal bands and luminance stats — all in the
 * browser. Only these tags are sent to the matcher; the photo itself never
 * leaves the device. Pure + unit-tested on synthetic pixels.
 */

export interface PhotoColourTag { hex: string; share: number }

export interface PhotoTags {
  colours: PhotoColourTag[]
  bands: { upper: string | null; middle: string | null; lower: string | null }
  contrast: string
  dark_share: number
  pale_share: number
  mean_luminance: number
}

interface Bucket { r: number; g: number; b: number; n: number }

function dominant(pixels: ArrayLike<number>, region: (x: number, y: number) => boolean, width: number, height: number): string | null {
  const buckets = new Map<number, Bucket>()
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (!region(x, y)) continue
      const i = (y * width + x) * 4
      const a = pixels[i + 3]
      if (a !== undefined && a < 128) continue
      const r = pixels[i] ?? 0, g = pixels[i + 1] ?? 0, b = pixels[i + 2] ?? 0
      const key = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5)
      const bucket = buckets.get(key) ?? { r: 0, g: 0, b: 0, n: 0 }
      bucket.r += r; bucket.g += g; bucket.b += b; bucket.n++
      buckets.set(key, bucket)
    }
  }
  let best: Bucket | null = null
  for (const bucket of buckets.values()) if (!best || bucket.n > best.n) best = bucket
  return best ? toHex(best.r / best.n, best.g / best.n, best.b / best.n) : null
}

function toHex(r: number, g: number, b: number): string {
  const part = (v: number) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0').toUpperCase()
  return `#${part(r)}${part(g)}${part(b)}`
}

export function extractPhotoTags(pixels: { data: ArrayLike<number>; width: number; height: number }): PhotoTags {
  const { data, width, height } = pixels
  const buckets = new Map<number, Bucket>()
  let total = 0
  let lumSum = 0, dark = 0, pale = 0, lumMin = 255, lumMax = 0
  for (let i = 0; i + 3 < data.length; i += 4) {
    const a = data[i + 3]
    if (a !== undefined && a < 128) continue
    const r = data[i] ?? 0, g = data[i + 1] ?? 0, b = data[i + 2] ?? 0
    const key = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5)
    const bucket = buckets.get(key) ?? { r: 0, g: 0, b: 0, n: 0 }
    bucket.r += r; bucket.g += g; bucket.b += b; bucket.n++
    buckets.set(key, bucket)
    total++
    const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    lumSum += lum
    if (lum < 60) dark++
    if (lum > 200) pale++
    if (lum < lumMin) lumMin = lum
    if (lum > lumMax) lumMax = lum
  }
  const colours: PhotoColourTag[] = [...buckets.values()]
    .sort((a, b) => b.n - a.n)
    .slice(0, 6)
    .map(bucket => ({
      hex: toHex(bucket.r / bucket.n, bucket.g / bucket.n, bucket.b / bucket.n),
      share: total > 0 ? Math.round((bucket.n / total) * 1000) / 10 : 0,
    }))
  const third = Math.max(1, Math.floor(height / 3))
  return {
    colours,
    bands: {
      upper: dominant(data, (_x, y) => y < third, width, height),
      middle: dominant(data, (_x, y) => y >= third && y < 2 * third, width, height),
      lower: dominant(data, (_x, y) => y >= 2 * third, width, height),
    },
    contrast: lumMax - lumMin > 140 ? 'high' : 'soft',
    dark_share: total > 0 ? Math.round((dark / total) * 1000) / 10 : 0,
    pale_share: total > 0 ? Math.round((pale / total) * 1000) / 10 : 0,
    mean_luminance: total > 0 ? Math.round(lumSum / total) : 128,
  }
}
