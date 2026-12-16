import { useEffect, useRef, useState } from 'react'
import type { DailyCommission, SideQuest } from '../net/socialApi'
import { useGameRuntime } from '../runtime/useGameRuntime'
import { danceJudgement } from '../../lib/styleFeatures'
import { trendForDay, trendMatchPercent } from '../world/trend'
import type { Look } from '../state/types'

/**
 * Pack 10 side doors in the Events drawer: today's procedural errand,
 * travel packing, and three forgiving mini-games. Weekend scores pay
 * once per game per day via the gateway; practice never expires.
 */

export function QuestSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [quest, setQuest] = useState<SideQuest | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    gw.social.rollQuest(dayIndex).then(setQuest).catch(() => undefined)
  }, [dayIndex])

  const complete = async () => {
    if (!look) { setNote('Wear a look first — complete it in the outfit the errand deserves.'); return }
    setBusy(true)
    try {
      const result = await gw.social.completeQuest(look.items, dayIndex)
      setNote(result.replayed
        ? 'Today\'s errand is already counted once — same time tomorrow.'
        : `Errand done (${result.rating.total}/100): +${result.rewards.coins} ORV, +${result.rewards.xp} XP · ${result.rewards.multiplier.toFixed(1)}× rank bonus.`)
      onSay?.('Luna: “Errand complete. The Lane runs on small kindnesses like that.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'The errand could not be completed right now.')
    } finally { setBusy(false) }
  }

  if (!quest) return <p className="ory-note">Today's errand is being written…</p>
  return (
    <section>
      <h3 className="ory-mission-season">Today's errand</h3>
      <div className="ory-event-card">
        <strong>{quest.title}</strong>
        <p className="ory-note">{quest.prompt} At {quest.venue_label}.</p>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void complete()}>
          Complete it in this look
        </button>
        {note && <p className="ory-note" role="status">{note}</p>}
      </div>
    </section>
  )
}

export function CommissionsSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [commissions, setCommissions] = useState<DailyCommission[]>([])
  const [busyId, setBusyId] = useState('')
  const [note, setNote] = useState('')

  useEffect(() => {
    let active = true
    gw.social.rollCommissions(dayIndex)
      .then(rows => { if (active) setCommissions(rows) })
      .catch(err => { if (active) setNote(err instanceof Error ? err.message : 'Daily commissions are unavailable right now.') })
    return () => { active = false }
  }, [dayIndex])

  const complete = async (commission: DailyCommission) => {
    if (!look) { setNote('Pick a look at the mirror before presenting a commission.'); return }
    setBusyId(commission.commission_id)
    setNote('')
    try {
      const result = await gw.social.completeCommission(commission.commission_id, look.items, dayIndex)
      setCommissions(previous => previous.map(item =>
        item.commission_id === commission.commission_id ? { ...item, completed: true } : item,
      ))
      setNote(result.replayed
        ? 'This commission has already paid today. Its reward cannot be claimed twice.'
        : `Judged ${result.rating.total}/100 · +${result.rewards.coins} ORV · +${result.rewards.xp} XP · ${result.rewards.multiplier.toFixed(1)}× rank bonus.`)
      if (!result.replayed) onSay?.('Luna: “Commission delivered. Your reputation is opening better briefs.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'That commission could not be completed right now.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Daily commissions</h3>
      <p className="ory-note">Three fresh style briefs each day. Better reputation raises the ORV and XP payout; each brief pays once.</p>
      {commissions.map(commission => (
        <div key={commission.commission_id} className="ory-event-card">
          <p className="ory-eyebrow">{commission.venue_label}</p>
          <strong>{commission.title}</strong>
          <p className="ory-note">{commission.prompt}</p>
          <button
            type="button"
            className={commission.completed ? 'ory-btn ory-btn--ghost' : 'ory-btn ory-btn--primary'}
            disabled={commission.completed || busyId !== '' || !look}
            onClick={() => void complete(commission)}
          >
            {commission.completed ? 'Completed today' : busyId === commission.commission_id ? 'Submitting look…' : 'Present this look'}
          </button>
        </div>
      ))}
      {!commissions.length && !note && <p className="ory-note">Today's briefs are being prepared…</p>}
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}

export function TravelSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [climate, setClimate] = useState('rainy')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const pack = async () => {
    if (!look) { setNote('Wear (or pick) a look first — that is what goes in the case.'); return }
    setBusy(true)
    try {
      const result = await gw.social.packTravel(climate, look.items, dayIndex)
      setNote(result.replayed
        ? 'Already packed and counted today — airports respect a prepared outfit.'
        : `Packed for ${climate}: practicality ${result.practicality}/100, style ${result.style_total}/100, total ${result.total}. +${result.rewards.coins} coins, +${result.rewards.xp} XP.`)
      onSay?.('Luna: “A well-packed case is a quiet kind of confidence.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'Packing could not be checked right now.')
    } finally { setBusy(false) }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Travel episodes</h3>
      <p className="ory-note">The airport desk rates your case on practicality (right pieces for the climate) plus style. Once a day counts.</p>
      <div className="ory-row">
        <label className="ory-settings-row">
          <span>Climate</span>
          <select value={climate} onChange={event => setClimate(event.target.value)} aria-label="Travel climate">
            <option value="sunny">Sunny</option>
            <option value="rainy">Rainy</option>
            <option value="snowy">Snowy</option>
          </select>
        </label>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void pack()}>
          Pack my case
        </button>
      </div>
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}

const COLOUR_ROUND = [
  { name: 'Ruby', hex: '#9e1b32' },
  { name: 'Emerald', hex: '#1f6b4a' },
  { name: 'Sapphire', hex: '#1f3f9e' },
  { name: 'Camel', hex: '#c68b59' },
  { name: 'Ivory', hex: '#f1e6d4' },
  { name: 'Ink', hex: '#23202a' },
  { name: 'Jade', hex: '#33524f' },
  { name: 'Gold', hex: '#c9a24a' },
]

export function MiniGamesSection({ dayIndex, onSay }: {
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [colourSeed, setColourSeed] = useState(0)
  const [lattePhase, setLattePhase] = useState<'idle' | 'pouring' | 'done'>('idle')
  const [lattePos, setLattePos] = useState(0)
  const latteStart = useRef(0)
  const latteTimer = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => () => { if (latteTimer.current) clearInterval(latteTimer.current) }, [])

  const report = async (game: string, score: number, label: string) => {
    setBusy(true)
    try {
      const result = await gw.social.submitMinigame(game, score, dayIndex)
      setNote(result.scored
        ? `${label}: ${score}/100${result.replayed ? ' (already counted today — practice still counts as practice)' : ` · +${result.xp_awarded ?? 0} XP`}`
        : `${label}: ${score}/100 — 60+ earns the bonus for today. No penalty, ever.`)
      if (result.scored && !result.replayed) onSay?.('Luna: “Nicely played.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'That game could not be scored right now.')
    } finally { setBusy(false) }
  }

  // Colour matching: deterministic targets by day + round.
  const target = COLOUR_ROUND[(dayIndex + colourSeed) % COLOUR_ROUND.length]
  const options = [0, 1, 2, 3].map(i => COLOUR_ROUND[(dayIndex + colourSeed + i * 2) % COLOUR_ROUND.length])
  if (!options.includes(target)) options[1] = target
  const guessColour = (hex: string) => {
    void report('colour-match', hex === target.hex ? 100 : 25, 'Colour match')
    setColourSeed(seed => seed + 1)
  }

  // Latte art: pour when the heart cursor crosses the centre.
  const pour = () => {
    latteStart.current = performance.now()
    setLattePhase('pouring')
    latteTimer.current = setInterval(() => {
      const elapsed = (performance.now() - latteStart.current) / 2200 // 0..1 cycle
      setLattePos(Math.abs(((elapsed % 1) + 1) % 1 - 0.5) * 2) // 0 centre .. 1 edge
    }, 30)
  }
  const stopPour = () => {
    if (lattePhase !== 'pouring') return
    if (latteTimer.current) clearInterval(latteTimer.current)
    latteTimer.current = null
    const offsetMs = lattePos * 900
    const score = Math.round({ perfect: 100, good: 75, ok: 45, miss: 10 }[danceJudgement(offsetMs)])
    setLattePhase('done')
    void report('latte', score, 'Latte art')
  }

  return (
    <section>
      <h3 className="ory-mission-season">Mini-games</h3>
      <p className="ory-note">Forgiving, optional, once-a-day bonuses. Practice as much as you like — scores bank once per game per day.</p>

      <div className="ory-event-card">
        <strong>Colour match</strong>
        <p className="ory-note">Find the {target.name.toLowerCase()} swatch.</p>
        <div className="ory-row">
          {options.map(option => (
            <button
              key={option.hex} type="button" disabled={busy}
              className="ory-paint-swatch" style={{ background: option.hex }} aria-label={option.name}
              title={option.name} onClick={() => guessColour(option.hex)}
            />
          ))}
        </div>
      </div>

      <div className="ory-event-card">
        <strong>Latte art</strong>
        <p className="ory-note">Start the pour, then stop it as the heart crosses the middle of the cup.</p>
        {lattePhase === 'idle' && (
          <button type="button" className="ory-btn ory-btn--primary" onClick={pour}>Start pouring</button>
        )}
        {lattePhase === 'pouring' && (
          <div>
            <div className="ory-latte-track" aria-hidden>
              <span style={{ left: `${50 - lattePos * 42}%` }}>❋</span>
            </div>
            <button type="button" className="ory-btn ory-btn--primary" onClick={stopPour}>Stop the pour</button>
          </div>
        )}
        {lattePhase === 'done' && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setLattePhase('idle')}>Pour again</button>
        )}
      </div>

      <SparkleGame busy={busy} report={report} />
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}

function SparkleGame({ busy, report }: {
  busy: boolean
  report: (game: string, score: number, label: string) => Promise<void>
}) {
  const gw = useGameRuntime().gateway
  const [stage, setStage] = useState<'idle' | 'ready' | 'go' | 'done'>('idle')
  const [pos, setPos] = useState({ x: 50, y: 50 })
  const startedAt = useRef(0)

  const arm = () => {
    setStage('ready')
    startedAt.current = performance.now() + 600 + Math.random() * 1400
    const wait = startedAt.current - performance.now()
    globalThis.setTimeout(() => {
      setPos({ x: 15 + Math.random() * 70, y: 15 + Math.random() * 70 })
      setStage('go')
    }, wait)
  }

  const tap = () => {
    if (stage === 'idle' || stage === 'done') { arm(); return }
    if (stage === 'ready') {
      setStage('done')
      void report('sparkle', 10, 'Sparkle setting (too soon — wait for the glint)')
      return
    }
    if (stage !== 'go') return
    const reaction = performance.now() - startedAt.current
    const score = Math.max(10, Math.round(100 - reaction / 12))
    setStage('done')
    void report('sparkle', score, `Sparkle setting (${Math.round(reaction)} ms)`)
  }

  return (
    <div className="ory-event-card">
      <strong>Sparkle setting</strong>
      <p className="ory-note">Set the gem the instant it glints — jeweller's reflexes, zero pressure.</p>
      <button
        type="button"
        className="ory-sparkle-stage"
        disabled={busy}
        onClick={tap}
        aria-label="Sparkle stage"
      >
        {stage === 'idle' && 'Arm the setting'}
        {stage === 'ready' && 'Waiting for the glint…'}
        {stage === 'go' && <span className="ory-sparkle-gem" style={{ left: `${pos.x}%`, top: `${pos.y}%` }}>✦</span>}
        {stage === 'done' && 'Again'}
      </button>
    </div>
  )
}


export function DailyMuseSection({ look, dayIndex, onSay }: {
  look: Look | null
  dayIndex: number
  onSay?: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const trend = trendForDay(dayIndex)

  const check = async () => {
    if (!look) { setNote('Wear a look first — the muse needs an outfit to judge.'); return }
    const match = trendMatchPercent(look.items.map(item => item.color), trend)
    setBusy(true)
    try {
      const result = await gw.social.submitMinigame('daily-muse', match, dayIndex)
      setNote(result.scored
        ? `Daily Muse match ${match}% — banked (+${result.xp_awarded ?? 0} XP${result.replayed ? ', already counted today' : ''}).`
        : `Daily Muse match ${match}% — 60%+ earns today's bonus. Tomorrow is a fresh muse; missing today changes nothing.`)
      if (result.scored && !result.replayed) onSay?.('Luna: “Muse accepted. The Lane noticed.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'Daily Muse could not be checked right now.')
    } finally { setBusy(false) }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Daily Muse</h3>
      <p className="ory-note">
        Today's prompt: <strong>{trend.label.toLowerCase()}</strong> — {trend.silhouette}, {trend.mood} mood.
        No streaks, no timers: miss a day and nothing happens at all.
      </p>
      <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void check()}>
        Check today's look
      </button>
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}

/**
 * Phase 3 daily/weekly credit rewards. The gateway derives the idempotency
 * key server-side, so each claim pays once per day/week no matter what the
 * client sends; a replay just reports the existing wallet.
 */
export function DailyWeeklySection() {
  const gw = useGameRuntime().gateway
  const [busy, setBusy] = useState<'daily' | 'weekly' | ''>('')
  const [note, setNote] = useState('')

  const claim = async (kind: 'daily' | 'weekly') => {
    setBusy(kind)
    setNote('')
    try {
      const result = kind === 'daily' ? await gw.social.dailyClaim() : await gw.social.weeklyClaim()
      if (result.replayed) {
        setNote(`${kind === 'daily' ? 'Daily' : 'Weekly'} reward already claimed — nothing new. Wallet: ${result.wallet?.credits ?? '?'} credits.`)
        return
      }
      const when = kind === 'daily' ? result.date : result.week
      setNote(`${kind === 'daily' ? 'Daily' : 'Weekly'} reward claimed: +${result.amount} credits${when ? ` (${when})` : ''}. Wallet: ${result.wallet?.credits ?? '?'} credits.`)
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'The credit reward could not be claimed right now.')
    } finally {
      setBusy('')
    }
  }

  return (
    <section>
      <h3 className="ory-mission-season">Daily / Weekly rewards</h3>
      <p className="ory-note">Once per day and once per week the visit credit is added. Claims are idempotent — replaying returns the existing wallet.</p>
      <span className="ory-row">
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy !== ''} onClick={() => void claim('daily')}>
          {busy === 'daily' ? 'Claiming…' : 'Claim daily reward'}
        </button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy !== ''} onClick={() => void claim('weekly')}>
          {busy === 'weekly' ? 'Claiming…' : 'Claim weekly reward'}
        </button>
      </span>
      {note && <p className="ory-note" role="status">{note}</p>}
    </section>
  )
}
