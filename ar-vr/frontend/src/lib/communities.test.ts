import { describe, expect, it } from 'vitest'
import { normalizeCommunities, normalizeCommunity, normalizeDetail, normalizeMember, normalizePosts, roleLabel, statusLabel, visibilityLabel } from './communities'

const raw = {
  community_id: 'com_1', name: 'Evening Book Circle', description: 'Readers',
  category: 'reading', visibility: 'public', color: '#7fbfa8', rules: 'Be kind',
  owner_id: 'u1', owner_name: 'Ada', member_count: 4, my_role: 'member', my_status: 'active',
  created_at: '2026-12-10T10:00:00',
}

describe('community normalisation', () => {
  it('accepts a valid summary and clamps unknown values', () => {
    const community = normalizeCommunity(raw)!
    expect(community.communityId).toBe('com_1')
    expect(community.visibility).toBe('public')
    expect(community.myRole).toBe('member')
    expect(normalizeCommunity({ ...raw, visibility: 'secret', color: 'red', my_role: 'king' })).toMatchObject({
      visibility: 'public', color: '#7fbfa8', myRole: null,
    })
  })

  it('rejects malformed identities and deduplicates lists', () => {
    expect(normalizeCommunity({ name: 'No id' })).toBeNull()
    expect(normalizeCommunity({ community_id: 'com_1' })).toBeNull()
    expect(normalizeCommunities([raw, raw, { community_id: 'com_2', name: 'Two' }, null])).toHaveLength(2)
    expect(normalizeCommunities('nope')).toEqual([])
  })

  it('normalises members and details', () => {
    expect(normalizeMember({ user_id: 'u1', role: 'owner', status: 'active' })).toMatchObject({ userId: 'u1', role: 'owner' })
    expect(normalizeMember({ user_id: 'u1', role: 'king', status: 'active' })).toBeNull()
    expect(normalizeMember({ user_id: 'u1', role: 'member', status: 'ghost' })).toBeNull()
    const detail = normalizeDetail({ ...raw, members: [{ user_id: 'u1', role: 'owner', status: 'active' }] })!
    expect(detail.members).toHaveLength(1)
  })

  it('normalises the community wall', () => {
    const posts = normalizePosts([
      { post_id: 'p1', body: 'Hello', author_name: 'Ada', can_delete: true },
      { post_id: 'p2', body: '   ' },
      { body: 'No id' },
    ])
    expect(posts).toHaveLength(1)
    expect(posts[0].canDelete).toBe(true)
  })

  it('labels roles, statuses and visibility', () => {
    expect(roleLabel('owner')).toBe('Owner')
    expect(statusLabel('pending')).toBe('Request pending')
    expect(visibilityLabel('private')).toBe('Invitation only')
  })
})
