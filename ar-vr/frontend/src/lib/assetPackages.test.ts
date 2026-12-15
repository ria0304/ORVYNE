import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
// Validator lives in the CLI's shared module (ar-vr/scripts) — same rules
// the `npm run assets:check` command enforces.
// @ts-expect-error plain-JS module shared with the node CLI
import { classifyPackFiles, isLicenceFileName, packVerdict, parseGlb, validateGltf } from '../../../scripts/assetPackages.mjs'
import { RIG_JOINTS } from './avatarRig'
import {
  ASSET_MANIFEST, licensedPacks, loadPackModel, manifestHdriUrl, selectCharacterPack, shouldUseRealAssets,
  type AssetManifest, type LicensedPack,
} from './assetPackages'

const pack = (over: Partial<LicensedPack>): LicensedPack => ({
  pack: 'demo', licenceFile: 'LICENCE.txt', models: [], hdri: [], textures: [], ...over,
})

describe('manifest selection (C3 fallback paths)', () => {
  it('ships the empty procedural manifest by default', () => {
    expect(ASSET_MANIFEST.packs).toEqual([])
    expect(shouldUseRealAssets()).toBe(false)
    expect(manifestHdriUrl()).toBeNull()
  })

  it('excludes unlicensed packs defensively', () => {
    const manifest: AssetManifest = { packs: [pack({ licenceFile: null, hdri: ['sky.hdr'] })] }
    expect(licensedPacks(manifest)).toEqual([])
    expect(shouldUseRealAssets(manifest)).toBe(false)
    expect(manifestHdriUrl(manifest)).toBeNull()
  })

  it('selects HDRI/models only from licensed packs', () => {
    const manifest: AssetManifest = {
      packs: [
        pack({ pack: 'no-licence', licenceFile: null, hdri: ['bad.hdr'] }),
        pack({ pack: 'good', hdri: ['sky.hdr'], models: [{ file: 'hero.glb', triangles: 10, joints: 20 }] }),
      ],
    }
    expect(shouldUseRealAssets(manifest)).toBe(true)
    expect(manifestHdriUrl(manifest)).toBe('assets-incoming/good/sky.hdr')
  })

  it('selectCharacterPack requires a full shared rig from a licensed pack (R2 C3)', () => {
    const fullRig = [...RIG_JOINTS]
    const good: AssetManifest = { packs: [pack({ models: [{ file: 'hero.glb', triangles: 100, joints: 24, rig: fullRig }] })] }
    expect(selectCharacterPack(good)).toEqual({ pack: good.packs[0], file: 'hero.glb' })
    const partial: AssetManifest = { packs: [pack({ models: [{ file: 'hero.glb', triangles: 100, joints: 3, rig: ['hips'] }] })] }
    expect(selectCharacterPack(partial)).toBeNull()
    const unlicensed: AssetManifest = { packs: [pack({ licenceFile: null, models: [{ file: 'hero.glb', triangles: 1, joints: 9, rig: fullRig }] })] }
    expect(selectCharacterPack(unlicensed)).toBeNull()
    expect(selectCharacterPack()).toBeNull() // shipped manifest: procedural fallback
  })

  it('loadPackModel returns null for unlicensed packs without touching the loader', async () => {
    let calls = 0
    const loader = { loadAsync: async () => { calls++; return { scene: new THREE.Group() } } }
    expect(await loadPackModel(pack({ licenceFile: null }), 'hero.glb', loader)).toBeNull()
    expect(calls).toBe(0)
  })

  it('loadPackModel falls back to null when loading fails', async () => {
    const loader = { loadAsync: async () => { throw new Error('404') } }
    expect(await loadPackModel(pack({}), 'hero.glb', loader)).toBeNull()
  })

  it('loadPackModel returns the loaded scene on success', async () => {
    const scene = new THREE.Group()
    const loader = { loadAsync: async (url: string) => {
      expect(url).toBe('assets-incoming/demo/hero.glb')
      return { scene }
    } }
    expect(await loadPackModel(pack({}), 'hero.glb', loader)).toBe(scene)
  })
})

function minimalDoc(withRig: boolean) {
  return {
    asset: { version: '2.0' },
    scenes: [{ nodes: [0] }],
    nodes: withRig
      ? [{ name: 'Hips' }, { name: 'Spine' }, { name: 'Head' }, { name: 'LeftArm' }, { name: 'RightArm' }, { name: 'LeftUpLeg' }, { name: 'RightUpLeg' }]
      : [{ name: 'Body' }],
    skins: withRig ? [{ joints: [0, 1, 2, 3, 4, 5, 6] }] : [],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1 }] }],
    accessors: [{ count: 12 }, { count: 36 }],
    images: [{ mimeType: 'image/png' }],
  }
}

describe('glTF validator (shared with assets:check CLI)', () => {
  it('accepts a skinned model with the full shared rig', () => {
    const report = validateGltf(minimalDoc(true))
    expect(report.ok).toBe(true)
    expect(report.stats.triangles).toBe(12)
    expect(report.stats.rigFound).toEqual([...RIG_JOINTS])
  })

  it('rejects a skinned model missing rig joints', () => {
    const doc = minimalDoc(false)
    doc.skins = [{ joints: [0] }]
    const report = validateGltf(doc)
    expect(report.ok).toBe(false)
    expect(report.stats.rigMissing.length).toBeGreaterThan(0)
  })

  it('parses a GLB container and rejects junk', () => {
    const json = JSON.stringify(minimalDoc(true))
    const jsonBytes = new TextEncoder().encode(json)
    const padded = Math.ceil(jsonBytes.length / 4) * 4
    const buf = new ArrayBuffer(20 + padded)
    const view = new DataView(buf)
    view.setUint32(0, 0x46546c67, true) // 'glTF' little-endian
    view.setUint32(4, 2, true)
    view.setUint32(8, buf.byteLength, true)
    view.setUint32(12, padded, true)
    view.setUint32(16, 0x4e4f534a, true) // 'JSON'
    new Uint8Array(buf, 20).set(jsonBytes)
    const parsed = parseGlb(new Uint8Array(buf))
    expect(parsed.error).toBeUndefined()
    expect(validateGltf(parsed.doc).ok).toBe(true)
    expect(parseGlb(new Uint8Array([1, 2, 3])).error).toBeTruthy()
  })

  it('classifies pack files and licence names', () => {
    expect(isLicenceFileName('LICENCE.txt')).toBe(true)
    expect(isLicenceFileName('license')).toBe(true)
    expect(isLicenceFileName('LICENCE.txt.bak')).toBe(false)
    expect(isLicenceFileName('hero.glb')).toBe(false)
    const kinds = classifyPackFiles(['a.glb', 'b.gltf', 'sky.hdr', 'tex.png', 'readme.txt'])
    expect(kinds.glb).toEqual(['a.glb'])
    expect(kinds.hdri).toEqual(['sky.hdr'])
    expect(kinds.textures).toEqual(['tex.png'])
  })

  it('verdicts: licence gate beats validity', () => {
    expect(packVerdict({ hasLicence: false, models: [{ ok: true }] })).toBe('missing-licence')
    expect(packVerdict({ hasLicence: true, models: [{ ok: false }] })).toBe('invalid')
    expect(packVerdict({ hasLicence: true, models: [{ ok: true }] })).toBe('ok')
  })
})
