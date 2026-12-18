import * as THREE from 'three'
import { RIG_JOINTS } from './avatarRig'
import manifestData from './assetPackManifest.json'

/**
 * Real-asset pack loading (Pack 2b / C3): the checker script
 * (`npm run assets:check`) writes `assetPackManifest.json` containing ONLY
 * packs that passed licence + glTF validation. This module re-checks the
 * licence gate defensively and loads models through the same GLTFLoader
 * the avatar/furniture paths already use. With the shipped empty manifest
 * every entry point returns the procedural fallback — zero behaviour change
 * until the owner drops licensed packs into `ar-vr/assets_incoming/`.
 */

export interface LicensedPackModel {
  file: string
  triangles: number
  joints: number
  /** Shared-rig joints the checker found in this model's skins. */
  rig?: string[]
}

export interface LicensedPack {
  pack: string
  licenceFile: string | null
  models: LicensedPackModel[]
  hdri: string[]
  textures: string[]
}

/** Public-domain pack: no licence file needed, CC0 dedication recorded by name. */
export interface Cc0Pack {
  pack: string
  licence: string
  models: LicensedPackModel[]
}

export type AssetPack = LicensedPack | Cc0Pack

export interface AssetManifest {
  generatedBy?: string
  packs: AssetPack[]
}

function isLicensedPack(pack: AssetPack): pack is LicensedPack {
  return 'licenceFile' in pack && Boolean(pack.licenceFile)
}

function isCc0Pack(pack: AssetPack): pack is Cc0Pack {
  return !('licenceFile' in pack) || !pack.licenceFile
}

export const ASSET_MANIFEST: AssetManifest = manifestData as AssetManifest

/** Base path the owner mirrors validated packs under (frontend/public). */
export const PACK_BASE_URL = 'assets-incoming'

/** Packs allowed to ship: licence file present (checker enforces; re-checked). */
export function licensedPacks(manifest: AssetManifest = ASSET_MANIFEST): LicensedPack[] {
  return (manifest.packs ?? []).filter(isLicensedPack)
}

/** CC0-licensed packs (no licence file needed, public domain). */
export function cc0Packs(manifest: AssetManifest = ASSET_MANIFEST): Cc0Pack[] {
  return (manifest.packs ?? []).filter(isCc0Pack)
}

/** Whether any real assets (licensed or CC0) are present. */
export function shouldUseRealAssets(manifest: AssetManifest = ASSET_MANIFEST): boolean {
  return licensedPacks(manifest).some(pack => pack.models.length > 0 || pack.hdri.length > 0)
    || cc0Packs(manifest).some(pack => pack.models.length > 0)
}

export function packAssetUrl(pack: { pack: string }, file: string): string {
  return `${PACK_BASE_URL}/${pack.pack}/${file}`
}

/**
 * First licensed character model whose skeleton covers the shared rig
 * (avatarRig.RIG_JOINTS), or null. The checker records found joints per
 * model; characters without a full rig never auto-apply — the procedural
 * avatar stays in charge.
 */
export function selectCharacterPack(manifest: AssetManifest = ASSET_MANIFEST): { pack: LicensedPack; file: string } | null {
  for (const pack of licensedPacks(manifest)) {
    for (const model of pack.models) {
      const rig = new Set(model.rig ?? [])
      if (RIG_JOINTS.every(joint => rig.has(joint))) return { pack, file: model.file }
    }
  }
  return null
}

/** First licensed HDRI file URL, or null (procedural sky stays in charge). */
export function manifestHdriUrl(manifest: AssetManifest = ASSET_MANIFEST): string | null {
  for (const pack of licensedPacks(manifest)) {
    if (pack.hdri.length > 0) return packAssetUrl(pack, pack.hdri[0])
  }
  return null
}

export interface PackModelLoader {
  loadAsync: (url: string) => Promise<{ scene: THREE.Object3D }>
}

/**
 * Load one licensed model; resolves null on ANY failure (missing file,
 * bad glTF, loader error) so callers fall back to procedural art. The
 * loader is injectable for tests; production uses GLTFLoader.
 */
export async function loadPackModel(
  pack: LicensedPack,
  file: string,
  loader?: PackModelLoader,
): Promise<THREE.Object3D | null> {
  if (!pack.licenceFile) return null
  try {
    const active = loader ?? new (await import('three/examples/jsm/loaders/GLTFLoader.js')).GLTFLoader()
    const gltf = await active.loadAsync(packAssetUrl(pack, file))
    return gltf.scene
  } catch {
    return null
  }
}
