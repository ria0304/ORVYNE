import * as THREE from 'three'
import { describe, expect, it, vi } from 'vitest'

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

import { createAvatar } from '../../lib/avatar'
import { normalizeAvatarModel } from '../../lib/avatarModel'
import { resolveAnimState, resolvePose } from './animationState'
import { AVATAR_CONTEXTS, BODY_PRESETS, CAPABILITY_LABEL, easeForBuild, resolveForContext } from './bodyPresets'
import { detectNpcStuck, intentForActivity, outfitHint, recoveryWaypoint } from '../world/npcDepth'
import { detectLunaStuck, lunaSnapTarget, proactiveAllowed, resolveLunaMode } from '../luna/lunaAutonomy'
import { isValidParking, nearestParking, pedestrianAhead } from '../../lib/parkingZones'
import { evaluatePerf, fpsFromFrameTimes, updateStride, LOW_END_BUDGET } from '../world/perfBudget'

const props = { type: 'human' as const, primary: 0x112233, secondary: 0x445566 }
const flush = () => new Promise(resolve => setTimeout(resolve, 10))
const find = (root: THREE.Object3D, name: string) => root.getObjectByName(name)

describe('A1 animation state machine', () => {
  it('resolves every required state and never T-poses at idle', () => {
    expect(resolveAnimState({})).toBe('idle')
    expect(resolveAnimState({ moving: true, speed: 2 })).toBe('walk')
    expect(resolveAnimState({ moving: true, speed: 7 })).toBe('run')
    expect(resolveAnimState({ sitting: true })).toBe('sit')
    expect(resolveAnimState({ emote: 'dance' })).toBe('dance')
    expect(resolveAnimState({ emote: 'wave' })).toBe('emote')
    expect(resolveAnimState({ drivePose: 'driver' })).toBe('driver')
    expect(resolveAnimState({ drivePose: 'passenger' })).toBe('passenger')
    expect(resolveAnimState({ airborne: true, moving: true })).toBe('airborne')
    const idle = resolvePose({})
    expect(idle.armSideRad).toBe(0)
    expect(idle.armForwardRad).toBe(0)
  })

  it('matches stride frequency to speed (no foot sliding)', () => {
    const slow = resolvePose({ moving: true, speed: 2 })
    const fast = resolvePose({ moving: true, speed: 7 })
    expect(fast.strideFreqHz).toBeGreaterThan(slow.strideFreqHz)
    expect(fast.legSwingAmp).toBeGreaterThan(slow.legSwingAmp)
  })

  it('applies driver/passenger poses in the rig', () => {
    const avatar = createAvatar(props, [])
    avatar.animate(0.05, { moving: false, onGround: true, drivePose: 'driver' })
    expect(find(avatar.mesh, 'avatar-arm-left')!.rotation.x).toBeLessThan(-0.5)
    expect(find(avatar.mesh, 'avatar-body')!.position.y).toBeLessThan(-0.3)
    avatar.animate(0.05, { moving: false, onGround: true, drivePose: 'passenger' })
    expect(find(avatar.mesh, 'avatar-arm-left')!.rotation.x).toBeGreaterThan(-0.5)
    avatar.dispose()
  })
})

describe('A1 body presets + cross-context consistency', () => {
  it('has 5 presets; larger builds get more garment ease', () => {
    expect(BODY_PRESETS).toHaveLength(5)
    expect(easeForBuild(1.22)).toBeGreaterThan(easeForBuild(0.85))
    expect(easeForBuild(0.85)).toBe(0)
    expect(CAPABILITY_LABEL).toMatch(/not photogrammetry/i)
  })

  it('same avatar resolves to same outfit+proportions in all 6 contexts', () => {
    const spec = normalizeAvatarModel({
      schema: 'orvyne.avatar/1', method: 'manual-parametric-v1', model_format: 'parametric-v1',
      body: { height_m: 1.8, build: 1.22, shoulder_width: 1.2, head_scale: 1, leg_length: 1 },
      palette: { skin: '#e8b899', hair: '#3c302a', top: '#6c5ce7', bottom: '#23283a', accent: '#a29bfe' },
      hair: { style: 'short', color: '#3c302a' }, outfit: { top: '#6c5ce7', bottom: '#23283a' }, limitations: [],
    })
    expect(spec).not.toBeNull()
    const outfit = [{ kind: 'top' as const, color: 'red', name: 'tee' }]
    const resolved = AVATAR_CONTEXTS.map(ctx => resolveForContext(spec, outfit, ctx, 'petite'))
    for (const r of resolved) {
      expect(r.proportions).toEqual(resolved[0].proportions) // spec wins over preset everywhere
      expect(r.outfit).toEqual(resolved[0].outfit)
      expect(r.capabilityLabel).toBe(CAPABILITY_LABEL)
    }
    expect(resolved[0].outfit[0].easeMetres).toBeCloseTo(easeForBuild(1.22), 6)
  })

  it('preset fills proportions when no spec, identically per context', () => {
    const a = resolveForContext(null, [], 'lane', 'tall')
    const b = resolveForContext(null, [], 'remote', 'tall')
    expect(a.proportions).toEqual(b.proportions)
    expect(a.proportions.heightM).toBe(1.92)
  })

  it('preset-built avatar is scaled by the preset', () => {
    const avatar = createAvatar({ ...props, bodyPreset: 'tall' }, [])
    const body = find(avatar.mesh, 'avatar-body')!
    expect(body.scale.y).toBeCloseTo(1.92 / 1.72, 5)
    avatar.dispose()
  })
})

describe('A1 placeholder fallback', () => {
  it('failed GLB shows honest parametric placeholder, never an empty scene', async () => {
    const avatar = createAvatar({
      ...props,
      modelSpec: normalizeAvatarModel({ schema: 'orvyne.avatar/1', palette: {}, glb_url: 'https://cdn.example/missing-a1.glb' }),
    }, [])
    await flush()
    const ph = find(avatar.mesh, 'avatar-placeholder')
    expect(ph).toBeTruthy()
    expect(ph!.visible).toBe(true)
    expect((find(avatar.mesh, 'avatar-torso') as THREE.Mesh).visible).toBe(true)
    expect(avatar.rigStatus().placeholder).toBe(true)
    expect(avatar.rigStatus().reason).toBeTruthy()
    avatar.dispose()
  })

  it('no GLB requested -> no placeholder marker', async () => {
    const avatar = createAvatar(props, [])
    await flush()
    expect(find(avatar.mesh, 'avatar-placeholder')!.visible).toBe(false)
    avatar.dispose()
  })
})

describe('A3 client NPC helpers', () => {
  it('archetype intents cover shop open/close, buy+bag, gather', () => {
    expect(intentForActivity('shopkeeper', 'serve_customers', true).kind).toBe('serve')
    expect(intentForActivity('shopkeeper', 'close_shop', false).kind).toBe('close_shop')
    expect(intentForActivity('shopper', 'carry_bags_home', false)).toMatchObject({ kind: 'carry_bags', carriesBag: true })
    expect(intentForActivity('socialiser', 'gather', false).kind).toBe('gather')
  })

  it('stuck detection + recovery waypoint', () => {
    const stuck = [{ x: 1, z: 1, t: 0 }, { x: 1, z: 1, t: 6 }]
    expect(detectNpcStuck(stuck, true)).toBe(true)
    expect(detectNpcStuck(stuck, false)).toBe(false)
    const r = recoveryWaypoint({ x: 0, z: 0 }, 90)
    expect(Math.hypot(r.x, r.z)).toBeCloseTo(3, 5)
    expect(outfitHint('rain', 12).palette).toBe('rainproof')
  })
})

describe('A4 Luna client autonomy', () => {
  it('modes: ride while driving, wait at threshold across places, follow otherwise', () => {
    expect(resolveLunaMode({ activity: 'driving', distance: 0, samePlace: true })).toBe('ride')
    expect(resolveLunaMode({ activity: 'venue', distance: 0, samePlace: false })).toBe('wait_at_threshold')
    expect(resolveLunaMode({ activity: 'on_foot', distance: 9, samePlace: true })).toBe('approach')
    expect(resolveLunaMode({ activity: 'on_foot', distance: 1, samePlace: true })).toBe('follow')
  })

  it('stuck detection, snap target, proactive mute/cooldown', () => {
    expect(detectLunaStuck([{ x: 0, z: 0, t: 0 }, { x: 0, z: 0, t: 5 }], 3)).toBe(true)
    expect(detectLunaStuck([{ x: 0, z: 0, t: 0 }, { x: 0, z: 0, t: 5 }], 0.5)).toBe(false)
    const t = lunaSnapTarget({ x: 10, z: 20 }, 0)
    expect(t.x).toBeCloseTo(10.95, 5)
    expect(proactiveAllowed({ enabled: true, quietMode: false, lastSentEpoch: 0, nowEpoch: 1000 })).toBe(true)
    expect(proactiveAllowed({ enabled: true, quietMode: true, lastSentEpoch: 0, nowEpoch: 1000 })).toBe(false)
    expect(proactiveAllowed({ enabled: true, quietMode: false, lastSentEpoch: 900, nowEpoch: 1000 })).toBe(false)
  })
})

describe('A2 parking + pedestrian avoidance (frontend mirror)', () => {
  it('zones and nearest-parking snap agree with backend constants', () => {
    expect(isValidParking(3, -7)).toBe(true)
    expect(isValidParking(200, 200)).toBe(false)
    const snapped = nearestParking(200, 200)
    expect(isValidParking(snapped.x, snapped.z)).toBe(true)
  })

  it('pedestrianAhead only fires in the corridor ahead', () => {
    const car = { x: 0, z: 0, yaw: 0 } // forward = -Z
    expect(pedestrianAhead(car, [{ x: 0, z: -4 }])).toBe(true)
    expect(pedestrianAhead(car, [{ x: 0, z: 4 }])).toBe(false) // behind
    expect(pedestrianAhead(car, [{ x: 5, z: -4 }])).toBe(false) // beside
  })
})

describe('A5 perf budgets', () => {
  it('judges samples against the low-end budget', () => {
    expect(evaluatePerf({ fps: 60, drawCalls: 300 }).pass).toBe(true)
    const bad = evaluatePerf({ fps: 5, drawCalls: LOW_END_BUDGET.maxDrawCalls + 1 })
    expect(bad.pass).toBe(false)
    expect(bad.failures).toHaveLength(2)
  })

  it('throttles updates on low tier and computes fps', () => {
    expect(updateStride('low', 1)).toEqual({ traffic: false, remote: false })
    expect(updateStride('low', 3)).toEqual({ traffic: true, remote: false })
    expect(updateStride('high', 1)).toEqual({ traffic: true, remote: true })
    expect(fpsFromFrameTimes([0, 16.7, 33.4, 50.1])).toBeCloseTo(59.9, 0)
  })
})
