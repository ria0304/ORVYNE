import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { WORLD_LIMIT, VEHICLE_RADIUS, cameraPose, createPlayer, createVehicleState, dampVector, defaultOptions, emptyInput, snapTurnStep, stepPlayer, stepVehicle, VEHICLE_BOOST_SPEED, VEHICLE_MAX_SPEED, xrFeetFromRig, xrMoveDelta, XR_MOVE_SPEED } from './player'

describe('dampVector', () => {
  it('moves toward the target without overshooting', () => {
    const current = new THREE.Vector3(0, 0, 0)
    const target = new THREE.Vector3(1, 2, 3)
    const result = dampVector(current, target, 10, 0.1)
    expect(result).toBe(current)
    expect(result.x).toBeGreaterThan(0)
    expect(result.x).toBeLessThan(1)
    expect(result.y).toBeGreaterThan(0)
    expect(result.y).toBeLessThan(2)
    expect(result.z).toBeGreaterThan(0)
    expect(result.z).toBeLessThan(3)
  })

  it('is stable across frame rates', () => {
    const target = new THREE.Vector3(4, 0, 0)
    const coarse = new THREE.Vector3()
    dampVector(coarse, target, 12, 0.05)
    dampVector(coarse, target, 12, 0.05)
    const fine = new THREE.Vector3()
    for (let i = 0; i < 4; i += 1) dampVector(fine, target, 12, 0.025)
    expect(coarse.x).toBeCloseTo(fine.x, 10)
  })

  it('ignores non-positive time and tolerates long pauses', () => {
    const target = new THREE.Vector3(1, 0, 0)
    const frozen = new THREE.Vector3()
    dampVector(frozen, target, 12, 0)
    dampVector(frozen, target, 12, -1)
    expect(frozen.x).toBe(0)
    const resumed = new THREE.Vector3()
    dampVector(resumed, target, 12, 5)
    expect(resumed.x).toBeGreaterThan(0.69)
    expect(resumed.x).toBeLessThan(1)
  })
})

describe('xrMoveDelta', () => {
  it('ignores dead-zone drift and normalizes diagonal input', () => {
    expect(xrMoveDelta([0, 0, 0.1, 0], 0, 0.1).length()).toBe(0)
    const cardinal = xrMoveDelta([0, 0, 0, -1], 0, 0.1)
    const diagonal = xrMoveDelta([0, 0, 0.7071, -0.7071], 0, 0.1)
    expect(cardinal.length()).toBeCloseTo(XR_MOVE_SPEED * 0.1, 5)
    expect(diagonal.length()).toBeCloseTo(cardinal.length(), 4)
  })

  it('rotates movement by yaw and clamps long frames', () => {
    const turned = xrMoveDelta([0, 0, 0, -1], Math.PI / 2, 0.1)
    expect(turned.x).toBeCloseTo(XR_MOVE_SPEED * 0.1, 5)
    expect(turned.z).toBeCloseTo(0, 5)
    const longFrame = xrMoveDelta([0, 0, 0, -1], 0, 5)
    const clampedFrame = xrMoveDelta([0, 0, 0, -1], 0, 0.1)
    expect(longFrame.distanceTo(clampedFrame)).toBeCloseTo(0, 5)
  })
})

describe('snapTurnStep', () => {
  it('turns once and requires the stick to recenter', () => {
    const first = snapTurnStep(0.8, true)
    expect(first.delta).toBeLessThan(0)
    expect(first.ready).toBe(false)
    expect(snapTurnStep(0.8, first.ready).delta).toBe(0)
    expect(snapTurnStep(0.2, first.ready).ready).toBe(true)
  })
})

describe('xrFeetFromRig', () => {
  it('combines rig position, head offset and rig yaw without negative height', () => {
    const feet = xrFeetFromRig(new THREE.Vector3(0, 0, 0), new THREE.Vector3(1, 1.8, 0), Math.PI / 2)
    expect(feet.x).toBeCloseTo(0, 5)
    expect(feet.z).toBeCloseTo(-1, 5)
    expect(feet.y).toBeCloseTo(0.2, 5)
    const still = xrFeetFromRig(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1.6, 0), 0)
    expect(still.length()).toBeCloseTo(0, 5)
  })

  it('keeps feet inside the world limit', () => {
    const feet = xrFeetFromRig(new THREE.Vector3(50, 0, -50), new THREE.Vector3(0, 1.6, 0), 0)
    expect(feet.x).toBe(45)
    expect(feet.z).toBe(-45)
  })
})

describe('per-frame scratch outputs', () => {
  it('produces the same camera pose with a reused output object', () => {
    const player = createPlayer(new THREE.Vector3(1, 0, 2))
    player.yaw = 0.4
    player.pitch = 0.2
    const expected = cameraPose(player, 'third')
    const out = { position: new THREE.Vector3(), target: new THREE.Vector3() }
    const actual = cameraPose(player, 'third', out)
    expect(actual).toBe(out)
    expect(actual.position.distanceTo(expected.position)).toBeCloseTo(0, 6)
    expect(actual.target.distanceTo(expected.target)).toBeCloseTo(0, 6)
  })

  it('produces the same XR vectors with reused outputs', () => {
    const deltaOut = new THREE.Vector3()
    const expectedDelta = xrMoveDelta([0, 0, 0.8, -0.4], 0.6, 0.08)
    const delta = xrMoveDelta([0, 0, 0.8, -0.4], 0.6, 0.08, deltaOut)
    expect(delta).toBe(deltaOut)
    expect(delta.distanceTo(expectedDelta)).toBeCloseTo(0, 6)

    const rig = new THREE.Vector3(2, 0, -1)
    const head = new THREE.Vector3(0.4, 1.8, -0.2)
    const feetOut = new THREE.Vector3()
    const expectedFeet = xrFeetFromRig(rig, head, 0.6)
    const feet = xrFeetFromRig(rig, head, 0.6, feetOut)
    expect(feet).toBe(feetOut)
    expect(feet.distanceTo(expectedFeet)).toBeCloseTo(0, 6)
  })

  it('produces the same player movement with a reused scratch vector', () => {
    const input = { ...emptyInput(), right: true }
    const owned = createPlayer(new THREE.Vector3(0, 0, 0))
    const reused = createPlayer(new THREE.Vector3(0, 0, 0))
    const scratch = new THREE.Vector3()
    stepPlayer(owned, input, 0.1, defaultOptions, [], scratch)
    stepPlayer(reused, input, 0.1, defaultOptions, [], scratch)
    expect(reused.position.distanceTo(owned.position)).toBeCloseTo(0, 6)
  })
})

describe('cruiser vehicle movement', () => {
  it('accelerates, steers, boosts and brakes with a bounded speed', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    const vehicle = createVehicleState()
    for (let i = 0; i < 30; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true, right: true }, 0.1)
    expect(vehicle.speed).toBeLessThanOrEqual(VEHICLE_MAX_SPEED)
    expect(player.yaw).toBeLessThan(0)
    expect(player.position.x).toBeGreaterThan(0)

    for (let i = 0; i < 30; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true, sprint: true }, 0.1)
    expect(vehicle.speed).toBeLessThanOrEqual(VEHICLE_BOOST_SPEED)
    for (let i = 0; i < 20; i++) stepVehicle(player, vehicle, { ...emptyInput(), backward: true }, 0.1)
    expect(vehicle.speed).toBeLessThan(VEHICLE_MAX_SPEED)
  })

  it('stops at a solid obstacle using the shared collision resolver', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    const vehicle = createVehicleState()
    const wall = { ax: -4, az: -1, bx: 4, bz: -1, r: 0.1 }
    for (let i = 0; i < 80; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true }, 0.1, [wall])
    expect(player.position.z).toBeGreaterThan(-0.15)
    expect(vehicle.speed).toBe(0)
  })

  it('stays inside the supplied district bounds', () => {
    const player = createPlayer(new THREE.Vector3(1, 0, 0))
    player.yaw = -Math.PI / 2
    const vehicle = createVehicleState()
    for (let i = 0; i < 20; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true }, 0.1, [], new THREE.Vector3(), { minX: -2, maxX: 2, minZ: -2, maxZ: 2 })
    expect(player.position.x).toBeLessThanOrEqual(2 - 0.82)
    expect(vehicle.speed).toBe(0)
  })
})

describe('city-scale world limits', () => {
  it('keeps the default walkable limit but lets callers raise it', () => {
    const run = (options: Parameters<typeof stepPlayer>[3]) => {
      const p = createPlayer(new THREE.Vector3(0, 0, 0))
      for (let i = 0; i < 400; i++) stepPlayer(p, { ...emptyInput(), right: true, sprint: true }, 0.1, options)
      return p.position.x
    }
    expect(run(defaultOptions)).toBe(WORLD_LIMIT)
    const wide = run({ ...defaultOptions, worldLimit: 200 })
    expect(wide).toBeGreaterThan(WORLD_LIMIT + 15)
    expect(wide).toBeLessThanOrEqual(200)
  })

  it('lets the vehicle use explicit bounds beyond WORLD_LIMIT and still clamps to them', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    player.yaw = -Math.PI / 2 // forward = +x
    const vehicle = createVehicleState()
    const bounds = { minX: -150, maxX: 150, minZ: -150, maxZ: 150 }
    for (let i = 0; i < 400; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true }, 0.1, [], new THREE.Vector3(), bounds)
    expect(player.position.x).toBeGreaterThan(WORLD_LIMIT + 15)
    expect(player.position.x).toBeLessThanOrEqual(150 - VEHICLE_RADIUS + 1e-9)
  })

  it('still clamps the vehicle to WORLD_LIMIT when no bounds are given', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    player.yaw = -Math.PI / 2
    const vehicle = createVehicleState()
    for (let i = 0; i < 400; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true }, 0.1)
    expect(player.position.x).toBeLessThanOrEqual(WORLD_LIMIT - VEHICLE_RADIUS + 1e-9)
  })

  it('stops the vehicle against a car-style capsule collider', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    player.yaw = -Math.PI / 2
    const vehicle = createVehicleState()
    const car = { ax: 20, az: -1.2, bx: 20, bz: 1.2, r: 0.95, kind: 'vehicle' as const }
    for (let i = 0; i < 200; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true }, 0.1, [car], new THREE.Vector3(), { minX: -150, maxX: 150, minZ: -150, maxZ: 150 })
    expect(player.position.x).toBeLessThan(20 - 0.95 - VEHICLE_RADIUS + 0.1)
    expect(vehicle.speed).toBe(0)
  })
})

describe("stepPlayer groundHeight", () => {
  it('defaults to a flat world', () => {
    const p = createPlayer()
    stepPlayer(p, emptyInput(), 1 / 60)
    expect(p.position.y).toBe(0)
    expect(p.onGround).toBe(true)
  })
  it('stands on a raised surface and can still jump from it', () => {
    const p = createPlayer()
    p.position.set(0, 2, 0)
    const o = { canJump: true, canSprint: false, canCrouch: false, groundHeight: () => 2 }
    for (let i = 0; i < 10; i++) stepPlayer(p, emptyInput(), 1 / 60, o)
    expect(p.position.y).toBe(2)
    expect(p.onGround).toBe(true)
    stepPlayer(p, { ...emptyInput(), jump: true }, 1 / 60, o)
    expect(p.position.y).toBeGreaterThan(2)
  })
})

describe('car handling', () => {
  const drive = (input: Partial<ReturnType<typeof emptyInput>>, frames: number, dt = 1 / 60, vehicle = createVehicleState(), player = createPlayer()) => {
    for (let i = 0; i < frames; i++) stepVehicle(player, vehicle, { ...emptyInput(), ...input }, dt, [], new THREE.Vector3(), { minX: -2000, maxX: 2000, minZ: -2000, maxZ: 2000 })
    return { vehicle, player }
  }

  it('launches hard then tapers toward top speed', () => {
    const early = drive({ forward: true }, 60).vehicle.speed
    const later = drive({ forward: true }, 60 * 8).vehicle.speed
    expect(early).toBeGreaterThan(5)
    expect(later).toBeGreaterThan(early)
    expect(later).toBeLessThanOrEqual(VEHICLE_MAX_SPEED)
    const gainEarly = early / 1
    const gainLate = (later - early) / 7
    expect(gainEarly).toBeGreaterThan(gainLate)
  })

  it('steers less per second at high speed than at low speed', () => {
    const low = drive({ forward: true, left: true }, 40)
    const lowYaw = Math.abs(low.player.yaw) / (40 / 60)
    const fast = createVehicleState(); fast.speed = 22
    const hi = drive({ forward: true, left: true }, 40, 1 / 60, fast)
    const hiYaw = Math.abs(hi.player.yaw) / (40 / 60)
    expect(hiYaw).toBeLessThan(lowYaw)
  })

  it('handbrake sheds speed faster than coasting and tightens the turn', () => {
    const a = createVehicleState(); a.speed = 20
    const b = createVehicleState(); b.speed = 20
    const coast = drive({}, 30, 1 / 60, a)
    const brake = drive({ crouch: true }, 30, 1 / 60, b)
    expect(brake.vehicle.speed).toBeLessThan(coast.vehicle.speed)
    const c = createVehicleState(); c.speed = 12
    const d = createVehicleState(); d.speed = 12
    const normalTurn = drive({ left: true }, 20, 1 / 60, c)
    const driftTurn = drive({ left: true, crouch: true }, 20, 1 / 60, d)
    expect(Math.abs(driftTurn.player.yaw)).toBeGreaterThan(Math.abs(normalTurn.player.yaw))
  })

  it('cannot tunnel through a thin wall at boost speed even on a long frame', () => {
    const vehicle = createVehicleState(); vehicle.speed = VEHICLE_BOOST_SPEED
    const player = createPlayer(new THREE.Vector3(0, 0, 10)) // heading -Z (yaw 0)
    const wall = { ax: -6, az: 0, bx: 6, bz: 0, r: 0.1 }
    for (let i = 0; i < 20; i++) stepVehicle(player, vehicle, { ...emptyInput(), forward: true, sprint: true }, 0.1, [wall], new THREE.Vector3(), { minX: -500, maxX: 500, minZ: -500, maxZ: 500 })
    expect(player.position.z).toBeGreaterThan(0)
    expect(vehicle.speed).toBe(0)
  })
})
