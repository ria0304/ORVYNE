import { useEffect, useMemo, useState } from 'react'
import type { Notify } from '../hooks/useToast'
import {
  acceptFriendRequest,
  acceptHomeInvite,
  blockUser,
  cancelFriendRequest,
  createHomeInvite,
  declineFriendRequest,
  declineHomeInvite,
  getMySocialProfile,
  getHomeAccess,
  listActiveHomeVisits,
  listBlocks,
  listFriendRequests,
  listFriends,
  listHomeInvites,
  listNotifications,
  markNotificationRead,
  removeFriend,
  revokeHomeVisit,
  searchSocialUsers,
  sendFriendRequest,
  unblockUser,
  updateMySocialProfile,
  cancelHomeInvite,
  type FriendRequestItem,
  type HomeInviteItem,
  type HomeVisitSessionItem,
  type HomeVisitPolicy,
  type NotificationItem,
  type SocialProfile,
} from '../lib/social'

const cardStyle: React.CSSProperties = {
  width: 'min(980px, calc(100vw - 1.5rem))',
  maxHeight: 'calc(100vh - 1.5rem)',
  overflow: 'auto',
  padding: '1rem',
  background: 'var(--ory-glass-strong)',
  border: '1px solid var(--ory-gold)',
  borderRadius: 14,
  color: 'var(--ory-text)',
  backdropFilter: 'blur(16px)',
  boxShadow: 'var(--ory-shadow-lg)',
}

const small = { color: 'var(--ory-dim)', fontSize: '0.78rem' } as const
const btn = (active = false): React.CSSProperties => ({
  padding: '0.35rem 0.7rem',
  borderRadius: 8,
  border: '1px solid rgba(244,239,230,0.18)',
  background: active ? 'rgba(201,169,110,0.22)' : 'rgba(244,239,230,0.06)',
  color: 'var(--ory-ivory)',
  cursor: 'pointer',
})

type Tab = 'profile' | 'friends' | 'requests' | 'invites' | 'notifications' | 'blocks' | 'search'

export function SocialPanel({ toast, onClose, onVisitHostHome }: { toast: Notify; onClose: () => void; onVisitHostHome?: (hostUserId: string) => void }) {
  const [tab, setTab] = useState<Tab>('profile')
  const [me, setMe] = useState<SocialProfile | null>(null)
  const [friends, setFriends] = useState<SocialProfile[]>([])
  const [requests, setRequests] = useState<{ incoming: FriendRequestItem[]; outgoing: FriendRequestItem[] }>({ incoming: [], outgoing: [] })
  const [invites, setInvites] = useState<{ incoming: HomeInviteItem[]; outgoing: HomeInviteItem[] }>({ incoming: [], outgoing: [] })
  const [sessions, setSessions] = useState<HomeVisitSessionItem[]>([])
  const [notes, setNotes] = useState<NotificationItem[]>([])
  const [blocks, setBlocks] = useState<SocialProfile[]>([])
  const [q, setQ] = useState('')
  const [results, setResults] = useState<SocialProfile[]>([])
  const [busy, setBusy] = useState(false)
  const [profileDraft, setProfileDraft] = useState({
    display_name: '',
    bio: '',
    status: '',
    home_visit_policy: 'friends' as HomeVisitPolicy,
    allow_friend_requests: true,
    allow_invites: true,
    show_in_discovery: true,
    is_online_visible: true,
  })

  const reload = async () => {
    setBusy(true)
    try {
      const [m, f, r, i, n, b, sv] = await Promise.all([
        getMySocialProfile(),
        listFriends(),
        listFriendRequests(),
        listHomeInvites(),
        listNotifications(false),
        listBlocks(),
        listActiveHomeVisits(),
      ])
      setMe(m)
      setFriends(f.friends)
      setRequests(r)
      setInvites(i)
      setNotes(n.notifications)
      setBlocks(b.blocked)
      setSessions(sv.sessions)
      setProfileDraft({
        display_name: m.display_name || '',
        bio: m.bio || '',
        status: m.status || '',
        home_visit_policy: (m.home_visit_policy || 'friends') as HomeVisitPolicy,
        allow_friend_requests: m.allow_friend_requests ?? true,
        allow_invites: m.allow_invites ?? true,
        show_in_discovery: m.show_in_discovery ?? true,
        is_online_visible: m.is_online_visible ?? true,
      })
    } catch (e) {
      toast(`Social data could not be loaded: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { void reload() }, [])

  const doSearch = async () => {
    if (!q.trim()) return
    setBusy(true)
    try {
      const res = await searchSocialUsers(q.trim())
      setResults(res.users)
    } catch (e) {
      toast(`Search failed: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  const saveProfile = async () => {
    setBusy(true)
    try {
      await updateMySocialProfile(profileDraft)
      toast('Profile updated')
      await reload()
    } catch (e) {
      toast(`Save failed: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  const unreadCount = useMemo(() => notes.filter(n => !n.read_at).length, [notes])

  return (
    <div style={{ position: 'absolute', inset: 0, zIndex: 20, display: 'grid', placeItems: 'center', padding: 12, background: 'rgba(0,0,0,0.35)' }}>
      <section role="dialog" aria-label="Social hub" style={cardStyle}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <h3 style={{ margin: 0 }}>Social</h3>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <span style={small}>{me?.username ? `@${me.username}` : ''} {me?.display_name ? `· ${me.display_name}` : ''}</span>
            <button type="button" onClick={onClose} style={btn(false)}>Close</button>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
          {(['profile', 'friends', 'requests', 'invites', 'notifications', 'blocks', 'search'] as Tab[]).map(t => (
            <button key={t} type="button" onClick={() => setTab(t)} style={btn(tab === t)}>
              {t === 'notifications' ? `Notifications${unreadCount > 0 ? ` (${unreadCount})` : ''}` : t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>

        {busy && <p style={{ ...small, marginTop: 8 }}>Working…</p>}

        {tab === 'profile' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 8, maxWidth: 560 }}>
            <label style={small}>Display name
              <input value={profileDraft.display_name} onChange={e => setProfileDraft(p => ({ ...p, display_name: e.target.value }))} style={{ width: '100%', marginTop: 4, padding: 6, borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(0,0,0,0.25)', color: 'var(--ory-text)' }} />
            </label>
            <label style={small}>Status
              <input value={profileDraft.status} onChange={e => setProfileDraft(p => ({ ...p, status: e.target.value }))} style={{ width: '100%', marginTop: 4, padding: 6, borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(0,0,0,0.25)', color: 'var(--ory-text)' }} />
            </label>
            <label style={small}>Bio
              <textarea value={profileDraft.bio} onChange={e => setProfileDraft(p => ({ ...p, bio: e.target.value }))} rows={3} style={{ width: '100%', marginTop: 4, padding: 6, borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(0,0,0,0.25)', color: 'var(--ory-text)' }} />
            </label>
            <label style={small}>Home visit policy
              <select value={profileDraft.home_visit_policy} onChange={e => setProfileDraft(p => ({ ...p, home_visit_policy: e.target.value as HomeVisitPolicy }))} style={{ width: '100%', marginTop: 4, padding: 6, borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(0,0,0,0.25)', color: 'var(--ory-text)' }}>
                <option value="private">Private</option>
                <option value="friends">Friends only</option>
                <option value="invite">Invite only</option>
                <option value="public">Public</option>
              </select>
            </label>
            <label style={small}><input type="checkbox" checked={profileDraft.allow_friend_requests} onChange={e => setProfileDraft(p => ({ ...p, allow_friend_requests: e.target.checked }))} /> Allow friend requests</label>
            <label style={small}><input type="checkbox" checked={profileDraft.allow_invites} onChange={e => setProfileDraft(p => ({ ...p, allow_invites: e.target.checked }))} /> Allow invites</label>
            <label style={small}><input type="checkbox" checked={profileDraft.show_in_discovery} onChange={e => setProfileDraft(p => ({ ...p, show_in_discovery: e.target.checked }))} /> Show in discovery</label>
            <label style={small}><input type="checkbox" checked={profileDraft.is_online_visible} onChange={e => setProfileDraft(p => ({ ...p, is_online_visible: e.target.checked }))} /> Show online status</label>
            <div><button type="button" onClick={() => void saveProfile()} style={btn(true)}>Save profile</button></div>
          </div>
        )}

        {tab === 'friends' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
            {friends.length === 0 && <p style={small}>No friends yet.</p>}
            {friends.map(f => (
              <div key={f.user_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <div>
                  <div>{f.display_name || f.username || f.user_id}</div>
                  <div style={small}>@{f.username || '—'} · {f.status || 'No status'}</div>
                </div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button type="button" style={btn()} onClick={async () => {
                    try {
                      const acc = await getHomeAccess(f.user_id)
                      if (!acc.allowed) {
                        toast(`Not allowed (policy: ${acc.policy}). Ask for an invite.`)
                        return
                      }
                      if (!acc.has_active_session) {
                        toast('No active visit session. Ask them to invite you, then accept the invite first.')
                        return
                      }
                      toast('Loading host home (visitor mode)…')
                      onVisitHostHome?.(f.user_id)
                      onClose()
                    } catch (e) { toast(String(e instanceof Error ? e.message : e)) }
                  }}>Visit home</button>
                  <button type="button" style={btn()} onClick={async () => { try { await createHomeInvite(f.user_id); toast('Invite sent'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Invite home</button>
                  <button type="button" style={btn()} onClick={async () => { try { await removeFriend(f.user_id); toast('Removed friend'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Remove</button>
                  <button type="button" style={btn()} onClick={async () => { try { await blockUser(f.user_id); toast('Blocked'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Block</button>
                </div>
              </div>
            ))}
            {sessions.length > 0 && (
              <>
                <h4 style={{ margin: '8px 0 0' }}>Active home visits</h4>
                {sessions.map(s => (
                  <div key={s.session_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <div style={small}>Session {s.session_id.slice(0, 8)}… with {s.other_user?.display_name || s.other_user?.username || 'someone'}</div>
                    <button type="button" style={btn()} onClick={async () => { try { await revokeHomeVisit(s.session_id); toast('Visit ended'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>End/Leave</button>
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {tab === 'requests' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
            <div>
              <h4 style={{ margin: '0 0 6px' }}>Incoming</h4>
              {requests.incoming.length === 0 && <p style={small}>None</p>}
              {requests.incoming.map(r => (
                <div key={r.id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, marginBottom: 6, display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <div><div>{r.user?.display_name || r.user?.username || r.sender_id}</div><div style={small}>{r.message || 'No message'}</div></div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button type="button" style={btn(true)} onClick={async () => { try { await acceptFriendRequest(r.id); toast('Accepted'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Accept</button>
                    <button type="button" style={btn()} onClick={async () => { try { await declineFriendRequest(r.id); toast('Declined'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Decline</button>
                  </div>
                </div>
              ))}
            </div>
            <div>
              <h4 style={{ margin: '0 0 6px' }}>Outgoing</h4>
              {requests.outgoing.length === 0 && <p style={small}>None</p>}
              {requests.outgoing.map(r => (
                <div key={r.id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, marginBottom: 6, display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <div style={small}>{r.user?.display_name || r.user?.username || r.receiver_id}</div>
                  <button type="button" style={btn()} onClick={async () => { try { await cancelFriendRequest(r.id); toast('Cancelled'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Cancel</button>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'invites' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
            <div>
              <h4 style={{ margin: '0 0 6px' }}>Incoming invites</h4>
              {invites.incoming.length === 0 && <p style={small}>None</p>}
              {invites.incoming.map(inv => (
                <div key={inv.invite_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, marginBottom: 6, display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <div style={small}>From {inv.user?.display_name || inv.user?.username || inv.host_user_id} · {inv.status}</div>
                  {inv.status === 'pending' && (
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button type="button" style={btn(true)} onClick={async () => { try { const r = await acceptHomeInvite(inv.invite_id); toast(`Invite accepted (session ${r.session_id.slice(0,8)}…)`); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Accept</button>
                      <button type="button" style={btn()} onClick={async () => { try { await declineHomeInvite(inv.invite_id); toast('Declined'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Decline</button>
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div>
              <h4 style={{ margin: '0 0 6px' }}>Outgoing invites</h4>
              {invites.outgoing.length === 0 && <p style={small}>None</p>}
              {invites.outgoing.map(inv => (
                <div key={inv.invite_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, marginBottom: 6, display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <div style={small}>To {inv.user?.display_name || inv.user?.username || inv.invitee_user_id} · {inv.status}</div>
                  {inv.status === 'pending' && <button type="button" style={btn()} onClick={async () => { try { await cancelHomeInvite(inv.invite_id); toast('Cancelled'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Cancel</button>}
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'notifications' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
            {notes.length === 0 && <p style={small}>No notifications.</p>}
            {notes.map(n => (
              <div key={n.id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, opacity: n.read_at ? 0.7 : 1 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <strong>{n.title}</strong>
                  {!n.read_at && <button type="button" style={btn()} onClick={async () => { try { await markNotificationRead(n.id); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Mark read</button>}
                </div>
                {n.body && <div style={small}>{n.body}</div>}
                <div style={small}>{n.kind}{n.created_at ? ` · ${new Date(n.created_at).toLocaleString()}` : ''}</div>
              </div>
            ))}
          </div>
        )}

        {tab === 'blocks' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
            {blocks.length === 0 && <p style={small}>No blocked users.</p>}
            {blocks.map(b => (
              <div key={b.user_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, display: 'flex', justifyContent: 'space-between' }}>
                <span>{b.display_name || b.username || b.user_id}</span>
                <button type="button" style={btn()} onClick={async () => { try { await unblockUser(b.user_id); toast('Unblocked'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Unblock</button>
              </div>
            ))}
          </div>
        )}

        {tab === 'search' && (
          <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search username or display name" style={{ flex: '1 1 240px', padding: 6, borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(0,0,0,0.25)', color: 'var(--ory-text)' }} />
              <button type="button" style={btn(true)} onClick={() => void doSearch()}>Search</button>
            </div>
            {results.length === 0 && <p style={small}>No results yet.</p>}
            {results.map(u => (
              <div key={u.user_id} style={{ padding: 8, border: '1px solid rgba(244,239,230,0.12)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <div>
                  <div>{u.display_name || u.username || u.user_id}</div>
                  <div style={small}>@{u.username || '—'} · {u.status || 'No status'}</div>
                </div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {u.is_friend ? (
                    <>
                      <span style={small}>Friends</span>
                      <button type="button" style={btn()} onClick={async () => { try { await createHomeInvite(u.user_id); toast('Invite sent'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Invite home</button>
                    </>
                  ) : (
                    <button type="button" style={btn()} onClick={async () => { try { await sendFriendRequest({ user_id: u.user_id }); toast('Request sent'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Add friend</button>
                  )}
                  <button type="button" style={btn()} onClick={async () => { try { await blockUser(u.user_id); toast('Blocked'); await reload() } catch (e) { toast(String(e instanceof Error ? e.message : e)) } }}>Block</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}