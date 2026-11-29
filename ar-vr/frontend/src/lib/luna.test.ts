import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createLuna } from './luna'
import { createPlayer } from './player'

describe('createLuna', () => {
  it('follows the player without overwriting walking height and facing', () => {
    const luna = createLuna()
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    luna.mesh.rotation.y = 0
    luna.follow(player, 0.1, 0)
    expect(luna.mesh.position.y).toBeGreaterThan(0.7)
    expect(luna.mesh.rotation.y).not.toBeCloseTo(0, 4)
    luna.dispose()
  })

  it('runs and restarts reactions independently of following', () => {
    const luna = createLuna()
    luna.mesh.position.y = 0.5
    luna.doReaction()
    luna.animateReaction(0.1)
    expect(luna.mesh.position.y).not.toBeCloseTo(0.5, 5)
    luna.animateReaction(0.25)
    expect(luna.mesh.position.y).toBeCloseTo(0.5, 5)
    luna.doReaction()
    luna.animateReaction(0.1)
    expect(luna.mesh.position.y).not.toBeCloseTo(0.5, 5)
    luna.dispose()
  })

  it('stores the reported battery level within safe bounds', () => {
    const luna = createLuna()
    luna.setBattery(42.6)
    expect(luna.getBattery()).toBeCloseTo(42.6)
    luna.setBattery(-5)
    expect(luna.getBattery()).toBe(0)
    luna.setBattery(150)
    expect(luna.getBattery()).toBe(100)
    luna.dispose()
  })
})
