import { api } from '../../lib/api'
import type { LookItem } from '../state/types'

/**
 * Social + creator clients (Pack 9). Friends/blocks/visits/commissions/
 * careers/communities live in the existing gateway social services;
 * swaps + diary are the game-shell additions in `game_social.py`.
 * Every call is authenticated by the shared api() helper.
 */

export interface RelationshipSummary {
  score: number
  tier: string
  tier_name: string
  to_next: number
}

export interface PublicPerson {
  id?: string
  user_id?: string
  display_name?: string
  name?: string
  username?: string
  relationship?: RelationshipSummary
  [key: string]: unknown
}

export const personId = (person: PublicPerson): string =>
  String(person.id ?? person.user_id ?? '')
export const personName = (person: PublicPerson): string =>
  String(person.display_name ?? person.name ?? person.username ?? 'Resident')

export async function listFriends(): Promise<PublicPerson[]> {
  const response = await api<{ friends: PublicPerson[] }>('/api/social/friends')
  return response.friends ?? []
}

export interface FriendRequestRow {
  id: number
  sender_id: string
  receiver_id: string
  message?: string
  user?: PublicPerson | null
}

export async function listFriendRequests(): Promise<{ incoming: FriendRequestRow[]; outgoing: FriendRequestRow[] }> {
  return api('/api/social/friend-requests')
}

export async function sendFriendRequest(userId: string): Promise<unknown> {
  return api('/api/social/friend-requests', {
    method: 'POST',
    body: JSON.stringify({ user_id: userId, message: 'Would love to swap style notes on the Lane.' }),
  })
}

export async function acceptFriendRequest(requestId: number): Promise<unknown> {
  return api('/api/social/friend-requests/accept', {
    method: 'POST',
    body: JSON.stringify({ request_id: requestId }),
  })
}

export async function listSuggestions(limit = 5): Promise<PublicPerson[]> {
  const response = await api<{ suggestions: PublicPerson[] }>(`/api/social/suggestions?limit=${limit}`)
  return response.suggestions ?? []
}

export async function blockUser(userId: string): Promise<unknown> {
  return api('/api/social/block', { method: 'POST', body: JSON.stringify({ user_id: userId }) })
}

export async function muteUser(userId: string): Promise<unknown> {
  return api('/api/social/mute', { method: 'POST', body: JSON.stringify({ user_id: userId, scope: 'chat' }) })
}

export async function reportUser(userId: string, reason = ''): Promise<unknown> {
  return api('/api/social/report', {
    method: 'POST',
    body: JSON.stringify({ target_user_id: userId, category: 'other', reason }),
  })
}

export type HomeVisitRole = 'visitor' | 'collaborator' | 'moderator'

export interface HomeInviteRow {
  invite_id: string
  host_user_id: string
  invitee_user_id: string
  status: string
  role?: HomeVisitRole
  expires_at?: string | null
  host?: PublicPerson | null
  invitee?: PublicPerson | null
}

export async function listHomeInvites(): Promise<{ incoming: HomeInviteRow[]; outgoing: HomeInviteRow[] }> {
  return api('/api/social/home-invites')
}

export async function inviteHomeVisit(friendId: string, role: HomeVisitRole = 'visitor'): Promise<unknown> {
  return api('/api/social/home-invites', {
    method: 'POST',
    body: JSON.stringify({ invitee_user_id: friendId, role }),
  })
}

export async function acceptHomeInvite(inviteId: string): Promise<{ session_id: string; host_user_id: string }> {
  return api('/api/social/home-invites/accept', {
    method: 'POST',
    body: JSON.stringify({ invite_id: inviteId }),
  })
}

export async function revokeHomeVisit(sessionId: string): Promise<unknown> {
  return api('/api/social/home-visits/revoke', {
    method: 'POST',
    body: JSON.stringify({ session_id: sessionId }),
  })
}

export interface HomeAccessGrantRow {
  grant_id: string
  host_user_id: string
  guest_user_id: string
  role: HomeVisitRole
  status: string
  note?: string
  created_at?: string | null
  updated_at?: string | null
}

export async function listHomeGrants(): Promise<{ given: HomeAccessGrantRow[]; received: HomeAccessGrantRow[] }> {
  return api('/api/social/home-grants')
}

export async function grantHomeAccess(
  guestUserId: string,
  role: HomeVisitRole = 'visitor',
  note = '',
): Promise<{ grant: HomeAccessGrantRow }> {
  return api('/api/social/home-grants', {
    method: 'POST',
    body: JSON.stringify({ guest_user_id: guestUserId, role, note }),
  })
}

export async function revokeHomeAccess(grantId: string): Promise<{ grant: HomeAccessGrantRow }> {
  return api(`/api/social/home-grants/${encodeURIComponent(grantId)}`, {
    method: 'DELETE',
  })
}

export interface ClosetSwap {
  swap_id: string
  owner_id: string
  borrower_id: string
  label: string
  look: { items: LookItem[] }
  day_index: number
  status: string
  direction?: string
  other_name?: string
}

export async function createSwap(friendId: string, label: string, items: LookItem[], dayIndex: number): Promise<ClosetSwap> {
  const response = await api<{ swap: ClosetSwap }>('/api/game/social/swaps', {
    method: 'POST',
    body: JSON.stringify({ friend_id: friendId, label, items, day_index: dayIndex }),
  })
  return response.swap
}

export async function listSwaps(dayIndex: number): Promise<ClosetSwap[]> {
  const response = await api<{ swaps: ClosetSwap[] }>(`/api/game/social/swaps?day_index=${dayIndex}`)
  return response.swaps ?? []
}

export async function returnSwap(swapId: string, dayIndex: number): Promise<unknown> {
  return api(`/api/game/social/swaps/${encodeURIComponent(swapId)}/return`, {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
}

export interface DiaryGarment {
  key: string
  name: string
  color: string
  category: string
  wears: number
  missions: string[]
  last_location: string
  noticed_by: string[]
}

export async function loadDiary(): Promise<{ garments: DiaryGarment[]; captures_total: number }> {
  return api('/api/game/social/diary')
}

export interface CareerTemplateRow {
  key: string
  title: string
  kind: string
  label: string
  target: number
  reward_xp: number
  reward_credits: number
  reward_reputation: number
}

export interface CareerRow {
  career_key: string
  title: string
  skill: string
  description: string
  xp: number
  level: number
  reputation: number
  credits_earned: number
  projects_completed: number
  templates?: CareerTemplateRow[]
}

export interface CareerProjectRow {
  project_id: string | number
  career_key: string
  template_key: string
  title: string
  requirements: Array<{ kind: string; target: number; label: string }>
  progress: Record<string, { current: number; target: number; met: boolean }>
  complete: boolean
  reward_xp: number
  reward_credits: number
  [key: string]: unknown
}

export async function listCareers(): Promise<CareerRow[]> {
  const response = await api<{ careers: CareerRow[] }>('/api/careers')
  return response.careers ?? []
}

export async function listCareerProjects(): Promise<CareerProjectRow[]> {
  const response = await api<{ projects: CareerProjectRow[] }>('/api/careers')
  return response.projects ?? []
}

export async function startCareerProject(careerKey: string, templateKey: string): Promise<CareerProjectRow> {
  return api<CareerProjectRow>(`/api/careers/${encodeURIComponent(careerKey)}/projects`, {
    method: 'POST',
    body: JSON.stringify({ template_key: templateKey }),
  })
}

export async function claimCareerProject(projectId: string | number): Promise<unknown> {
  return api(`/api/careers/projects/${encodeURIComponent(String(projectId))}/claim`, {
    method: 'POST',
    body: '{}',
  })
}

export interface CommissionRow {
  commission_id: string
  title: string
  prompt: string
  status: string
  rewards?: Record<string, unknown>
  current_step?: number
  total_steps?: number
}

export async function listCommissions(): Promise<CommissionRow[]> {
  const response = await api<{ commissions: CommissionRow[] }>('/api/commissions')
  return response.commissions ?? []
}

export async function acceptCommission(id: string): Promise<unknown> {
  return api(`/api/commissions/${encodeURIComponent(id)}/accept`, { method: 'POST', body: '{}' })
}

export async function dismissCommission(id: string): Promise<unknown> {
  return api(`/api/commissions/${encodeURIComponent(id)}/dismiss`, { method: 'POST', body: '{}' })
}

export async function claimCommission(id: string, requestId: string): Promise<unknown> {
  return api(`/api/commissions/${encodeURIComponent(id)}/claim`, {
    method: 'POST',
    body: JSON.stringify({ request_id: requestId }),
  })
}

export interface CommunityRow {
  community_id?: string
  id?: string
  name?: string
  title?: string
  description?: string
  [key: string]: unknown
}

export async function listCommunities(): Promise<CommunityRow[]> {
  const response = await api<{ communities?: CommunityRow[] } | CommunityRow[]>('/api/communities')
  if (Array.isArray(response)) return response
  return response.communities ?? []
}

export async function joinCommunity(id: string): Promise<unknown> {
  return api(`/api/communities/${encodeURIComponent(id)}/join`, { method: 'POST', body: '{}' })
}

export interface CommunityMemberRow {
  user_id: string
  name: string
  role: string
  status: string
  is_me?: boolean
  [key: string]: unknown
}

export interface CommunityDetail {
  community_id: string
  name: string
  description?: string
  category?: string
  my_role?: string | null
  my_status?: string | null
  members?: CommunityMemberRow[]
  [key: string]: unknown
}

export interface CommunityPostRow {
  post_id: string
  author_name?: string
  body: string
  [key: string]: unknown
}

export async function createCommunity(input: { name: string; description: string; category: string }): Promise<CommunityDetail> {
  return api<CommunityDetail>('/api/communities', {
    method: 'POST',
    body: JSON.stringify({ name: input.name, description: input.description, category: input.category, visibility: 'public' }),
  })
}

export async function getCommunity(id: string): Promise<CommunityDetail> {
  return api<CommunityDetail>(`/api/communities/${encodeURIComponent(id)}`)
}

export async function listCommunityPosts(id: string): Promise<CommunityPostRow[]> {
  const response = await api<{ posts: CommunityPostRow[] }>(`/api/communities/${encodeURIComponent(id)}/posts`)
  return response.posts ?? []
}

export async function createCommunityPost(id: string, body: string): Promise<CommunityPostRow> {
  return api<CommunityPostRow>(`/api/communities/${encodeURIComponent(id)}/posts`, {
    method: 'POST',
    body: JSON.stringify({ body }),
  })
}

export async function decideCommunityMember(id: string, targetUserId: string, action: 'approve' | 'reject' | 'ban'): Promise<unknown> {
  return api(`/api/communities/${encodeURIComponent(id)}/members/${encodeURIComponent(targetUserId)}/decide`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
}

export interface CommunityProgress {
  community_id: string
  xp: number
  level: number
  tier: string
  level_floor: number
  next_level_xp: number | null
  next_tier: string | null
  member_count: number
  post_count: number
  event_count: number
}

export interface CommunityEventRow {
  event_id: string
  community_id: string
  title: string
  description: string
  kind: string
  status: string
  start_at: string | null
  end_at: string | null
  location_id: string | null
  max_participants: number | null
  current_participants: number
  participants: string[]
  joined: boolean
  created_by?: string | null
}

export async function getCommunityProgress(id: string): Promise<CommunityProgress> {
  return api<CommunityProgress>(`/api/communities/${encodeURIComponent(id)}/progress`)
}

export async function listCommunityEvents(id: string): Promise<CommunityEventRow[]> {
  const response = await api<{ events?: CommunityEventRow[] }>(`/api/communities/${encodeURIComponent(id)}/events`)
  return response.events ?? []
}

export async function createCommunityEvent(id: string, input: {
  title: string
  description?: string
  kind?: string
  start_at: string
  end_at?: string | null
  location_id?: string | null
  max_participants?: number | null
}): Promise<CommunityEventRow> {
  return api<CommunityEventRow>(`/api/communities/${encodeURIComponent(id)}/events`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export async function joinCommunityEvent(id: string, eventId: string): Promise<CommunityEventRow> {
  return api<CommunityEventRow>(`/api/communities/${encodeURIComponent(id)}/events/${encodeURIComponent(eventId)}/join`, {
    method: 'POST', body: '{}',
  })
}

export async function leaveCommunityEvent(id: string, eventId: string): Promise<CommunityEventRow> {
  return api<CommunityEventRow>(`/api/communities/${encodeURIComponent(id)}/events/${encodeURIComponent(eventId)}/leave`, {
    method: 'POST', body: '{}',
  })
}

export async function cancelCommunityEvent(id: string, eventId: string): Promise<CommunityEventRow> {
  return api<CommunityEventRow>(`/api/communities/${encodeURIComponent(id)}/events/${encodeURIComponent(eventId)}`, {
    method: 'DELETE',
  })
}

export interface CommunityProjectRow {
  project_id: string
  community_id: string
  creator_id: string
  title: string
  description: string
  goal_points: number
  current_points: number
  reward_xp: number
  status: string
  contributor_count: number
}

export interface CommunityProposalRow {
  proposal_id: string
  community_id: string
  author_id: string
  title: string
  description: string
  kind: string
  status: string
  yes_votes: number
  no_votes: number
  my_vote: string | null
}

export async function listCommunityProjects(id: string): Promise<CommunityProjectRow[]> {
  const res = await api<{ projects?: CommunityProjectRow[] }>(`/api/communities/${encodeURIComponent(id)}/projects`)
  return res.projects ?? []
}

export async function createCommunityProject(id: string, input: {
  title: string
  description?: string
  goal_points?: number
}): Promise<CommunityProjectRow> {
  return api(`/api/communities/${encodeURIComponent(id)}/projects`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export async function contributeCommunityProject(id: string, projectId: string, points = 10): Promise<CommunityProjectRow> {
  return api(`/api/communities/${encodeURIComponent(id)}/projects/${encodeURIComponent(projectId)}/contribute`, {
    method: 'POST',
    body: JSON.stringify({ points }),
  })
}

export async function listCommunityProposals(id: string): Promise<CommunityProposalRow[]> {
  const res = await api<{ proposals?: CommunityProposalRow[] }>(`/api/communities/${encodeURIComponent(id)}/proposals`)
  return res.proposals ?? []
}

export async function createCommunityProposal(id: string, input: {
  title: string
  description?: string
  kind?: string
}): Promise<CommunityProposalRow> {
  return api(`/api/communities/${encodeURIComponent(id)}/proposals`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export async function voteCommunityProposal(id: string, proposalId: string, vote: 'yes' | 'no'): Promise<CommunityProposalRow> {
  return api(`/api/communities/${encodeURIComponent(id)}/proposals/${encodeURIComponent(proposalId)}/vote`, {
    method: 'POST',
    body: JSON.stringify({ vote }),
  })
}

export async function resolveCommunityProposal(id: string, proposalId: string): Promise<CommunityProposalRow> {
  return api(`/api/communities/${encodeURIComponent(id)}/proposals/${encodeURIComponent(proposalId)}/resolve`, {
    method: 'POST',
    body: '{}',
  })
}

export interface PetRow {
  pet_id: string
  species: string
  name: string
  coat_color: string
  accessory: string
  mood?: string
  needs?: Record<string, number>
  cooldowns?: Record<string, number>
  [key: string]: unknown
}

export async function listPets(): Promise<PetRow[]> {
  const response = await api<{ pets: PetRow[] }>('/api/pets')
  return response.pets ?? []
}

export async function adoptPet(species: string, name: string, coatColor: string): Promise<PetRow> {
  return api<PetRow>('/api/pets/adopt', {
    method: 'POST',
    body: JSON.stringify({ species, name, coat_color: coatColor }),
  })
}

export async function carePet(petId: string, action: string): Promise<PetRow> {
  return api<PetRow>(`/api/pets/${encodeURIComponent(petId)}/care`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
}

export async function updatePet(petId: string, patch: { accessory?: string; name?: string; coat_color?: string }): Promise<PetRow> {
  return api<PetRow>(`/api/pets/${encodeURIComponent(petId)}`, {
    method: 'PUT',
    body: JSON.stringify(patch),
  })
}

export interface MemoryEntryRow {
  memory_id: string
  source: string
  title: string
  at?: string | null
  detail?: Record<string, unknown>
  [key: string]: unknown
}

export interface MemoryFavouriteRow {
  memory_id: string
  snapshot?: { source?: string; title?: string; at?: string | null; detail?: Record<string, unknown> }
  [key: string]: unknown
}

export async function loadTimeline(sources?: string[]): Promise<MemoryEntryRow[]> {
  const query = sources?.length ? `?sources=${encodeURIComponent(sources.join(','))}` : ''
  const response = await api<{ memories: MemoryEntryRow[] }>(`/api/memories/timeline${query}`)
  return response.memories ?? []
}

export async function listMemoryFavourites(): Promise<MemoryFavouriteRow[]> {
  const response = await api<{ favourites: MemoryFavouriteRow[] }>('/api/memories/favourites')
  return response.favourites ?? []
}

export async function addMemoryFavourite(memoryId: string, snapshot: { source: string; title: string; at?: string | null; detail?: Record<string, unknown> }): Promise<unknown> {
  return api('/api/memories/favourites', {
    method: 'POST',
    body: JSON.stringify({ memory_id: memoryId, snapshot }),
  })
}

export async function removeMemoryFavourite(memoryId: string): Promise<unknown> {
  return api(`/api/memories/favourites/${encodeURIComponent(memoryId)}`, { method: 'DELETE' })
}

export interface CollectionSummaryRow {
  collection_id: string
  name: string
  kind: string
  updated_at: string | null
  item_count: number
  room_count: number
  [key: string]: unknown
}

export async function listCollections(): Promise<CollectionSummaryRow[]> {
  const response = await api<{ collections: CollectionSummaryRow[] }>('/api/collections')
  return response.collections ?? []
}

export async function saveCollection(name: string, payload: Record<string, unknown>): Promise<unknown> {
  return api('/api/collections', {
    method: 'POST',
    body: JSON.stringify({ name, kind: 'room-layout', payload }),
  })
}

export async function restoreCollection(collectionId: string): Promise<unknown> {
  return api(`/api/collections/${encodeURIComponent(collectionId)}/restore`, {
    method: 'POST',
    body: '{}',
  })
}

export async function deleteCollection(collectionId: string): Promise<unknown> {
  return api(`/api/collections/${encodeURIComponent(collectionId)}`, { method: 'DELETE' })
}

export interface ReminderRow {
  reminder_id: string
  text: string
  due_at?: string | null
  overdue?: boolean
  [key: string]: unknown
}

export async function listReminders(): Promise<ReminderRow[]> {
  const response = await api<{ reminders: ReminderRow[] }>('/api/luna/reminders')
  return response.reminders ?? []
}

export async function createReminder(text: string, dueAtIso: string): Promise<ReminderRow> {
  return api<ReminderRow>('/api/luna/reminders', {
    method: 'POST',
    body: JSON.stringify({ text, due_at: dueAtIso }),
  })
}

export async function completeReminder(reminderId: string): Promise<unknown> {
  return api(`/api/luna/reminders/${encodeURIComponent(reminderId)}/complete`, {
    method: 'POST',
    body: '{}',
  })
}

export async function submitMinigame(game: string, score: number, dayIndex: number): Promise<{ scored: boolean; xp_awarded?: number; replayed?: boolean; reason?: string }> {
  return api('/api/game/events/minigame', {
    method: 'POST',
    body: JSON.stringify({ game, score, day_index: dayIndex }),
  })
}

export interface SideQuest {
  quest_id: string
  kind: string
  title: string
  venue_id: string
  venue_label: string
  theme_tags: string[]
  prompt: string
  day_index: number
}

export async function rollQuest(dayIndex: number): Promise<SideQuest> {
  const response = await api<{ quest: SideQuest }>('/api/game/events/quests/roll', {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
  return response.quest
}

export async function completeQuest(items: LookItem[], dayIndex: number): Promise<{ rewards: { coins: number; xp: number; multiplier: number }; replayed: boolean; rating: { total: number } }> {
  return api('/api/game/events/quests/complete', {
    method: 'POST',
    body: JSON.stringify({ items, day_index: dayIndex }),
  })
}

export interface DailyCommission {
  commission_id: string
  title: string
  venue_id: string
  venue_label: string
  theme_tags: string[]
  prompt: string
  day_index: number
  completed: boolean
}

export async function rollCommissions(dayIndex: number): Promise<DailyCommission[]> {
  const response = await api<{ commissions: DailyCommission[] }>('/api/game/events/commissions/roll', {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
  return response.commissions ?? []
}

export async function completeCommission(
  commissionId: string,
  items: LookItem[],
  dayIndex: number,
): Promise<{ commission: DailyCommission; rewards: { coins: number; xp: number; multiplier: number }; replayed: boolean; rating: { total: number } }> {
  return api('/api/game/events/commissions/complete', {
    method: 'POST',
    body: JSON.stringify({ commission_id: commissionId, items, day_index: dayIndex }),
  })
}

export interface TravelResult {
  climate: string
  practicality: number
  style_total: number
  total: number
  rewards: { coins: number; xp: number }
  replayed: boolean
}

export async function packTravel(climate: string, items: LookItem[], dayIndex: number): Promise<TravelResult> {
  return api<TravelResult>('/api/game/events/travel/pack', {
    method: 'POST',
    body: JSON.stringify({ climate, items, day_index: dayIndex }),
  })
}

export async function claimGardenSecret(dayIndex: number): Promise<{ xp_awarded: number; unlock: string; replayed: boolean }> {
  return api('/api/game/events/secrets/garden/claim', {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
}

export async function claimRooftopSecret(dayIndex: number): Promise<{ xp_awarded: number; unlock: string; replayed: boolean }> {
  return api('/api/game/events/secrets/rooftop/claim', {
    method: 'POST',
    body: JSON.stringify({ day_index: dayIndex }),
  })
}

export interface DailyClaimResult {
  success: boolean
  amount: number
  /** Present on the daily claim ("date") and the weekly claim ("week"). */
  date?: string
  week?: string
  replayed?: boolean
  transaction_id?: number
  wallet?: { credits?: number }
}

/** Claim the once-per-day social/visit credit reward (server derives the key). */
export async function dailyClaim(): Promise<DailyClaimResult> {
  return api<DailyClaimResult>('/api/economy/daily-claim', {
    method: 'POST',
    body: '{}',
  })
}

/** Claim the once-per-week social/visit credit reward (server derives the key). */
export async function weeklyClaim(): Promise<DailyClaimResult> {
  return api<DailyClaimResult>('/api/economy/weekly-claim', {
    method: 'POST',
    body: '{}',
  })
}
