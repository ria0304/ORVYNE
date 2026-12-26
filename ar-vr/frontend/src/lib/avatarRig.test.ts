import * as THREE from 'three'
import { describe, expect, it, vi } from 'vitest'

// A fake GLTFLoader that returns a synthetic scene per URL, so the GLB path runs without a network or a file.
const scenes = vi.hoisted(() => ({ byUrl: new Map<string, () => unknown>() }))
vi.mock('three/examples/jsm/loaders/GLTFLoader.js', () => ({
  GLTFLoader: class {
    load(url: string, ok: (gltf: unknown) => void, _p: unknown, fail: (e: unknown) => void) {
      const make = scenes.byUrl.get(url)
      if (!make) { fail(new Error('404')); return }
      setTimeout(() => ok({ scene: make() }), 0)
    }
  },
}))

import { createAvatar } from './avatar'
import { fitGlbToHeight, isSafeGlbUrl, normaliseBoneName, verifyRig, RIG_JOINTS } from './avatarRig'
import { normalizeAvatarModel } from './avatarModel'
import { avatarOutfitPieces, type AvatarOutfitItem } from './avatarOutfit'

const props = { type: 'human' as const, primary: 0x112233, secondary: 0x445566 }
const flush = () => new Promise(resolve => setTimeout(resolve, 10))

function skinnedHumanoid(names: Partial<Record<string, string>> = {}, omit: string[] = []): THREE.Group {
  const n = (key: string, fallback: string) => names[key] ?? fallback
  const make = (key: string, fallback: string, y: number) => { const b = new THREE.Bone(); b.name = n(key, fallback); b.position.y = y; return b }
  const hips = make('hips', 'mixamorig:Hips', 1)
  const spine = make('spine', 'mixamorig:Spine', 0.2)
  const head = make('head', 'mixamorig:Head', 0.6)
  const armL = make('armL', 'mixamorig:LeftArm', 0.3)
  const armR = make('armR', 'mixamorig:RightArm', 0.3)
  const legL = make('legL', 'mixamorig:LeftUpLeg', -0.1)
  const legR = make('legR', 'mixamorig:RightUpLeg', -0.1)
  hips.add(spine, legL, legR); spine.add(head, armL, armR)
  const all = [hips, spine, head, armL, armR, legL, legR].filter(b => !omit.includes(b.name))
  const geometry = new THREE.BoxGeometry(1, 2, 1); geometry.translate(0, 1, 0)
  const count = geometry.attributes.position.count
  geometry.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(new Array(count * 4).fill(0), 4))
  geometry.setAttribute('skinWeight', new THREE.Float32BufferAttribute(Array.from({ length: count * 4 }, (_, i) => (i % 4 === 0 ? 1 : 0)), 4))
  const mesh = new THREE.SkinnedMesh(geometry, new THREE.MeshStandardMaterial())
  mesh.add(hips)
  mesh.bind(new THREE.Skeleton(all))
  const root = new THREE.Group(); root.add(mesh)
  if (omit.length) for (const bone of [...omit]) root.getObjectByName(bone)?.removeFromParent()
  return root
}

describe('rig verification (2.3)', () => {
  it('normalises bone names from common GLB exporters', () => {
    expect(normaliseBoneName('mixamorig:LeftArm')).toBe('leftarm')
    expect(normaliseBoneName('Armature|Spine_1')).toBe('spine1')
  })

  it('verifies the built-in avatar has every joint', () => {
    const avatar = createAvatar(props, [])
    const report = verifyRig(avatar.mesh)
    expect(report.ok).toBe(true)
    expect(report.kind).toBe('parametric')
    for (const joint of RIG_JOINTS) expect(report.joints[joint]).toBeDefined()
    expect(avatar.rigStatus()).toMatchObject({ source: 'parametric', ok: true })
  })

  it('accepts a Mixamo-style skinned skeleton and rejects one missing a limb', () => {
    const ok = verifyRig(skinnedHumanoid())
    expect(ok.ok).toBe(true)
    expect(ok.kind).toBe('skinned')
    const bad = skinnedHumanoid({}, ['mixamorig:LeftArm'])
    const report = verifyRig(bad)
    expect(report.ok).toBe(false)
    expect(report.missing).toContain('armL')
    expect(report.reason).toMatch(/armL/)
  })

  it('rejects a mesh that has no skeleton at all', () => {
    const plain = new THREE.Group(); plain.add(new THREE.Mesh(new THREE.BoxGeometry(1, 2, 1)))
    const report = verifyRig(plain)
    expect(report.ok).toBe(false)
    expect(report.reason).toMatch(/no skeleton/)
  })

  it('only allows safe GLB URLs', () => {
    expect(isSafeGlbUrl('https://cdn.example/a.glb')).toBe(true)
    expect(isSafeGlbUrl('/models/a.glb')).toBe(true)
    expect(isSafeGlbUrl('http://insecure.example/a.glb')).toBe(false)
    expect(isSafeGlbUrl('javascript:alert(1)')).toBe(false)
    expect(isSafeGlbUrl('https://cdn.example/../../etc')).toBe(false)
    expect(isSafeGlbUrl('data:model/gltf-binary;base64,AAAA')).toBe(true)
  })

  it('scales a GLB to the saved height and stands it on the floor', () => {
    const root = skinnedHumanoid(); root.position.y = -3
    fitGlbToHeight(root, 1.8)
    const box = new THREE.Box3().setFromObject(root)
    expect(box.getSize(new THREE.Vector3()).y).toBeCloseTo(1.8, 1)
    expect(box.min.y).toBeCloseTo(0, 1)
  })
})

describe('GLB avatar body (2.3)', () => {
  const specFor = (url: string) => normalizeAvatarModel({ schema: 'orvyne.avatar/1', palette: {}, glb_url: url })

  it('draws a verified GLB and hides the parametric body, then swings its limbs', async () => {
    scenes.byUrl.set('https://cdn.example/good.glb', () => skinnedHumanoid())
    const avatar = createAvatar({ ...props, modelSpec: specFor('https://cdn.example/good.glb') }, [])
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-glb-body')).toBeTruthy()
    expect((avatar.mesh.getObjectByName('avatar-torso') as THREE.Mesh).visible).toBe(false)
    expect(avatar.rigStatus()).toMatchObject({ source: 'glb', ok: true })
    const arm = avatar.mesh.getObjectByName('mixamorig:LeftArm') as THREE.Object3D
    avatar.animate(0.1, { moving: true, speed: 1, onGround: true })
    expect(arm.rotation.x).not.toBe(0)
    avatar.dispose()
  })

  it('falls back to the parametric body, with a reason, when the skeleton is unusable', async () => {
    scenes.byUrl.set('https://cdn.example/bad.glb', () => skinnedHumanoid({}, ['mixamorig:RightUpLeg']))
    const avatar = createAvatar({ ...props, modelSpec: specFor('https://cdn.example/bad.glb') }, [])
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-glb-body')).toBeUndefined()
    expect((avatar.mesh.getObjectByName('avatar-torso') as THREE.Mesh).visible).toBe(true)
    const status = avatar.rigStatus()
    expect(status.source).toBe('parametric')
    expect(status.reason).toMatch(/legR/)
    avatar.dispose()
  })

  it('falls back when the GLB fails to load', async () => {
    const avatar = createAvatar({ ...props, modelSpec: specFor('https://cdn.example/missing.glb') }, [])
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-glb-body')).toBeUndefined()
    expect(avatar.rigStatus().reason).toMatch(/could not be loaded|404|failed/i)
    avatar.dispose()
  })
})

describe('clothing and jewellery follow animation (2.3)', () => {
  const item = (slot: AvatarOutfitItem['slot'], id: string): AvatarOutfitItem => ({ slot, source: 'wya', item_id: id, name: id, category: slot, color: 'red', metadata: {} })
  const world = (o: THREE.Object3D) => o.getWorldPosition(new THREE.Vector3())
  const first = (root: THREE.Object3D, test: (o: THREE.Object3D) => boolean) => { let hit: THREE.Object3D | null = null; root.traverse(o => { if (!hit && test(o)) hit = o }); return hit as THREE.Object3D | null }

  it('swings sleeves, shoes, a bracelet and a ring with their limbs', () => {
    const pieces = avatarOutfitPieces([item('outer', 'coat'), item('shoes', 'boots'), item('bracelet', 'cuff'), item('ring', 'band')])
    const avatar = createAvatar(props, pieces)
    avatar.mesh.updateMatrixWorld(true)
    const names = ['garment-outer-sleeve', 'garment-shoes', 'garment-accessory-bracelet', 'garment-accessory-ring']
    const parts = names.map(name => first(avatar.mesh, o => o.name === name)!)
    parts.forEach(part => expect(part).toBeTruthy())
    const before = parts.map(part => world(part))
    avatar.animate(0.1, { moving: true, speed: 1, onGround: true })
    avatar.mesh.updateMatrixWorld(true)
    const after = parts.map(part => world(part))
    after.forEach((position, i) => expect(position.distanceTo(before[i])).toBeGreaterThan(0.001))
    avatar.dispose()
  })

  it('keeps rest-pose positions where the old body-space garments were', () => {
    const avatar = createAvatar(props, avatarOutfitPieces([item('outer', 'coat'), item('shoes', 'boots')]))
    avatar.mesh.updateMatrixWorld(true)
    const sleeves: THREE.Vector3[] = []
    avatar.mesh.traverse(o => { if (o.name === 'garment-outer-sleeve') sleeves.push(world(o)) })
    expect(sleeves).toHaveLength(2)
    expect(sleeves.map(v => Math.abs(v.x)).every(x => Math.abs(x - 0.27) < 1e-6)).toBe(true)
    expect(sleeves.every(v => Math.abs(v.y - 1.02) < 1e-6)).toBe(true)
    const shoes: THREE.Vector3[] = []
    avatar.mesh.traverse(o => { if (o.name === 'garment-shoes') shoes.push(world(o)) })
    expect(shoes.every(v => Math.abs(v.y - 0.06) < 1e-6)).toBe(true)
    avatar.dispose()
  })

  it('cleans up attached parts when the outfit changes', () => {
    const avatar = createAvatar(props, avatarOutfitPieces([item('outer', 'coat')]))
    avatar.setAppearance(props, avatarOutfitPieces([item('top', 'tee')]))
    let sleeves = 0
    avatar.mesh.traverse(o => { if (o.name === 'garment-outer-sleeve') sleeves += 1 })
    expect(sleeves).toBe(0)
    avatar.dispose()
  })
})
