import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createLuna, normalizeLunaAppearance, normalizeLunaProfile, wrapSpeechText } from './luna'
import { createPlayer } from './player'

describe('createLuna', () => {
  it('is a tiny robot, about half a metre tall', () => {
    const luna = createLuna()
    luna.mesh.updateMatrixWorld(true)
    const size = new THREE.Box3().setFromObject(luna.mesh).getSize(new THREE.Vector3())
    expect(size.y).toBeGreaterThan(0.3)
    expect(size.y).toBeLessThan(0.75)
  })

  it('follows the player without overwriting walking height and facing', () => {
    const luna = createLuna()
    const player = createPlayer(new THREE.Vector3(3, 0, 2))
    luna.mesh.rotation.y = 0
    luna.follow(player, 0.1, 0)
    expect(luna.mesh.position.y).toBeGreaterThan(0.3)
    expect(luna.mesh.position.y).toBeLessThan(1.0)
    expect(luna.mesh.rotation.y).not.toBeCloseTo(0, 4)
    luna.dispose()
  })

  it('keeps a comfortable distance instead of standing inside the player', () => {
    const luna = createLuna()
    const player = createPlayer(new THREE.Vector3(5, 0, 5))
    for (let i = 0; i < 240; i++) luna.follow(player, 1 / 60, i / 60)
    const distance = Math.hypot(luna.mesh.position.x - 5, luna.mesh.position.z - 5)
    expect(distance).toBeGreaterThan(0.5)
    expect(distance).toBeLessThan(2)
    luna.dispose()
  })

  it('does not walk through walls while following', () => {
    const luna = createLuna()
    const player = createPlayer(new THREE.Vector3(0, 0, 4))
    const wall = { ax: -6, az: 2, bx: 6, bz: 2, r: 0.12 }
    for (let i = 0; i < 300; i++) luna.follow(player, 1 / 60, i / 60, [wall])
    if (Math.abs(luna.mesh.position.x) < 6 && luna.mesh.position.z > 2) {
      expect(luna.mesh.position.z).toBeGreaterThanOrEqual(2 + 0.18 + 0.12 - 0.05)
    }
    luna.dispose()
  })

  it('applies the saved appearance and rejects invalid colours', () => {
    const luna = createLuna({ shellColor: '#112233', eyeColor: '#ff0000', accentColor: '#00ff00' })
    expect(luna.getAppearance()).toEqual({ shellColor: '#112233', eyeColor: '#ff0000', accentColor: '#00ff00', accessory: 'none' })
    luna.setAppearance({ shellColor: 'not-a-colour' })
    expect(luna.getAppearance().shellColor).toBe('#112233')
    expect(luna.getAppearance().eyeColor).toBe('#ff0000')
    luna.dispose()
  })

  it('toggles accessories without adding or removing robot parts', () => {
    const luna = createLuna()
    const childCount = luna.mesh.children.length
    luna.setAppearance({ accessory: 'halo' })
    expect(luna.getAppearance().accessory).toBe('halo')
    luna.setAppearance({ accessory: 'antenna' })
    expect(luna.getAppearance().accessory).toBe('antenna')
    luna.setAppearance({ accessory: 'bogus' as any })
    expect(luna.getAppearance().accessory).toBe('antenna')
    expect(luna.mesh.children.length).toBe(childCount)
    luna.dispose()
  })

  it('normalises partial and remote appearance payloads', () => {
    expect(normalizeLunaAppearance(null)).toEqual({ shellColor: '#4a3d67', eyeColor: '#00ffcc', accentColor: '#5d5185', accessory: 'none' })
    expect(normalizeLunaAppearance({ shellColor: '#ABCDEF' }).shellColor).toBe('#abcdef')
    const profile = normalizeLunaProfile({ name: '  Nova  ', theme: 'ember', accessory: 'visor' })
    expect(profile.name).toBe('Nova')
    expect(profile.theme).toBe('ember')
    expect(profile.accessory).toBe('visor')
    expect(normalizeLunaProfile({ theme: 'nonsense' as any }).theme).toBe('companion')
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

  it('wraps speech into a bounded bubble and marks truncation', () => {
    expect(wrapSpeechText('')).toEqual([])
    expect(wrapSpeechText('Hi there')).toEqual(['Hi there'])
    const wrapped = wrapSpeechText('word '.repeat(60), 20, 2)
    expect(wrapped.length).toBe(2)
    expect(wrapped[0].length).toBeLessThanOrEqual(20)
    expect(wrapped[1].endsWith('…')).toBe(true)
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
