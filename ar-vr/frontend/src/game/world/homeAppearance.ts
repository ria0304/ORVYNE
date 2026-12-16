import * as THREE from 'three'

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

const FLOOR_FINISH: Record<string, { roughness: number; metalness: number }> = {
  wood: { roughness: 0.68, metalness: 0.02 },
  tile: { roughness: 0.3, metalness: 0.04 },
  carpet: { roughness: 0.98, metalness: 0 },
}

const floorTextures = new Map<string, THREE.DataTexture>()

/** Small deterministic tiling detail keeps home finishes readable without external assets. */
function floorTexture(style: string): THREE.DataTexture {
  const cached = floorTextures.get(style)
  if (cached) return cached
  const size = 64
  const pixels = new Uint8Array(size * size * 4)
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    let value: number
    if (style === 'tile') {
      value = x % 32 < 2 || y % 32 < 2 ? 142 : 224 + ((x * 13 + y * 7) % 18)
    } else if (style === 'carpet') {
      value = 206 + ((x * 17 + y * 29 + x * y) % 35) - 17
    } else {
      const seam = y % 32 === 0 || (x % 32 === 0 && Math.floor(y / 32) % 2 === 0)
      value = seam ? 128 : 204 + Math.round(Math.sin(x * 1.7 + y * 0.13) * 18)
    }
    const i = (y * size + x) * 4
    pixels[i] = pixels[i + 1] = pixels[i + 2] = value
    pixels[i + 3] = 255
  }
  const texture = new THREE.DataTexture(pixels, size, size, THREE.RGBAFormat)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping
  texture.repeat.set(style === 'wood' ? 2 : 3, 4)
  texture.needsUpdate = true
  floorTextures.set(style, texture)
  return texture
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
    layout.floorMaterial.map = floorTexture(floorStyle)
    layout.floorMaterial.roughness = FLOOR_FINISH[floorStyle].roughness
    layout.floorMaterial.metalness = FLOOR_FINISH[floorStyle].metalness
    layout.floorMaterial.needsUpdate = true
  }
  const preset = LIGHTING_PRESETS[appearance.lightingPreset ?? 'warm'] ?? LIGHTING_PRESETS.warm
  layout.houseLights.hemi.intensity = preset.hemi
  layout.houseLights.hemi.color.setHex(preset.hemiColor)
  layout.houseLights.mirror.intensity = preset.mirror
  layout.houseLights.mirror.color.setHex(preset.mirrorColor)
}
