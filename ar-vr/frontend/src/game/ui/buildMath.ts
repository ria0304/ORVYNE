/**
 * Pure helpers for the home-build panel (Pack 6): dominant-colour extraction
 * from mood-board images (local-only, in-browser) and plan geometry.
 * Pixels are processed locally — images are never uploaded for colour
 * extraction; only the resulting hex palette goes to the gateway proposal.
 */

export interface Rgb { r: number; g: number; b: number }

const toHex = ({ r, g, b }: Rgb): string =>
  `#${[r, g, b].map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')}`

/**
 * Bucket-averaged dominant colours from raw RGBA pixels.
 * Returns up to `count` hex colours, most populous buckets first.
 */
export function dominantColoursFromPixels(
  data: ArrayLike<number>,
  count = 5,
): string[] {
  if (!data || data.length < 4) return []
  const buckets = new Map<string, { total: Rgb; n: number }>()
  for (let i = 0; i + 3 < data.length; i += 4) {
    const r = data[i]; const g = data[i + 1]; const b = data[i + 2]
    const a = data[i + 3]
    if (a < 128) continue
    const key = `${r >> 5},${g >> 5},${b >> 5}`
    const bucket = buckets.get(key) ?? { total: { r: 0, g: 0, b: 0 }, n: 0 }
    bucket.total.r += r; bucket.total.g += g; bucket.total.b += b; bucket.n++
    buckets.set(key, bucket)
  }
  return [...buckets.values()]
    .sort((a, b) => b.n - a.n)
    .slice(0, count)
    .map(bucket => toHex({
      r: bucket.total.r / bucket.n,
      g: bucket.total.g / bucket.n,
      b: bucket.total.b / bucket.n,
    }))
}

/** Extract dominant colours from an image file via canvas (local-only). */
export async function extractImageColours(file: File, count = 5): Promise<string[]> {
  if (typeof document === 'undefined') return []
  const url = URL.createObjectURL(file)
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => reject(new Error('That image could not be read.'))
      img.src = url
    })
    const canvas = document.createElement('canvas')
    canvas.width = 24
    canvas.height = 24
    const ctx = canvas.getContext('2d')
    if (!ctx) return []
    ctx.drawImage(image, 0, 0, 24, 24)
    const pixels = ctx.getImageData(0, 0, 24, 24).data
    return dominantColoursFromPixels(pixels, count)
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Which plan room (if any) contains a plan point. */
export function roomAtPoint(
  rooms: { id: string; x: number; z: number; w: number; d: number }[],
  px: number, pz: number,
): string | null {
  const room = rooms.find(r => px >= r.x && px < r.x + r.w && pz >= r.z && pz < r.z + r.d)
  return room?.id ?? null
}

/** Furniture catalogue defaults (kind → colour) shared by panel + world. */
export const FURNITURE_CATALOGUE: { kind: string; label: string; color: string }[] = [
  { kind: 'sofa', label: 'Sofa', color: '#a67a5a' },
  { kind: 'table', label: 'Table', color: '#8f6448' },
  { kind: 'chair', label: 'Chair', color: '#c59b72' },
  { kind: 'lamp', label: 'Lamp', color: '#ffd79b' },
  { kind: 'plant', label: 'Plant', color: '#4f8a68' },
  { kind: 'frame', label: 'Frame', color: '#d8b98a' },
  { kind: 'desk', label: 'Desk', color: '#6e4e66' },
  { kind: 'shelf', label: 'Shelf', color: '#5a4133' },
  { kind: 'rug', label: 'Rug', color: '#6e3c34' },
  { kind: 'wardrobe', label: 'Wardrobe', color: '#5a4133' },
]

export const ZONE_LABELS: Record<string, string> = {
  living: 'Living room',
  bedroom: 'Bedroom',
  kitchen: 'Kitchen',
  bath: 'Bathroom',
}

export const PAINT_SWATCHES = ['#5b4c63', '#4a4157', '#33524f', '#7fb4a8', '#7a1f2b', '#d8b98a', '#e9dcc6', '#2e4057']
