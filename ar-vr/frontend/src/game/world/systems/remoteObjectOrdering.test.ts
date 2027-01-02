import { describe, expect, it } from 'vitest'
import { acceptRemoteObjectUpdate, type RemoteObjectSeen } from './remoteObjectOrdering'

const update = (nonce: number, version?: number) => ({
  state: { open: true },
  userId: 'peer',
  nonce,
  version,
})

describe('remote object ordering', () => {
  it('applies a newer version and remembers it', () => {
    const seen: RemoteObjectSeen = { nonce: 3, version: 7 }
    const decision = acceptRemoteObjectUpdate(seen, update(4, 8))
    expect(decision).toEqual({ accept: true, nonce: 4, version: 8 })
  })

  it('drops a broadcast with an older version even when its nonce is newer', () => {
    const decision = acceptRemoteObjectUpdate({ nonce: 3, version: 7 }, update(4, 6))
    expect(decision.accept).toBe(false)
    expect(decision.nonce).toBe(4)
    expect(decision.version).toBe(7)
  })

  it('drops replayed nonces', () => {
    expect(acceptRemoteObjectUpdate({ nonce: 9, version: 2 }, update(9, 99)).accept).toBe(false)
    expect(acceptRemoteObjectUpdate({ nonce: 9, version: 2 }, update(8, 99)).accept).toBe(false)
  })

  it('accepts an unversioned update on a new nonce and keeps the known version', () => {
    const decision = acceptRemoteObjectUpdate({ nonce: 1, version: 5 }, update(2))
    expect(decision).toEqual({ accept: true, nonce: 2, version: 5 })
  })

  it('accepts the first broadcast for an object', () => {
    expect(acceptRemoteObjectUpdate({ nonce: 0, version: -1 }, update(1, 1))).toEqual({ accept: true, nonce: 1, version: 1 })
  })
})
