import { describe, expect, it } from 'vitest'
import {
  appendPresenceSocial,
  describeActivityError,
  normalizePresenceActivity,
  normalizePresenceObject,
  normalizePresencePlayer,
  normalizePresenceSocial,
  presenceWebSocketUrl,
  reducePresence,
  reducePresenceActivity,
  type PresencePlayer,
  type PresenceSocialMessage,
} from './presence'

const player = (id: string, x = 0): PresencePlayer => ({
  userId: id,
  displayName: 'Neighbour',
  position: { x, y: 0, z: 0 },
  yaw: 0,
  room: null,
  avatar: { type: 'human', primary: 0x111111, secondary: 0x222222 },
  companion: null,
  pets: [],
})

describe('normalizePresencePlayer', () => {
  it('accepts a valid server payload', () => {
    const result = normalizePresencePlayer({
      user_id: 'abc',
      display_name: 'Ava',
      position: { x: 1, y: 0, z: -2 },
      yaw: 0.5,
      room: 'mall',
      avatar: { type: 'elf', primary: 10, secondary: 20 },
    })
    expect(result).toEqual({
      userId: 'abc',
      displayName: 'Ava',
      position: { x: 1, y: 0, z: -2 },
      yaw: 0.5,
      room: 'mall',
      avatar: { type: 'elf', primary: 10, secondary: 20 },
      companion: null,
      pets: [],
      vehicle: null,
    })
  })

  it('normalises shared cruiser state and drops non-driving payloads', () => {
    const driving = normalizePresencePlayer({
      user_id: 'driver-1',
      position: { x: 4, y: 0, z: 2 },
      yaw: 1.2,
      avatar: { type: 'human', primary: 10, secondary: 20 },
      vehicle: { x: 4, z: 2, yaw: 999, speed: 120, driving: true },
    })
    expect(driving?.vehicle).toEqual({ x: 4, z: 2, yaw: Math.PI * 4, speed: 60, driving: true })
    const parked = normalizePresencePlayer({
      user_id: 'driver-2',
      position: { x: 0, y: 0, z: 0 },
      avatar: { type: 'human', primary: 10, secondary: 20 },
      vehicle: { x: 0, z: 0, yaw: 0, speed: 0, driving: false },
    })
    expect(parked?.vehicle).toBeNull()
  })

  it('normalises remote Luna and pet state without trusting raw shapes', () => {
    const result = normalizePresencePlayer({
      user_id: 'abc',
      position: { x: 0, y: 0, z: 0 },
      companion: {
        name: 'Nova', mode: 'following', accessory: 'halo',
        shell_color: '#223344', eye_color: '#AABBCC', accent_color: 'red',
      },
      pets: [
        { species: 'dog', name: 'Biscuit', coat_color: '#aabbcc', accessory: 'collar' },
        { species: 'dragon', name: 'Nope' },
        { species: 'cat', name: 'Miso' },
      ],
    })
    expect(result?.companion).toEqual({
      name: 'Nova', mode: 'following', accessory: 'halo',
      shellColor: '#223344', eyeColor: '#aabbcc',
    })
    expect(result?.pets).toHaveLength(2)
    expect(result?.pets[0]).toEqual({ species: 'dog', name: 'Biscuit', coatColor: '#aabbcc', accessory: 'collar' })
    expect(result?.pets[1].species).toBe('cat')
  })

  it('normalizes a shared model spec and worn outfit without trusting raw shapes', () => {
    const result = normalizePresencePlayer({
      user_id: 'abc',
      position: { x: 0, y: 0, z: 0 },
      avatar: {
        type: 'human',
        primary: 0x654321,
        secondary: 0xa29bfe,
        model_spec: {
          schema: 'orvyne.avatar/1',
          fingerprint: 'server-fp',
          body: { height_m: 1.9, build: 1.1, shoulder_width: 1, head_scale: 1, leg_length: 1 },
          palette: { skin: '#8d5524', hair: '#191414', top: '#654321', bottom: '#23283a', accent: '#a29bfe' },
          hair: { style: 'long', color: '#191414' },
          outfit: { top: '#654321', bottom: '#23283a' },
        },
        outfit: [
          { kind: 'top', slot: 'top', color: '#654321', name: 'Silk top', fabric: 'silk', ease_metres: 0.03, image_url: 'https://cdn.example/top.png' },
          { kind: 'dragon', slot: 'top' },
          { kind: 'accessory', slot: 'ring', asset_url: 'data:model/gltf-binary;base64,AAA', easeMetres: 9 },
          { kind: 'shoes', slot: 'wings', image_url: 'javascript:alert(1)', easeMetres: 'loose' },
        ],
      },
    })
    expect(result?.avatar.modelSpec?.body.height_m).toBe(1.9)
    expect(result?.avatar.modelSpec?.fingerprint).toBe('server-fp')
    expect(result?.avatar.outfit).toEqual([
      { kind: 'top', slot: 'top', color: '#654321', name: 'Silk top', fabric: 'silk', easeMetres: 0.03, image_url: 'https://cdn.example/top.png' },
      { kind: 'accessory', slot: 'ring', easeMetres: 0.06 },
      { kind: 'shoes' },
    ])
  })

  it('rejects payloads without an id or numeric position', () => {
    expect(normalizePresencePlayer({ position: { x: 0, y: 0, z: 0 } })).toBeNull()
    expect(normalizePresencePlayer({ user_id: 'a', position: { x: NaN, y: 0, z: 0 } })).toBeNull()
  })

  it('clamps unsafe values and falls back to a human palette', () => {
    const result = normalizePresencePlayer({
      user_id: 'abc',
      position: { x: 99999, y: -9999, z: 2 },
      yaw: 1e9,
      avatar: { type: 'dragon', primary: 1e30, secondary: -10 },
    })
    expect(result).not.toBeNull()
    expect(result!.position.x).toBe(1000)
    expect(result!.position.y).toBe(-5)
    expect(result!.yaw).toBeCloseTo(Math.PI * 4)
    expect(result!.avatar).toEqual({ type: 'human', primary: 0xffffff, secondary: 0 })
  })
})

describe('reducePresence', () => {
  it('replaces the list on a welcome message and deduplicates ids', () => {
    const next = reducePresence([player('stale')], {
      type: 'welcome',
      players: [player('a'), player('a'), player('b')],
    })
    expect(next.map(p => p.userId)).toEqual(['a', 'b'])
  })

  it('adds joins, applies updates and removes leaves', () => {
    const afterJoin = reducePresence([player('a')], { type: 'join', player: player('b') })
    expect(afterJoin.map(p => p.userId)).toEqual(['a', 'b'])

    const afterUpdate = reducePresence(afterJoin, {
      type: 'update',
      player: { ...player('b', 12), display_name: 'Bea' },
    })
    expect(afterUpdate.find(p => p.userId === 'b')).toMatchObject({ displayName: 'Bea', position: { x: 12 } })

    // A moved update must not drop the freshly-published identity/outfit.
    const dressed = player('b', 20)
    dressed.avatar = {
      type: 'human',
      primary: 0x654321,
      secondary: 0xa29bfe,
      outfit: [{ kind: 'top', slot: 'top', color: '#654321', name: 'Silk top' }],
    }
    const afterDressing = reducePresence(afterUpdate, { type: 'update', player: dressed })
    expect(afterDressing.find(p => p.userId === 'b')?.avatar.outfit).toEqual(dressed.avatar.outfit)

    // A moved update must also keep the coexisting cruiser snapshot.
    const driving = {
      ...player('b', 24),
      vehicle: { x: 24, z: 0, yaw: 0.5, speed: 8, driving: true },
    }
    const afterDriving = reducePresence(afterDressing, {
      type: 'update',
      player: {
        ...driving,
        vehicle: { x: 24, z: 0, yaw: 0.5, speed: 8, driving: true },
      },
    })
    expect(afterDriving.find(p => p.userId === 'b')?.vehicle).toEqual({ x: 24, z: 0, yaw: 0.5, speed: 8, driving: true })

    const afterLeave = reducePresence(afterUpdate, { type: 'leave', user_id: 'a' })
    expect(afterLeave.map(p => p.userId)).toEqual(['b'])
  })

  it('returns the same array when nothing changed', () => {
    const current = [player('a')]
    expect(reducePresence(current, { type: 'leave', user_id: 'missing' })).toBe(current)
    expect(reducePresence(current, { type: 'update', player: null })).toBe(current)
  })

  it('does not clone the player from the reconnect self snapshot', () => {
    const current = [player('a')]
    expect(reducePresence(current, { type: 'reconnect', player: player('me') })).toBe(current)
  })
})

describe('social presence', () => {
  it('normalizes chat and emote events while rejecting unsafe payloads', () => {
    expect(normalizePresenceSocial({
      type: 'chat', user_id: 'ava', display_name: 'Ava', text: '  hello there  ', at: 12,
    })).toMatchObject({ kind: 'chat', userId: 'ava', displayName: 'Ava', text: 'hello there' })
    expect(normalizePresenceSocial({
      type: 'emote', user_id: 'bea', display_name: 'Bea', emote: 'wave', at: 13,
    })).toMatchObject({ kind: 'emote', emote: 'wave', text: '' })
    expect(normalizePresenceSocial({ type: 'chat', user_id: 'ava', text: '   ' })).toBeNull()
    expect(normalizePresenceSocial({ type: 'emote', user_id: 'ava', emote: 'explode' })).toBeNull()
    expect(normalizePresenceSocial({ type: 'chat', user_id: '', text: 'hi' })).toBeNull()
  })

  it('appends without mutating and de-duplicates replayed ids', () => {
    const first: PresenceSocialMessage = {
      id: 'chat:a:1:hi', kind: 'chat', userId: 'a', displayName: 'Ava', text: 'hi', emote: null, at: 1,
    }
    const next = appendPresenceSocial([], first)
    expect(next).toEqual([first])
    expect(appendPresenceSocial(next, first)).toBe(next)
    const second = { ...first, id: 'chat:a:2:again', text: 'again', at: 2 }
    expect(appendPresenceSocial(next, second)).toEqual([first, second])
  })

  it('caps retained social messages at 40', () => {
    let messages: PresenceSocialMessage[] = []
    for (let i = 0; i < 45; i++) {
      messages = appendPresenceSocial(messages, {
        id: `chat:a:${i}:${i}`, kind: 'chat', userId: 'a', displayName: 'Ava', text: String(i), emote: null, at: i,
      })
    }
    expect(messages).toHaveLength(40)
    expect(messages[0].text).toBe('5')
    expect(messages[39].text).toBe('44')
  })
})

describe('presenceWebSocketUrl', () => {
  it('maps HTTP bases to scoped WS URLs without putting the JWT in the URL', () => {
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', 'a b')).toBe(
      'ws://127.0.0.1:8001/api/world/presence?scope=mall',
    )
    expect(presenceWebSocketUrl('https://orvyne.example', 'token', 'mall')).toBe(
      'wss://orvyne.example/api/world/presence?scope=mall',
    )
  })

  it('returns a cookie-authenticated URL without a token and null without a base or scope', () => {
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', null)).toBe(
      'ws://127.0.0.1:8001/api/world/presence?scope=mall',
    )
    expect(presenceWebSocketUrl('', 'token')).toBeNull()
    expect(presenceWebSocketUrl('not a url', 'token')).toBeNull()
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', 'token', null)).toBeNull()
  })
})


describe('shared presence activities', () => {
  const raw = {
    activity_id: 'abc123',
    kind: 'dance_circle',
    host_user_id: 'host-1',
    state: 'lobby',
    participants: [
      { user_id: 'host-1', display_name: 'Ava', joined_at: 10 },
      { user_id: 'host-1', display_name: 'duplicate', joined_at: 11 },
    ],
    min_participants: 2,
    started_at: null,
    completed_at: null,
  }

  it('normalizes a server activity and deduplicates participants', () => {
    const activity = normalizePresenceActivity(raw)
    expect(activity).not.toBeNull()
    expect(activity).toMatchObject({
      activityId: 'abc123',
      kind: 'dance_circle',
      hostUserId: 'host-1',
      state: 'lobby',
      minParticipants: 2,
    })
    expect(activity!.participants).toEqual([
      { userId: 'host-1', displayName: 'Ava', joinedAt: 10 },
    ])
  })

  it('rejects unknown activity kinds and malformed payloads', () => {
    expect(normalizePresenceActivity({ ...raw, kind: 'explode' })).toBeNull()
    expect(normalizePresenceActivity({ ...raw, activity_id: '' })).toBeNull()
    expect(normalizePresenceActivity(null)).toBeNull()
  })

  it('selects an activity from welcome and clears it when the server says it ended', () => {
    const fromWelcome = reducePresenceActivity(null, { type: 'welcome', activities: [raw] })
    expect(fromWelcome?.activityId).toBe('abc123')
    expect(reducePresenceActivity(fromWelcome, {
      type: 'activity', event: 'ended', activity: raw,
    })).toBeNull()
    const active = reducePresenceActivity(fromWelcome, {
      type: 'activity', event: 'started', activity: { ...raw, state: 'active', started_at: 20 },
    })
    expect(active?.state).toBe('active')
    expect(reducePresenceActivity(active, { type: 'update', player: null })).toBe(active)
  })

  it('describes activity errors without leaking server details', () => {
    expect(describeActivityError('too_far')).toContain('closer')
    expect(describeActivityError('needs_participants')).toContain('two')
    expect(describeActivityError('something-else')).toBe('That activity could not be updated.')
  })
})

describe('shared object presence', () => {
  it('normalizes bounded scalar object state', () => {
    const update = normalizePresenceObject({
      type: 'object', object_key: 'venue:orvyne-museum:display-1', kind: 'info_display',
      state: { page: 2, open: true, label: 'History', nested: { skip: 1 } }, user_id: 'ava', at: 10,
    })
    expect(update).toEqual({
      objectKey: 'venue:orvyne-museum:display-1', kind: 'info_display',
      state: { page: 2, open: true, label: 'History' }, userId: 'ava', at: 10,
    })
  })

  it('rejects unsafe object keys and missing state', () => {
    expect(normalizePresenceObject({ object_key: 'bad key!', state: {} })).toBeNull()
    expect(normalizePresenceObject({ object_key: 'ok', state: 'nope' })).toBeNull()
    expect(normalizePresenceObject(null)).toBeNull()
  })
})

describe('presence update ordering', () => {
  it('drops an out-of-order update older than the accepted one', () => {
    const current = [{ ...player('a', 10), updatedAt: 200 }]
    const stale = reducePresence(current, {
      type: 'update',
      player: { ...player('a', 1), updated_at: 100 },
    })
    expect(stale).toBe(current)
    expect(stale[0].position.x).toBe(10)

    const newer = reducePresence(current, {
      type: 'update',
      player: { ...player('a', 12), updated_at: 300 },
    })
    expect(newer[0].position.x).toBe(12)
    expect(newer[0].updatedAt).toBe(300)
  })
})
