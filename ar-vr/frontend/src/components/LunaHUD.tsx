import { useState } from 'react'
import type { LunaState } from '../lib/luna'
import type { Commission } from '../lib/commissions'

const Indicator = ({ label, color, value, icon }: {
  label: string
  color: string
  value: number | string
  icon: string
}) => (
  <div className="ory-luna-indicator" style={{ borderColor: color }}>
    <span className="ory-luna-indicator-icon">{icon}</span>
    <span className="ory-luna-indicator-value" style={{ color }}>{value}</span>
    <span className="ory-luna-indicator-label">{label}</span>
  </div>
)

const BatteryBar = ({ level }: { level: number }) => {
  const color = level > 30 ? 'var(--ory-success)' : level > 10 ? 'var(--ory-warning)' : 'var(--ory-danger)'
  return (
    <div role="progressbar" aria-label="Luna battery" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={Math.round(level)} aria-valuetext={`${Math.round(level)}%`}
      className="ory-luna-battery">
      <div style={{ height: '100%', width: `${Math.max(0, Math.min(100, level))}%`, background: color }} />
    </div>
  )
}

export function LunaHUD({ luna, feedback, busy = false, onCommand, activeCommission, onOpenSocial, onOpenPets, onOpenMemories, onOpenAgents, onOpenCommunities, onOpenCareers, inert = false }: {
  luna: LunaState | null
  feedback?: string
  busy?: boolean
  onCommand?: (command: string) => void
  activeCommission?: Commission | null
  onOpenSocial?: () => void
  onOpenPets?: () => void
  onOpenMemories?: () => void
  onOpenAgents?: () => void
  onOpenCommunities?: () => void
  onOpenCareers?: () => void
  /** Keep telemetry visible but let a dialog above it receive pointer events. */
  inert?: boolean
}) {
  const [listening, setListening] = useState(false)
  if (!luna) return null

  const SpeechRecognitionCtor = typeof window !== 'undefined'
    ? ((window as unknown as { SpeechRecognition?: any; webkitSpeechRecognition?: any }).SpeechRecognition
      || (window as unknown as { webkitSpeechRecognition?: any }).webkitSpeechRecognition)
    : null

  const send = (cmd: string) => {
    if (onCommand) onCommand(cmd)
    else window.dispatchEvent(new CustomEvent('luna-command', { detail: { text: cmd } }))
  }

  const startVoice = () => {
    if (!SpeechRecognitionCtor || listening || busy) return
    try {
      const rec = new SpeechRecognitionCtor()
      rec.lang = 'en-US'
      rec.interimResults = false
      rec.maxAlternatives = 1
      setListening(true)
      rec.onresult = (event: any) => {
        const transcript = String(event?.results?.[0]?.[0]?.transcript ?? '').trim()
        if (transcript) send(transcript)
      }
      rec.onerror = () => setListening(false)
      rec.onend = () => setListening(false)
      rec.start()
    } catch {
      setListening(false)
    }
  }
  const expressionLabel = luna.currentExpression === 'thinking' ? 'Thinking'
    : luna.currentExpression === 'happy' ? 'Happy'
      : luna.currentExpression === 'sleepy' ? 'Sleepy'
        : luna.currentExpression === 'walking' ? 'Walking' : 'Idle'

  return (
    <div role="region" aria-label="Luna companion" aria-busy={busy} className="ory-luna-hud" style={inert ? { pointerEvents: 'none' } : undefined}>
      <div className="ory-luna-status-wrap">
        <div role="status" aria-live="polite" aria-label="Luna status" className="ory-luna-status" data-helping={luna.interactionStatus === 'providing_help'}>
          {luna.speechActive ? 'Speaking…' : luna.interactionStatus === 'providing_help' ? 'Helping' : 'Idle'}
        </div>
      </div>
      <div role="group" aria-label="Luna telemetry" className="ory-luna-telemetry">
        <Indicator
          label={luna.isFollowing ? 'Following You' : 'Standing Still'}
          color="var(--ory-success)"
          value={luna.isFollowing ? 'ON' : 'OFF'}
          icon="◉"
        />
        <Indicator label={expressionLabel} color="var(--ory-domain-luna)" value={String(luna.currentExpression).toUpperCase()} icon="◇" />
        <Indicator label={`Zone ${luna.zone || 'unknown'}`} color="var(--ory-accent)" value={luna.zone || 'unknown'} icon="⌂" />
        <Indicator label="Power" color="var(--ory-gold)" value={`${Math.round(luna.battery)}%`} icon="▣" />
        <BatteryBar level={luna.battery} />
      </div>
      <div className="ory-luna-actions">
        {(['follow', 'stay', 'status', 'help'] as const).map(cmd => (
          <button key={cmd} type="button" disabled={busy} onClick={() => send(cmd)} aria-label={`Luna ${cmd}`}>
            {cmd.charAt(0).toUpperCase() + cmd.slice(1)}
          </button>
        ))}
        {SpeechRecognitionCtor && (
          <button type="button" disabled={busy || listening} onClick={startVoice} aria-label="Luna voice command" data-listening={listening}>
            {listening ? 'Listening…' : 'Voice'}
          </button>
        )}
        {onOpenPets && (
          <button type="button" disabled={busy} onClick={onOpenPets} aria-label="Open pets">
            Pets
          </button>
        )}
        {onOpenMemories && (
          <button type="button" disabled={busy} onClick={onOpenMemories} aria-label="Open memories">
            Memories
          </button>
        )}
        {onOpenAgents && (
          <button type="button" disabled={busy} onClick={onOpenAgents} aria-label="Open agents">
            Agents
          </button>
        )}
        {onOpenCommunities && (
          <button type="button" disabled={busy} onClick={onOpenCommunities} aria-label="Open communities">
            Communities
          </button>
        )}
        {onOpenCareers && (
          <button type="button" disabled={busy} onClick={onOpenCareers} aria-label="Open careers">
            Careers
          </button>
        )}
        {onOpenSocial && (
          <button type="button" disabled={busy} onClick={onOpenSocial} aria-label="Open social">
            Social
          </button>
        )}
      </div>
      {feedback && <p role="status" aria-label="Luna feedback" className="ory-luna-feedback">{feedback}</p>}
      {activeCommission && (
        <div role="status" aria-label="Luna commission" className="ory-luna-commission" data-ready={activeCommission.status === 'ready'}>
          <strong>{activeCommission.title}</strong> · {activeCommission.status === 'ready' ? 'Ready to claim in World (O)' : activeCommission.prompt}
        </div>
      )}
    </div>
  )
}
