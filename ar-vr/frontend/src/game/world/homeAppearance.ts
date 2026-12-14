import type * as THREE from 'three'

/**
 * House appearance application (extracted from WorldCanvas, Priority 7):
 * zone wall paint, floor style colour and lighting presets applied to the
 * live house layout. Works for the player's own home and for a visited
 * host's saved home alike — the caller supplies whichever build is shown.
 * Purely material/light mutation; no scene construction.
 */

export interface HomeAppearanceLayout {
  zoneMaterials: Record<'living' | 'bedroom' | 'kitchen' | 'bath', THREE.MeshStandardMaterial>
  floorMaterial: THREE.MeshStandardMaterial
  houseLights: { hemi: THREE.HemisphereLight; mirror: THREE.PointLight }
}

export interface HomeAppearance {
  wallPaint?: Record<string, string>
  floorStyle?: string
  lightingPreset?: string
}

export const FLOOR_COLORS: Record<string, number> = {
  wood: 0x54402f, tile: 0x8a939e, carpet: 0x6e3c34,
}

export const LIGHTING_PRESETS: Record<string, {
  hemi: number; hemiColor: number; mirror: number; mirrorColor: number
}> = {
  warm: { hemi: 0.95, hemiColor: 0xcfe0f2, mirror: 10, mirrorColor: 0xffc98a },
  bright: { hemi: 1.3, hemiColor: 0xffffff, mirror: 14, mirrorColor: 0xfff6e0 },
  romantic: { hemi: 0.65, hemiColor: 0xffc98a, mirror: 7, mirrorColor: 0xff9db0 },
  studio: { hemi: 1.15, hemiColor: 0xe8f0ff, mirror: 13, mirrorColor: 0xffffff },
}

/** Apply paint/floor/lighting to a built house layout (unknown values are
 * ignored rather than throwing — a host's exotic preset must never break
 * the visitor's render loop). */
export function applyHomeAppearance(layout: HomeAppearanceLayout, appearance: HomeAppearance): void {
  const zones = layout.zoneMaterials
  const paint = (key: keyof typeof zones, color: string | undefined) => {
    if (color && zones[key]) zones[key].color.set(color)
  }
  paint('living', appearance.wallPaint?.living)
  paint('bedroom', appearance.wallPaint?.bedroom)
  paint('kitchen', appearance.wallPaint?.kitchen)
  paint('bath', appearance.wallPaint?.bath)
  const floorStyle = appearance.floorStyle ?? ''
  if (FLOOR_COLORS[floorStyle] !== undefined) {
    layout.floorMaterial.color.setHex(FLOOR_COLORS[floorStyle])
  }
  const preset = LIGHTING_PRESETS[appearance.lightingPreset ?? 'warm'] ?? LIGHTING_PRESETS.warm
  layout.houseLights.hemi.intensity = preset.hemi
  layout.houseLights.hemi.color.setHex(preset.hemiColor)
  layout.houseLights.mirror.intensity = preset.mirror
  layout.houseLights.mirror.color.setHex(preset.mirrorColor)
}
