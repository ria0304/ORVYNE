import { useCallback, useEffect, useRef, useState } from 'react'
import { playChime } from '../../lib/audioEngine'
import { danceJudgement, scoreDanceHits } from '../../lib/styleFeatures'
import { loadWardrobe } from '../net/fashionApi'
import {
  buyThrift, downloadStylePng, downloadStyleSvg, generateMagazine, getColourQuiz, getColourSeason, getCostumeBriefs,
  getForecast, getMagazine, getPassport, getThriftMarket, itemsToLook, photoMatchTags, rateForecast, saveStyleLook,
  scoreDance, startDance, submitColourQuiz, submitCostume, upcycleThrift,
  type CostumeBrief, type CostumeRating, type DanceChart, type DanceGrade, type Forecast,
  type MagazineCoverData, type Passport, type PhotoMatchResult, type QuizQuestion,
  type SeasonResult, type ThriftMarket,
} from '../net/styleApi'
import { STARTER_LOOKS } from '../state/mission'
import { extractPhotoTags } from './photoMatchMath'
import { harmonyPercent } from './smartMirrorMath'
import { CapsulePanel } from './CapsulePanel'
import type { Look, LookItem, StyleTab } from '../state/types'

const TABS: { id: StyleTab; label: string; icon: string }[] = [
  { id: 'passport', label: 'Passport', icon: '▣' },
  { id: 'season', label: 'Colour Season', icon: '◐' },
  { id: 'forecast', label: 'Forecast', icon: '☀' },
  { id: 'thrift', label: 'Thrift Market', icon: '♻' },
  { id: 'magazine', label: 'Magazine', icon: '❖' },
  { id: 'dance', label: 'Dance Floor', icon: '♪' },
  { id: 'costume', label: 'Costume', icon: '✦' },
  { id: 'photo', label: 'Photo Match', icon: '◎' },
  { id: 'capsule', label: 'Capsule', icon: '▦' },
]

interface HubProps {
  look: Look | null
  laneDayIndex: number
  laneWeather: string
  laneHour: number
  laneIsNight: boolean
  soundOn: boolean
  tab: StyleTab
  onTabChange: (tab: StyleTab) => void
  onSay: (line: string) => void
  onWearLook: (look: Look) => void
  onFashionChanged?: () => void
}

function Swatches({ colours, size = 26 }: { colours: string[]; size?: number }) {
  return (
    <span className="ory-style-swatches" aria-hidden>
      {colours.map((c, i) => (
        <i key={`${c}-${i}`} style={{ background: c, width: size, height: size }} title={c} />
      ))}
    </span>
  )
}

function BreakdownBars({ rows }: { rows: { label: string; score: number; max: number }[] }) {
  return (
    <ul className="ory-style-bars">
      {rows.map(row => (
        <li key={row.label}>
          <span>{row.label}</span>
          <span className="ory-style-bar" aria-hidden><i style={{ width: `${Math.min(100, Math.round((row.score / Math.max(1, row.max)) * 100))}%` }} /></span>
          <b>{row.score}</b>
        </li>
      ))}
    </ul>
  )
}

// ---------------------------------------------------------------- passport

function PassportPanel({ onSay }: { onSay: (line: string) => void }) {
  const [card, setCard] = useState<Passport | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    getPassport()
      .then(next => { if (active) setCard(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Passport unavailable.') })
    return () => { active = false }
  }, [])

  const download = async (format: 'svg' | 'png') => {
    setBusy(true)
    try {
      if (format === 'png') {
        await downloadStylePng('/api/style/passport/image.svg', 'orvyne-style-passport.png')
      } else {
        await downloadStyleSvg('/api/style/passport/image.svg', 'orvyne-style-passport.svg')
      }
      onSay('Style Passport downloaded — portfolio-ready.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed.')
    } finally { setBusy(false) }
  }

  const copyShare = async () => {
    if (!card) return
    try {
      await navigator.clipboard?.writeText(card.share_text)
      onSay('Share text copied — show the Lane who you are.')
    } catch { setError('Clipboard unavailable in this browser.') }
  }

  if (error && !card) return <p className="ory-error" role="alert">{error}</p>
  if (!card) return <p className="ory-note">Stamping your Style Passport…</p>
  return (
    <div className="ory-style-panel">
      <div className="ory-passport-card">
        <div className="ory-passport-avatar" style={{ background: card.primary_color }} aria-hidden>
          {card.avatar_initial}
        </div>
        <div className="ory-passport-meta">
          <p className="ory-eyebrow">Style Passport</p>
          <h3>{card.display_name}</h3>
          <p>{card.rank} · Level {card.style_level} · {card.title}</p>
          <p className="ory-note">
            {card.colour_season_label ? `${card.colour_season_label} palette` : 'Colour season unfolding'}
            {' · '}{card.green_score} Green Score · {card.missions_completed} looks judged
          </p>
        </div>
      </div>
      <section>
        <h3 className="ory-mission-season">Favourite colours</h3>
        <Swatches colours={card.favourite_colours.map(f => f.color)} size={30} />
        <p className="ory-note">{card.favourite_colours.map(f => `${f.color} ×${f.count}`).join(' · ')}</p>
      </section>
      <section>
        <h3 className="ory-mission-season">Top three looks</h3>
        {card.top_looks.length ? card.top_looks.map((look, i) => (
          <div key={look.mission_id} className="ory-style-rank-row">
            <strong>{i + 1}. {look.title}</strong>
            <span>{'★'.repeat(look.stars)}{'☆'.repeat(Math.max(0, 3 - look.stars))} · {look.total}/100</span>
          </div>
        )) : <p className="ory-note">Complete a Lane mission and your best look lands here.</p>}
      </section>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void copyShare()}>Copy share text</button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void download('svg')}>
          {busy ? 'Preparing…' : 'Download SVG'}
        </button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void download('png')}>
          {busy ? 'Preparing…' : 'Download PNG'}
        </button>
      </div>
    </div>
  )
}

// ------------------------------------------------------------- colour season

function SeasonPanel({ onSay, onWearLook }: { onSay: (line: string) => void; onWearLook: (look: Look) => void }) {
  const [saved, setSaved] = useState<SeasonResult | null>(null)
  const [questions, setQuestions] = useState<QuizQuestion[] | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [result, setResult] = useState<SeasonResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    getColourSeason()
      .then(next => { if (active && next.season) setSaved(next) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  const start = async () => {
    setBusy(true); setError('')
    try {
      const quiz = await getColourQuiz()
      setQuestions(quiz.questions)
      setAnswers({})
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Quiz unavailable.')
    } finally { setBusy(false) }
  }

  const submit = async () => {
    setBusy(true); setError('')
    try {
      const next = await submitColourQuiz(answers)
      setResult(next)
      setSaved(next)
      onSay(next.luna_line ?? `Your season is ${next.label ?? next.season}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not score the quiz.')
    } finally { setBusy(false) }
  }

  const shown = result ?? saved
  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Six questions, one palette. Luna tints wardrobe suggestions and her advice to your colour season.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {shown?.season && !questions && (
        <section className="ory-style-result">
          <p className="ory-eyebrow">Your season</p>
          <h3>{shown.label} — {shown.tagline}</h3>
          <p>{shown.description}</p>
          <Swatches colours={shown.palette} size={34} />
          <p className="ory-note">Avoid: {shown.avoid}</p>
          <p className="ory-note">{shown.luna_tip}</p>
          {shown.scores && (
            <BreakdownBars rows={Object.entries(shown.scores).map(([k, v]) => ({ label: k, score: Number(v), max: 12 }))} />
          )}
          {shown.suggested_looks && shown.suggested_looks.length > 0 && (
            <>
              <h3 className="ory-mission-season">Looks Luna suggests for you</h3>
              {shown.suggested_looks.map(look => (
                <div key={look.id} className="ory-style-rank-row">
                  <span><strong>{look.name}</strong> <small>{look.palette_match}% in palette</small></span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onWearLook(itemsToLook(look.id, look.name, look.note, look.items))}>Wear</button>
                </div>
              ))}
            </>
          )}
        </section>
      )}
      {questions && !result && (
        <form onSubmit={event => { event.preventDefault(); void submit() }}>
          {questions.map(question => (
            <fieldset key={question.id} className="ory-quiz-q">
              <legend>{question.question}</legend>
              {question.options.map(option => (
                <label key={option.id} className={`ory-quiz-option${answers[question.id] === option.id ? ' active' : ''}`}>
                  <input
                    type="radio" name={question.id} value={option.id}
                    checked={answers[question.id] === option.id}
                    onChange={() => setAnswers(prev => ({ ...prev, [question.id]: option.id }))}
                  />
                  <Swatches colours={option.swatches} size={18} />
                  <span>{option.label}</span>
                </label>
              ))}
            </fieldset>
          ))}
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setQuestions(null)}>Not now</button>
            <button type="submit" className="ory-btn ory-btn--primary" disabled={busy || Object.keys(answers).length < questions.length}>
              {busy ? 'Reading your palette…' : 'Reveal my season'}
            </button>
          </div>
        </form>
      )}
      {!questions && (
        <div className="ory-drawer-actions">
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void start()}>
            {saved?.season ? 'Retake the quiz' : 'Take the Colour Season Quiz'}
          </button>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- forecast

function ForecastPanel({ look, dayIndex, weather, onSay }: {
  look: Look | null; dayIndex: number; weather: string; onSay: (line: string) => void
}) {
  const [forecast, setForecast] = useState<Forecast | null>(null)
  const [rating, setRating] = useState<{ total: number; stars: number; follows: boolean; line: string; coins: number } | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    setRating(null)
    getForecast(dayIndex, weather)
      .then(next => { if (active) setForecast(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Forecast unavailable.') })
    return () => { active = false }
  }, [dayIndex, weather])

  const rate = async () => {
    if (!look) return
    setBusy(true); setError('')
    try {
      const next = await rateForecast(dayIndex, weather, look.items)
      setRating({
        total: next.rating.total, stars: next.rating.stars,
        follows: next.rating.follows_forecast, line: next.rating.luna_line, coins: next.rewards.coins,
      })
      onSay(next.rating.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not rate the look.')
    } finally { setBusy(false) }
  }

  if (error && !forecast) return <p className="ory-error" role="alert">{error}</p>
  if (!forecast) return <p className="ory-note">Luna is reading the sky…</p>
  return (
    <div className="ory-style-panel">
      <p className="ory-eyebrow">{forecast.day_label} · {forecast.season} · {forecast.weather}</p>
      <h3 className="ory-style-headline">{forecast.headline}</h3>
      <ul className="ory-style-list">
        {forecast.wear_today.map(line => <li key={line}>{line}</li>)}
      </ul>
      {forecast.palette_hint.length > 0 && (
        <p className="ory-note">Your {forecast.palette_label} hint <Swatches colours={forecast.palette_hint} size={20} /></p>
      )}
      <div className="ory-looks">
        {look ? (
          <div className="ory-style-worn">
            <strong>Wearing: {look.name}</strong>
            <Swatches colours={look.items.map(i => i.color)} size={20} />
          </div>
        ) : <p className="ory-note">Pick a look at the mirror first, then Luna rates it against today's sky.</p>}
      </div>
      {rating && (
        <div className="ory-result">
          <strong>{rating.total} / 100</strong>
          <div className="ory-stars">{'★'.repeat(rating.stars)}{'☆'.repeat(Math.max(0, 3 - rating.stars))}</div>
          <p>{rating.line}</p>
          {rating.coins > 0 && <p className="ory-note">⛁ +{rating.coins} ORV forecast bonus</p>}
        </div>
      )}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy} onClick={() => void rate()}>
          {busy ? 'Checking the sky…' : 'Rate my look for today'}
        </button>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ thrift

function ThriftPanel({ dayIndex, onSay, onFashionChanged }: {
  dayIndex: number; onSay: (line: string) => void; onFashionChanged?: () => void
}) {
  const [market, setMarket] = useState<ThriftMarket | null>(null)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [hint, setHint] = useState('')
  const [upcycled, setUpcycled] = useState<string[]>([])

  const load = useCallback(async () => {
    try {
      setMarket(await getThriftMarket(dayIndex))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Thrift Market unavailable.')
    }
  }, [dayIndex])

  useEffect(() => { void load() }, [load])

  const buy = async (listingId: string) => {
    setBusyId(listingId); setError('')
    try {
      const next = await buyThrift(listingId, dayIndex)
      if (next.upcycle_hint) setHint(next.upcycle_hint)
      if (next.luna_line) onSay(next.luna_line)
      onFashionChanged?.()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Purchase failed.')
    } finally { setBusyId(null) }
  }

  const upcycle = async (listingId: string) => {
    setBusyId(listingId); setError('')
    try {
      const next = await upcycleThrift(listingId)
      setUpcycled(prev => [...prev, listingId])
      if (next.luna_line) onSay(next.luna_line)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upcycle failed.')
    } finally { setBusyId(null) }
  }

  if (error && !market) return <p className="ory-error" role="alert">{error}</p>
  if (!market) return <p className="ory-note">Setting up the stalls…</p>
  return (
    <div className="ory-style-panel">
      <div className="ory-style-rank-row">
        <span>♻ Green Score <strong>{market.green_score}</strong> · {market.thrift_buys} thrift buys</span>
        <span>⛁ {market.wallet_credits} ORV</span>
      </div>
      <p className={market.is_open ? 'ory-lead' : 'ory-note'}>{market.luna_line}</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {hint && <p className="ory-note">Upcycle idea: {hint}</p>}
      {market.stalls.map(stall => (
        <section key={stall.seller}>
          <h3 className="ory-mission-season">{stall.seller}’s rail</h3>
          {stall.items.map(item => (
            <div key={item.listing_id} className="ory-style-item-row">
              <span className="ory-style-tile" style={{ background: item.color }} aria-hidden />
              <div className="ory-style-item-copy">
                <strong>{item.name}</strong>
                <small>{item.condition} · ♻ {item.sustainability_score}/100 · <s>{item.original_price}</s> → <b>{item.price} ORV</b> · +{item.green_gain} Green</small>
                <small>{item.story}</small>
              </div>
              {item.owned ? (
                upcycled.includes(item.listing_id)
                  ? <em>Upcycled ✓</em>
                  : (
                    <button type="button" className="ory-btn ory-btn--ghost" disabled={busyId === item.listing_id} onClick={() => void upcycle(item.listing_id)}>
                      Upcycle +5
                    </button>
                  )
              ) : (
                <button
                  type="button" className="ory-btn ory-btn--primary" disabled={!market.is_open || busyId === item.listing_id}
                  onClick={() => void buy(item.listing_id)}
                >
                  {busyId === item.listing_id ? '…' : market.is_open ? 'Buy' : 'Market closed'}
                </button>
              )}
            </div>
          ))}
        </section>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- magazine

function MagazinePanel({ onSay }: { onSay: (line: string) => void }) {
  const [cover, setCover] = useState<MagazineCoverData | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    getMagazine()
      .then(next => { if (active) setCover(next.cover) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Magazine unavailable.') })
    return () => { active = false }
  }, [])

  const generate = async (force: boolean) => {
    setBusy(true); setError('')
    try {
      const next = await generateMagazine(force)
      setCover(next.cover)
      onSay(next.cover.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not build the cover.')
    } finally { setBusy(false) }
  }

  const download = async (format: 'svg' | 'png') => {
    if (!cover) return
    setBusy(true)
    try {
      const path = `/api/style/magazine/${encodeURIComponent(cover.cover_id)}/image.svg`
      if (format === 'png') {
        await downloadStylePng(path, 'orvyne-magazine-cover.png')
      } else {
        await downloadStyleSvg(path, 'orvyne-magazine-cover.svg')
      }
      onSay('Magazine cover downloaded — front page energy.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed.')
    } finally { setBusy(false) }
  }

  return (
    <div className="ory-style-panel">
      {error && <p className="ory-error" role="alert">{error}</p>}
      {cover ? (
        <>
          <div className="ory-mag-cover">
            <p className="ory-mag-masthead">{cover.masthead}</p>
            <p className="ory-mag-issue">{cover.issue}</p>
            <div
              className="ory-mag-hero"
              style={{ background: `linear-gradient(135deg, ${cover.palette.join(', ') || '#C68B59'})` }}
              aria-hidden
            >
              <span className="ory-mag-initial" style={{ background: cover.avatar_primary }}>{cover.avatar_initial}</span>
              <strong>{cover.display_name}</strong>
            </div>
            <p className="ory-mag-headline">“{cover.headline}”</p>
            <ul className="ory-style-list">
              {cover.cover_lines.map(line => <li key={line}>{line}</li>)}
            </ul>
          </div>
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void generate(true)}>Rebuild cover</button>
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void download('svg')}>Download SVG</button>
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void download('png')}>Download PNG</button>
          </div>
        </>
      ) : (
        <>
          <p className="ory-lead">At season’s end the Lane prints a cover from your best look — headline written from your style history.</p>
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void generate(false)}>
              {busy ? 'Printing…' : 'Print my magazine cover'}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------- dance

const DANCE_LANE_KEYS = ['a', 's', 'd', 'f']
const DANCE_LANE_ARROWS = ['ArrowLeft', 'ArrowDown', 'ArrowUp', 'ArrowRight']
const DANCE_APPROACH_MS = 1600

function DancePanel({ dayIndex, hour, isNight, soundOn, onSay, look }: {
  dayIndex: number; hour: number; isNight: boolean; soundOn: boolean; onSay: (line: string) => void; look?: Look | null
}) {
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
      const next = await scoreDance(sid, hits)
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
      const next = await startDance(dayIndex, hour)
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

// ----------------------------------------------------------------- costume

function CostumePanel({ look, onSay, onFashionChanged }: {
  look: Look | null; onSay: (line: string) => void; onFashionChanged?: () => void
}) {
  const [briefs, setBriefs] = useState<CostumeBrief[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [source, setSource] = useState<string>('current')
  const [result, setResult] = useState<{ rating: CostumeRating; quote: string; coins: number } | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    getCostumeBriefs()
      .then(next => {
        if (!active) return
        setBriefs(next.briefs)
        setSelectedId(prev => prev ?? next.briefs[0]?.id ?? null)
      })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Briefs unavailable.') })
    return () => { active = false }
  }, [])

  const brief = briefs.find(b => b.id === selectedId) ?? null
  const submitItems: LookItem[] = source === 'current'
    ? (look?.items ?? [])
    : (STARTER_LOOKS.find(l => l.id === source)?.items ?? [])

  const submit = async () => {
    if (!brief || !submitItems.length) return
    setBusy(true); setError(''); setSaved(false)
    try {
      const next = await submitCostume(brief.id, submitItems)
      setResult({ rating: next.rating, quote: next.client_quote, coins: next.rewards.coins })
      onSay(`Costume for ${brief.client}: ${next.rating.total}/100. ${next.client_quote}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Submission failed.')
    } finally { setBusy(false) }
  }

  const save = async () => {
    if (!brief || !result?.rating.items.length) return
    setBusy(true); setError('')
    try {
      await saveStyleLook(`${brief.title} costume`, result.rating.items)
      setSaved(true)
      onSay('Costume saved to your lookbook — wear it again anytime.')
      onFashionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the costume.')
    } finally { setBusy(false) }
  }

  if (error && !briefs.length) return <p className="ory-error" role="alert">{error}</p>
  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Neighbours commission story costumes — a ghost story, a beach wedding, a cyberpunk night. Design the look, get rated on the brief.</p>
      <div className="ory-chip-row" role="tablist" aria-label="Costume briefs">
        {briefs.map(b => (
          <button
            key={b.id} type="button" role="tab" aria-selected={b.id === selectedId}
            className={b.id === selectedId ? 'active' : ''}
            onClick={() => { setSelectedId(b.id); setResult(null) }}
          >
            {b.title}{b.my_best_total ? ` · best ${b.my_best_total}` : ''}
          </button>
        ))}
      </div>
      {brief && (
        <>
          <p className="ory-eyebrow">{brief.client} commissions you</p>
          <h3 className="ory-style-headline">{brief.title}</h3>
          <p>{brief.story}</p>
          <p className="ory-code">Needs · {brief.required.join(' + ').replaceAll('_', ' ')}</p>
          <p className="ory-note">Colour family: {brief.tags.join(', ')}</p>
          <div className="ory-chip-row" role="radiogroup" aria-label="Look to submit">
            <button type="button" className={source === 'current' ? 'active' : ''} disabled={!look} onClick={() => setSource('current')}>
              My current look{look ? ` (${look.name})` : ''}
            </button>
            {STARTER_LOOKS.map(starter => (
              <button key={starter.id} type="button" className={source === starter.id ? 'active' : ''} onClick={() => setSource(starter.id)}>
                {starter.name}
              </button>
            ))}
          </div>
          {result && (
            <div className="ory-result">
              <strong>{result.rating.total} / 100</strong>
              <div className="ory-stars">{'★'.repeat(result.rating.stars)}{'☆'.repeat(Math.max(0, 3 - result.rating.stars))}</div>
              <BreakdownBars rows={[
                { label: 'Brief fit', score: result.rating.breakdown.brief_fit, max: 35 },
                { label: 'Completeness', score: result.rating.breakdown.completeness, max: 20 },
                { label: 'Harmony', score: result.rating.breakdown.harmony, max: 15 },
                { label: 'Originality', score: result.rating.breakdown.originality, max: 10 },
                { label: 'Story details', score: result.rating.breakdown.story_details, max: 5 },
                { label: 'Sustainability (re-worn pieces)', score: result.rating.breakdown.sustainability ?? 0, max: 15 },
              ]} />
              <p>{result.quote}</p>
              {result.rating.keyword_hits.length > 0 && (
                <p className="ory-note">Story details noticed: {result.rating.keyword_hits.join(', ')}</p>
              )}
              {result.coins > 0 && <p className="ory-note">⛁ +{result.coins} ORV commission fee</p>}
            </div>
          )}
          <div className="ory-drawer-actions">
            {result && result.rating.items.length > 0 && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || saved} onClick={() => void save()}>
                {saved ? 'Saved to lookbook ✓' : 'Save costume to lookbook'}
              </button>
            )}
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !submitItems.length} onClick={() => void submit()}>
              {busy ? 'Presenting to ' + brief.client + '…' : `Present to ${brief.client}`}
            </button>
          </div>
        </>
      )}
      {briefs.length === 0 && !brief && <p className="ory-note">Loading briefs…</p>}
    </div>
  )
}

// ------------------------------------------------------------------- photo


function PhotoPanel({ onSay, onWearLook, onFashionChanged }: {
  onSay: (line: string) => void; onWearLook: (look: Look) => void; onFashionChanged?: () => void
}) {
  const [result, setResult] = useState<PhotoMatchResult | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const save = async () => {
    if (!result?.suggested_look.items.length) return
    setBusy(true); setError('')
    try {
      await saveStyleLook('Photo Recreation', result.suggested_look.items)
      setSaved(true)
      onSay('Photo recreation saved to your lookbook.')
      onFashionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the recreation.')
    } finally { setBusy(false) }
  }

  const onFile = async (file: File | undefined) => {
    if (!file) return
    setBusy(true); setError(''); setResult(null); setSaved(false)
    try {
      // R2 D7 local-only: decode + quantise on-device; only colour tags are
      // sent for matching. The photo bytes never leave the browser.
      const bitmap = await createImageBitmap(file).catch(() => null)
      const canvas = document.createElement('canvas')
      canvas.width = 96
      canvas.height = 96
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('Canvas unavailable.')
      if (bitmap) {
        ctx.drawImage(bitmap, 0, 0, 96, 96)
        bitmap.close()
      } else {
        const url = URL.createObjectURL(file)
        try {
          const image = await new Promise<HTMLImageElement>((resolve, reject) => {
            const img = new Image()
            img.onload = () => resolve(img)
            img.onerror = () => reject(new Error('That photo could not be read.'))
            img.src = url
          })
          ctx.drawImage(image, 0, 0, 96, 96)
        } finally {
          URL.revokeObjectURL(url)
        }
      }
      const tags = extractPhotoTags(ctx.getImageData(0, 0, 96, 96))
      let wardrobe: unknown[] = []
      try {
        wardrobe = await loadWardrobe()
      } catch { wardrobe = [] }
      const next = await photoMatchTags(tags, wardrobe)
      setResult(next)
      onSay(next.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Photo match failed.')
    } finally { setBusy(false) }
  }

  const clearPhoto = () => {
    setResult(null); setSaved(false); setError('')
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Bring a real outfit photo. Luna reads its colours and bands right here in your browser and recreates the look from your wardrobe.</p>
      <p className="ory-note">Local-only: your photo never leaves this device — only its extracted colour tags are sent for matching, and Clear removes the result from this screen.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <input
        ref={inputRef} type="file" accept="image/png,image/jpeg,image/webp" className="ory-style-file"
        aria-label="Outfit photo"
        onChange={event => { void onFile(event.target.files?.[0]); event.target.value = '' }}
      />
      {busy && <p className="ory-note">Reading your photo’s colours…</p>}
      {result && (
        <div className="ory-style-result">
          <p className="ory-eyebrow">Extracted palette</p>
          <div className="ory-style-photo-swatches">
            {result.extracted.colours.map(c => (
              <span key={c.hex} className="ory-style-photo-swatch">
                <i style={{ background: c.hex }} aria-hidden />
                <small>{c.hex} · {c.share}%<br />{c.families.join(', ')}</small>
              </span>
            ))}
          </div>
          <p>
            {result.extracted.mood} · {result.extracted.silhouette} · {result.extracted.contrast} contrast
            {' · '}match <strong>{result.match_score}/100</strong>
            {' · '}pool: {result.pool_source === 'wardrobe' ? 'your wardrobe' : 'starter capsule'}
          </p>
          <h3 className="ory-mission-season">Suggested recreation</h3>
          {result.suggested_look.items.map(item => (
            <div key={`${item.slot}-${item.item_id}`} className="ory-style-rank-row">
              <span><i className="ory-style-dot" style={{ background: item.color }} aria-hidden /> {item.slot} — {item.name}</span>
              <span>{item.color}</span>
            </div>
          ))}
          {result.suggested_look.items.length === 0 && (
            <p className="ory-note">No close wardrobe match yet — the palette readout above still tells your style story.</p>
          )}
          <div className="ory-drawer-actions">
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={busy || saved || !result.suggested_look.items.length}
              onClick={() => void save()}
            >
              {saved ? 'Saved to lookbook ✓' : 'Save to lookbook'}
            </button>
            <button
              type="button" className="ory-btn ory-btn--primary" disabled={!result.suggested_look.items.length}
              onClick={() => onWearLook(result.suggested_look)}
            >
              Wear this recreation
            </button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={clearPhoto}>
              Clear photo &amp; result
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------- hub

export function StyleHub(props: HubProps) {
  const { tab, onTabChange } = props
  return (
    <div className="ory-style-hub">
      <div className="ory-style-tabs" role="tablist" aria-label="Style features">
        {TABS.map(item => (
          <button
            key={item.id} type="button" role="tab" aria-selected={tab === item.id}
            className={tab === item.id ? 'active' : ''}
            onClick={() => onTabChange(item.id)}
          >
            <span aria-hidden>{item.icon}</span> {item.label}
          </button>
        ))}
      </div>
      {tab === 'passport' && <PassportPanel onSay={props.onSay} />}
      {tab === 'season' && <SeasonPanel onSay={props.onSay} onWearLook={props.onWearLook} />}
      {tab === 'capsule' && <CapsulePanel onSay={props.onSay} />}
      {tab === 'forecast' && (
        <ForecastPanel look={props.look} dayIndex={props.laneDayIndex} weather={props.laneWeather} onSay={props.onSay} />
      )}
      {tab === 'thrift' && (
        <ThriftPanel dayIndex={props.laneDayIndex} onSay={props.onSay} onFashionChanged={props.onFashionChanged} />
      )}
      {tab === 'magazine' && <MagazinePanel onSay={props.onSay} />}
      {tab === 'dance' && (
        <DancePanel dayIndex={props.laneDayIndex} hour={props.laneHour} isNight={props.laneIsNight}
          soundOn={props.soundOn} onSay={props.onSay} look={props.look} />
      )}
      {tab === 'costume' && <CostumePanel look={props.look} onSay={props.onSay} onFashionChanged={props.onFashionChanged} />}
      {tab === 'photo' && (
        <PhotoPanel onSay={props.onSay} onWearLook={props.onWearLook} onFashionChanged={props.onFashionChanged} />
      )}
    </div>
  )
}
