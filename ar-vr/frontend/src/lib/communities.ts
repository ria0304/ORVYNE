import { api } from './api'

export const COMMUNITY_CATEGORIES = [
  'fashion', 'architecture', 'art', 'photography', 'jewellery',
  'gardening', 'sports', 'reading', 'neighbourhood', 'business', 'lifestyle',
] as const

export type CommunityCategory = typeof COMMUNITY_CATEGORIES[number]
export type CommunityVisibility = 'public' | 'invite' | 'private'
export type CommunityRole = 'owner' | 'moderator' | 'member'
export type CommunityMemberStatus = 'active' | 'pending' | 'invited' | 'banned'

export interface CommunitySummary {
  communityId: string
  name: string
  description: string
  category: string
  visibility: CommunityVisibility
  color: string
  rules: string
  ownerId: string
  ownerName: string
  memberCount: number
  myRole: CommunityRole | null
  myStatus: CommunityMemberStatus | null
  createdAt: string | null
}

export interface CommunityMember {
  userId: string
  name: string
  role: CommunityRole
  status: CommunityMemberStatus
  joinedAt: string | null
  isMe: boolean
}

export interface CommunityPost {
  postId: string
  userId: string
  authorName: string
  body: string
  createdAt: string | null
  canDelete: boolean
}

export interface CommunityDetail extends CommunitySummary {
  members: CommunityMember[]
}

export interface FriendSummary {
  user_id: string
  display_name?: string
  username?: string
}

const HEX = /^#[0-9a-fA-F]{6}$/
const VISIBILITIES = new Set(['public', 'invite', 'private'])
const ROLES = new Set(['owner', 'moderator', 'member'])
const STATUSES = new Set(['active', 'pending', 'invited', 'banned'])

const asRecord = (value: unknown): Record<string, unknown> =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}

const asString = (value: unknown, fallback = ''): string => (typeof value === 'string' ? value : fallback)

export function normalizeCommunity(raw: unknown): CommunitySummary | null {
  const value = asRecord(raw)
  const communityId = asString(value.community_id).trim()
  const name = asString(value.name).trim()
  if (!communityId || !name) return null
  const visibility = asString(value.visibility)
  const role = asString(value.my_role)
  const status = asString(value.my_status)
  return {
    communityId,
    name: name.slice(0, 80),
    description: asString(value.description).slice(0, 500),
    category: asString(value.category, 'lifestyle'),
    visibility: (VISIBILITIES.has(visibility) ? visibility : 'public') as CommunityVisibility,
    color: HEX.test(asString(value.color)) ? asString(value.color) : '#7fbfa8',
    rules: asString(value.rules).slice(0, 1000),
    ownerId: asString(value.owner_id),
    ownerName: asString(value.owner_name, 'Resident'),
    memberCount: Math.max(0, Number(value.member_count) || 0),
    myRole: ROLES.has(role) ? role as CommunityRole : null,
    myStatus: STATUSES.has(status) ? status as CommunityMemberStatus : null,
    createdAt: asString(value.created_at) || null,
  }
}

export function normalizeCommunities(raw: unknown): CommunitySummary[] {
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  const out: CommunitySummary[] = []
  for (const item of raw) {
    const community = normalizeCommunity(item)
    if (!community || seen.has(community.communityId)) continue
    seen.add(community.communityId)
    out.push(community)
  }
  return out
}

export function normalizeMember(raw: unknown): CommunityMember | null {
  const value = asRecord(raw)
  const userId = asString(value.user_id).trim()
  const role = asString(value.role)
  const status = asString(value.status)
  if (!userId || !ROLES.has(role) || !STATUSES.has(status)) return null
  return {
    userId,
    name: asString(value.name, `Resident ${userId.slice(0, 6)}`),
    role: role as CommunityRole,
    status: status as CommunityMemberStatus,
    joinedAt: asString(value.joined_at) || null,
    isMe: value.is_me === true,
  }
}

export function normalizeDetail(raw: unknown): CommunityDetail | null {
  const summary = normalizeCommunity(raw)
  if (!summary) return null
  const members = Array.isArray(asRecord(raw).members)
    ? (asRecord(raw).members as unknown[]).map(normalizeMember).filter((m): m is CommunityMember => !!m)
    : []
  return { ...summary, members }
}

export function normalizePost(raw: unknown): CommunityPost | null {
  const value = asRecord(raw)
  const postId = asString(value.post_id).trim()
  const body = asString(value.body).trim()
  if (!postId || !body) return null
  return {
    postId,
    userId: asString(value.user_id),
    authorName: asString(value.author_name, 'Resident'),
    body: body.slice(0, 1000),
    createdAt: asString(value.created_at) || null,
    canDelete: value.can_delete === true,
  }
}

export function normalizePosts(raw: unknown): CommunityPost[] {
  if (!Array.isArray(raw)) return []
  return raw.map(normalizePost).filter((post): post is CommunityPost => !!post)
}

export const visibilityLabel = (visibility: CommunityVisibility): string =>
  visibility === 'public' ? 'Public' : visibility === 'invite' ? 'Request to join' : 'Invitation only'

export const roleLabel = (role: CommunityRole | null): string =>
  role === 'owner' ? 'Owner' : role === 'moderator' ? 'Moderator' : role === 'member' ? 'Member' : ''

export const statusLabel = (status: CommunityMemberStatus | null): string =>
  status === 'active' ? 'Member' : status === 'pending' ? 'Request pending' : status === 'invited' ? 'Invited' : status === 'banned' ? 'Banned' : ''

// ── API ───────────────────────────────────────────────────────────────

const encode = (value: string) => encodeURIComponent(value)

export async function listCommunities(query = '', category = ''): Promise<{ discover: CommunitySummary[]; mine: CommunitySummary[] }> {
  const params = new URLSearchParams()
  if (query.trim()) params.set('query', query.trim())
  if (category) params.set('category', category)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  const data = await api<{ discover?: unknown; mine?: unknown }>(`/api/communities${suffix}`)
  return { discover: normalizeCommunities(data?.discover), mine: normalizeCommunities(data?.mine) }
}

export async function createCommunity(body: { name: string; description?: string; category?: string; visibility?: CommunityVisibility }): Promise<CommunitySummary> {
  const raw = await api<unknown>('/api/communities', { method: 'POST', body: JSON.stringify(body) })
  const community = normalizeCommunity(raw)
  if (!community) throw new Error('The gateway returned an invalid community')
  return community
}

export async function getCommunity(communityId: string): Promise<CommunityDetail> {
  const detail = normalizeDetail(await api<unknown>(`/api/communities/${encode(communityId)}`))
  if (!detail) throw new Error('The gateway returned an invalid community')
  return detail
}

export async function updateCommunity(communityId: string, patch: Partial<{ name: string; description: string; visibility: CommunityVisibility; category: string; rules: string }>): Promise<void> {
  await api(`/api/communities/${encode(communityId)}`, { method: 'PUT', body: JSON.stringify(patch) })
}

export async function disbandCommunity(communityId: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}`, { method: 'DELETE' })
}

export async function joinCommunity(communityId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/api/communities/${encode(communityId)}/join`, { method: 'POST' })
}

export async function leaveCommunity(communityId: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/leave`, { method: 'POST' })
}

export async function listMembers(communityId: string): Promise<{ members: CommunityMember[]; canModerate: boolean; canManageRoles: boolean }> {
  const data = await api<{ members?: unknown; can_moderate?: boolean; can_manage_roles?: boolean }>(`/api/communities/${encode(communityId)}/members`)
  return {
    members: Array.isArray(data?.members) ? data.members.map(normalizeMember).filter((m): m is CommunityMember => !!m) : [],
    canModerate: data?.can_moderate === true,
    canManageRoles: data?.can_manage_roles === true,
  }
}

export async function inviteToCommunity(communityId: string, userId: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/invite`, { method: 'POST', body: JSON.stringify({ user_id: userId }) })
}

export async function decideMember(communityId: string, userId: string, action: 'approve' | 'reject' | 'ban'): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/members/${encode(userId)}/decide`, { method: 'POST', body: JSON.stringify({ action }) })
}

export async function kickMember(communityId: string, userId: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/members/${encode(userId)}`, { method: 'DELETE' })
}

export async function setMemberRole(communityId: string, userId: string, role: 'moderator' | 'member'): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/members/${encode(userId)}/role`, { method: 'PUT', body: JSON.stringify({ role }) })
}

export async function listPosts(communityId: string): Promise<CommunityPost[]> {
  const data = await api<{ posts?: unknown }>(`/api/communities/${encode(communityId)}/posts`)
  return normalizePosts(data?.posts)
}

export async function createPost(communityId: string, body: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/posts`, { method: 'POST', body: JSON.stringify({ body }) })
}

export async function deletePost(communityId: string, postId: string): Promise<void> {
  await api(`/api/communities/${encode(communityId)}/posts/${encode(postId)}`, { method: 'DELETE' })
}

export async function listFriends(): Promise<FriendSummary[]> {
  const data = await api<unknown>('/api/social/friends')
  const list = Array.isArray(data) ? data : Array.isArray((data as { friends?: unknown })?.friends) ? (data as { friends: unknown[] }).friends : []
  return list.flatMap(item => {
    const value = asRecord(item)
    const userId = asString(value.user_id)
    if (!userId) return []
    return [{ user_id: userId, display_name: asString(value.display_name), username: asString(value.username) }]
  })
}
