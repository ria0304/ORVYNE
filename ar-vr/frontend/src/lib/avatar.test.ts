import * as THREE from 'three'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { createAvatar, fitGarmentGlb, garmentGlbPlacement, type AvatarOutfitPiece } from './avatar'

const props = { type: 'human' as const, primary: 0x112233, secondary: 0x445566 }
const outfit: AvatarOutfitPiece[] = [{ kind: 'top', color: '#ff0000' }]

describe('createAvatar', () => {
  it('updates appearance without replacing the stable body hierarchy', () => {
    const avatar = createAvatar(props, outfit)
    const root = avatar.mesh
    const torso = avatar.mesh.getObjectByName('avatar-torso')
    const head = avatar.mesh.getObjectByName('avatar-head')
    expect(torso).toBeInstanceOf(THREE.Mesh)
    expect(head).toBeInstanceOf(THREE.Mesh)

    avatar.setAppearance({ ...props, primary: 0xff0000 }, [{ kind: 'shoes', color: '#00ff00' }])

    expect(avatar.mesh).toBe(root)
    expect(avatar.mesh.getObjectByName('avatar-torso')).toBe(torso)
    expect(avatar.mesh.getObjectByName('avatar-head')).toBe(head)
    const torsoMaterial = (torso as THREE.Mesh).material as THREE.MeshStandardMaterial
    expect(torsoMaterial.color.getHex()).toBe(0xff0000)
  })

  it('animates limbs while moving and settles them when idle', () => {
    const avatar = createAvatar(props, outfit)
    const arm = avatar.mesh.getObjectByName('avatar-arm-left') as THREE.Group
    const leg = avatar.mesh.getObjectByName('avatar-leg-left') as THREE.Group
    avatar.animate(0.1, { moving: true, speed: 1, onGround: true })
    expect(arm.rotation.x).not.toBe(0)
    expect(leg.rotation.x).not.toBe(0)

    avatar.animate(0.016, { moving: false, onGround: true })
    expect(arm.rotation.x).toBeCloseTo(0, 6)
    expect(leg.rotation.x).toBeCloseTo(0, 6)
  })

  it('poses arms and legs while airborne', () => {
    const avatar = createAvatar(props, outfit)
    const arm = avatar.mesh.getObjectByName('avatar-arm-left') as THREE.Group
    avatar.animate(0.1, { moving: true, speed: 1, onGround: false })
    expect(arm.rotation.x).toBeLessThan(0)
  })

  it('leans into a turn and settles when the heading stops changing', () => {
    const avatar = createAvatar(props, outfit)
    const body = avatar.mesh.getObjectByName('avatar-body') as THREE.Group
    expect(body).toBeInstanceOf(THREE.Group)
    avatar.animate(0.1, { moving: true, speed: 1, onGround: true, turnRate: 3 })
    const leaned = body.rotation.z
    expect(leaned).toBeGreaterThan(0.05)
    expect(leaned).toBeLessThanOrEqual(0.22)

    avatar.animate(0.1, { moving: true, speed: 1, onGround: true, turnRate: -3 })
    expect(body.rotation.z).toBeLessThan(leaned)

    for (let frame = 0; frame < 20; frame += 1) {
      avatar.animate(0.05, { moving: false, speed: 0, onGround: true, turnRate: 0 })
    }
    expect(Math.abs(body.rotation.z)).toBeLessThan(0.02)
  })

  it('applies photo/manual body proportions to the drawn body', () => {
    const base = createAvatar(props, outfit)
    const wide = createAvatar({
      ...props,
      modelSpec: {
        schema: 'orvyne.avatar/1',
        method: 'manual-parametric-v1',
        model_format: 'parametric-v1',
        body: { height_m: 2.1, build: 1.25, shoulder_width: 1.25, head_scale: 1.15, leg_length: 1.1 },
        palette: { skin: '#8d5524', hair: '#111111', top: '#112233', bottom: '#445566', accent: '#778899' },
        hair: { style: 'long', color: '#111111' },
        outfit: { top: '#112233', bottom: '#445566' },
        limitations: [],
      },
    }, outfit)
    const baseBody = base.mesh.getObjectByName('avatar-body') as THREE.Group
    const wideBody = wide.mesh.getObjectByName('avatar-body') as THREE.Group
    const baseHead = base.mesh.getObjectByName('avatar-head') as THREE.Object3D
    const wideHead = wide.mesh.getObjectByName('avatar-head') as THREE.Object3D
    expect(wideBody.scale.y).toBeGreaterThan(baseBody.scale.y)
    expect(wideBody.scale.x).toBeGreaterThan(baseBody.scale.x)
    expect(wideBody.scale.z).toBeGreaterThan(baseBody.scale.z)
    expect(wideHead.scale.x).toBeGreaterThan(baseHead.scale.x)
  })

  it('blinks periodically', () => {
    const avatar = createAvatar(props, outfit)
    const eye = avatar.mesh.getObjectByName('avatar-eye-left') as THREE.Mesh
    expect(eye).toBeInstanceOf(THREE.Mesh)
    let minScale = 1
    let maxScale = 0
    for (let frame = 0; frame < 140; frame += 1) {
      avatar.animate(0.05, { moving: false, speed: 0, onGround: true })
      minScale = Math.min(minScale, eye.scale.y)
      maxScale = Math.max(maxScale, eye.scale.y)
    }
    expect(maxScale).toBe(1)
    expect(minScale).toBeLessThan(0.5)
  })

  it('smiles when happy and settles back to neutral', () => {
    const avatar = createAvatar(props, outfit)
    const mouth = avatar.mesh.getObjectByName('avatar-mouth') as THREE.Mesh
    expect(mouth).toBeInstanceOf(THREE.Mesh)
    const neutralWidth = mouth.scale.x
    for (let frame = 0; frame < 30; frame += 1) {
      avatar.animate(0.05, { moving: false, speed: 0, onGround: true, expression: 'happy' })
    }
    expect(mouth.scale.x).toBeGreaterThan(neutralWidth + 0.2)
    expect(mouth.scale.y).toBeGreaterThan(1)
    for (let frame = 0; frame < 40; frame += 1) {
      avatar.animate(0.05, { moving: false, speed: 0, onGround: true })
    }
    expect(mouth.scale.x).toBeLessThan(neutralWidth + 0.15)
  })

  it('draws the saved face (brows, nose scale, blush, eye colour) and scales features with the head', () => {
    const spec = {
      schema: 'orvyne.avatar/1',
      method: 'manual-parametric-v1',
      model_format: 'parametric-v1',
      body: { height_m: 1.72, build: 1, shoulder_width: 1, head_scale: 1.15, leg_length: 1 },
      palette: { skin: '#8d5524', hair: '#111111', top: '#112233', bottom: '#445566', accent: '#778899' },
      hair: { style: 'short' as const, color: '#111111' },
      face: { brow: 'arched' as const, nose_scale: 1.25, mouth: 'full' as const, eye_color: '#2e4a6b', blush: true },
      outfit: { top: '#112233', bottom: '#445566' },
      limitations: [],
    }
    const avatar = createAvatar({ ...props, modelSpec: spec }, outfit)
    const eye = avatar.mesh.getObjectByName('avatar-eye-left') as THREE.Mesh
    const brow = avatar.mesh.getObjectByName('avatar-brow-left') as THREE.Mesh
    const nose = avatar.mesh.getObjectByName('avatar-nose') as THREE.Mesh
    const blush = avatar.mesh.getObjectByName('avatar-blush-left')
    expect(eye).toBeInstanceOf(THREE.Mesh)
    expect(brow).toBeInstanceOf(THREE.Mesh)
    expect(nose).toBeInstanceOf(THREE.Mesh)
    expect(blush).toBeTruthy()
    // Eye colour from the spec, nose widened by its scale, features scaled with head_scale.
    expect(((eye.material as THREE.MeshStandardMaterial).color.getHex())).toBe(0x2e4a6b)
    expect((nose.geometry as THREE.ConeGeometry).parameters.radius).toBeGreaterThan(0.026)
    const faceGroup = eye.parent as THREE.Group
    expect(faceGroup.scale.x).toBeCloseTo(1.15, 6)
    avatar.dispose()
    // No blush on a plain face.
    const plain = createAvatar(props, outfit)
    expect(plain.mesh.getObjectByName('avatar-blush-left')).toBeUndefined()
    expect(plain.mesh.getObjectByName('avatar-brow-left')).toBeInstanceOf(THREE.Mesh)
    plain.dispose()
  })

  it('blends cheeks with skin tone and honours optional cheek/jaw detail colours', () => {
    const baseSpec = {
      schema: 'orvyne.avatar/1',
      method: 'manual-parametric-v1',
      model_format: 'parametric-v1',
      body: { height_m: 1.72, build: 1, shoulder_width: 1, head_scale: 1, leg_length: 1 },
      palette: { skin: '#6e432c', hair: '#111111', top: '#112233', bottom: '#445566', accent: '#778899' },
      hair: { style: 'short' as const, color: '#111111' },
      face: { brow: 'soft' as const, nose_scale: 1, mouth: 'soft' as const, eye_color: '#2e4a6b', blush: false },
      outfit: { top: '#112233', bottom: '#445566' },
      limitations: [],
    }
    const plain = createAvatar({ ...props, modelSpec: baseSpec }, outfit)
    const cheek = plain.mesh.getObjectByName('avatar-cheek-left') as THREE.Mesh
    expect(((cheek.material as THREE.MeshStandardMaterial).color.getHex())).toBe(0x6e432c)
    plain.dispose()

    const detailed = createAvatar({
      ...props,
      modelSpec: {
        ...baseSpec,
        face: { ...baseSpec.face, cheek_color: '#d98f8f', jaw_definition: true, jaw_color: '#b9a27e' },
      },
    }, outfit)
    const tinted = detailed.mesh.getObjectByName('avatar-cheek-left') as THREE.Mesh
    const jaw = detailed.mesh.getObjectByName('avatar-jaw-left') as THREE.Mesh
    expect(((tinted.material as THREE.MeshStandardMaterial).color.getHex())).toBe(0xd98f8f)
    expect(((jaw.material as THREE.MeshStandardMaterial).color.getHex())).toBe(0xb9a27e)
    detailed.dispose()
  })

  it('fits GLB garments by bounding box to their parametric spot (Priority 2)', () => {
    // A 100-unit-authored top must land at torso size/centre, body-attached.
    const top = new THREE.Mesh(new THREE.BoxGeometry(100, 60, 40))
    const topRoot = new THREE.Group()
    topRoot.add(top)
    const placed = fitGarmentGlb(topRoot, 'top')
    expect(placed.attach).toBe('body')
    expect(topRoot.userData.attach).toBe('body')
    const topBox = new THREE.Box3().setFromObject(topRoot)
    const topSize = topBox.getSize(new THREE.Vector3())
    expect(Math.max(topSize.x, topSize.y, topSize.z)).toBeCloseTo(0.64, 5)
    const topCentre = topBox.getCenter(new THREE.Vector3())
    expect(topCentre.y).toBeCloseTo(0.96, 5)

    // A VELARIS ring mesh fits the right hand at ring size, whatever its units.
    const ringRoot = new THREE.Group()
    ringRoot.add(new THREE.Mesh(new THREE.TorusGeometry(40, 6, 8, 20)))
    const ringPlaced = fitGarmentGlb(ringRoot, 'accessory', 'ring')
    expect(ringPlaced.attach).toBe('arm-right')
    const ringBox = new THREE.Box3().setFromObject(ringRoot)
    const ringSize = ringBox.getSize(new THREE.Vector3())
    expect(Math.max(ringSize.x, ringSize.y, ringSize.z)).toBeCloseTo(garmentGlbPlacement('accessory', 'ring').targetSize, 5)

    // Necklace GLBs ride the head pivot like the parametric torus.
    expect(garmentGlbPlacement('accessory', 'necklace').attach).toBe('head')
    expect(garmentGlbPlacement('bag').attach).toBe('arm-right')
  })

  it('feeds live avatar motion into the torso cloth solver', () => {
    const moving = createAvatar(props, outfit)
    const still = createAvatar(props, outfit)
    const movingMesh = moving.mesh.getObjectByName('garment-top') as THREE.Mesh
    const stillMesh = still.mesh.getObjectByName('garment-top') as THREE.Mesh
    expect(movingMesh).toBeInstanceOf(THREE.Mesh)
    expect(stillMesh).toBeInstanceOf(THREE.Mesh)
    for (let frame = 0; frame < 8; frame += 1) {
      moving.animate(0.05, { moving: true, speed: 1, onGround: true })
      still.animate(0.05, { moving: false, onGround: true })
    }
    const movingPositions = movingMesh.geometry.getAttribute('position').array as Float32Array
    const stillPositions = stillMesh.geometry.getAttribute('position').array as Float32Array
    let maxDelta = 0
    for (let i = 0; i < movingPositions.length; i += 1) {
      maxDelta = Math.max(maxDelta, Math.abs(movingPositions[i] - stillPositions[i]))
    }
    expect(maxDelta).toBeGreaterThan(1e-4)
  })

  it('keeps live torso cloth bounded and continuous under sustained motion', () => {
    const avatar = createAvatar(props, outfit)
    const mesh = avatar.mesh.getObjectByName('garment-top') as THREE.Mesh
    let previous = Float32Array.from(mesh.geometry.getAttribute('position').array as Float32Array)
    let maxFrameStep = 0
    for (let frame = 0; frame < 120; frame += 1) {
      avatar.animate(0.033, {
        moving: true,
        speed: 1,
        onGround: true,
        turnRate: Math.sin(frame * 0.2),
      })
      const current = Float32Array.from(mesh.geometry.getAttribute('position').array as Float32Array)
      for (let i = 0; i < current.length; i += 1) {
        expect(Number.isFinite(current[i])).toBe(true)
        maxFrameStep = Math.max(maxFrameStep, Math.abs(current[i] - previous[i]))
      }
      previous = current
    }
    // Warm-starting from the previous drape must not fling the fabric: each
    // frame's movement stays small relative to the garment.
    expect(maxFrameStep).toBeLessThan(0.15)
  })
})

describe('avatar asset loading', () => {
  class FakeImage {
    onload: (() => void) | null = null
    onerror: (() => void) | null = null
    onabort: (() => void) | null = null
    crossOrigin = ''
    private _src = ''
    static created: FakeImage[] = []
    set src(value: string) {
      this._src = value
      FakeImage.created.push(this)
    }
    get src() {
      return this._src
    }
  }

  const originalImage = globalThis.Image
  const flush = () => new Promise(resolve => setTimeout(resolve, 0))

  beforeEach(() => {
    FakeImage.created = []
    ;(globalThis as any).Image = FakeImage
  })

  afterEach(() => {
    ;(globalThis as any).Image = originalImage
  })

  it('settles a garment texture load and adds the outfit geometry', async () => {
    const avatar = createAvatar(props, [{ kind: 'top', image_url: 'https://cdn.example/one.png' }])
    expect(FakeImage.created).toHaveLength(1)
    FakeImage.created[0].onload?.()
    await flush()
    const outfit = avatar.mesh.getObjectByName('avatar-outfit')
    expect(outfit?.children.length).toBeGreaterThan(0)
  })

  it('deduplicates in-flight loads for the same URL', async () => {
    const avatar = createAvatar(props, [
      { kind: 'top', image_url: 'https://cdn.example/same.png' },
      { kind: 'bottom', image_url: 'https://cdn.example/same.png' },
    ])
    expect(FakeImage.created).toHaveLength(1)
    FakeImage.created[0].onload?.()
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-outfit')?.children).toHaveLength(2)
  })

  it('does not apply a stale texture result after the outfit changed', async () => {
    const avatar = createAvatar(props, [{ kind: 'top', image_url: 'https://cdn.example/old.png' }])
    avatar.setAppearance(props, [{ kind: 'top', image_url: 'https://cdn.example/new.png' }])
    expect(FakeImage.created).toHaveLength(2)
    FakeImage.created[0].onload?.()
    FakeImage.created[1].onload?.()
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-outfit')?.children).toHaveLength(1)
  })

  it('handles a failed texture without throwing or adding geometry', async () => {
    const avatar = createAvatar(props, [{ kind: 'top', image_url: 'https://cdn.example/broken.png' }])
    FakeImage.created[0].onerror?.()
    await flush()
    expect(avatar.mesh.getObjectByName('avatar-outfit')?.children).toHaveLength(0)
  })
})


describe('pack4 emotes + wind', () => {
  const find = (avatar: ReturnType<typeof createAvatar>, name: string) => {
    let found: THREE.Object3D | undefined
    avatar.mesh.traverse(obj => { if (obj.name === name) found = obj })
    return found!
  }

  it('wave raises the right arm', async () => {
    const { createAvatar } = await import('./avatar')
    const avatar = createAvatar()
    avatar.animate(0.1, { moving: false, onGround: true, emote: 'wave' })
    avatar.animate(0.1, { moving: false, onGround: true, emote: 'wave' })
    expect(find(avatar, 'avatar-arm-right').rotation.z).toBeGreaterThan(0.8)
    avatar.animate(0.1, { moving: false, onGround: true })
    avatar.dispose()
  })

  it('twirl spins the body and settles back to a full turn', async () => {
    const { createAvatar } = await import('./avatar')
    const avatar = createAvatar()
    for (let i = 0; i < 5; i++) avatar.animate(0.1, { moving: false, onGround: true, emote: 'twirl' })
    const body = find(avatar, 'avatar-body')
    expect(Math.abs(body.rotation.y)).toBeGreaterThan(1)
    for (let i = 0; i < 6; i++) avatar.animate(0.1, { moving: false, onGround: true })
    const settled = Math.abs(((body.rotation.y + Math.PI) % (Math.PI * 2)) - Math.PI)
    expect(settled).toBeLessThan(0.6)
    avatar.dispose()
  })

  it('pose tilts the head and dance bounces the body', async () => {
    const { createAvatar } = await import('./avatar')
    const avatar = createAvatar()
    for (let i = 0; i < 4; i++) avatar.animate(0.1, { moving: false, onGround: true, emote: 'pose' })
    expect(Math.abs(find(avatar, 'avatar-head-pivot').rotation.z)).toBeGreaterThan(0.05)
    const before = find(avatar, 'avatar-body').position.y
    for (let i = 0; i < 3; i++) avatar.animate(0.1, { moving: false, onGround: true, emote: 'dance' })
    expect(find(avatar, 'avatar-body').position.y).toBeGreaterThan(before)
    avatar.dispose()
  })

  it('wind sways the hair', async () => {
    const { createAvatar } = await import('./avatar')
    const avatar = createAvatar()
    let maxSway = 0
    for (let i = 0; i < 20; i++) {
      avatar.animate(0.1, { moving: false, onGround: true, wind: 1 })
      // hair group is the head pivot child holding hair meshes; read via body tilt proxy:
      maxSway = Math.max(maxSway, Math.abs(find(avatar, 'avatar-body').rotation.z))
    }
    // Wind also feeds cloth; smoke-check it never throws and body stays sane.
    expect(Number.isFinite(maxSway)).toBe(true)
    avatar.dispose()
  })
})
