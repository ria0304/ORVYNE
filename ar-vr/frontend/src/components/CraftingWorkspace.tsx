import type { CSSProperties } from 'react'
import { createInventoryItem } from '../lib/inventory'
import { formatSeconds, type CraftingState, type CraftingJob } from '../lib/crafting'
import type { StationKind } from '../lib/furniture'

export interface CraftingWorkspaceProps {
  station: StationKind
  stationId?: string | null
  state: CraftingState
  message?: string
  onStart: (recipeId: string) => void
  onCancel: (jobId: string) => void
  onComplete: (jobId: string) => void
}

const row: CSSProperties = { display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }
const card: CSSProperties = { border: '1px solid var(--ory-line-strong)', borderRadius: 10, padding: '0.65rem', marginBottom: '0.6rem', background: 'rgba(255,255,255,0.035)' }
const button: CSSProperties = { padding: '0.4rem 0.7rem', borderRadius: 8, border: '1px solid var(--ory-gold)', background: 'rgba(216,185,138,0.18)', color: 'var(--ory-text)', cursor: 'pointer' }
const disabled: CSSProperties = { ...button, borderColor: 'var(--ory-dim)', background: 'rgba(100,116,139,0.2)', cursor: 'not-allowed' }
const muted: CSSProperties = { color: 'var(--ory-muted)', fontSize: '0.82rem' }

function inventoryCounts(state: CraftingState): Map<string, number> {
  const counts = new Map<string, number>()
  for (const entry of [...state.inventory.slots, ...state.inventory.storage]) {
    if (!entry) continue
    counts.set(entry.id, (counts.get(entry.id) ?? 0) + Math.max(0, entry.quantity))
  }
  return counts
}

function JobRow({ job, onCancel, onComplete }: {
  job: CraftingJob
  onCancel: (jobId: string) => void
  onComplete: (jobId: string) => void
}) {
  const item = createInventoryItem(job.output.item_id)
  const label = `${item.icon} ${item.label}${job.output.quantity > 1 ? ` ×${job.output.quantity}` : ''}`
  const progress = job.status === 'completed' ? 100 : job.status === 'cancelled' ? 0 : 0
  return (
    <div style={card}>
      <div style={row}>
        <strong>{label}</strong>
        <span style={muted}>{job.status}</span>
      </div>
      {job.status === 'running' && (
        <>
          <div style={{ ...muted, marginTop: 6 }}>
            {job.seconds_remaining > 0 ? `Ready in ${formatSeconds(job.seconds_remaining)}` : 'Ready to collect'}
          </div>
          <div style={{ ...row, marginTop: 8 }}>
            <button type="button" style={disabled} disabled aria-label="Crafting progress">
              Crafting…
            </button>
            <button type="button" style={button} onClick={() => onCancel(job.job_id)}>Cancel & refund</button>
            {job.seconds_remaining <= 0 && <button type="button" style={button} onClick={() => onComplete(job.job_id)}>Collect</button>}
          </div>
        </>
      )}
      {progress === 100 && <div style={{ ...muted, marginTop: 6 }}>Added to your inventory.</div>}
      {job.status === 'cancelled' && <div style={{ ...muted, marginTop: 6 }}>Inputs refunded.</div>}
    </div>
  )
}

export function CraftingWorkspace({ station, stationId, state, message, onStart, onCancel, onComplete }: CraftingWorkspaceProps) {
  const counts = inventoryCounts(state)
  const stationIds = new Set(state.stations.filter(entry => entry.station === station).map(entry => entry.station_id))
  const jobs = state.jobs.filter(job => stationId ? job.station_id === stationId : stationIds.has(job.station_id))
  const activeJobs = jobs.filter(job => job.status === 'running')
  const finishedJobs = jobs.filter(job => job.status !== 'running')
  const recipes = state.catalog.recipes.filter(recipe => recipe.station === station)
  const { progression } = state

  return (
    <>
      <div style={muted}>
        Level {progression.level} · {progression.xp} XP · {progression.resources_collected} gathered · {progression.items_crafted} crafted
      </div>
      {message && <div role="status" style={{ ...card, marginTop: '0.7rem' }}>{message}</div>}

      {activeJobs.length > 0 && (
        <section aria-label="Crafting progress" style={{ marginTop: '0.9rem' }}>
          <h3 style={{ fontSize: '0.95rem' }}>In progress</h3>
          {activeJobs.map(job => <JobRow key={job.job_id} job={job} onCancel={onCancel} onComplete={onComplete} />)}
        </section>
      )}

      {finishedJobs.length > 0 && (
        <section aria-label="Crafting history" style={{ marginTop: '0.9rem' }}>
          <h3 style={{ fontSize: '0.95rem' }}>Recent jobs</h3>
          {finishedJobs.map(job => <JobRow key={job.job_id} job={job} onCancel={onCancel} onComplete={onComplete} />)}
        </section>
      )}

      <section aria-label="Recipes" style={{ marginTop: '0.9rem' }}>
        <h3 style={{ fontSize: '0.95rem' }}>Recipes</h3>
        {recipes.map(recipe => {
          const missing = recipe.inputs.filter(input => (counts.get(input.item_id) ?? 0) < input.quantity)
          const canStart = recipe.unlocked && missing.length === 0 && activeJobs.length < 3
          return (
            <div key={recipe.id} style={card}>
              <div style={row}>
                <strong>{createInventoryItem(recipe.output.item_id).icon} {recipe.output.label}</strong>
                <span style={muted}>{recipe.duration_seconds}s</span>
              </div>
              <div style={{ ...muted, marginTop: 4 }}>{recipe.description}</div>
              <div style={{ ...muted, marginTop: 6 }}>
                {recipe.inputs.map(input => {
                  const item = createInventoryItem(input.item_id)
                  const held = counts.get(input.item_id) ?? 0
                  return <span key={input.item_id} style={{ marginRight: 10, color: held < input.quantity ? 'var(--ory-danger)' : undefined }}>
                    {item.icon} {item.label} {held}/{input.quantity}
                  </span>
                })}
              </div>
              {!recipe.unlocked && <div style={{ ...muted, marginTop: 6 }}>
                Unlock: {Object.entries(recipe.unlock).map(([key, value]) => `${key.replace('min_', '')} ${value}`).join(' · ')}
              </div>}
              <div style={{ ...row, marginTop: 8 }}>
                <span style={muted}>{activeJobs.length >= 3 ? 'Three jobs maximum' : ''}</span>
                <button
                  type="button"
                  style={canStart ? button : disabled}
                  disabled={!canStart}
                  onClick={() => onStart(recipe.id)}
                >
                  {recipe.unlocked ? missing.length ? 'Missing materials' : 'Start crafting' : 'Locked'}
                </button>
              </div>
            </div>
          )
        })}
      </section>
    </>
  )
}
