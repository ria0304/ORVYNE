import { useCallback, useEffect, useState } from "react"
import { createWorldGateway, type CommissionStreak, type DestinationCommission, type ExplorerRoute } from "../../world/worldGateway"
import {
  type HistoryEntry, type LeaderboardEntry, formatExplorerRoute, parseHistory, parseLeaderboard,
  streakMilestoneSummary,
} from "./commissionBoard"
import { useGameRuntime } from "../runtime/useGameRuntime"

const gateway = createWorldGateway()

type BoardTab = 'board' | 'records' | 'leaderboard' | 'streak' | 'route'

export function DestinationCommissionCard({ destinationId }: { destinationId: string }) {
  const [commission, setCommission] = useState<DestinationCommission | null>(null)
export function DestinationCommissionCard({ destinationId }: { destinationId: string }) {
  const runtime = useGameRuntime()
  const gw = runtime.gateway
  const [commission, setCommission] = useState<DestinationCommission | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [tab, setTab] = useState<BoardTab>('board')
  const [history, setHistory] = useState<HistoryEntry[]>([])
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([])
  const [streak, setStreak] = useState<CommissionStreak | null>(null)
  const [route, setRoute] = useState<ExplorerRoute | null>(null)
  const [recordsBusy, setRecordsBusy] = useState(false)

  useEffect(() => {
    let active = true
    setCommission(null)
    setBusy(false)
    setError('')
    setFeedback('')
    setTab('board')
    setHistory([])
    setLeaderboard([])
    setStreak(null)
    setRoute(null)
    gw.loadCommission(destinationId)
      .then(next => { if (active) setCommission(next) })
      .catch(() => { if (active) setError('The commission board is unavailable right now.') })
    return () => { active = false }
  }, [destinationId])

  useEffect(() => {
    if (tab === 'board') return
    let active = true
    setRecordsBusy(true)
    const load = tab === 'records'
      ? gw.loadCommissionHistory(destinationId).then(data => { if (active) setHistory(parseHistory(data.history)) })
      : tab === 'leaderboard'
        ? gw.loadCommissionLeaderboard(destinationId).then(data => { if (active) setLeaderboard(parseLeaderboard(data.leaderboard)) })
        : tab === 'streak'
          ? gw.loadCommissionStreak().then(data => { if (active) setStreak(data) })
          : gw.loadExplorerRoute().then(data => { if (active) setRoute(data) })
    load
      .catch(() => { if (active) setError('The commission records are unavailable right now.') })
      .finally(() => { if (active) setRecordsBusy(false) })
    return () => { active = false }
  }, [destinationId, tab, commission?.status, commission?.day_index])

  const start = useCallback(async () => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const next = await gw.startCommission(destinationId)
      setCommission(next)
      setTab('board')
      setFeedback('Your focus is limited — read each brief before choosing.')
    } catch {
      setError('Step inside the destination, then try the commission again.')
    } finally {
      setBusy(false)
    }
  }, [busy, destinationId])

  const choose = useCallback(async (choiceId: string) => {
    if (busy || !commission?.current_round) return
    setBusy(true)
    setError('')
    try {
      const result = await gw.answerCommission(
        destinationId, commission.commission_id, commission.round_index, choiceId,
      )
      setCommission(result.commission)
      if (result.outcome === 'correct') setFeedback(`Correct — ${result.commission.solved_rounds}/${result.commission.rounds_total} rounds solved.`)
      else if (result.outcome === 'wrong') setFeedback(`Not quite. Focus remaining: ${result.commission.focus}/${result.commission.focus_max}.`)
      else if (result.outcome === 'solved') setFeedback(`Commission solved: +${result.commission.reward_credits} credits and +${result.commission.xp_reward} mastery XP.`)
      else setFeedback('Your focus is spent. A fresh commission arrives on the next game day.')
    } catch {
      setError('That answer could not be recorded. Refresh the board and try again.')
    } finally {
      setBusy(false)
    }
  }, [busy, commission, destinationId])

  const claimStreak = async () => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await gateway.claimCommissionStreak()
      setStreak(result)
      setFeedback(result.awarded_bonuses.length
        ? `Streak bonus paid: +${result.awarded_bonuses.reduce((sum, item) => sum + item.bonus_credits, 0)} credits.`
        : 'Every earned streak bonus is already claimed.')
    } catch {
      setError('The streak ledger is unavailable right now.')
    } finally {
      setBusy(false)
    }
  }

  const claimRoute = async () => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await gateway.claimExplorerRoute()
      setRoute(result)
      setFeedback(result.awarded
        ? `Explorer route bonus paid: +${result.bonus_credits} credits.`
        : result.reward_paid
          ? 'Today’s explorer route bonus is already claimed.'
          : 'Visit three different destinations today to complete the route.')
    } catch {
      setError('The explorer route ledger is unavailable right now.')
    } finally {
      setBusy(false)
    }
  }

  const activeRound = commission?.status === 'active' ? commission.current_round : null

  useEffect(() => {
    if (!activeRound || tab !== 'board') return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      const target = event.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return
      const index = Number(event.key) - 1
      const option = activeRound.options[index]
      if (option) {
        event.preventDefault()
        void choose(option.id)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeRound, tab, choose])

  if (!commission && !error) return <p className="ory-note">Checking today’s commission board…</p>
  if (!commission) {
    return (
      <section className="ory-commission" aria-label="Daily commission">
        <p className="ory-note" role="alert">{error}</p>
      </section>
    )
  }

  const current = commission.current_round
  const progress = Math.round((commission.solved_rounds / Math.max(1, commission.rounds_total)) * 100)

  return (
    <section className="ory-commission" aria-label="Daily commission" data-testid="destination-commission">
      <div className="ory-row ory-commission-head">
        <p className="ory-eyebrow">Daily commission · {commission.mechanic_label} · Day {commission.day_index}{commission.clock_anchored ? ' · Live clock' : ''}</p>
        <div className="ory-chip-row" role="tablist" aria-label="Commission sections">
          {(['board', 'records', 'leaderboard', 'streak', 'route'] as const).map(item => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={tab === item}
              className={tab === item ? 'active' : ''}
              onClick={() => setTab(item)}
            >
              {item === 'board' ? 'Board'
                : item === 'records' ? 'Records'
                  : item === 'leaderboard' ? 'Leaderboard'
                    : item === 'streak' ? 'Streak' : 'Route'}
            </button>
          ))}
        </div>
      </div>

      {tab === 'board' && (
        <>
          <div
            className="ory-commission-progress"
            role="progressbar"
            aria-label="Commission rounds solved"
            aria-valuenow={commission.solved_rounds}
            aria-valuemin={0}
            aria-valuemax={commission.rounds_total}
          >
            <div className="ory-commission-progress-fill" style={{ width: `${progress}%` }} />
          </div>
          <p className="ory-note">Rounds: {commission.solved_rounds}/{commission.rounds_total}</p>
          {commission.status === 'available' && (
            <>
              <strong>{current?.title}</strong>
              <p>{current?.prompt}</p>
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void start()}>
                Start commission
              </button>
            </>
          )}
          {commission.status === 'active' && current && (
            <>
              <strong>{current.title} <small>({commission.round_index + 1}/{commission.rounds_total})</small></strong>
              <p>{current.prompt}</p>
              <p className="ory-note"><strong>Brief:</strong> {current.brief}</p>
              <div className="ory-row" role="group" aria-label="Commission options">
                {current.options.map((option, index) => (
                  <button
                    key={option.id}
                    type="button"
                    className="ory-btn ory-btn--ghost"
                    disabled={busy}
                    aria-keyshortcuts={String(index + 1)}
                    onClick={() => void choose(option.id)}
                  >
                    {index + 1}. {option.label}
                  </button>
                ))}
              </div>
              <div className="ory-commission-focus" aria-label={`Focus remaining: ${commission.focus} of ${commission.focus_max}`}>
                {Array.from({ length: commission.focus_max }, (_, index) => (
                  <span
                    key={index}
                    className={index < commission.focus ? 'ory-commission-pip ory-commission-pip--on' : 'ory-commission-pip'}
                  />
                ))}
                <span className="ory-note">Focus: {commission.focus}/{commission.focus_max}</span>
              </div>
            </>
          )}
          {commission.status === 'solved' && (
            <p><strong>Solved.</strong> +{commission.reward_credits} credits · +{commission.xp_reward} {commission.mechanic_label} mastery XP{commission.reward_paid ? '' : ' (reward pending)'}.</p>
          )}
          {commission.status === 'failed' && (
            <p><strong>Out of focus.</strong> This commission returns as a fresh brief on the next game day.</p>
          )}
        </>
      )}

      {tab === 'records' && (
        <div className="ory-commission-records" data-testid="commission-records">
          {recordsBusy && <p className="ory-note">Loading your commission records…</p>}
          {!recordsBusy && !history.length && <p className="ory-note">No commissions recorded at this destination yet.</p>}
          {!recordsBusy && history.map(entry => (
            <p key={`${entry.dayIndex}-${entry.status}`} className="ory-note">
              Day {entry.dayIndex} · <strong>{entry.status}</strong> · {entry.solvedRounds}/{entry.roundsTotal} rounds ·
              {' '}{entry.rewardPaid ? `+${entry.rewardCredits} credits` : 'no payout'}
            </p>
          ))}
        </div>
      )}

      {tab === 'leaderboard' && (
        <div className="ory-commission-records" data-testid="commission-leaderboard">
          {recordsBusy && <p className="ory-note">Loading the venue leaderboard…</p>}
          {!recordsBusy && !leaderboard.length && <p className="ory-note">No solved commissions here yet — be the first.</p>}
          {!recordsBusy && leaderboard.map((entry, index) => (
            <p key={entry.userId} className="ory-note">
              #{index + 1} · {entry.userId.slice(0, 16)} · {entry.solved} solved
            </p>
          ))}
        </div>
      )}

      {tab === 'streak' && (
        <div className="ory-commission-records" data-testid="commission-streak">
          {recordsBusy && <p className="ory-note">Loading your commission streak…</p>}
          {!recordsBusy && !streak && <p className="ory-note">Your streak ledger is unavailable right now.</p>}
          {!recordsBusy && streak && (
            <>
              <p><strong>{streak.current_streak}-day active streak</strong> · best {streak.best_streak} · {streak.solved_commissions} commissions solved</p>
              <p className="ory-note">{streakMilestoneSummary(streak)}</p>
              {streak.next_milestone && (
                <p className="ory-note">
                  Next milestone: {streak.next_milestone.streak} days for +{streak.next_milestone.bonus_credits} credits.
                </p>
              )}
              {streak.milestones.map(milestone => (
                <p key={milestone.streak} className="ory-note">
                  {milestone.reached ? '✓' : '○'} {milestone.streak} days → +{milestone.bonus_credits} credits
                </p>
              ))}
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void claimStreak()}>
                Check streak bonuses
              </button>
            </>
          )}
        </div>
      )}

      {tab === 'route' && (
        <div className="ory-commission-records" data-testid="explorer-route">
          {recordsBusy && <p className="ory-note">Loading today’s explorer route…</p>}
          {!recordsBusy && !route && <p className="ory-note">The explorer route is unavailable right now.</p>}
          {!recordsBusy && route && (
            <>
              <p><strong>{formatExplorerRoute(route)}</strong></p>
              {route.visited.map(stop => (
                <p key={stop} className="ory-note">✓ {stop}</p>
              ))}
              <button
                type="button"
                className="ory-btn ory-btn--ghost"
                disabled={busy || !route.completed || route.reward_paid}
                onClick={() => void claimRoute()}
              >
                {route.reward_paid ? 'Route bonus claimed' : route.completed ? 'Claim route bonus' : 'Visit more destinations'}
              </button>
            </>
          )}
        </div>
      )}

      {feedback && <p className="ory-note" role="status" aria-live="polite">{feedback}</p>}
      {error && <p className="ory-note" role="alert">{error}</p>}
    </section>
  )
}
