import { describe, expect, it } from 'vitest'
import { applyPresence, editorBadge, emptyPresence, mergeSceneDocuments, pruneCollabPresence, visibleCursors } from './collab'

describe('collaboration presence', () => {
  it('merges heartbeat responses and lists active editors', () => {
    const joined = applyPresence(emptyPresence, {
      self: 'me',
      peers: [{ user_id: 'peer', label: 'Peer', color: '#60a5fa', cursor: { x: 1, y: 0, z: 2 } }],
      active_editors: [{ user_id: 'me' }, { user_id: 'peer' }],
    })
    expect(joined.self).toBe('me')
    expect(joined.activeEditors).toEqual(['me', 'peer'])
    expect(editorBadge(joined)).toBe('2 collaborators')
    expect(visibleCursors(joined).map(peer => peer.user_id)).toEqual(['peer'])
  })

  it('prunes peers whose heartbeat went stale', () => {
    const now = 1000
    const presence = applyPresence(emptyPresence, {
      self: 'me',
      peers: [
        { user_id: 'fresh', label: 'Fresh', color: '#fff', updated_at: now - 5 },
        { user_id: 'stale', label: 'Stale', color: '#fff', updated_at: now - 120 },
        { user_id: 'timeless', label: 'Timeless', color: '#fff' },
      ],
      active_editors: [{ user_id: 'me' }, { user_id: 'fresh' }, { user_id: 'stale' }],
    }, now)
    expect(presence.peers.map(peer => peer.user_id)).toEqual(['fresh', 'timeless'])
    expect(presence.activeEditors).toEqual(['me', 'fresh'])
    expect(pruneCollabPresence(presence, now)).toBe(presence)
  })

  it('hides peers without a valid cursor', () => {
    const presence = applyPresence(emptyPresence, {
      peers: [{ user_id: 'idle', label: 'Idle', color: '#fff' }],
    })
    expect(visibleCursors(presence)).toEqual([])
    expect(editorBadge(emptyPresence)).toBe('Only you')
  })
})

describe('three-way scene merge', () => {
  const base = { objects: [{ id: 'sofa', x: 0 }, { id: 'lamp', x: 0 }] } as any
  it('keeps edits to different objects from both editors', () => {
    const local = { objects: [{ id: 'sofa', x: 5 }, { id: 'lamp', x: 0 }] } as any
    const remote = { objects: [{ id: 'sofa', x: 0 }, { id: 'lamp', x: 9 }] } as any
    const merged = mergeSceneDocuments(base, local, remote)
    expect(merged.conflicts).toEqual([])
    expect(Object.fromEntries(merged.data.objects.map((item: any) => [item.id, item.x]))).toEqual({ sofa: 5, lamp: 9 })
  })

  it('reports the same object changed differently on both sides', () => {
    const local = { objects: [{ id: 'sofa', x: 5 }, { id: 'lamp', x: 0 }] } as any
    const remote = { objects: [{ id: 'sofa', x: 7 }, { id: 'lamp', x: 0 }] } as any
    expect(mergeSceneDocuments(base, local, remote).conflicts).toEqual(['sofa'])
  })

  it('honours deletions from one side', () => {
    const local = { objects: [{ id: 'sofa', x: 0 }] } as any
    const remote = base
    const merged = mergeSceneDocuments(base, local, remote)
    expect(merged.data.objects.map((item: any) => item.id)).toEqual(['sofa'])
  })
})
