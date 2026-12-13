import { useCallback, useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { ApiError } from '../lib/api'
import {
  COMMUNITY_CATEGORIES, createCommunity, createPost, decideMember, deletePost, disbandCommunity,
  getCommunity, inviteToCommunity, joinCommunity, kickMember, leaveCommunity, listCommunities,
  listFriends, listMembers, listPosts, roleLabel, setMemberRole, statusLabel, updateCommunity, visibilityLabel,
  type CommunityDetail, type CommunityMember, type CommunityPost, type CommunitySummary,
  type CommunityVisibility, type FriendSummary,
} from '../lib/communities'

const btn = (active = false): React.CSSProperties => ({
  padding: '0.3rem 0.65rem', borderRadius: 8, border: '1px solid rgba(244,239,230,0.18)',
  background: active ? 'rgba(201,169,110,0.22)' : 'rgba(244,239,230,0.06)',
  color: 'var(--ory-ivory)', cursor: 'pointer', fontSize: '0.72rem',
})
const small = { color: 'var(--ory-dim)', fontSize: '0.72rem' } as const
const inputStyle: React.CSSProperties = {
  width: '100%', boxSizing: 'border-box', padding: '0.4rem 0.55rem', borderRadius: 8,
  border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)', fontSize: '0.78rem',
}
const errText = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e))

export function CommunitiesPanel({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const [discover, setDiscover] = useState<CommunitySummary[]>([])
  const [mine, setMine] = useState<CommunitySummary[]>([])
  const [tab, setTab] = useState<'discover' | 'mine'>('discover')
  const [selected, setSelected] = useState<CommunityDetail | null>(null)
  const [members, setMembers] = useState<{ list: CommunityMember[]; canModerate: boolean; canManageRoles: boolean }>({ list: [], canModerate: false, canManageRoles: false })
  const [posts, setPosts] = useState<CommunityPost[]>([])
  const [friends, setFriends] = useState<FriendSummary[]>([])
  const [draft, setDraft] = useState('')
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', description: '', category: 'lifestyle', visibility: 'public' as CommunityVisibility })
  const [searchQuery, setSearchQuery] = useState('')
  const [searchCategory, setSearchCategory] = useState('')
  const [editing, setEditing] = useState(false)
  const [editForm, setEditForm] = useState({ name: '', description: '', category: 'lifestyle', visibility: 'public' as CommunityVisibility, rules: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    try {
      const data = await listCommunities(searchQuery, searchCategory)
      setDiscover(data.discover)
      setMine(data.mine)
      setError(null)
    } catch (e) {
      setError(`Communities could not be loaded: ${errText(e)}`)
    }
  }, [searchQuery, searchCategory])

  useEffect(() => { void refresh() }, [refresh])

  const open = useCallback(async (communityId: string) => {
    setBusy(true)
    setError(null)
    setNotice('')
    try {
      const detail = await getCommunity(communityId)
      setSelected(detail)
      setEditing(false)
      setEditForm({ name: detail.name, description: detail.description, category: detail.category, visibility: detail.visibility, rules: detail.rules })
      if (detail.myStatus === 'active') {
        const [memberData, postData] = await Promise.all([listMembers(communityId), listPosts(communityId)])
        setMembers({ list: memberData.members, canModerate: memberData.canModerate, canManageRoles: memberData.canManageRoles })
        setPosts(postData)
        if (memberData.canModerate) listFriends().then(setFriends).catch(() => setFriends([]))
      } else {
        setMembers({ list: [], canModerate: false, canManageRoles: false })
        setPosts([])
      }
    } catch (e) {
      setError(`That community could not be opened: ${errText(e)}`)
    } finally {
      setBusy(false)
    }
  }, [])

  const run = useCallback(async (task: () => Promise<void>, success: string) => {
    setBusy(true)
    setError(null)
    setNotice('')
    try {
      await task()
      setNotice(success)
      await refresh()
      if (selected) await open(selected.communityId)
    } catch (e) {
      setError(errText(e))
    } finally {
      setBusy(false)
    }
  }, [open, refresh, selected])

  const onCreate = () => {
    if (!form.name.trim()) return
    void run(async () => {
      const created = await createCommunity({
        name: form.name.trim(),
        description: form.description.trim(),
        category: form.category,
        visibility: form.visibility,
      })
      setCreating(false)
      setForm({ name: '', description: '', category: 'lifestyle', visibility: 'public' })
      await open(created.communityId)
    }, 'Community created.')
  }

  const active = selected && selected.myStatus === 'active'

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Communities" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(860px, 95%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <strong>Communities</strong>
        <div style={{ display: 'flex', gap: 6 }}>
          <button type="button" style={btn(tab === 'discover')} onClick={() => setTab('discover')}>Discover</button>
          <button type="button" style={btn(tab === 'mine')} onClick={() => setTab('mine')}>My communities ({mine.length})</button>
          <button type="button" style={btn()} onClick={() => setCreating(value => !value)}>Create community</button>
          <button onClick={onClose} aria-label="Close communities" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
        </div>
      </div>
      <p style={{ ...small, margin: '8px 0' }}>
        Join shared spaces with other residents. Public communities are open, request communities need approval, private ones are invitation only.
      </p>
      {error && <p role="alert" style={{ color: 'var(--ory-danger)', fontSize: '0.76rem' }}>{error}</p>}
      {notice && <p role="status" style={{ color: 'var(--ory-success)', fontSize: '0.76rem' }}>{notice}</p>}

      {creating && (
        <section aria-label="Create a community" style={{ padding: '0.8rem', marginBottom: 10, borderRadius: 10, border: '1px dashed var(--ory-gold)', background: 'rgba(216,185,138,0.06)', display: 'grid', gap: 6 }}>
          <label htmlFor="community-name" style={small}>Name</label>
          <input id="community-name" aria-label="Community name" value={form.name} maxLength={60} style={inputStyle}
            onChange={e => setForm(prev => ({ ...prev, name: e.target.value }))} placeholder="e.g. Evening Book Circle" />
          <label htmlFor="community-description" style={small}>Description</label>
          <input id="community-description" aria-label="Community description" value={form.description} maxLength={500} style={inputStyle}
            onChange={e => setForm(prev => ({ ...prev, description: e.target.value }))} />
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <select aria-label="Community category" value={form.category} onChange={e => setForm(prev => ({ ...prev, category: e.target.value }))} style={{ ...inputStyle, width: 'auto' }}>
              {COMMUNITY_CATEGORIES.map(category => <option key={category} value={category}>{category}</option>)}
            </select>
            <select aria-label="Community visibility" value={form.visibility} onChange={e => setForm(prev => ({ ...prev, visibility: e.target.value as CommunityVisibility }))} style={{ ...inputStyle, width: 'auto' }}>
              <option value="public">Public</option>
              <option value="invite">Request to join</option>
              <option value="private">Invitation only</option>
            </select>
            <button type="button" style={btn()} disabled={busy || !form.name.trim()} onClick={onCreate}>Create</button>
          </div>
        </section>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: selected ? 'minmax(180px, 240px) 1fr' : '1fr', gap: 12, alignItems: 'start' }}>
        <section aria-label="Community list" style={{ display: 'grid', gap: 6 }}>
          {tab === 'discover' && (
            <div style={{ display: 'grid', gap: 6 }}>
              <input aria-label="Search communities" placeholder="Search communities…" value={searchQuery} style={inputStyle}
                onChange={e => setSearchQuery(e.target.value)} />
              <select aria-label="Filter communities by category" value={searchCategory} style={inputStyle}
                onChange={e => setSearchCategory(e.target.value)}>
                <option value="">All categories</option>
                {COMMUNITY_CATEGORIES.map(category => <option key={category} value={category}>{category}</option>)}
              </select>
            </div>
          )}
          {(tab === 'discover' ? discover : mine).length === 0 && (
            <p style={small}>{tab === 'discover' ? 'No communities yet. Create the first one.' : 'You have not joined a community yet.'}</p>
          )}
          {(tab === 'discover' ? discover : mine).map(community => (
            <button key={community.communityId} type="button" onClick={() => void open(community.communityId)}
              aria-label={`Open ${community.name}`}
              style={{ textAlign: 'left', padding: '0.55rem 0.7rem', borderRadius: 10, border: `1px solid ${selected?.communityId === community.communityId ? 'var(--ory-gold)' : 'var(--ory-line-strong)'}`, background: 'rgba(255,255,255,0.03)', color: 'var(--ory-text)', cursor: 'pointer' }}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span aria-hidden="true" style={{ width: 10, height: 10, borderRadius: '50%', background: community.color }} />
                <strong style={{ fontSize: '0.8rem' }}>{community.name}</strong>
              </span>
              <span style={{ ...small, display: 'block' }}>
                {community.category} · {community.memberCount} member{community.memberCount === 1 ? '' : 's'}
                {community.myStatus ? ` · ${statusLabel(community.myStatus)}` : ''}
              </span>
            </button>
          ))}
        </section>

        {selected && (
          <section aria-label="Community detail" style={{ padding: '0.8rem', borderRadius: 10, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <h3 style={{ margin: 0, fontSize: '1rem' }}>{selected.name}</h3>
              <span style={{ ...small }}>{visibilityLabel(selected.visibility)} · {selected.memberCount} members · owner {selected.ownerName}</span>
              <button type="button" style={btn()} disabled={busy} onClick={() => void open(selected.communityId)}>Refresh community</button>
              {active ? (
                <>
                  <span style={{ ...small, color: 'var(--ory-success)' }}>{roleLabel(selected.myRole)}</span>
                  {selected.myRole !== 'owner' && (
                    <button type="button" style={btn()} disabled={busy} onClick={() => void run(async () => { await leaveCommunity(selected.communityId); setSelected(null) }, 'You left the community.')}>Leave community</button>
                  )}
                  {selected.myRole === 'owner' && (
                    <button type="button" style={btn()} disabled={busy} onClick={() => void run(async () => { await disbandCommunity(selected.communityId); setSelected(null) }, 'Community disbanded.')}>Disband</button>
                  )}
                </>
              ) : (
                <>
                  <span style={{ ...small }}>{statusLabel(selected.myStatus)}</span>
                  {selected.myStatus !== 'banned' && selected.myStatus !== 'pending' && (
                    <button type="button" style={btn()} disabled={busy} onClick={() => void run(async () => { await joinCommunity(selected.communityId) }, selected.visibility === 'invite' ? 'Request sent.' : 'Joined.')}>
                      {selected.visibility === 'invite' ? 'Request to join' : 'Join community'}
                    </button>
                  )}
                  {selected.myStatus === 'invited' && (
                    <button type="button" style={btn()} disabled={busy} onClick={() => void run(async () => { await joinCommunity(selected.communityId) }, 'Invitation accepted.')}>Accept invitation</button>
                  )}
                </>
              )}
            </div>
            {selected.description && <p style={{ fontSize: '0.78rem', margin: '8px 0' }}>{selected.description}</p>}
            {selected.rules && <p style={{ ...small, margin: '4px 0' }}>Rules: {selected.rules}</p>}
            {selected.myRole === 'owner' && (
              <div style={{ marginTop: 8 }}>
                <button type="button" style={btn()} disabled={busy} onClick={() => setEditing(value => !value)}>{editing ? 'Cancel edit' : 'Edit community'}</button>
                {editing && (
                  <div style={{ display: 'grid', gap: 6, marginTop: 8 }} aria-label="Edit community form">
                    <input aria-label="Edit community name" value={editForm.name} maxLength={60} style={inputStyle} onChange={e => setEditForm(prev => ({ ...prev, name: e.target.value }))} />
                    <input aria-label="Edit community description" value={editForm.description} maxLength={500} style={inputStyle} onChange={e => setEditForm(prev => ({ ...prev, description: e.target.value }))} />
                    <input aria-label="Edit community rules" value={editForm.rules} maxLength={1000} style={inputStyle} placeholder="Community rules" onChange={e => setEditForm(prev => ({ ...prev, rules: e.target.value }))} />
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      <select aria-label="Edit community category" value={editForm.category} style={{ ...inputStyle, width: 'auto' }} onChange={e => setEditForm(prev => ({ ...prev, category: e.target.value }))}>
                        {COMMUNITY_CATEGORIES.map(category => <option key={category} value={category}>{category}</option>)}
                      </select>
                      <select aria-label="Edit community visibility" value={editForm.visibility} style={{ ...inputStyle, width: 'auto' }} onChange={e => setEditForm(prev => ({ ...prev, visibility: e.target.value as CommunityVisibility }))}>
                        <option value="public">Public</option>
                        <option value="invite">Request to join</option>
                        <option value="private">Invitation only</option>
                      </select>
                      <button type="button" style={btn()} disabled={busy || !editForm.name.trim()}
                        onClick={() => void run(async () => { await updateCommunity(selected.communityId, { name: editForm.name.trim(), description: editForm.description, category: editForm.category, visibility: editForm.visibility, rules: editForm.rules }); setEditing(false) }, 'Community updated.')}>Save changes</button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {active && (
              <>
                <section aria-label="Community wall" style={{ marginTop: 10 }}>
                  <strong style={{ fontSize: '0.82rem' }}>Wall</strong>
                  <div style={{ display: 'flex', gap: 6, margin: '6px 0' }}>
                    <textarea aria-label="Community post body" value={draft} maxLength={1000} rows={2}
                      onChange={e => setDraft(e.target.value)} style={{ ...inputStyle, flex: 1, resize: 'vertical' }} />
                    <button type="button" style={btn()} disabled={busy || !draft.trim()}
                      onClick={() => void run(async () => { await createPost(selected.communityId, draft.trim()); setDraft('') }, 'Posted.')}>Post to wall</button>
                  </div>
                  <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
                    {posts.map(post => (
                      <li key={post.postId} style={{ padding: '4px 0', borderBottom: '1px solid var(--ory-line)', fontSize: '0.76rem' }}>
                        <strong>{post.authorName}</strong>: {post.body}
                        {post.canDelete && (
                          <button type="button" style={{ ...btn(), marginLeft: 6, padding: '0.1rem 0.4rem' }} disabled={busy}
                            aria-label={`Delete post by ${post.authorName}`}
                            onClick={() => void run(async () => { await deletePost(selected.communityId, post.postId) }, 'Post deleted.')}>Delete</button>
                        )}
                      </li>
                    ))}
                    {posts.length === 0 && <li style={small}>The wall is quiet. Say hello.</li>}
                  </ul>
                </section>

                <section aria-label="Community members" style={{ marginTop: 10 }}>
                  <strong style={{ fontSize: '0.82rem' }}>Members</strong>
                  <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, display: 'grid', gap: 3 }}>
                    {members.list.map(member => (
                      <li key={member.userId} style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', fontSize: '0.74rem' }}>
                        <span style={{ flex: 1 }}>{member.name}{member.isMe ? ' (you)' : ''} · {roleLabel(member.role)} · {statusLabel(member.status)}</span>
                        {members.canModerate && member.role !== 'owner' && member.status === 'pending' && (
                          <>
                            <button type="button" style={btn()} disabled={busy} aria-label={`Approve ${member.name}`} onClick={() => void run(async () => { await decideMember(selected.communityId, member.userId, 'approve') }, 'Member approved.')}>Approve</button>
                            <button type="button" style={btn()} disabled={busy} aria-label={`Reject ${member.name}`} onClick={() => void run(async () => { await decideMember(selected.communityId, member.userId, 'reject') }, 'Request rejected.')}>Reject</button>
                          </>
                        )}
                        {members.canModerate && member.role !== 'owner' && member.status !== 'banned' && (
                          <button type="button" style={btn()} disabled={busy} aria-label={`Ban ${member.name}`} onClick={() => void run(async () => { await decideMember(selected.communityId, member.userId, 'ban') }, 'Member banned.')}>Ban</button>
                        )}
                        {members.canModerate && member.role !== 'owner' && !member.isMe && (
                          <button type="button" style={btn()} disabled={busy} aria-label={`Remove ${member.name}`} onClick={() => void run(async () => { await kickMember(selected.communityId, member.userId) }, 'Member removed.')}>Remove</button>
                        )}
                        {members.canManageRoles && member.role !== 'owner' && member.status === 'active' && (
                          <button type="button" style={btn()} disabled={busy}
                            aria-label={`${member.role === 'moderator' ? 'Demote' : 'Make moderator'} ${member.name}`}
                            onClick={() => void run(async () => { await setMemberRole(selected.communityId, member.userId, member.role === 'moderator' ? 'member' : 'moderator') }, 'Role updated.')}>
                            {member.role === 'moderator' ? 'Demote' : 'Make moderator'}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </section>

                {members.canModerate && friends.length > 0 && (
                  <section aria-label="Invite friends" style={{ marginTop: 10 }}>
                    <strong style={{ fontSize: '0.82rem' }}>Invite friends</strong>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                      {friends.filter(friend => !members.list.some(member => member.userId === friend.user_id && member.status !== 'banned')).map(friend => (
                        <button key={friend.user_id} type="button" style={btn()} disabled={busy}
                          aria-label={`Invite ${friend.display_name || friend.username || friend.user_id}`}
                          onClick={() => void run(async () => { await inviteToCommunity(selected.communityId, friend.user_id) }, 'Invitation sent.')}>
                          Invite {friend.display_name || friend.username || friend.user_id.slice(0, 6)}
                        </button>
                      ))}
                    </div>
                  </section>
                )}
              </>
            )}
            {!active && selected.myStatus === 'pending' && <p style={small}>Your request is waiting for a moderator.</p>}
            {selected.myStatus === 'banned' && <p style={{ ...small, color: 'var(--ory-danger)' }}>You are banned from this community.</p>}
          </section>
        )}
      </div>
    </div>
  )
}
