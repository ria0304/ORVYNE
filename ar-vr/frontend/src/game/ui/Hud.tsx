import { useEffect, useRef } from 'react'
import type { LaneTimeInfo, NearTarget } from '../world/WorldCanvas'
import { MAP_DESTINATIONS, MAP_ROADS, minimapPoint } from './minimap'

interface Props {
  objective: string
  luna: string
  near: NearTarget
  player: { x: number; z: number; yaw: number }
  /** Current mission or navigation destination, in world coordinates. */
  waypoint?: { x: number; z: number }
  distance: number
  completed: boolean
  onInteract: () => void
  /** Living-Lane clock (Pack 1): world time, weather, day count. */
  laneTime?: LaneTimeInfo | null
  /** Nearest neighbour within talking range, when mirror/studio are farther. */
  npcPrompt?: string | null
  /** Seat prompt label ("Sit · Sofa" / "Stand up") when near is 'seat'. */
  seatPrompt?: string | null
  /** Priority 1: destination-door / venue-interactive prompt, when near. */
  nearLabel?: string | null
  /** Crafting resource/station label, when near is 'resource'/'station'. */
  stationPrompt?: string | null
  /** Pack 4 radial emote wheel. */
  emoteOpen?: boolean
  onToggleEmotes?: () => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit') => void
  /** Pack 4 camera modes + photo overlay. */
  cameraMode?: 'follow' | 'first' | 'photo'
  photoFov?: number
  onPhotoFov?: (fov: number) => void
  onExitPhoto?: () => void
  onCapture?: () => void
  photoFilter?: 'none' | 'warm' | 'mono'
  onPhotoFilter?: (filter: 'none' | 'warm' | 'mono') => void
  photoSticker?: string
  onPhotoSticker?: (sticker: string) => void
  /** Nearest-NPC mood/energy/relationship status (optional; hidden when absent). */
  mood?: number
  energy?: number
  relationship?: string
  onPresentLook?: () => void
  canPresentLook?: boolean
  missionSecondsLeft?: number | null
}

const EMOTES: { id: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit'; label: string; icon: string; angle: number }[] = [
  { id: 'wave', label: 'Wave', icon: '👋', angle: -72 },
  { id: 'twirl', label: 'Twirl', icon: '🌀', angle: -36 },
  { id: 'pose', label: 'Pose', icon: '✨', angle: 0 },
  { id: 'dance', label: 'Dance', icon: '💃', angle: 36 },
  { id: 'sit', label: 'Sit', icon: '🪑', angle: 72 },
]

const WEATHER_LABEL: Record<string, string> = {
  clear: 'clear', cloudy: 'cloudy', rain: 'rain',
}

function clockLine(laneTime?: LaneTimeInfo | null): string {
  if (!laneTime) return '☀ --:-- · the Lane wakes'
  const icon = laneTime.isNight ? '☾' : '☀'
  const weather = WEATHER_LABEL[laneTime.weather] ?? laneTime.weather
  return `${icon} ${laneTime.label} · ${weather} · Day ${laneTime.dayIndex + 1}`
}

function statusLabel(mood: number, energy: number, relationship: string): string {
  const relLabels: Record<string, string> = { friend: 'Friend', rival: 'Rival', neutral: 'Neutral' }
  const rel = relLabels[relationship] ?? relationship
  const energyText = energy > 0.7 ? 'energetic' : energy < 0.3 ? 'tired' : 'rested'
  return `${rel} · ${energyText}`
}

function Minimap({ player, distance, completed, waypoint }: { player: Props['player']; distance: number; completed: boolean; waypoint: Props['waypoint'] }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    const width = canvas.width
    const height = canvas.height
    ctx.clearRect(0, 0, width, height)
    ctx.fillStyle = 'rgba(10,11,16,0.82)'
    ctx.fillRect(0, 0, width, height)
    ctx.strokeStyle = 'rgba(216,185,138,0.25)'
    ctx.strokeRect(0.5, 0.5, width - 1, height - 1)
    // R2 B4: full-city map — avenue roads and every destination door, not
    // just the Lane. Pure transform lives in ./minimap (unit-tested).
    ctx.strokeStyle = 'rgba(216,185,138,0.28)'
    ctx.lineWidth = 2
    ctx.beginPath()
    for (const road of MAP_ROADS) {
      const a = minimapPoint(road.x1, road.z1, width, height)
      const b = minimapPoint(road.x2, road.z2, width, height)
      ctx.moveTo(a.x, a.y)
      ctx.lineTo(b.x, b.y)
    }
    ctx.stroke()
    ctx.fillStyle = 'rgba(240,217,181,0.55)'
    for (const dest of MAP_DESTINATIONS) {
      const p = minimapPoint(dest.x, dest.z, width, height)
      ctx.beginPath()
      ctx.arc(p.x, p.y, 1.6, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.lineWidth = 1
    const toMap = (x: number, z: number) => minimapPoint(x, z, width, height)
    const playerPoint = toMap(player.x, player.z)
    const target = waypoint ? toMap(waypoint.x, waypoint.z) : null
    ctx.fillStyle = completed ? 'rgba(134,200,168,0.9)' : 'rgba(240,217,181,0.95)'
    if (target) {
      ctx.beginPath()
      ctx.arc(target.x, target.y, 4.5, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.save()
    ctx.translate(playerPoint.x, playerPoint.y)
    ctx.rotate(-player.yaw)
    ctx.fillStyle = '#f4efe7'
    ctx.beginPath()
    ctx.moveTo(0, -7)
    ctx.lineTo(5, 6)
    ctx.lineTo(0, 3)
    ctx.lineTo(-5, 6)
    ctx.closePath()
    ctx.fill()
    ctx.restore()
    ctx.fillStyle = 'rgba(244,239,231,0.7)'
    ctx.font = '10px Inter, sans-serif'
    ctx.fillText(distance > 0 ? `${distance} m` : 'here', 8, height - 9)
  }, [player, distance, completed, waypoint])
  return <canvas ref={ref} width={168} height={132} className="ory-minimap" aria-label="Minimap" />
}

export function Hud({ objective, luna, near, player, distance, completed, waypoint, onInteract, laneTime, npcPrompt, seatPrompt, nearLabel = null, stationPrompt = null, emoteOpen = false, onToggleEmotes, onEmote, cameraMode = 'follow', photoFov = 55, onPhotoFov, onExitPhoto, onCapture, photoFilter = 'none', onPhotoFilter, photoSticker = 'none', onPhotoSticker, mood, energy, relationship = 'neutral', onPresentLook, canPresentLook = false, missionSecondsLeft = null }: Props) {
  const prompt = nearLabel
    ? 'E · ' + nearLabel
    : near === 'mirror'
    ? 'E · Look in the mirror'
    : near === 'studio'
      ? (completed ? 'E · Studio 12' : 'E · Meet Ines')
      : near === 'seat'
        ? `E · ${seatPrompt ?? 'Sit down'}`
        : near === 'car'
          ? `E · ${seatPrompt ?? 'Drive the car'}`
          : near === 'boutique'
            ? 'E · Browse the boutique'
            : near === 'trial'
              ? 'E · TryOn fitting room'
              : near === 'cafe'
                ? 'E · Café counter — meet neighbours'
                : near === 'wardrobe'
                  ? 'E · Open your wardrobe'
                  : near === 'rooftop-secret'
                    ? 'E · Open the rooftop chest'
                    : near === 'secret'
                      ? 'E · Open the hidden chest'
                      : near === 'destination'
                        ? 'E · Step through'
                        : (near === 'resource' || near === 'station')
                          ? `E · ${stationPrompt ?? (near === 'resource' ? 'Gather' : 'Craft')}`
                        : npcPrompt
                          ? `E · Talk to ${npcPrompt}`
                          : null
  const relLabels: Record<string, string> = { friend: 'Friend', rival: 'Rival', neutral: 'Neutral' }
  const statusText = mood !== undefined && energy !== undefined ? `${relLabels[relationship] ?? relationship} · ${energy > 0.7 ? 'energetic' : energy < 0.3 ? 'tired' : 'rested'}` : ''
  return (
    <div className="ory-hud">
      <div className="ory-objective" aria-live="polite">
        <small>Objective{distance > 0 ? ` · ${distance} m` : ''}</small>
        <strong>{objective}</strong>
        <span className="ory-clock" aria-label="Lane time and weather">{clockLine(laneTime)}</span>
        {typeof missionSecondsLeft === 'number' && missionSecondsLeft > 0 && (
          <span className="ory-clock" aria-label="Time left">⏱ {Math.floor(missionSecondsLeft/60)}:{String(missionSecondsLeft%60).padStart(2,'0')}</span>
        )}
        {statusText && <span className="ory-status" aria-label="Player status">{statusText}</span>}
      </div>
      <Minimap player={player} distance={distance} completed={completed} waypoint={waypoint} />
      <div className="ory-luna-speech" role="status">
        <span className="ory-luna-dot" aria-hidden />
        <p>{luna}</p>
      </div>
      {prompt && cameraMode !== 'photo' && <button type="button" className="ory-interact" onClick={onInteract}>{prompt}</button>}
      {canPresentLook && cameraMode !== 'photo' && (
        <button type="button" className="ory-interact ory-interact--present" onClick={onPresentLook}>Enter · Present look</button>
      )}
      <button
        type="button"
        className={`ory-emote-btn${emoteOpen ? ' ory-emote-btn--open' : ''}`}
        onClick={() => onToggleEmotes?.()}
        aria-label="Emotes"
        aria-expanded={emoteOpen}
      >
        ✦
      </button>
      {emoteOpen && (
        <div className="ory-emote-wheel" role="menu" aria-label="Emotes">
          {EMOTES.map(item => {
            const rad = (item.angle * Math.PI) / 180
            const x = Math.sin(rad) * 78
            const y = -Math.cos(rad) * 78
            return (
              <button
                key={item.id}
                type="button"
                role="menuitem"
                className="ory-emote-item"
                style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}
                onClick={() => onEmote?.(item.id)}
                aria-label={item.label}
                title={item.label}
              >
                <span aria-hidden>{item.icon}</span>
                <small>{item.label}</small>
              </button>
            )
          })}
        </div>
      )}
      {cameraMode === 'photo' && (
        <div className="ory-photo-bar" role="status">
          <span>Photo mode — drag to aim · WASD + Space/C move · wheel zooms · P exits</span>
          <label>
            Lens
            <input
              type="range" min={35} max={90} step={1} value={photoFov}
              aria-label="Photo lens field of view"
              onChange={event => onPhotoFov?.(Number(event.target.value))}
            />
          </label>
          <label>
            Filter
            <select value={photoFilter} aria-label="Photo filter" onChange={event => onPhotoFilter?.(event.target.value as 'none' | 'warm' | 'mono')}>
              <option value="none">Original</option>
              <option value="warm">Golden</option>
              <option value="mono">Mono</option>
            </select>
          </label>
          <label>
            Sticker
            <select value={photoSticker} aria-label="Photo sticker" onChange={event => onPhotoSticker?.(event.target.value)}>
              <option value="none">None</option>
              <option value="✿">✿ Bloom</option>
              <option value="★">★ Star</option>
              <option value="❋">❋ Luna</option>
            </select>
          </label>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onCapture?.()}>Capture</button>
          <button type="button" className="ory-btn ory-btn--primary" onClick={() => onExitPhoto?.()}>Done</button>
        </div>
      )}
      {cameraMode === 'first' && (
        <div className="ory-cam-hint" role="status">First-person — V returns to follow</div>
      )}
    </div>
  )
}


/**
 * Pack 4 reward flight: gold coins arc from screen centre into the wallet
 * chip (top-left) whenever `flyKey` increments. Purely decorative —
 * aria-hidden, pointer-events none, skipped under reduced motion.
 */
export function CoinArc({ flyKey }: { flyKey: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!flyKey) return
    const host = ref.current
    if (!host) return
    if (typeof globalThis.matchMedia === 'function'
      && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const wallet = document.querySelector('.ory-side-coins')?.getBoundingClientRect()
    const start = host.getBoundingClientRect()
    const sx = start.left + start.width / 2
    const sy = start.top + start.height * 0.45
    const tx = wallet ? wallet.left + wallet.width / 2 : 70
    const ty = wallet ? wallet.top + wallet.height / 2 : 130
    const dx = tx - sx
    const dy = ty - sy
    for (let i = 0; i < 8; i++) {
      const coin = document.createElement('span')
      coin.className = 'ory-coin-fly'
      coin.textContent = '⛁'
      host.appendChild(coin)
      const animation = coin.animate([
        { transform: 'translate(-50%, -50%) scale(1)', opacity: 1 },
        { offset: 0.55, transform: `translate(calc(-50% + ${dx * 0.5}px), calc(-50% + ${dy * 0.5 - 110}px)) scale(1.05)`, opacity: 1 },
        { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px)) scale(0.45)`, opacity: 0.15 },
      ], { duration: 720 + i * 55, delay: i * 50, easing: 'cubic-bezier(0.22, 0.61, 0.36, 1)', fill: 'forwards' })
      animation.onfinish = () => coin.remove()
    }
  }, [flyKey])
  return <div ref={ref} className="ory-coin-arc" aria-hidden />
}

/** Pack 4 screen-edge glow on discoveries (mission rewards, new Codex entries). */
export function EdgeGlow({ glowKey }: { glowKey: number }) {
  if (!glowKey) return null
  return <div key={glowKey} className="ory-edge-glow" aria-hidden />
}

// R2 E3: the three first-entry cards double as the 90-second controls tour
// (move · interact · mirror · mission · photo) — same card flow as before,
// with the working knowledge written into the bodies and a Skip on each card.
const INTRO_CARDS = [
  { icon: '⌂', title: 'Welcome to ORVYNE Lane', body: 'One home, one Lane, one persistent you. Move with WASD or the arrows, drag to look around, Shift to hurry — your home is right here.' },
  { icon: '▣', title: 'Your first reward is close', body: 'Head to Studio 12, find Ines and present any look to earn your first ORV and XP. Press E near gold rings, doors and neighbours to interact; the mirror is on your left wall.' },
  { icon: '❋', title: 'Luna walks with you', body: 'She talks, remembers, speaks aloud if you like — and never guilt-trips you for a day off. Press P for photo mode whenever the light is right.' },
]

/** Cinematic intro cards on first entering the world (bonus #3). */
export function IntroCards({ step, onNext, onDone }: {
  step: number
  onNext: () => void
  onDone: () => void
}) {
  if (step < 1 || step > INTRO_CARDS.length) return null
  const card = INTRO_CARDS[step - 1]
  const last = step === INTRO_CARDS.length
  return (
    <div className="ory-intro-card" role="dialog" aria-label={card.title}>
      <span className="ory-intro-icon" aria-hidden>{card.icon}</span>
      <h2>{card.title}</h2>
      <p>{card.body}</p>
      <button
        type="button" className="ory-btn ory-btn--primary"
        onClick={() => (last ? onDone() : onNext())}
      >
        {last ? 'Step into the Lane' : 'Continue'}
      </button>
      <small>{step} / {INTRO_CARDS.length}</small>{' '}
      <button type="button" className="ory-btn ory-btn--ghost" onClick={onDone}>
        Skip tour
      </button>
    </div>
  )
}

/** Season-change title card (bonus #3), auto-dismissed by the owner. */
export function SeasonCard({ season }: { season: string }) {
  const label = season.charAt(0).toUpperCase() + season.slice(1)
  return (
    <div className="ory-season-card" role="status" aria-live="polite">
      <span aria-hidden>{season === 'winter' ? '❄' : season === 'autumn' ? '🍂' : season === 'summer' ? '☀' : '✿'}</span>
      <strong>{label} on the Lane</strong>
      <small>The light, the leaves and the looks are changing.</small>
    </div>
  )
}
