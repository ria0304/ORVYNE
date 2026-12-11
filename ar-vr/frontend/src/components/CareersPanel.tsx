import { useCallback, useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { ApiError } from '../lib/api'
import {
  abandonCareerProject, claimCareerProject, getCareers, startCareerProject,
  type CareerOverview,
} from '../lib/careers'

const btn = (active = false): React.CSSProperties => ({
  padding: '0.3rem 0.65rem', borderRadius: 8, border: '1px solid rgba(244,239,230,0.18)',
  background: active ? 'rgba(201,169,110,0.22)' : 'rgba(244,239,230,0.06)',
  color: 'var(--ory-ivory)', cursor: 'pointer', fontSize: '0.72rem',
})
const small = { color: 'var(--ory-dim)', fontSize: '0.72rem' } as const
const errText = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e))

const bar = (value: number, max: number) => (
  <div role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.min(value, max)}
    style={{ height: 5, borderRadius: 999, background: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
    <div style={{ height: '100%', width: `${Math.max(0, Math.min(100, (value / Math.max(1, max)) * 100))}%`, background: 'var(--ory-gold)' }} />
  </div>
)

/** Careers & skills: start real-activity projects, watch progress, claim rewards. */
export function CareersPanel({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const [overview, setOverview] = useState<CareerOverview | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState('')

  const reload = useCallback(async () => {
    try {
      setOverview(await getCareers())
      setError(null)
    } catch (e) {
      setError(`Careers could not be loaded: ${errText(e)}`)
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

  const run = useCallback(async (task: () => Promise<void>, success: string) => {
    setBusy(true)
    setError(null)
    setNotice('')
    try {
      await task()
      if (success) setNotice(success)
      await reload()
    } catch (e) {
      setError(errText(e))
    } finally {
      setBusy(false)
    }
  }, [reload])

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Careers and skills" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(780px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <strong>Careers &amp; skills</strong>
        <div style={{ display: 'flex', gap: 6 }}>
          <button type="button" style={btn()} disabled={busy} onClick={() => void reload()}>Refresh career progress</button>
          <button onClick={onClose} aria-label="Close careers" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
        </div>
      </div>
      <p style={{ ...small, margin: '8px 0' }}>
        Projects count real activity you do after starting them. Rewards are in-world Orvyne credits and mastery XP, never real money.
      </p>
      {error && <p role="alert" style={{ color: 'var(--ory-danger)', fontSize: '0.76rem' }}>{error}</p>}
      {notice && <p role="status" style={{ color: 'var(--ory-success)', fontSize: '0.76rem' }}>{notice}</p>}
      {!overview && !error && <p role="status" style={small}>Loading careers…</p>}

      {overview && (
        <>
          <section aria-label="Skills" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
            {overview.skills.map(skill => (
              <span key={skill.skill} style={{ padding: '4px 8px', borderRadius: 999, border: '1px solid var(--ory-line)', fontSize: '0.68rem', color: 'var(--ory-muted)' }}>
                {skill.label} · Lv {skill.level} · {skill.xp} XP
              </span>
            ))}
          </section>

          <section aria-label="Active career projects" style={{ marginBottom: 12 }}>
            <strong style={{ fontSize: '0.84rem' }}>Active projects ({overview.projects.length}/{overview.maxActiveProjects})</strong>
            {overview.projects.length === 0 && <p style={small}>No active projects. Start one from a career below.</p>}
            <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, display: 'grid', gap: 6 }}>
              {overview.projects.map(project => (
                <li key={project.projectId} style={{ padding: '0.6rem 0.7rem', borderRadius: 10, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.03)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: '0.8rem' }}>{project.title}</strong>
                    <span style={small}>{project.careerKey} · +{project.rewardXp} XP · +{project.rewardCredits} ORV</span>
                    <span style={{ flex: 1 }} />
                    <button type="button" style={btn(project.complete)} disabled={busy} aria-label={`Claim ${project.title}`}
                      onClick={() => void run(async () => {
                        const result = await claimCareerProject(project.projectId)
                        setNotice(result.replayed ? 'Reward was already claimed.' : `Reward claimed: +${project.rewardCredits} ORV and +${project.rewardXp} XP.`)
                      }, '')}>Claim reward</button>
                    <button type="button" style={btn()} disabled={busy} aria-label={`Abandon ${project.title}`}
                      onClick={() => void run(async () => { await abandonCareerProject(project.projectId) }, 'Project abandoned.')}>Abandon</button>
                  </div>
                  {project.requirements.map(requirement => {
                    const progress = project.progress[requirement.kind] ?? { current: 0, target: requirement.target, met: false }
                    return (
                      <div key={requirement.kind} style={{ marginTop: 6 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', ...small }}>
                          <span>{requirement.label}</span>
                          <span>{progress.current}/{progress.target}{progress.met ? ' ✓' : ''}</span>
                        </div>
                        {bar(progress.current, progress.target)}
                      </div>
                    )
                  })}
                </li>
              ))}
            </ul>
          </section>

          <section aria-label="Career tracks">
            <strong style={{ fontSize: '0.84rem' }}>Career tracks</strong>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 8, marginTop: 6 }}>
              {overview.careers.map(career => (
                <article key={career.careerKey} aria-label={career.title}
                  style={{ padding: '0.65rem 0.75rem', borderRadius: 10, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.03)' }}>
                  <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
                    <strong style={{ fontSize: '0.82rem' }}>{career.title}</strong>
                    <span style={small}>Lv {career.level}</span>
                  </div>
                  <p style={{ ...small, margin: '2px 0 4px' }}>{career.description}</p>
                  {bar(career.xp % 100, 100)}
                  <p style={{ ...small, margin: '4px 0' }}>{career.xp} XP · {career.reputation} reputation · {career.projectsCompleted} completed</p>
                  <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                    {career.templates.map(template => (
                      <button key={template.key} type="button" style={btn()} disabled={busy}
                        aria-label={`Start ${template.title}`}
                        title={`${template.label}: ${template.target} · +${template.rewardXp} XP, +${template.rewardCredits} ORV`}
                        onClick={() => void run(async () => { await startCareerProject(career.careerKey, template.key) }, `Started: ${template.title}.`)}>
                        {template.title}
                      </button>
                    ))}
                  </div>
                </article>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  )
}
