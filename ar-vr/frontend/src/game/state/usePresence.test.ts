import { describe, expect, it } from 'vitest'
import { buildPresenceUpdate } from './usePresence'
import { gameEmoteToPresence, presenceEmoteToAvatar } from '../world/remotePlayers'

describe('buildPresenceUpdate', () => {
  it('builds a sanitiser-compatible update with avatar + outfit', () => {
    const update = buildPresenceUpdate(
      { x: 1.5, z: -3, yaw: 0.7 },
      {
        displayName: 'Ada',
        avatar: {
          type: 'elf', primary: 0x123456, secondary: 0xabcdef,
          outfit: [{ kind: 'dress', slot: 'dress', color: '#8D3F3A', name: 'Wrap dress' }],
        },
      },
    )
    expect(update.type).toBe('update')
    expect(update.position).toEqual({ x: 1.5, y: 0, z: -3 })
    expect(update.yaw).toBeCloseTo(0.7)
    expect(update.display_name).toBe('Ada')
    expect((update.avatar as { outfit: unknown[] }).outfit).toHaveLength(1)
    expect(update.room).toBe('orvyne-lane')
  })

  it('labels the room with the venue the player is inside', () => {
    const update = buildPresenceUpdate(
      { x: 410, z: 240, yaw: 1 },
      {
        displayName: 'Ada',
        room: 'orvyne-museum',
        avatar: { type: 'human', primary: 1, secondary: 2, outfit: [] },
      },
    )
    expect(update.room).toBe('orvyne-museum')
  })

  it('never carries private fields (no token, photo or memory)', () => {
    const update = buildPresenceUpdate(
      { x: 0, z: 0, yaw: 0 },
      { displayName: 'Bo', avatar: { type: 'human', primary: 1, secondary: 2, outfit: [] } },
    )
    const keys = Object.keys(update).join(' ')
    expect(keys).not.toMatch(/token|photo|memory|password/i)
  })
})

describe('emote mapping', () => {
  it('maps wire emotes onto rig emotes', () => {
    expect(presenceEmoteToAvatar('wave')).toBe('wave')
    expect(presenceEmoteToAvatar('dance')).toBe('dance')
    expect(presenceEmoteToAvatar('bow')).toBe('pose')
    expect(presenceEmoteToAvatar('clap')).toBe('pose')
    expect(presenceEmoteToAvatar('cheer')).toBe('wave')
    expect(presenceEmoteToAvatar('laugh')).toBe('twirl')
    expect(presenceEmoteToAvatar('something-else')).toBe('wave')
  })

  it('maps game emotes onto the wire vocabulary', () => {
    expect(gameEmoteToPresence('wave')).toBe('wave')
    expect(gameEmoteToPresence('dance')).toBe('dance')
    expect(gameEmoteToPresence('pose')).toBe('bow')
    expect(gameEmoteToPresence('twirl')).toBe('cheer')
  })
})
