/**
 * 3D-side palette tokens (Pack 2, F2.1).
 *
 * Single source for colours used by procedural world building. Values mirror
 * the CSS tokens in `styles/tokens.css` exactly (guarded by palette.test.ts)
 * and the one-page bible in `report/ar-vr/ART_DIRECTION.md`. New world code imports
 * from here instead of scattering hex literals.
 */

export const PALETTE_HEX = {
  void: '#06070a',
  obsidian: '#0a0b10',
  charcoal: '#11131a',
  elevated: '#161922',
  gold: '#d8b98a',
  goldBright: '#f0d9b5',
  ivory: '#f4efe7',
  muted: '#a6a7b0',
  wya: '#7fbfa8',
  tryon: '#e0a86a',
  velaris: '#b49ae0',
  luna: '#e08aa8',
  success: '#86c8a8',
  warn: '#e0b06a',
  danger: '#e2908f',
} as const

export type PaletteKey = keyof typeof PALETTE_HEX

const hexToInt = (hex: string): number => Number.parseInt(hex.slice(1), 16)

/** Numeric (0xRRGGBB) forms for Three.js colour/material args. */
export const PALETTE: Record<PaletteKey, number> = Object.fromEntries(
  Object.entries(PALETTE_HEX).map(([key, hex]) => [key, hexToInt(hex)]),
) as Record<PaletteKey, number>

/** Domain accent for a game service (WYA/TryOn/VELARIS/Luna), else gold. */
export function accentFor(service: string): number {
  switch (service.toLowerCase()) {
    case 'wya':
    case 'wardrobe':
      return PALETTE.wya
    case 'tryon':
    case 'fitting':
      return PALETTE.tryon
    case 'velaris':
    case 'jewellery':
    case 'jewelry':
      return PALETTE.velaris
    case 'luna':
      return PALETTE.luna
    default:
      return PALETTE.gold
  }
}
