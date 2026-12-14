import { describe, expect, it } from 'vitest'
import {
  captureWorldSnapshot, companionOffsets, compareWorldSnapshots, totalTransitionMs,
  transitionOpacity, transitionStageAt, transitionTiming, type SnapshotInput,
} from './worldTransition'

function base(overrides: Partial<SnapshotInput> = {}): SnapshotInput {
  return {
    destinationId: null,
    player: { x: 4, z: 9, yaw: 0.5, pitch: 0.2 },
    cameraMode: 'follow',
    vehicle: { driving: false, x: -3, z: 7, yaw: 1.1 },
    companions: { luna: { x: 4.95, z: 8.75 }, pet: { x: 3.15, z: 9.55 } },
    clockSeconds: 412.5,
    seatedAt: null,
    ...overrides,
  }
}

describe('world transition continuity', () => {
  it('captures a defensive copy of the shared world state', () => {
    const input = base()
    const snapshot = captureWorldSnapshot(input)

    input.player.x = 999
    input.vehicle.x = 999
    input.companions.luna.x = 999

    expect(snapshot.player.x).toBe(4)
    expect(snapshot.vehicle.x).toBe(-3)
    expect(snapshot.companions.luna.x).toBe(4.95)
  })

  it('reports continuity when the cell swaps but the owned state survives', () => {
    const before = captureWorldSnapshot(base())
    const after = captureWorldSnapshot(base({
      destinationId: 'orvyne-museum',
      player: { x: 400, z: 248.5, yaw: Math.PI, pitch: 0.2 },
      companions: { luna: { x: 400.95, z: 248.25 }, pet: { x: 399.15, z: 249.05 } },
      vehicle: { driving: false, x: -3, z: 7, yaw: 1.1 },
      clockSeconds: 412.6,
    }))

    const result = compareWorldSnapshots(before, after)
    expect(result.continuous).toBe(true)
    expect(result.lost).toEqual([])
    expect(result.preserved).toEqual(
      expect.arrayContaining(['cameraMode', 'lookPitch', 'vehicle', 'companions', 'clock', 'seat']),
    )
  })

  it('flags a reset camera mode, pitch, car, companions or clock', () => {
    const before = captureWorldSnapshot(base())
    const after = captureWorldSnapshot(base({
      destinationId: 'orvyne-museum',
      player: { x: 400, z: 248.5, yaw: Math.PI, pitch: 0 },
      cameraMode: 'first',
      vehicle: { driving: false, x: 0, z: 0, yaw: 0 },
      companions: { luna: { x: 401.6, z: 249.4 }, pet: { x: 399.4, z: 250.2 } },
      clockSeconds: 0,
    }))

    const result = compareWorldSnapshots(before, after)
    expect(result.continuous).toBe(false)
    expect(result.lost).toEqual(
      expect.arrayContaining(['cameraMode', 'lookPitch', 'vehicle', 'companions', 'clock']),
    )
  })

  it('measures companion formation relative to the player', () => {
    const snapshot = captureWorldSnapshot(base())
    expect(companionOffsets(snapshot)).toEqual({
      luna: { x: expect.closeTo(0.95, 5), z: expect.closeTo(-0.25, 5) },
      pet: { x: expect.closeTo(-0.85, 5), z: expect.closeTo(0.55, 5) },
    })
  })

  it('holds full occlusion only for the short cell-swap moment', () => {
    expect(transitionOpacity(0)).toBe(0)
    expect(transitionOpacity(0.2)).toBeCloseTo(0.5)
    expect(transitionOpacity(0.45)).toBe(1)
    expect(transitionOpacity(0.5)).toBe(1)
    expect(transitionOpacity(1)).toBe(0)
  })

  it('walks through the transition stages in order', () => {
    const timing = transitionTiming(false)
    expect(transitionStageAt(0, timing)).toBe('visible')
    expect(transitionStageAt(1, timing)).toBe('closing')
    expect(transitionStageAt(timing.fadeOutMs + 1, timing)).toBe('occluded')
    expect(transitionStageAt(timing.fadeOutMs + timing.holdMs + 1, timing)).toBe('opening')
    expect(transitionStageAt(totalTransitionMs(timing), timing)).toBe('visible')
  })

  it('cuts the transition instantly for reduced motion', () => {
    const timing = transitionTiming(true)
    expect(totalTransitionMs(timing)).toBe(0)
    expect(transitionStageAt(0, timing)).toBe('visible')
  })
})
