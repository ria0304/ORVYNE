import { useEffect, useRef, useState } from 'react'
import type { BattleState, CaptureSummary, InvitationState } from '../net/eventsApi'
import type { RunwayShow } from '../net/fashionApi'
import { useGameRuntime } from '../runtime/useGameRuntime'
import { danceJudgement } from '../../lib/styleFeatures'
import { seasonForDay, trendForDay, trendMatchPercent } from '../world/trend'
import { breakdownHints } from '../state/mission'
import type { Look } from '../state/types'

/**
 * Events drawer (Pack 7): weekly trend, seasonal invitations, the runway
 * beat-walk, async style battles, and the photoshoot album. Everything
 * rewarding goes through the gateway events router (once-per-day /
 * once-per-invitation dedupe keys); this panel only presents and submits.
 */

type RunwayAction = 'walk' | 'pose' | 'turn'
const CUE_PATTERN: RunwayAction[] = ['walk', 'walk', 'pose', 'turn', 'walk', 'pose', 'turn', 'walk']
const CUE_MS = 650
const JUDGE_POINTS = { perfect: 100, good: 75, ok: 45, miss: 10 } as const

export function EventsPanel({ look, dayIndex, rankIndex, onSay, onEmote, onOpenPhoto }: {
  look: Look | null
  dayIndex: number
  rankIndex: number
  onSay?: (line: string) => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance') => void
  onOpenPhoto?: () => void
}) {
  const gw = useGameRuntime().gateway
  const trend = trendForDay(dayIndex)
  const season = seasonForDay(dayIndex)
  const match = look ? trendMatchPercent(look.items.map(item => item.color), trend) : 0
  return (
    <div className="ory-events">
      <section className="ory-event-card">
        <p className="ory-eyebrow">Trend · week {trend.week_index + 1} · {season}</p>
        <h3>{trend.label}</h3>
        <p className="ory-note">{trend.silhouette} · {trend.mood} mood. Boutique windows and neighbours are following it this week.</p>
        {look && <p className="ory-note">Your current look matches the trend {match}%.</p>}
        {rankIndex >= 3 && <p className="ory-note">As a Muse+, the looks you present help set what the Lane copies next.</p>}
      </section>
      <InvitationsSection look={look} dayIndex={dayIndex} onSay={onSay} />
      <RunwaySection look={look} dayIndex={dayIndex} onSay={onSay} onEmote={onEmote} />
      <RunwayShowsSection look={look} />
      <BattlesSection look={look} dayIndex={dayIndex} onSay={onSay} />
      <PhotoshootSection dayIndex={dayIndex} onSay={onSay} onEmote={onEmote} onOpenPhoto={onOpenPhoto} />
    </div>
  )
}

function InvitationsSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [invites, setInvites] = useState<InvitationState[]>([])
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [results, setResults] = useState<Record<string, string>>({})

  useEffect(() => {
    let active = true
    gw.events.listInvitations(dayIndex)
      .then(next => { if (active) setInvites(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Invitations are unavailable right now.') })
    return () => { active = false }
  }, [dayIndex])

  const act = async (invite: InvitationState, action: 'respond' | 'attend') => {
    setBusyId(invite.id)
    setError('')
    try {
      if (action === 'respond') {
        await gw.events.respondInvitation(invite.id)
        setInvites(prev => prev.map(i => i.id === invite.id ? { ...i, status: 'accepted' } : i))
      } else {
        if (!look) { setError('Pick a look at the mirror first, then arrive in it.'); return }
        const result = await gw.events.attendInvitation(invite.id, look.items, dayIndex)
        setResults(prev => ({
          ...prev,
          [invite.id]: result.replayed
            ? `${invite.host} already rated this visit — rewards stay paid once.`
            : `${invite.host} rated it ${result.rating.total}/100 (${result.rating.stars}★, +${result.rewards.coins} coins, +${result.rewards.xp} XP).`
              + (result.rewards.unlock ? ' Title earned: Winter Gala Guest — the season finale is yours.' : ''),
        }))
        setInvites(prev => prev.map(i => i.id === invite.id ? { ...i, status: 'attended', score: result.rating } : i))
        onSay?.(`Luna: “${invite.title} — ${invite.host} loved the entrance.”`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That invitation could not be handled right now.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Invitations</h3>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {!invites.length && !error && <p className="ory-note">Invitations are on their way…</p>}
      {invites.map(invite => (
        <div key={invite.id} className="ory-event-card">
          <p className="ory-eyebrow">{invite.season} · hosted by {invite.host}{invite.finale ? ' · season finale' : ''}</p>
          <strong>{invite.title}</strong>
          <p className="ory-note">{invite.venue_label} — {invite.dress_code}</p>
          {invite.finale && (
            <p className="ory-note">
              Fashion Week Finale: all five neighbours gather at the Studio 12 plaza to judge.
              Arrive dressed, walk the runway, and earn the Winter Gala Guest title.
            </p>
          )}
          {!invite.window_open && <p className="ory-note">Arrives in {invite.season}.</p>}
          {results[invite.id] && <p className="ory-note" role="status">{results[invite.id]}</p>}
          <div className="ory-row">
            {invite.status === 'invited' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busyId === invite.id}
                onClick={() => void act(invite, 'respond')}>Accept</button>
            )}
            {invite.status === 'accepted' && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busyId === invite.id || !invite.window_open}
                onClick={() => void act(invite, 'attend')}>
                {invite.window_open ? `Arrive — ${invite.host} is waiting` : 'Season not here yet'}
              </button>
            )}
            {invite.status === 'attended' && <span className="ory-note">Attended ✓</span>}
          </div>
        </div>
      ))}
    </section>
  )
}

function RunwaySection({ look, dayIndex, onSay, onEmote }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance') => void
}) {
  const gw = useGameRuntime().gateway
  const [running, setRunning] = useState(false)
  const [cueIndex, setCueIndex] = useState(-1)
  const [rhythm, setRhythm] = useState<number | null>(null)
  const [result, setResult] = useState('')
  const startRef = useRef(0)
  const clicksRef = useRef<{ action: RunwayAction; at: number }[]>([])
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => () => { if (timerRef.current) clearInterval(timerRef.current) }, [])

  const finish = () => {
    if (timerRef.current) clearInterval(timerRef.current)
    timerRef.current = null
    const started = startRef.current
    let total = 0
    CUE_PATTERN.forEach((action, index) => {
      const expected = started + index * CUE_MS
      const hit = clicksRef.current
        .filter(click => click.action === action)
        .map(click => Math.abs(click.at - expected))
        .sort((a, b) => a - b)[0]
      total += hit === undefined ? JUDGE_POINTS.miss : JUDGE_POINTS[danceJudgement(hit)]
    })
    setRhythm(Math.round(total / CUE_PATTERN.length))
    setRunning(false)
    setCueIndex(-1)
  }

  const start = () => {
    clicksRef.current = []
    setRhythm(null)
    setResult('')
    startRef.current = performance.now()
    setRunning(true)
    setCueIndex(0)
    timerRef.current = setInterval(() => {
      const elapsed = performance.now() - startRef.current
      const index = Math.floor(elapsed / CUE_MS)
      if (index >= CUE_PATTERN.length) finish()
      else setCueIndex(index)
    }, 60)
  }

  const press = (action: RunwayAction) => {
    clicksRef.current.push({ action, at: performance.now() })
    if (action === 'turn') onEmote?.('twirl')
    if (action === 'pose') onEmote?.('pose')
  }

  const submit = async () => {
    if (!look || rhythm === null) return
    try {
      const response = await gw.events.submitRunway(look.items, rhythm, dayIndex)
      setResult(response.replayed
        ? 'Walked today already — today\'s runway reward is already counted once.'
        : `Runway total ${response.rating.total}/100 (${response.rating.stars}★) · rhythm ${rhythm} · +${response.rewards.coins} coins, +${response.rewards.xp} XP. Walk it again tomorrow for a fresh score.`)
      onSay?.('Luna: “The crowd loved the walk. Same time tomorrow?”')
    } catch (err) {
      setResult(err instanceof Error ? err.message : 'The runway judging is unavailable right now.')
    }
  }

  const current = cueIndex >= 0 && cueIndex < CUE_PATTERN.length ? CUE_PATTERN[cueIndex] : null
  return (
    <section>
      <h3 className="ory-mission-season">Runway</h3>
      <p className="ory-note">Eight cues on the beat — Walk, Walk, Pose, Turn… Tap the matching button as each cue flashes. Forgiving: every walk is scored, there is no failing out here.</p>
      {!running && (
        <button type="button" className="ory-btn ory-btn--primary" onClick={start}>Start the walk</button>
      )}
      {running && current && (
        <div className="ory-runway-stage">
          <p className="ory-runway-cue" aria-live="polite">Next: {current.toUpperCase()} ({cueIndex + 1}/{CUE_PATTERN.length})</p>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-chip-btn" onClick={() => press('walk')}>Walk</button>
            <button type="button" className="ory-btn ory-chip-btn" onClick={() => press('pose')}>Pose</button>
            <button type="button" className="ory-btn ory-chip-btn" onClick={() => press('turn')}>Turn</button>
          </div>
        </div>
      )}
      {rhythm !== null && !running && (
        <div>
          <p className="ory-note" role="status">Rhythm {rhythm}/100</p>
          <button type="button" className="ory-btn ory-btn--primary" disabled={!look} onClick={() => void submit()}>
            Present this look on the runway
          </button>
          {!look && <p className="ory-note">Pick a look at the mirror first.</p>}
        </div>
      )}
      {result && <p className="ory-note" role="status">{result}</p>}
    </section>
  )
}

function RunwayShowsSection({ look }: { look: Look | null }) {
  const gw = useGameRuntime().gateway
  const [shows, setShows] = useState<RunwayShow[]>([])
  const [title, setTitle] = useState('')
  const [theme, setTheme] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const load = () => gw.fashion.listShows(false)
    .then(setShows)
    .catch(err => setError(err instanceof Error ? err.message : 'Runway shows are unavailable right now.'))

  useEffect(() => { void load() }, [])

  const replace = (next: RunwayShow) =>
    setShows(prev => prev.map(show => show.show_id === next.show_id ? next : show))

  const create = async () => {
    if (!title.trim()) return
    setBusy('create')
    setError('')
    try {
      const show = await gw.fashion.createShow({ title: title.trim(), theme: theme.trim() })
      setShows(prev => [show, ...prev])
      setTitle('')
      setTheme('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That show could not be opened.')
    } finally {
      setBusy('')
    }
  }

  const walk = async (show: RunwayShow) => {
    if (!look) { setError('Pick a look at the mirror first, then walk it.'); return }
    setBusy(show.show_id)
    setError('')
    try { replace(await gw.fashion.submitShowLook(show.show_id, look.items)) }
    catch (err) { setError(err instanceof Error ? err.message : 'That look could not be submitted.') }
    finally { setBusy('') }
  }

  const vote = async (show: RunwayShow, entryUserId: string) => {
    setBusy(show.show_id)
    setError('')
    try { replace(await gw.fashion.voteShow(show.show_id, entryUserId)) }
    catch (err) { setError(err instanceof Error ? err.message : 'That vote could not be cast.') }
    finally { setBusy('') }
  }

  const close = async (show: RunwayShow) => {
    setBusy(show.show_id)
    setError('')
    try { replace(await gw.fashion.closeShow(show.show_id)) }
    catch (err) { setError(err instanceof Error ? err.message : 'That show could not be judged.') }
    finally { setBusy('') }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Hosted runway shows</h3>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <div className="ory-row">
        <input value={title} onChange={event => setTitle(event.target.value)} placeholder="Show title" maxLength={120} aria-label="Runway show title" />
        <input value={theme} onChange={event => setTheme(event.target.value)} placeholder="Theme" maxLength={120} aria-label="Runway show theme" />
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy === 'create' || !title.trim()} onClick={() => void create()}>
          Open a show
        </button>
      </div>
      {shows.length === 0 && <p className="ory-note">No runway shows yet. Open one and let the Lane walk it.</p>}
      {shows.map(show => (
        <div key={show.show_id} className="ory-event-card">
          <p className="ory-eyebrow">
            {show.status} · hosted by {show.host_user_id} · {show.entries.length}/{show.max_entries} looks · {show.votes} vote{show.votes === 1 ? '' : 's'}
          </p>
          <strong>{show.title}</strong>
          {show.theme && <p className="ory-note">Theme: {show.theme}</p>}
          <div className="ory-row">
            {show.status !== 'closed' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy === show.show_id} onClick={() => void walk(show)}>
                {show.my_entry ? 'Replace my look' : 'Walk this look'}
              </button>
            )}
            {show.can_manage && show.status !== 'closed' && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy === show.show_id} onClick={() => void close(show)}>
                Judge &amp; close
              </button>
            )}
          </div>
          {show.entries.map(entry => (
            <p key={entry.user_id} className="ory-note">
              {entry.user_id}{show.my_entry === entry.user_id ? ' (you)' : ''} · {entry.votes} vote{entry.votes === 1 ? '' : 's'}
              {typeof entry.score.rank === 'number' ? ` · rank #${entry.score.rank} · ${entry.score.total}/100` : ''}
              {show.status !== 'closed' && show.my_entry !== entry.user_id && (
                <button type="button" className="ory-btn ory-btn--ghost" aria-pressed={show.my_vote === entry.user_id}
                  disabled={busy === show.show_id} onClick={() => void vote(show, entry.user_id)}>
                  {show.my_vote === entry.user_id ? 'Voted' : 'Vote'}
                </button>
              )}
            </p>
          ))}
          {show.status === 'closed' && typeof show.judging.winner_user_id === 'string' && (
            <p className="ory-note" role="status">Winner: {show.judging.winner_user_id}</p>
          )}
        </div>
      ))}
    </section>
  )
}

function BattlesSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const week = Math.floor(Math.max(0, dayIndex) / 7)
  const [battle, setBattle] = useState<BattleState | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => gw.events.getBattle(week).then(setBattle).catch(() => undefined)
  useEffect(() => { load() }, [week])

  const submit = async () => {
    if (!look) { setNote('Pick a look at the mirror first, then submit it.'); return }
    setBusy(true)
    try {
      await gw.events.submitBattle(look.items, week)
      await load()
      setNote('Look entered. Vote when you are ready — friendly only, nothing wagered.')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'Battle entry is unavailable right now.')
    } finally { setBusy(false) }
  }

  const vote = async (choice: 'you' | 'rival') => {
    setBusy(true)
    try {
      await gw.events.voteBattle(week, choice)
      await load()
      onSay?.('Luna: “Vote counted. May the best look win — no hard feelings either way.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'Voting is unavailable right now.')
    } finally { setBusy(false) }
  }

  if (!battle) return <p className="ory-note">This week's battle is loading…</p>
  return (
    <section>
      <h3 className="ory-mission-season">Mirror Duel — week {week + 1}</h3>
      <p className="ory-note">Theme: {battle.theme}. Submit your look, face {battle.rival.name}'s entry, and vote once. Friendly async duels — no stakes, no wagering.</p>
      {battle.you.score ? (
        <p className="ory-note">Your entry: {battle.you.score.total}/100 · {battle.rival.name}: {battle.rival.score.total}/100</p>
      ) : (
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !look} onClick={() => void submit()}>
          Submit current look
        </button>
      )}
      {!battle.you.score && !look && <p className="ory-note">Pick a look at the mirror first.</p>}
      {battle.you.score && !battle.your_vote && (
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void vote('you')}>Vote: my look</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void vote('rival')}>{battle.rival.name}'s look</button>
        </div>
      )}
      {battle.winner && (
        <p className="ory-note" role="status">
          {battle.winner === 'you' ? 'You take the week — nicely styled.' : `${battle.rival.name} takes the week. Rematch next week.`}
        </p>
      )}
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}

function PhotoshootSection({ onSay, onEmote, onOpenPhoto }: {
  dayIndex: number
  onSay?: (line: string) => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance') => void
  onOpenPhoto?: () => void
}) {
  const gw = useGameRuntime().gateway
  const [captures, setCaptures] = useState<CaptureSummary[]>([])
  const [thumbs, setThumbs] = useState<Record<string, string>>({})
  const [note, setNote] = useState('')

  const loadAlbum = () => {
    gw.captures.list()
      .then(list => {
        setCaptures(list.slice(0, 6))
        list.slice(0, 6).forEach(capture => {
          gw.events.captureObjectUrl(capture.capture_id)
            .then(url => setThumbs(prev => ({ ...prev, [capture.capture_id]: url })))
            .catch(() => undefined)
        })
      })
      .catch(() => setNote('Your album could not be loaded right now.'))
  }
  useEffect(() => { loadAlbum() }, [])

  const pose = (emote: 'wave' | 'twirl' | 'pose' | 'dance') => {
    onEmote?.(emote)
    onSay?.(`Luna: “Hold that ${emote} — now frame it with P and capture.”`)
  }

  return (
    <section>
      <h3 className="ory-mission-season">Photoshoot</h3>
      <p className="ory-note">Pick a pose, open photo mode (P), frame your look, and capture — it lands in your album below (and counts toward the Codex photo moments).</p>
      <div className="ory-row">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => pose('pose')}>Pose</button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => pose('dance')}>Dance</button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => pose('twirl')}>Twirl</button>
        <button type="button" className="ory-btn ory-btn--primary" onClick={() => onOpenPhoto?.()}>Open photo mode</button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={loadAlbum}>Refresh album</button>
      </div>
      {note && <p className="ory-note" role="status">{note}</p>}
      {captures.length ? (
        <div className="ory-album">
          {captures.map(capture => (
            thumbs[capture.capture_id]
              ? <img key={capture.capture_id} src={thumbs[capture.capture_id]} alt={capture.name} />
              : <span key={capture.capture_id} className="ory-note">{capture.name}</span>
          ))}
        </div>
      ) : (
        <p className="ory-note">No captures yet — your first photo moment is waiting in photo mode.</p>
      )}
    </section>
  )
}
