/**
 * Footstep surfaces for the Lane (Pack 4, F4.2/F4.3).
 *
 * Pure position→surface classification shared by footstep dust (WorldCanvas)
 * and footstep sounds (audio engine): the house interior is wood, the road
 * centre (|x| ≤ 4) is asphalt, everything else on the Lane is pavement.
 */

export type FootstepSurface = 'wood' | 'asphalt' | 'pavement'

export function surfaceAt(x: number, z: number): FootstepSurface {
  // House footprint in scene.ts: x -5..5, z 2..20.
  if (x >= -5 && x <= 5 && z >= 2 && z <= 20) return 'wood'
  if (Math.abs(x) <= 4) return 'asphalt'
  return 'pavement'
}

/** Dust tint per surface (pale wood dust, grey asphalt grit, pale pavement). */
export const SURFACE_DUST_COLOR: Record<FootstepSurface, number> = {
  wood: 0xd8c39a,
  asphalt: 0x9aa0ab,
  pavement: 0xcbb59a,
}
