import { useEffect, useState } from 'react'
import {
  acceptCommission, claimCommission, dismissCommission, joinCommunity,
  listCareers, listCommissions, listCommunities,
  type CareerRow, type CommissionRow, type CommunityRow,
} from '../net/socialApi'

/**
 * Creator hub for the Studio drawer (Pack 9): career profiles earned from
 * real activity, Luna/NPC commissions (virtual credits only, claimed
 * once), and communities to join. The co-op 3D studio itself (real-time
 * shared editing over presence) stays in the Studio web app; this panel
 * is the game-shell window onto the same services.
 */

const communityId = (row: CommunityRow) => String(row.community_id ?? row.id ?? '')
const communityName = (row: CommunityRow) => String(row.name ?? row.title ?? 'Community')

export function CreatorPanel({ onSay }: { onSay?: (line: string) => void }) {
  const [careers, setCareers] = useState<CareerRow[]>([])
  const [commissions, setCommissions] = useState<CommissionRow[]>([])
  const [communities, setCommunities] = useState<CommunityRow[]>([])
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => {
    listCareers().then(setCareers).catch(() => setCareers([]))
    listCommissions().then(setCommissions)
      .catch(err => setError(err instanceof Error ? err.message : 'Commissions could not be loaded.'))
    listCommunities().then(setCommunities).catch(() => setCommunities([]))
  }
  useEffect(load, [])

  const run = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true)
    setError('')
    try {
      await action()
      setNote(success)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That did not work — nothing was changed.')
    } finally {
      setBusy(false)
      load()
    }
  }

  const claim = (commission: CommissionRow) => {
    const requestId = `claim-${commission.commission_id}-${Date.now()}`
    void run(async () => {
      const result = await claimCommission(commission.commission_id, requestId) as Record<string, unknown>
      const already = String(result.status ?? result.state ?? '') === 'already_claimed'
      setNote(already
        ? 'Already claimed once — commissions never double-pay.'
        : `Commission claimed. ${JSON.stringify(result.rewards ?? result.reward ?? 'Reward added to your wallet.')} `)
      onSay?.('Luna: “Commission done — nicely worked.”')
    }, '')
  }

  return (
    <div className="ory-creator">
      <p className="ory-lead">Careers grow from what you actually do on the Lane — styling, photographing, building, designing. Commissions pay virtual ORV only, once each.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-note" role="status">{note}</p>}

      <h3 className="ory-mission-season">Careers</h3>
      {careers.length ? careers.map(career => (
        <div key={career.career_key} className="ory-codex-item ory-codex-item--unlocked">
          <div>
            <strong>{career.title}</strong>
            <p>{career.description}</p>
            <small>Level {career.level} · {career.xp} XP · {career.projects_completed} project{career.projects_completed === 1 ? '' : 's'} · {career.credits_earned} ORV earned</small>
          </div>
        </div>
      )) : <p className="ory-note">Career profiles could not be loaded right now — styling a look still earns Stylist XP on missions.</p>}

      <h3 className="ory-mission-season">Commissions</h3>
      {commissions.length ? commissions.map(commission => (
        <div key={commission.commission_id} className="ory-event-card">
          <strong>{commission.title}</strong>
          <p className="ory-note">{commission.prompt}</p>
          <p className="ory-note">Status: {commission.status}
            {commission.total_steps ? ` · step ${Math.min((commission.current_step ?? 0) + 1, commission.total_steps)}/${commission.total_steps}` : ''}
          </p>
          <div className="ory-row">
            {commission.status === 'offered' && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => void run(() => acceptCommission(commission.commission_id), 'Commission accepted — steps are in the commission card.')}>
                Accept
              </button>
            )}
            {commission.status === 'offered' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => dismissCommission(commission.commission_id), 'Commission dismissed — no penalty, ever.')}>
                Dismiss
              </button>
            )}
            {(commission.status === 'ready' || commission.status === 'active') && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => claim(commission)}>
                Claim reward
              </button>
            )}
          </div>
        </div>
      )) : <p className="ory-note">No commissions on offer right now — Luna and the neighbours send new ones as you explore.</p>}

      <h3 className="ory-mission-season">Communities</h3>
      {communities.length ? communities.map(community => (
        <div key={communityId(community)} className="ory-codex-item">
          <div>
            <strong>{communityName(community)}</strong>
            {community.description ? <p>{String(community.description)}</p> : null}
          </div>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !communityId(community)}
            onClick={() => void run(() => joinCommunity(communityId(community)), `Joined ${communityName(community)} — its wall is in the Studio web app.`)}>
            Join
          </button>
        </div>
      )) : <p className="ory-note">No communities listed right now — the Studio web app hosts creation and walls.</p>}

      <p className="ory-note">
        Co-op Studio (shared 3D editing with live cursors) runs in the Studio web workspace;
        this drawer is your game-shell window onto the same account, careers and commissions.
      </p>
    </div>
  )
}
