import { useEffect, useRef, useState } from 'react'
import { evaluateBook, type BookEvaluation } from '../../lib/bookOfFate'
import { advanceStory, listDestinationVisits, listStories, startStory, type StoryProgress } from '../../lib/studio'
import { loadEchoInspirations } from '../net/echoesApi'
import { listStyleLooks } from '../net/styleApi'
import type { GameState } from '../state/types'

/**
 * Book of Fate (Pack 10, F10.10): chapters are written by actually living
 * them — missions completed, looks worn, conversations held, pets adopted,
 * photos kept. Signals come from the live game state (no fake progress):
 * the book only claims deeds it can point at. A newly written chapter
 * turns with a flipping title card.
 */

const CHAPTER_ART: Record<string, string> = {
  prologue: 'linear-gradient(120deg, #2b2018, #5b4c63)',
  threshold: 'linear-gradient(120deg, #33524f, #7fb4a8)',
  mirror: 'linear-gradient(120deg, #3d2c22, #d8b98a)',
  galleria: 'linear-gradient(120deg, #23202a, #7a1f2b)',
  'wider-world': 'linear-gradient(120deg, #1f3f9e, #7fbfa8)',
  'open-road': 'linear-gradient(120deg, #c68b59, #8d3f3a)',
  neighbours: 'linear-gradient(120deg, #6e3c34, #e0a86a)',
  chronicle: 'linear-gradient(120deg, #23202a, #33524f)',
  echoes: 'linear-gradient(120deg, #0e2b3a, #9fe8ff)',
  epilogue: 'linear-gradient(120deg, #d8b98a, #f4efe7)',
}
const CHAPTER_ICONS: Record<string, string> = {
  prologue: '🚪', threshold: '⌂', mirror: '🪞', galleria: '🛍️',
  'wider-world': '🧭', 'open-road': '🛣️', neighbours: '❋', chronicle: '📖', echoes: '✦', epilogue: '✨',
}

export function StoriesPanel({ state, petsCount = 0, capturesCount = 0, onClose }: {
  state: GameState | null
  petsCount?: number
  capturesCount?: number
  onClose: () => void
}) {
  const missions = state?.missions ?? []
  const completed = missions.filter(m => m.status === 'completed')
  const wears = completed.reduce((sum, m) => sum + (m.score?.items?.length ?? 0), 0)
  const conversations = (state?.npcs ?? []).reduce((sum, n) => sum + n.talks, 0)
  // Real destination visits recorded server-side on every venue entry
  // (world sessions) — the wider-world chapter counts doors actually walked
  // through, not just mission stages.
  const [serverVisits, setServerVisits] = useState(0)
  const [echoInspirations, setEchoInspirations] = useState(0)
  const [savedLooksCount, setSavedLooksCount] = useState(0)
  const [stories, setStories] = useState<StoryProgress[] | null>(null)
  const [storyBusy, setStoryBusy] = useState<string | null>(null)
  const [storyError, setStoryError] = useState('')
  useEffect(() => {
    let active = true
    listStories()
      .then(response => { if (active) setStories(response.stories ?? []) })
      .catch(() => undefined)
    listDestinationVisits()
      .then(response => {
        if (!active) return
        const ids = new Set((response.visits ?? []).map(visit => visit.destination_id).filter(Boolean))
        setServerVisits(ids.size)
      })
      .catch(() => undefined)
    loadEchoInspirations().then(result => { if (active) setEchoInspirations(result.count) }).catch(() => undefined)
    listStyleLooks()
      .then(response => { if (active) setSavedLooksCount((response.looks ?? []).length) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])
  const completedStories = (stories ?? []).filter(story => story.status === 'completed')
  async function beginStory(storyId: string, replay = false) {
    setStoryBusy(storyId)
    setStoryError('')
    try {
      const updated = await startStory(storyId, replay)
      setStories(current => (current ?? []).map(story => story.story_id === updated.story_id ? { ...story, ...updated } : story))
    } catch {
      setStoryError('That story could not be opened just now. Try again.')
    } finally {
      setStoryBusy(null)
    }
  }
  async function decideStory(storyId: string, objectiveId: string, choice: string) {
    setStoryBusy(storyId)
    setStoryError('')
    try {
      const updated = await advanceStory(storyId, objectiveId, { choice })
      setStories(current => (current ?? []).map(story => story.story_id === updated.story_id ? { ...story, ...updated } : story))
    } catch {
      setStoryError('That decision could not be recorded just now. Try again.')
    } finally {
      setStoryBusy(null)
    }
  }
  const evaluation: BookEvaluation = evaluateBook({
    journey: {
      home: true,
      style: Boolean(state?.player.avatar_saved),
      shop: (state?.wallet.owned_count ?? 0) > 0 || completed.length > 0,
      discover: completed.length > 0,
      drive: typeof globalThis !== 'undefined' && globalThis.localStorage?.getItem('ory-drove') === '1',
      belong: (state?.npcs ?? []).some(n => n.level >= 2),
    },
    hasHome: true,
    styled: Boolean(state?.player.avatar_saved),
    venuesVisited: Math.max(new Set(completed.map(m => m.location_id)).size, serverVisits),
    keepsake: capturesCount > 0 || savedLooksCount > 0 || (state?.achievements?.some(a => a.unlocked) ?? false),
    keepsakes: capturesCount + savedLooksCount + (state?.achievements?.filter(a => a.unlocked).length ?? 0),
    wears,
    npcConversations: conversations,
    pets: petsCount,
    storiesLived: completedStories.length,
    storiesTotal: stories?.length ?? 0,
    activitiesCompleted: completed.length + (state?.achievements?.filter(a => a.unlocked).length ?? 0),
    echoInspirations,
  })

  const [turnCard, setTurnCard] = useState<string | null>(null)
  const prevWritten = useRef<number | null>(null)
  useEffect(() => {
    const prev = prevWritten.current
    prevWritten.current = evaluation.written
    if (prev !== null && evaluation.written > prev) {
      const newest = [...evaluation.chapters].reverse().find(c => c.status === 'written')
      if (newest) {
        setTurnCard(newest.title)
        const id = globalThis.setTimeout(() => setTurnCard(null), 3200)
        return () => globalThis.clearTimeout(id)
      }
    }
    return undefined
  }, [evaluation.written, evaluation.chapters])

  const current = evaluation.chapters.find(c => c.status === 'current')

  return (
    <div className="ory-stories">
      {turnCard && (
        <div className="ory-page-turn" role="status" onClick={() => setTurnCard(null)}>
          <span aria-hidden>{CHAPTER_ICONS.epilogue}</span>
          <strong>{turnCard}</strong>
          <small>Written by living it — tap to read on</small>
        </div>
      )}
      <div
        className="ory-story-hero"
        style={{ background: CHAPTER_ART[current?.id ?? 'prologue'] }}
        aria-hidden
      >
        <span>{CHAPTER_ICONS[current?.id ?? 'prologue']}</span>
      </div>
      <p className="ory-lead">
        {evaluation.written} of {evaluation.total} chapters written by living them.
        {current ? ` You are in: ${current.title}.` : ' Every chapter is written — the epilogue is yours to keep living.'}
      </p>
      {current && (
        <div className="ory-event-card">
          <strong>{current.title}</strong>
          {current.narration.map((line, index) => <p key={index} className="ory-note">{line}</p>)}
          {current.progress && <p className="ory-note">{current.progress}</p>}
        </div>
      )}
      {stories && stories.length > 0 && (
        <section className="ory-story-list" aria-label="Living stories">
          <p className="ory-lead">
            Optional stories unfold as you live in ORVYNE — walk through the right doors, talk to neighbours,
            inspect landmarks and photograph what you find to turn their pages.
          </p>
          {storyError && <p className="ory-note" role="alert">{storyError}</p>}
          {stories.map(story => {
            const objective = story.current_objective
            const statusLabel = story.status === 'active'
              ? 'being lived'
              : story.status === 'completed' ? 'lived to the end' : 'not yet begun'
            return (
              <div key={story.story_id} className="ory-event-card">
                <strong>{story.title}</strong>
                <span className="ory-note"> · {statusLabel}</span>
                <p className="ory-note">{story.summary}</p>
                {story.status === 'available' && (
                  <>
                    <p className="ory-note">{story.total_objectives} small things to do in the wider world.</p>
                    <button
                      type="button"
                      className="ory-btn ory-btn--ghost"
                      disabled={storyBusy === story.story_id}
                      onClick={() => beginStory(story.story_id)}
                    >
                      {storyBusy === story.story_id ? 'Beginning…' : 'Begin story'}
                    </button>
                  </>
                )}
                {story.status === 'active' && (
                  <>
                    <p className="ory-note">
                      {Math.min(story.completed_objectives.length, story.total_objectives)} of {story.total_objectives} objectives lived.
                    </p>
                    {objective && (
                      <p className="ory-note">
                        Next: {objective.label}
                        {story.current_chapter?.title ? ` — ${story.current_chapter.title}` : ''}
                        {objective.hint ? ` (${objective.hint})` : ''}
                      </p>
                    )}
                    {objective?.choices && objective.choices.length > 0 && (
                      <div className="ory-row">
                        {objective.choices.map(choice => (
                          <button
                            key={choice.choice_id}
                            type="button"
                            className="ory-btn ory-btn--ghost"
                            disabled={storyBusy === story.story_id}
                            onClick={() => decideStory(story.story_id, objective.objective_id, choice.choice_id)}
                          >
                            {choice.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </>
                )}
                {story.status === 'completed' && (
                  <>
                    <p className="ory-note">All {story.total_objectives} objectives lived to their end.</p>
                    {story.replayable && (
                      <button
                        type="button"
                        className="ory-btn ory-btn--ghost"
                        disabled={storyBusy === story.story_id}
                        onClick={() => beginStory(story.story_id, true)}
                      >
                        {storyBusy === story.story_id ? 'Opening…' : 'Live it again'}
                      </button>
                    )}
                  </>
                )}
              </div>
            )
          })}
        </section>
      )}
      {evaluation.chapters.map(chapter => (
        <details key={chapter.id} className="ory-chapter" open={chapter.status === 'current'}>
          <summary>
            <span aria-hidden>{CHAPTER_ICONS[chapter.id]}</span> {chapter.title}
            <small> {chapter.status === 'written' ? '· written' : chapter.status === 'current' ? '· being lived' : '· unwritten'}</small>
          </summary>
          {chapter.status === 'unwritten'
            ? <p className="ory-note">{chapter.hint}</p>
            : chapter.narration.map((line, index) => <p key={index} className="ory-note">{line}</p>)}
          {chapter.progress && <p className="ory-note">{chapter.progress}</p>}
        </details>
      ))}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Back to the Lane</button>
      </div>
    </div>
  )
}
