import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { cameraPose, createPlayer, createVehicleState, dampVector, defaultOptions, emptyInput, snapTurnStep, stepPlayer, stepVehicle, VEHICLE_BOOST_SPEED, VEHICLE_MAX_SPEED, xrFeetFromRig, xrMoveDelta, XR_MOVE_SPEED } from './player'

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
