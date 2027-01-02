import { useCallback, useEffect, useRef, useState } from 'react'
import { playChime } from '../../../lib/audioEngine'
import { danceJudgement, scoreDanceHits } from '../../../lib/styleFeatures'
import { harmonyPercent } from '../smartMirrorMath'
import type { DanceChart, DanceGrade } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'
import type { Look } from '../../state/types'

const DANCE_LANE_KEYS = ['a', 's', 'd', 'f']
const DANCE_LANE_ARROWS = ['ArrowLeft', 'ArrowDown', 'ArrowUp', 'ArrowRight']
const DANCE_APPROACH_MS = 1600

export function DancePanel({ dayIndex, hour, isNight, soundOn, onSay, look }: {
  dayIndex: number; hour: number; isNight: boolean; soundOn: boolean; onSay: (line: string) => void; look?: Look | null
}) {
  const gw = useGameRuntime().gateway
  const [chart, setChart] = useState<DanceChart | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [phase, setPhase] = useState<'idle' | 'playing' | 'done'>('idle')
  const [elapsed, setElapsed] = useState(0)
  const [grade, setGrade] = useState<DanceGrade | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const startRef = useRef(0)
  const hitsRef = useRef(new Map<number, number>())
  const finishedRef = useRef(false)
  const rafRef = useRef(0)
  // R2 D2 accessibility: calm cues = slower approach, no audio-beat reliance.
  // Notes never flash (static judgement colours, chart density ≤ ~2/s).
  const [calmCues, setCalmCues] = useState(() => {
    try { return localStorage.getItem('ory-dance-calm') === '1' } catch { return false }
  })
  const approachMs = calmCues ? 2600 : DANCE_APPROACH_MS
  const toggleCalm = (next: boolean) => {
    setCalmCues(next)
    try { localStorage.setItem('ory-dance-calm', next ? '1' : '0') } catch { /* private mode */ }
  }

  const finish = useCallback(async (sid: string, hits: { note_index: number; offset_ms: number }[]) => {
    if (finishedRef.current) return
    finishedRef.current = true
    setPhase('done')
    try {
      const next = await gw.style.scoreDance(sid, hits)
      setGrade(next.grade_result)
      onSay(next.grade_result.luna_line ?? `Dance Floor grade ${next.grade_result.grade}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not score the set.')
    }
  }, [onSay])

  useEffect(() => {
    if (phase !== 'playing' || !chart || !sessionId) return
    const tick = () => {
      const now = performance.now() - startRef.current
      setElapsed(now)
      if (now >= chart.duration_ms + 600) {
        void finish(sessionId, [...hitsRef.current].map(([note_index, offset_ms]) => ({ note_index, offset_ms })))
        return
      }
      rafRef.current = requestAnimationFrame(tick)
    }
    rafRef.current = requestAnimationFrame(tick)
    const beatId = globalThis.setInterval(() => playChime('interact', !soundOn || calmCues, 0.12), Math.round(60000 / chart.bpm))
    return () => {
      cancelAnimationFrame(rafRef.current)
      globalThis.clearInterval(beatId)
    }
  }, [phase, chart, sessionId, soundOn, finish])

  const tapLane = useCallback((lane: number) => {
    if (phase !== 'playing' || !chart) return
    const now = performance.now() - startRef.current
    let best: { index: number; offset: number } | null = null
    for (const note of chart.notes) {
      if (note.lane !== lane || hitsRef.current.has(note.index)) continue
      const offset = now - note.time_ms
      if (Math.abs(offset) <= 300 && (!best || Math.abs(offset) < Math.abs(best.offset))) {
        best = { index: note.index, offset }
      }
    }
    if (best) {
      hitsRef.current.set(best.index, Math.round(best.offset))
      playChime(danceJudgement(best.offset) === 'perfect' ? 'mission' : 'interact', !soundOn, 0.5)
      setElapsed(now)
    }
  }, [phase, chart, soundOn])

  useEffect(() => {
    if (phase !== 'playing') return
    const onKey = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase()
      const lane = DANCE_LANE_KEYS.indexOf(key) >= 0 ? DANCE_LANE_KEYS.indexOf(key) : DANCE_LANE_ARROWS.indexOf(event.key)
      if (lane >= 0) {
        event.preventDefault()
        tapLane(lane)
      }
    }
    globalThis.addEventListener('keydown', onKey)
    return () => globalThis.removeEventListener('keydown', onKey)
  }, [phase, tapLane])

  const start = async () => {
    setBusy(true); setError(''); setGrade(null)
    try {
      const next = await gw.style.startDance(dayIndex, hour)
      setSessionId(next.session_id)
      setChart(next.chart)
      hitsRef.current = new Map()
      finishedRef.current = false
      startRef.current = performance.now() + 400
      setElapsed(-400)
      setPhase('playing')
      onSay(next.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The floor is not ready yet.')
    } finally { setBusy(false) }
  }

  const live = chart ? scoreDanceHits(chart.notes, [...hitsRef.current].map(([note_index, offset_ms]) => ({ note_index, offset_ms }))) : null

  return (
    <div className="ory-style-panel">
      <p className="ory-lead">
        {isNight ? 'Club night is on. ' : 'The Lane floor is warmed up for you. '}
        Tap <b>A S D F</b> (or ← ↓ ↑ →) as notes cross the line — windows are generous, groove first.
      </p>
      <label className="ory-note" style={{ display: 'block', marginBottom: 8 }}>
        <input type="checkbox" checked={calmCues} onChange={event => toggleCalm(event.target.checked)} aria-label="Calm cues slower notes" />{' '}
        Calm cues — slower notes, visuals only, no flashing
      </label>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {phase === 'playing' && chart && (
        <>
          <div className="ory-dance-stage" aria-label="Dance floor notes">
            {[0, 1, 2, 3].map(lane => (
              <div key={lane} className="ory-dance-lane">
                {chart.notes.filter(n => n.lane === lane).map(note => {
                  const remaining = note.time_ms - elapsed
                  if (remaining > approachMs || remaining < -350) return null
                  const hit = hitsRef.current.has(note.index)
                  const judgement = hit ? danceJudgement(hitsRef.current.get(note.index) ?? 999) : null
                  const progressed = 100 - (remaining / approachMs) * 100
                  return (
                    <span
                      key={note.index}
                      className={`ory-dance-note${judgement ? ` ory-dance-note--${judgement}` : ''}`}
                      style={{ top: `${Math.max(0, Math.min(92, progressed))}%` }}
                      aria-hidden
                    >
                      {note.label}
                    </span>
                  )
                })}
                <span className="ory-dance-target" aria-hidden>{['A', 'S', 'D', 'F'][lane]}</span>
              </div>
            ))}
          </div>
          <div className="ory-dance-keys" role="group" aria-label="Dance lanes">
            {[0, 1, 2, 3].map(lane => (
              <button key={lane} type="button" className="ory-btn ory-btn--ghost" onPointerDown={() => tapLane(lane)}>
                {['← A', '↓ S', '↑ D', '→ F'][lane]}
              </button>
            ))}
          </div>
          {live && <p className="ory-note">Perfect {live.counts.perfect} · Good {live.counts.good} · OK {live.counts.ok} · Combo ×{live.maxCombo}</p>}
        </>
      )}
      {phase === 'done' && grade && (
        <div className="ory-result">
          <p className="ory-eyebrow">Dance Floor grade</p>
          <strong>{grade.grade} · {grade.percent}%</strong>
          <p>Perfect {grade.counts.perfect} · Good {grade.counts.good} · OK {grade.counts.ok} · Miss {grade.counts.miss} · Max combo ×{grade.max_combo}</p>
          <div className="ory-rewards">
            <span>⛁ +{grade.rewards?.coins ?? 0} ORV</span>
            <span>✧ +{grade.rewards?.xp ?? 0} XP</span>
          </div>
          {grade.night_replay && <p className="ory-note">Tonight&apos;s reward is already banked — this set was for the groove.</p>}
          {look && (
            <p className="ory-note">
              The floor notices the look: {harmonyPercent(look.items)}% harmony
              {harmonyPercent(look.items) >= 74 ? ' — heads turn when you cross the light.' : ' — a braver palette would turn more heads.'}
            </p>
          )}
          <p className="ory-note">{grade.luna_line}</p>
        </div>
      )}
      {phase !== 'playing' && (
        <div className="ory-drawer-actions">
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void start()}>
            {busy ? 'Cueing the track…' : phase === 'done' ? 'Dance another set' : 'Hit the floor'}
          </button>
        </div>
      )}
    </div>
  )
}
