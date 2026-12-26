import { api } from './api'

export type HomeVisitPolicy = 'private' | 'friends' | 'invite' | 'public'

export interface SocialProfile {
  user_id: string
  username: string
  display_name: string
  email?: string | null
  bio: string
  status: string
  profile_photo_url?: string | null
  interests: string[]
  friends_count: number
  home_visit_policy: HomeVisitPolicy
  show_in_discovery: boolean
  allow_friend_requests: boolean
  is_online_visible: boolean
  is_online?: boolean
  allow_invites?: boolean
  avatar?: {
    avatar_type: string
    primary_color: string
    secondary_color: string
    generation_status?: string
  }
  is_friend?: boolean
  friend_request_status?: string | null
  friend_request_direction?: 'incoming' | 'outgoing' | null
}

export interface FriendRequestItem {
  id: number
  sender_id: string
  receiver_id: string
  message: string
  created_at?: string | null
  user: SocialProfile
}

export interface NotificationItem {
  id: number
  kind: string
  title: string
  body: string
  payload: Record<string, unknown>
  read_at?: string | null
  created_at?: string | null
}

export interface HomeInviteItem {
  invite_id: string
  host_user_id: string
  invitee_user_id: string
  status: string
  expires_at?: string | null
  created_at?: string | null
  user?: SocialProfile
}

export interface HomeVisitSessionItem {
  session_id: string
  invite_id?: string | null
  host_user_id: string
  visitor_user_id: string
  status: string
  created_at?: string | null
  other_user?: SocialProfile
}

export async function getMySocialProfile(): Promise<SocialProfile> {
  return api<SocialProfile>('/api/social/me/profile')
}

export async function updateMySocialProfile(body: Partial<{
  display_name: string
  bio: string
  status: string
  profile_photo_url: string | null
  is_online_visible: boolean
  allow_friend_requests: boolean
  allow_invites: boolean
  show_in_discovery: boolean
  home_visit_policy: HomeVisitPolicy
  interests: string[]
}>) {
  return api('/api/social/me/profile', { method: 'PUT', body: JSON.stringify(body) })
}

export async function searchSocialUsers(q: string) {
  const qs = new URLSearchParams({ q })
  return api<{ users: SocialProfile[] }>(`/api/social/users/search?${qs.toString()}`)
}

export async function getSocialUser(userId: string) {
  return api<SocialProfile>(`/api/social/users/${encodeURIComponent(userId)}`)
}

export async function listFriends() {
  return api<{ friends: SocialProfile[] }>('/api/social/friends')
}

export async function listSuggestions() {
  return api<{ suggestions: SocialProfile[] }>('/api/social/suggestions')
}

export async function sendFriendRequest(payload: { user_id?: string; username?: string; message?: string }) {
  return api('/api/social/friend-requests', { method: 'POST', body: JSON.stringify(payload) })
}

export async function listFriendRequests() {
  return api<{ incoming: FriendRequestItem[]; outgoing: FriendRequestItem[] }>('/api/social/friend-requests')
}

export async function acceptFriendRequest(requestId: number) {
  return api('/api/social/friend-requests/accept', { method: 'POST', body: JSON.stringify({ request_id: requestId }) })
}

export async function declineFriendRequest(requestId: number) {
  return api('/api/social/friend-requests/decline', { method: 'POST', body: JSON.stringify({ request_id: requestId }) })
}

export async function cancelFriendRequest(requestId: number) {
  return api('/api/social/friend-requests/cancel', { method: 'POST', body: JSON.stringify({ request_id: requestId }) })
}

export async function removeFriend(userId: string) {
  return api(`/api/social/friends/${encodeURIComponent(userId)}`, { method: 'DELETE' })
}

export async function blockUser(userId: string) {
  return api('/api/social/block', { method: 'POST', body: JSON.stringify({ user_id: userId }) })
}

export async function unblockUser(userId: string) {
  return api('/api/social/unblock', { method: 'POST', body: JSON.stringify({ user_id: userId }) })
}

export async function listBlocks() {
  return api<{ blocked: SocialProfile[] }>('/api/social/blocks')
}

export async function listNotifications(unreadOnly = false) {
  const qs = new URLSearchParams(unreadOnly ? { unread_only: 'true' } : {})
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return api<{ notifications: NotificationItem[] }>(`/api/social/notifications${suffix}`)
}

export async function markNotificationRead(id: number) {
  return api(`/api/social/notifications/${id}/read`, { method: 'POST' })
}

export async function createHomeInvite(inviteeUserId: string, expiresInMinutes = 60) {
  return api<{ success: boolean; invite_id: string; expires_at?: string }>('/api/social/home-invites', {
    method: 'POST',
    body: JSON.stringify({ invitee_user_id: inviteeUserId, expires_in_minutes: expiresInMinutes }),
  })
}

export async function listHomeInvites() {
  return api<{ incoming: HomeInviteItem[]; outgoing: HomeInviteItem[] }>('/api/social/home-invites')
}

export async function acceptHomeInvite(inviteId: string) {
  return api<{ success: boolean; session_id: string; host_user_id: string }>('/api/social/home-invites/accept', {
    method: 'POST',
    body: JSON.stringify({ invite_id: inviteId }),
  })
}

export async function declineHomeInvite(inviteId: string) {
  return api('/api/social/home-invites/decline', { method: 'POST', body: JSON.stringify({ invite_id: inviteId }) })
}

export async function cancelHomeInvite(inviteId: string) {
  return api('/api/social/home-invites/cancel', { method: 'POST', body: JSON.stringify({ invite_id: inviteId }) })
}

export async function listActiveHomeVisits() {
  return api<{ sessions: HomeVisitSessionItem[] }>('/api/social/home-visits/active')
}

export async function revokeHomeVisit(sessionId: string) {
  return api('/api/social/home-visits/revoke', { method: 'POST', body: JSON.stringify({ session_id: sessionId }) })
}

export async function getHomeAccess(hostUserId: string) {
  return api<{ allowed: boolean; policy: HomeVisitPolicy; has_active_session: boolean }>(`/api/social/home-access/${encodeURIComponent(hostUserId)}`)
}

export async function getHomeStarterFor(hostUserId: string) {
  return api<any>(`/api/home/starter/for/${encodeURIComponent(hostUserId)}`)
}

export async function getHomeBatisseGeometryFor(hostUserId: string) {
  return api<any>(`/api/home/batisse-geometry/${encodeURIComponent(hostUserId)}`)
}

export async function muteUser(userId: string, scope: 'all' | 'chat' = 'all') {
  return api('/api/social/mute', { method: 'POST', body: JSON.stringify({ user_id: userId, scope }) })
}
export async function unmuteUser(userId: string, scope: 'all' | 'chat' = 'all') {
  return api('/api/social/unmute', { method: 'POST', body: JSON.stringify({ user_id: userId, scope }) })
}
export async function listMutes() {
  return api<{ muted: Array<SocialProfile & { scope?: string }> }>('/api/social/mutes')
}
export async function reportUser(payload: { target_user_id: string; category: 'harassment'|'spam'|'inappropriate'|'impersonation'|'other'; reason?: string; context?: Record<string, unknown> }) {
  return api<{ success: boolean; report_id: string; status: string }>('/api/social/report', { method: 'POST', body: JSON.stringify(payload) })
}
export async function listModerationReports(status?: string) {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  return api<{ reports: any[] }>(`/api/moderation/reports${qs}`)
}
export async function resolveModerationReport(reportId: string, payload: { status: 'reviewing'|'resolved'|'dismissed'; resolution_note?: string }) {
  return api(`/api/moderation/reports/${encodeURIComponent(reportId)}/resolve`, { method: 'POST', body: JSON.stringify(payload) })
}
export async function giftCredits(receiverUserId: string, amount: number, note = '', idempotencyKey?: string) {
  return api('/api/economy/gift', { method: 'POST', body: JSON.stringify({ receiver_user_id: receiverUserId, kind: 'credits', amount, note, idempotency_key: idempotencyKey }) })
}
export async function giftItem(receiverUserId: string, productId: string, note = '', idempotencyKey?: string) {
  return api('/api/economy/gift', { method: 'POST', body: JSON.stringify({ receiver_user_id: receiverUserId, kind: 'item', product_id: productId, note, idempotency_key: idempotencyKey }) })
}
export async function listGifts() { return api<{ gifts: any[] }>('/api/economy/gifts') }
export async function createTrade(payload: { receiver_user_id: string; offer_credits?: number; offer_items?: Array<{product_id:string;qty:number}>; request_credits?: number; request_items?: Array<{product_id:string;qty:number}>; note?: string }) {
  return api('/api/economy/trades', { method: 'POST', body: JSON.stringify(payload) })
}
export async function listTrades() { return api<{ trades: any[] }>('/api/economy/trades') }
export async function acceptTrade(tradeId: string) { return api('/api/economy/trades/accept', { method: 'POST', body: JSON.stringify({ trade_id: tradeId }) }) }
export async function declineTrade(tradeId: string) { return api('/api/economy/trades/decline', { method: 'POST', body: JSON.stringify({ trade_id: tradeId }) }) }
export async function cancelTrade(tradeId: string) { return api('/api/economy/trades/cancel', { method: 'POST', body: JSON.stringify({ trade_id: tradeId }) }) }
export async function dailyClaim(idempotencyKey?: string) { return api('/api/economy/daily-claim', { method: 'POST', body: JSON.stringify({ idempotency_key: idempotencyKey }) }) }
export async function weeklyClaim(idempotencyKey?: string) { return api('/api/economy/weekly-claim', { method: 'POST', body: JSON.stringify({ idempotency_key: idempotencyKey }) }) }
export async function adminAdjustCredits(payload: { user_id: string; amount: number; reason: string; kind?: 'admin_adjustment'|'refund'; idempotency_key?: string }) {
  return api('/api/economy/admin/adjust-credits', { method: 'POST', body: JSON.stringify(payload) })
}