import { describe, expect, it } from 'vitest'
import type { PresencePlayer } from '../../lib/presence'
import { RemotePlayerLayer } from './remotePlayers'

const player = (overrides: Partial<PresencePlayer> = {}): PresencePlayer => ({
  userId: 'user-1',
  displayName: 'Ada',
  position: { x: 0, y: 0, z: 0 },
  yaw: 0,
  room: 'city',
  avatar: {
    type: 'elf', primary: 0x8d3f3a, secondary: 0xd8b98a,
    outfit: [{ kind: 'dress', slot: 'dress', color: '#8D3F3A', name: 'Wrap dress' }],
  },
  companion: null,
  pets: [],
  ...overrides,
})

describe('RemotePlayerLayer', () => {
  it('creates a dressed rig per remote player and eases toward reported positions', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player()])
    expect(layer.size).toBe(1)
    layer.sync([player({ position: { x: 6, y: 0, z: 0 } })])
    for (let i = 0; i < 40; i++) layer.update(0.1, i * 0.1)
    const [pos] = layer.positions()
    expect(pos.x).toBeGreaterThan(5.5)
    layer.dispose()
    expect(layer.size).toBe(0)
  })

  it('removes rigs for players who left', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player(), player({ userId: 'user-2', displayName: 'Bo' })])
    expect(layer.size).toBe(2)
    layer.sync([player()])
    expect(layer.size).toBe(1)
    layer.dispose()
  })

  it('culls far visitors on low-quality devices but brings them back', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player()])
    const mesh = () => (layer as unknown as {
      rigs: Map<string, { presence: { mesh: { visible: boolean } } }>
    }).rigs.get('user-1')!.presence.mesh
    layer.update(0.1, 0, {}, { x: 200, z: 200 }, 'low')
    expect(mesh().visible).toBe(false)
    layer.update(0.1, 0.1, {}, { x: 0, z: 0 }, 'high')
    expect(mesh().visible).toBe(true)
    layer.dispose()
  })

  it('applies a remote emote exactly once per nonce', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player()])
    layer.update(0.05, 1, { 'user-1': { emote: 'dance', nonce: 1 } })
    // Second tick with the same nonce must not restart the emote window.
    layer.update(0.05, 1.05, { 'user-1': { emote: 'dance', nonce: 1 } })
    const rigs = (layer as unknown as {
      rigs: Map<string, { emoteUntil: number }>
    }).rigs
    // dance window is 4s from t=1 → until 5; a restart at 1.05 would give 5.05.
    expect(rigs.get('user-1')?.emoteUntil).toBeCloseTo(5, 5)
    layer.dispose()
  })
})
