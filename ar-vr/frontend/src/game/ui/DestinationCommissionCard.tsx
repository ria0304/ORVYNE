import { useEffect, useState } from 'react'
import { createWorldGateway, type DestinationCommission } from '../../world/worldGateway'

const gateway = createWorldGateway()

/** Daily venue commission: a short, server-owned reasoning challenge. */
export function DestinationCommissionCard({ destinationId }: { destinationId: string }) {
  const [commission, setCommission] = useState<DestinationCommission | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')

  useEffect(() => {
    let active = true
    setCommission(null)
    setError('')
    setFeedback('')
    gateway.loadCommission(destinationId)
      .then(next => { if (active) setCommission(next) })
      .catch(() => { if (active) setError('The commission board is unavailable right now.') })
    return () => { active = false }
  }, [destinationId])

  const start = async () => {
    setBusy(true)
    setError('')
    try {
      const next = await gateway.startCommission(destinationId)
      setCommission(next)
      setFeedback('Your focus is limited — read each brief before choosing.')
    } catch {
      setError('Step inside the destination, then try the commission again.')
    } finally {
      setBusy(false)
    }
  }

  const choose = async (choiceId: string) => {
    if (!commission?.current_round) return
    setBusy(true)
    setError('')
    try {
      const result = await gateway.answerCommission(
        destinationId, commission.commission_id, commission.round_index, choiceId,
      )
      setCommission(result.commission)
      if (result.outcome === 'correct') setFeedback('Correct — the next brief is ready.')
      else if (result.outcome === 'wrong') setFeedback(`Not quite. Focus remaining: ${result.commission.focus}.`)
      else if (result.outcome === 'solved') setFeedback(`Commission solved: +${result.commission.reward_credits} credits and +${result.commission.xp_reward} mastery XP.`)
      else setFeedback('Your focus is spent. A fresh commission arrives on the next game day.')
    } catch {
      setError('That answer could not be recorded. Refresh the board and try again.')
    } finally {
      setBusy(false)
    }
  }

  if (!commission && !error) return <p className="ory-note">Checking today’s commission board…</p>
  if (!commission) {
    return (
      <section className="ory-commission" aria-label="Daily commission">
        <p className="ory-note">{error}</p>
      </section>
    )
  }

  const current = commission.current_round
  return (
    <section className="ory-commission" aria-label="Daily commission" data-testid="destination-commission">
      <p className="ory-eyebrow">Daily commission · {commission.mechanic_label} · Day {commission.day_index}</p>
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
            {current.options.map(option => (
              <button
                key={option.id}
                type="button"
                className="ory-btn ory-btn--ghost"
                disabled={busy}
                onClick={() => void choose(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <p className="ory-note">Focus: {commission.focus}/{commission.focus_max}</p>
        </>
      )}
      {commission.status === 'solved' && (
        <p><strong>Solved.</strong> +{commission.reward_credits} credits · +{commission.xp_reward} {commission.mechanic_label} mastery XP{commission.reward_paid ? '' : ' (reward pending)'}.</p>
      )}
      {commission.status === 'failed' && (
        <p><strong>Out of focus.</strong> This commission returns as a fresh brief on the next game day.</p>
      )}
      {feedback && <p className="ory-note" role="status">{feedback}</p>}
      {error && <p className="ory-note" role="alert">{error}</p>}
    </section>
  )
}
