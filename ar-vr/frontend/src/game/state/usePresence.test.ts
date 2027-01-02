import { describe, expect, it } from 'vitest'
import { buildPresenceUpdate } from './usePresence'
import { gameEmoteToPresence, presenceEmoteToAvatar } from '../world/remotePlayers'
import { defaultAvatarSpec, normalizeAvatarModel } from '../../lib/avatarModel'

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

  it('publishes the saved body spec and fitted outfit, stripped for the wire', () => {
    const spec = normalizeAvatarModel({
      ...defaultAvatarSpec(),
      body: { height_m: 1.9, build: 1.15, shoulder_width: 1.1, head_scale: 0.95, leg_length: 1.08 },
      glb_url: 'data:model/gltf-binary;base64,QUJD',
      source: { width: 800, height: 1200 },
      limitations: ['must not ride presence frames'],
    })
    const update = buildPresenceUpdate(
      { x: 0, z: 0, yaw: 0 },
      {
        displayName: 'Ada',
        avatar: {
          type: 'human', primary: 0x654321, secondary: 0xa29bfe, modelSpec: spec,
          outfit: [{ kind: 'top', slot: 'top', color: '#654321', name: 'Silk top', fabric: ' silk ', easeMetres: 9 }],
        },
      },
    )
    const avatar = update.avatar as { modelSpec?: Record<string, unknown>; outfit: Record<string, unknown>[] }
    expect(avatar.modelSpec?.body).toMatchObject({ height_m: 1.9, build: 1.15 })
    expect(avatar.modelSpec).not.toHaveProperty('source')
    expect(avatar.modelSpec).not.toHaveProperty('limitations')
    expect(avatar.modelSpec).not.toHaveProperty('glb_url')
    expect(avatar.outfit[0]).toMatchObject({ fabric: 'silk', easeMetres: 0.06 })
    expect(JSON.stringify(update)).not.toMatch(/full_body_image|data:image/i)
  })

  it('keeps frames inside the gateway byte budget by shedding outfit URLs first', () => {
    const longUrl = `https://cdn.example/${'a'.repeat(220)}.png`
    const update = buildPresenceUpdate(
      { x: 0, z: 0, yaw: 0 },
      {
        displayName: 'Ada',
        avatar: {
          type: 'human', primary: 1, secondary: 2, modelSpec: defaultAvatarSpec(),
          outfit: Array.from({ length: 10 }, (_, i) => ({
            kind: 'top' as const, slot: 'top', color: '#111111', name: `Piece ${i}`,
            image_url: longUrl, asset_url: longUrl,
          })),
        },
      },
    )
    expect(new TextEncoder().encode(JSON.stringify(update)).length).toBeLessThanOrEqual(4096)
    const avatar = update.avatar as { modelSpec?: unknown; outfit: { image_url?: string; asset_url?: string }[] }
    expect(avatar.modelSpec).toBeTruthy()
    expect(avatar.outfit).toHaveLength(10)
    expect(avatar.outfit.every(piece => !piece.image_url && !piece.asset_url)).toBe(true)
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

  it('publishes the player Luna cosmetics (colours + accessory), sanitised', () => {
    const update = buildPresenceUpdate(
      { x: 0, z: 0, yaw: 0 },
      {
        displayName: 'Ada',
        avatar: { type: 'human', primary: 1, secondary: 2, outfit: [] },
        companion: {
          shellColor: '#223344', eyeColor: '#AABBCC', accentColor: 'not-a-colour',
          accessory: 'halo', drone: true,
        },
      },
    )
    expect(update.companion).toEqual({
      name: 'Luna', mode: 'following', accessory: 'halo',
      shell_color: '#223344', eye_color: '#aabbcc',
    })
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
