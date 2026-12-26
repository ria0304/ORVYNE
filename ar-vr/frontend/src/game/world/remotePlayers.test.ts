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

  it('renders a shared cruiser while the owner drives and hides the avatar inside', () => {
    const layer = new RemotePlayerLayer()
    const driving = player({
      position: { x: 4, y: 0, z: 2 },
      vehicle: { x: 4, z: 2, yaw: 1.2, speed: 8, driving: true },
    })
    layer.sync([driving])
    const rig = (layer as unknown as {
      rigs: Map<string, { car: unknown; presence: { mesh: { visible: boolean } } }>
    }).rigs.get('user-1')!
    expect(rig.car).toBeTruthy()
    expect(layer.group.children.some(child => child.name === 'remote-car:user-1')).toBe(true)
    layer.update(0.1, 0, {}, { x: 4, z: 2 }, 'high')
    expect(rig.presence.mesh.visible).toBe(false)
    // Parking removes the car and shows the avatar again.
    layer.sync([player({ position: { x: 6, y: 0, z: 2 }, vehicle: null })])
    expect(rig.car).toBeNull()
    layer.update(0.1, 0.1, {}, { x: 6, z: 2 }, 'high')
    expect(rig.presence.mesh.visible).toBe(true)
    layer.dispose()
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

  it('snaps to a far reported position (portal/teleport) instead of sliding', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player()])
    layer.update(0.1, 0)
    layer.sync([player({ position: { x: 60, y: 0, z: -40 } })])
    layer.update(0.016, 0.1)
    const [pos] = layer.positions()
    expect(pos.x).toBeCloseTo(60, 3)
    expect(pos.z).toBeCloseTo(-40, 3)
    layer.dispose()
  })

  it('still eases (does not snap) for ordinary nearby movement', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player()])
    layer.sync([player({ position: { x: 2, y: 0, z: 0 } })])
    layer.update(0.016, 0.1)
    const [pos] = layer.positions()
    expect(pos.x).toBeGreaterThan(0)
    expect(pos.x).toBeLessThan(1)
    layer.dispose()
  })

  it('renders the peer Luna companion and first pet beside their avatar', () => {
    const layer = new RemotePlayerLayer()
    layer.sync([player({
      companion: {
        name: 'Luna', mode: 'following', accessory: 'visor',
        shellColor: '#223344', eyeColor: '#aabbcc', accentColor: '#ddeeff',
      },
      pets: [{ species: 'cat', name: 'Miso', coatColor: '#c9a96e', accessory: 'collar' }],
    })])
    const names = layer.group.children.map(child => child.name)
    expect(names).toContain('remote-luna:user-1')
    expect(names).toContain('remote-pet:user-1')
    layer.update(0.1, 1, {}, { x: 0, z: 0 }, 'high')
    const luna = layer.group.children.find(child => child.name === 'remote-luna:user-1')!
    expect(luna.visible).toBe(true)
    // Docked Luna disappears; removing the player cleans companions up too.
    layer.sync([player({ companion: { name: 'Luna', mode: 'docked', accessory: 'none' } })])
    expect(layer.group.children.map(child => child.name)).not.toContain('remote-luna:user-1')
    layer.sync([])
    expect(layer.group.children).toHaveLength(0)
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
