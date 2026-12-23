import { useEffect, useState } from 'react'
import { normalizeAgentBrief, normalizeAgents, type AgentBrief, type AgentSummary } from '../../lib/agents'
import { useGameRuntime } from '../runtime/useGameRuntime'

/**
 * Personal agents drawer: the five coordinated ORVYNE agents (fashion,
 * architecture, jewellery, world, organiser) backed by the gateway's
 * authorised-brief endpoints. Each brief is assembled server-side from
 * the signed-in user's own data only; anything unavailable is shown as
 * unavailable rather than invented.
 */
export function AgentsPanel() {
  const gateway = useGameRuntime().gateway
  const [agents, setAgents] = useState<AgentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [briefs, setBriefs] = useState<Record<string, AgentBrief>>({})
  const [asking, setAsking] = useState<string | null>(null)
  const [briefErrors, setBriefErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    let alive = true
    gateway.agents.list()
      .then(res => { if (alive) setAgents(normalizeAgents(res.agents)) })
      .catch((err: unknown) => { if (alive) setError(err instanceof Error ? err.message : 'Agents unavailable') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [])

  const ask = async (agent: AgentSummary) => {
    setAsking(agent.key)
    try {
      const raw = await gateway.agents.brief(agent.key)
      const brief = normalizeAgentBrief(raw)
      if (!brief) throw new Error('The agent returned an unreadable brief.')
      setBriefs(prev => ({ ...prev, [agent.key]: brief }))
      setBriefErrors(prev => ({ ...prev, [agent.key]: '' }))
    } catch (err) {
      setBriefErrors(prev => ({ ...prev, [agent.key]: err instanceof Error ? err.message : 'Brief unavailable' }))
    } finally {
      setAsking(null)
    }
  }

  if (loading) return <p className="ory-note" role="status">Loading your agents…</p>
  if (error) return <p className="ory-error" role="alert">Agents unavailable: {error}</p>
  if (!agents.length) return <p className="ory-note">No personal agents are configured.</p>

  return (
    <>
      <p className="ory-lead">
        Five specialists share your authorised context through Luna. Ask one and it
        reports only what it can actually see of your wardrobe, home, jewellery,
        world and reminders — gaps are labelled, never filled in.
      </p>
      {agents.map(agent => {
        const brief = briefs[agent.key]
        const briefError = briefErrors[agent.key]
        return (
          <section key={agent.key} aria-label={agent.title} className="ory-agent-card">
            <h3>{agent.title}</h3>
            <p>{agent.description}</p>
            <div className="ory-drawer-actions">
              <button
                type="button"
                className="ory-btn ory-btn--ghost"
                disabled={asking === agent.key}
                onClick={() => void ask(agent)}
              >
                {asking === agent.key ? 'Asking…' : `Ask ${agent.title}`}
              </button>
            </div>
            {briefError && <p className="ory-error" role="alert">{briefError}</p>}
            {brief && (
              <>
                <ul aria-label={`${agent.title} highlights`}>
                  {brief.highlights.map((line, i) => <li key={i}>{line}</li>)}
                </ul>
                {brief.unavailable.length > 0 && (
                  <p className="ory-note" role="status">
                    Unavailable: {brief.unavailable.join('; ')}
                  </p>
                )}
              </>
            )}
          </section>
        )
      })}
    </>
  )
}
