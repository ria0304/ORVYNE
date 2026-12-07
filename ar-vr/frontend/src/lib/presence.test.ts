import { describe, expect, it } from 'vitest'
import {
  normalizePresencePlayer,
  presenceWebSocketUrl,
  reducePresence,
  type PresencePlayer,
} from './presence'

const player = (id: string, x = 0): PresencePlayer => ({
  userId: id,
  displayName: 'Neighbour',
  position: { x, y: 0, z: 0 },
  yaw: 0,
  room: null,
  avatar: { type: 'human', primary: 0x111111, secondary: 0x222222 },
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
    })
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

    const afterLeave = reducePresence(afterUpdate, { type: 'leave', user_id: 'a' })
    expect(afterLeave.map(p => p.userId)).toEqual(['b'])
  })

  it('returns the same array when nothing changed', () => {
    const current = [player('a')]
    expect(reducePresence(current, { type: 'leave', user_id: 'missing' })).toBe(current)
    expect(reducePresence(current, { type: 'update', player: null })).toBe(current)
  })
})

describe('presenceWebSocketUrl', () => {
  it('maps HTTP bases to authenticated, scoped WS URLs', () => {
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', 'a b')).toBe(
      'ws://127.0.0.1:8001/api/world/presence?token=a+b&scope=mall',
    )
    expect(presenceWebSocketUrl('https://orvyne.example', 'token', 'mall')).toBe(
      'wss://orvyne.example/api/world/presence?token=token&scope=mall',
    )
  })

  it('returns null without a base, token or scope', () => {
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', null)).toBeNull()
    expect(presenceWebSocketUrl('', 'token')).toBeNull()
    expect(presenceWebSocketUrl('not a url', 'token')).toBeNull()
    expect(presenceWebSocketUrl('http://127.0.0.1:8001', 'token', null)).toBeNull()
  })
})
