import { describe, expect, it } from 'vitest'
import {
  applyLiveTransforms, applyPeerTransforms, applyStudioMessage, emptyStudioCollab, pruneStudioPeers,
  STUDIO_PEER_TTL_SECONDS, studioCursors, studioPeerList,
} from './studioCollab'
import type { PresenceStudioState } from './presence'

const peer = (userId: string, extra: Partial<PresenceStudioState> = {}): PresenceStudioState => ({
  userId, cursor: null, selection: [], transforms: [], at: 0, ...extra,
})

describe('studio collaboration state', () => {
  it('upserts peers and keeps the newest cursor and selection', () => {
    let state = applyStudioMessage(emptyStudioCollab, peer('ava', { cursor: { x: 1, y: 0, z: 2 } }), 10)
    state = applyStudioMessage(state, peer('ava', { cursor: { x: 3, y: 0, z: 4 }, selection: ['obj-1'] }), 12)
    expect(studioPeerList(state)).toHaveLength(1)
    expect(state.peers.ava.cursor).toEqual({ x: 3, y: 0, z: 4 })
    expect(state.peers.ava.selection).toEqual(['obj-1'])
    expect(studioCursors(state).map(cursor => cursor.user_id)).toEqual(['ava'])
  })

  it('prunes peers that stopped speaking', () => {
    const state = applyStudioMessage(emptyStudioCollab, peer('ava'), 10)
    expect(pruneStudioPeers(state, 10 + STUDIO_PEER_TTL_SECONDS - 1)).toBe(state)
    expect(pruneStudioPeers(state, 10 + STUDIO_PEER_TTL_SECONDS + 1).peers).toEqual({})
  })

  it('hides peers without a cursor', () => {
    const state = applyStudioMessage(emptyStudioCollab, peer('ava'), 1)
    expect(studioCursors(state)).toEqual([])
  })
})

describe('live transform merge', () => {
  const objects = [
    { id: 'sofa', position: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 } },
    { id: 'lamp', position: { x: 1, y: 0, z: 1 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 } },
  ]

  it('applies a peer transform to objects the local editor is not touching', () => {
    const next = applyLiveTransforms(objects, [{ id: 'lamp', position: { x: 9, y: 0, z: 9 } }], new Set(['sofa']))
    expect(next.find(object => object.id === 'lamp')!.position).toEqual({ x: 9, y: 0, z: 9 })
    expect(next.find(object => object.id === 'sofa')!.position).toEqual({ x: 0, y: 0, z: 0 })
  })

  it('protects objects the local editor has selected', () => {
    const next = applyLiveTransforms(objects, [{ id: 'sofa', position: { x: 9, y: 0, z: 9 } }], new Set(['sofa']))
    expect(next).toBe(objects)
  })

  it('returns the same array when nothing changes', () => {
    const next = applyLiveTransforms(objects, [{ id: 'lamp', position: { x: 1, y: 0, z: 1 } }], new Set())
    expect(next).toBe(objects)
  })

  it('lets the newest peer heartbeat win when two collaborators drag one object', () => {
    const older = { ...peer('ava', { transforms: [{ id: 'lamp', position: { x: 5, y: 0, z: 5 } }], at: 10 }), lastSeen: 10 }
    const newer = { ...peer('bo', { transforms: [{ id: 'lamp', position: { x: 9, y: 0, z: 9 } }], at: 20 }), lastSeen: 20 }
    // Listed newest-first on purpose: ordering must come from `at`, not array order.
    const next = applyPeerTransforms(objects, [newer, older], new Set())
    expect(next.find(object => object.id === 'lamp')!.position).toEqual({ x: 9, y: 0, z: 9 })
  })

  it('merges rotation and scale without dropping untouched fields', () => {
    const next = applyLiveTransforms(objects, [{ id: 'lamp', rotation: { x: 0, y: 1, z: 0 } }], new Set())
    expect(next.find(object => object.id === 'lamp')!.rotation).toEqual({ x: 0, y: 1, z: 0 })
    expect(next.find(object => object.id === 'lamp')!.position).toEqual({ x: 1, y: 0, z: 1 })
  })
})
