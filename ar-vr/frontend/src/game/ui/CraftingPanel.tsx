import { createInventoryItem } from '../../lib/inventory'
import { formatSeconds, type CraftingJob, type CraftingState } from '../../lib/crafting'
import { STATION_DEFINITIONS, type StationKind } from '../../lib/furniture'

export interface CraftingPanelProps {
  /** When set (station dialog), only this station kind's recipes/jobs show. */
  station?: StationKind | null
  /** When set, jobs/recipes are scoped to this one station instance. */
  stationId?: string | null
  state: CraftingState
  message?: string
  /** Player world position (drawer mode: start needs a matching station in reach). */
  playerPos?: { x: number; z: number } | null
  onStart: (recipeId: string, stationId: string) => void
  onCancel: (jobId: string) => void
  onComplete: (jobId: string) => void
}

function inventoryCounts(state: CraftingState): Map<string, number> {
  const counts = new Map<string, number>()
  for (const entry of [...state.inventory.slots, ...state.inventory.storage]) {
    if (!entry) continue
    counts.set(entry.id, (counts.get(entry.id) ?? 0) + Math.max(0, entry.quantity))
  }
  return counts
}

/** Nearest station of a kind to the player, or null (drawer-mode gating). */
function reachableStation(state: CraftingState, kind: StationKind, playerPos?: { x: number; z: number } | null) {
  if (!playerPos) return null
  let best: CraftingState['stations'][number] | null = null
  let bestDistance = 3.4
  for (const station of state.stations) {
    if (station.station !== kind) continue
    const distance = Math.hypot(station.position.x - playerPos.x, station.position.z - playerPos.z)
    if (distance <= bestDistance) {
      bestDistance = distance
      best = station
    }
  }
  return best
}

function JobRow({ job, onCancel, onComplete }: {
  job: CraftingJob
  onCancel: (jobId: string) => void
  onComplete: (jobId: string) => void
}) {
  const item = createInventoryItem(job.output.item_id)
  const label = `${item.icon} ${item.label}${job.output.quantity > 1 ? ` ×${job.output.quantity}` : ''}`
  return (
    <div className="ory-craft-card">
      <div className="ory-craft-row">
        <strong>{label}</strong>
        <span className="ory-note">{job.status}</span>
      </div>
      {job.status === 'running' && (
        <>
          <p className="ory-note" role="status">
            {job.seconds_remaining > 0 ? `Ready in ${formatSeconds(job.seconds_remaining)}` : 'Ready to collect'}
          </p>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-btn--ghost" disabled aria-label="Crafting progress">
              Crafting…
            </button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onCancel(job.job_id)}>Cancel &amp; refund</button>
            {job.seconds_remaining <= 0 && (
              <button type="button" className="ory-btn ory-btn--primary" onClick={() => onComplete(job.job_id)}>Collect</button>
            )}
          </div>
        </>
      )}
      {job.status === 'completed' && <p className="ory-note">Added to your inventory.</p>}
      {job.status === 'cancelled' && <p className="ory-note">Inputs refunded.</p>}
    </div>
  )
}

/**
 * Crafting workspace restored in the redesigned shell: recipes with live
 * ingredient counts from the server inventory, honest locked/missing
 * states, and job progress with collect/cancel. Used both in the station
 * dialog (one bench, in reach) and the Crafting drawer (all stations;
 * starting a job needs a matching station nearby, labelled honestly).
 */
export function CraftingPanel({ station, stationId, state, message, playerPos = null, onStart, onCancel, onComplete }: CraftingPanelProps) {
  const counts = inventoryCounts(state)
  const stationIds = new Set(state.stations.filter(entry => !station || entry.station === station).map(entry => entry.station_id))
  const jobs = state.jobs.filter(job => stationId ? job.station_id === stationId : stationIds.has(job.station_id))
  const activeJobs = jobs.filter(job => job.status === 'running')
  const finishedJobs = jobs.filter(job => job.status !== 'running')
  const recipes = state.catalog.recipes.filter(recipe => !station || recipe.station === station)
  const { progression } = state

  return (
    <>
      <p className="ory-note" role="status">
        Level {progression.level} · {progression.xp} XP · {progression.resources_collected} gathered · {progression.items_crafted} crafted
      </p>
      {message && <p className="ory-error" role="alert">{message}</p>}

      {activeJobs.length > 0 && (
        <section aria-label="Crafting progress">
          <h3>In progress</h3>
          {activeJobs.map(job => <JobRow key={job.job_id} job={job} onCancel={onCancel} onComplete={onComplete} />)}
        </section>
      )}

      {finishedJobs.length > 0 && (
        <section aria-label="Crafting history">
          <h3>Recent jobs</h3>
          {finishedJobs.map(job => <JobRow key={job.job_id} job={job} onCancel={onCancel} onComplete={onComplete} />)}
        </section>
      )}

      <section aria-label="Recipes">
        <h3>Recipes</h3>
        {recipes.map(recipe => {
          const missing = recipe.inputs.filter(input => (counts.get(input.item_id) ?? 0) < input.quantity)
          const bench = stationId
            ? { station_id: stationId }
            : reachableStation(state, recipe.station, playerPos)
          const canStart = recipe.unlocked && missing.length === 0 && activeJobs.length < 3 && Boolean(bench)
          const buttonLabel = !recipe.unlocked
            ? 'Locked'
            : missing.length
              ? 'Missing materials'
              : !bench
                ? `Go to a ${STATION_DEFINITIONS[recipe.station]?.label ?? recipe.station}`
                : 'Start crafting'
          return (
            <div key={recipe.id} className="ory-craft-card">
              <div className="ory-craft-row">
                <strong>{createInventoryItem(recipe.output.item_id).icon} {recipe.output.label}</strong>
                <span className="ory-note">{recipe.duration_seconds}s</span>
              </div>
              <p className="ory-note">{recipe.description}</p>
              <p className="ory-row">
                {recipe.inputs.map(input => {
                  const item = createInventoryItem(input.item_id)
                  const held = counts.get(input.item_id) ?? 0
                  return (
                    <span key={input.item_id} className={held < input.quantity ? 'ory-craft-missing' : undefined}>
                      {item.icon} {item.label} {held}/{input.quantity}
                    </span>
                  )
                })}
              </p>
              {!recipe.unlocked && (
                <p className="ory-note">
                  Unlock: {Object.entries(recipe.unlock).map(([key, value]) => `${key.replace('min_', '')} ${value}`).join(' · ')}
                </p>
              )}
              <div className="ory-craft-row">
                <span className="ory-note">{activeJobs.length >= 3 ? 'Three jobs maximum' : ''}</span>
                <button
                  type="button"
                  className={canStart ? 'ory-btn ory-btn--primary' : 'ory-btn'}
                  disabled={!canStart}
                  onClick={() => bench && onStart(recipe.id, bench.station_id)}
                >
                  {buttonLabel}
                </button>
              </div>
            </div>
          )
        })}
        {!recipes.length && <p className="ory-note">No recipes for this station yet.</p>}
      </section>
    </>
  )
}
