import { useEffect, useRef } from 'react'
import type { LaneTimeInfo, NearTarget } from '../world/WorldCanvas'

interface Props {
  objective: string
  luna: string
  near: NearTarget
  player: { x: number; z: number; yaw: number }
  distance: number
  completed: boolean
  onInteract: () => void
  /** Living-Lane clock (Pack 1): world time, weather, day count. */
  laneTime?: LaneTimeInfo | null
  /** Nearest neighbour within talking range, when mirror/studio are farther. */
  npcPrompt?: string | null
  /** Seat prompt label ("Sit · Sofa" / "Stand up") when near is 'seat'. */
  seatPrompt?: string | null
  /** Pack 4 radial emote wheel. */
  emoteOpen?: boolean
  onToggleEmotes?: () => void
  onEmote?: (emote: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit') => void
  /** Pack 4 camera modes + photo overlay. */
  cameraMode?: 'follow' | 'first' | 'photo'
  photoFov?: number
  onPhotoFov?: (fov: number) => void
  onExitPhoto?: () => void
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

function Minimap({ player, distance, completed }: { player: Props['player']; distance: number; completed: boolean }) {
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
    ctx.strokeStyle = 'rgba(216,185,138,0.16)'
    ctx.beginPath()
    ctx.moveTo(width / 2, 8)
    ctx.lineTo(width / 2, height - 8)
    ctx.stroke()
    const toMap = (x: number, z: number) => ({
      x: width / 2 + x * 4.2,
      y: height / 2 + (z + 6.5) * 3.5,
    })
    const playerPoint = toMap(player.x, player.z)
    const target = toMap(0, -22)
    ctx.fillStyle = completed ? 'rgba(134,200,168,0.9)' : 'rgba(240,217,181,0.95)'
    ctx.beginPath()
    ctx.arc(target.x, target.y, 4.5, 0, Math.PI * 2)
    ctx.fill()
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
  }, [player, distance, completed])
  return <canvas ref={ref} width={168} height={132} className="ory-minimap" aria-label="Minimap" />
}

export function Hud({ objective, luna, near, player, distance, completed, onInteract, laneTime, npcPrompt, seatPrompt, emoteOpen = false, onToggleEmotes, onEmote, cameraMode = 'follow', photoFov = 55, onPhotoFov, onExitPhoto }: Props) {
  const prompt = near === 'mirror'
    ? 'E · Look in the mirror'
    : near === 'studio'
      ? (completed ? 'E · Studio 12' : 'E · Meet Ines')
      : near === 'seat'
        ? `E · ${seatPrompt ?? 'Sit down'}`
        : near === 'boutique'
          ? 'E · Browse the boutique'
          : near === 'trial'
            ? 'E · TryOn fitting room'
            : near === 'cafe'
              ? 'E · Café counter — meet neighbours'
        : npcPrompt
          ? `E · Talk to ${npcPrompt}`
          : null
  return (
    <div className="ory-hud">
      <div className="ory-objective">
        <small>Current objective{distance > 0 ? ` · ${distance} m` : ''}</small>
        <strong>{objective}</strong>
        <span className="ory-clock" aria-label="Lane time and weather">{clockLine(laneTime)}</span>
      </div>
      <Minimap player={player} distance={distance} completed={completed} />
      <div className="ory-luna-speech" role="status">
        <span className="ory-luna-dot" aria-hidden />
        <p>{luna}</p>
      </div>
      {prompt && cameraMode !== 'photo' && <button type="button" className="ory-interact" onClick={onInteract}>{prompt}</button>}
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
          <button type="button" className="ory-btn ory-btn--primary" onClick={() => onExitPhoto?.()}>Done</button>
        </div>
      )}
      {cameraMode === 'first' && (
        <div className="ory-cam-hint" role="status">First-person — V returns to follow</div>
      )}
    </div>
  )
}
