/**
 * Smart Mirror math (Pack 5, F5.2): hue placement for the harmony wheel and
 * the same colour-family cohesion the backend judge uses, so the mirror's
 * preview matches the scored breakdown. Pure + unit-tested.
 */
import type { LookItem } from '../state/types'

export function hueOf(color: string | undefined): number {
  const hex = (color ?? '').trim().replace('#', '')
  if (!/^[0-9a-f]{6}$/i.test(hex)) return 999 // greys/unknowns sort last
  const r = parseInt(hex.slice(0, 2), 16) / 255
  const g = parseInt(hex.slice(2, 4), 16) / 255
  const b = parseInt(hex.slice(4, 6), 16) / 255
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const delta = max - min
  if (delta < 0.12) return 999
  let hue: number
  if (max === r) hue = ((g - b) / delta) % 6
  else if (max === g) hue = (b - r) / delta + 2
  else hue = (r - g) / delta + 4
  hue *= 60
  return hue < 0 ? hue + 360 : hue
}

export interface WheelPoint {
  x: number
  y: number
  color: string
  label: string
}

/** Place look colours around a wheel (centre 0,0, radius 1) by hue. */
export function wheelPoints(items: LookItem[], radius = 1): WheelPoint[] {
  return items.map((item, index) => {
    const hue = hueOf(item.color)
    const angle = ((hue === 999 ? index * 47 : hue) * Math.PI) / 180
    return {
      x: Math.sin(angle) * radius,
      y: -Math.cos(angle) * radius,
      color: item.color || '#888888',
      label: item.name || item.slot,
    }
  })
}

function rgbOf(color: string | undefined): [number, number, number] | null {
  const hex = (color ?? '').trim().replace('#', '')
  if (!/^[0-9a-f]{6}$/i.test(hex)) return null
  return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16)]
}

/** Distance (RGB Euclidean, 0–441) under which an item counts as "in palette". */
export const PALETTE_MATCH_DISTANCE = 110

/** True when `color` sits close to any hex in the season palette (R2 D1). */
export function itemMatchesPalette(color: string | undefined, palette: readonly string[]): boolean {
  const rgb = rgbOf(color)
  if (!rgb || palette.length === 0) return false
  for (const entry of palette) {
    const target = rgbOf(entry)
    if (!target) continue
    const d = Math.hypot(rgb[0] - target[0], rgb[1] - target[1], rgb[2] - target[2])
    if (d <= PALETTE_MATCH_DISTANCE) return true
  }
  return false
}

/** % of look items whose colour sits in the saved season palette (0–100). */
export function paletteMatchPercent(items: LookItem[], palette: readonly string[]): number {
  const coloured = items.filter(item => rgbOf(item.color))
  if (coloured.length === 0 || palette.length === 0) return 0
  const hits = coloured.filter(item => itemMatchesPalette(item.color, palette)).length
  return Math.round((hits / coloured.length) * 100)
}

/** Colour-family cohesion %, mirroring game_scoring's harmony families. */
export function harmonyPercent(items: LookItem[]): number {
  const families = new Set(items.map(i => (i.color || '').trim().toLowerCase()))
  families.delete('')
  if (families.size <= 2) return 92
  if (families.size === 3) return 74
  if (families.size === 4) return 58
  return 40
}
