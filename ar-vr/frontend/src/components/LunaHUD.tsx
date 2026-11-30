import { useState } from 'react'
import type { LunaState } from '../lib/luna'
import type { Commission } from '../lib/commissions'

const Indicator = ({
  label, color, value, icon,
}: {
  label: string
  color: string
  value: number | string
  icon: string
}) => (
  <div style={{
    display: 'flex', alignItems: 'center', gap: 6,
    background: 'rgba(30, 41, 59, 0.85)', border: `1px solid ${color}`,
    borderRadius: 8, padding: '4px 10px', fontSize: '0.72rem', color: '#e0e7ff',
  }}>
    <span style={{ fontSize: '0.8rem' }}>{icon}</span>
    <span style={{ color, fontWeight: 600, minWidth: 40, textAlign: 'right' }}>{value}</span>
    <span style={{ opacity: 0.7 }}>{label}</span>
  </div>
)

const BatteryBar = ({ level }: { level: number }) => {
  const color = level > 30 ? '#22c55e' : level > 10 ? '#f59e0b' : '#ef4444'
  return (
    <div role="progressbar" aria-label="Luna battery" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={Math.round(level)} aria-valuetext={`${Math.round(level)}%`}
      style={{
        width: 64, height: 6, background: 'rgba(255,255,255,0.15)', borderRadius: 3,
        overflow: 'hidden',
      }}>
      <div
        style={{
          height: '100%', width: `${Math.max(0, Math.min(100, level))}%`, background: color, transition: 'width 0.5s',
        }}
      />
    </div>
  )
}

export function LunaHUD({ luna, feedback, busy = false, onCommand, activeCommission }: {
  luna: LunaState | null
  feedback?: string
  busy?: boolean
  onCommand?: (command: string) => void
  activeCommission?: Commission | null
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
    <div role="region" aria-label="Luna companion" aria-busy={busy} style={{
      position: 'fixed', bottom: 72, right: 12, display: 'flex', flexDirection: 'column',
      gap: 6, zIndex: 20, userSelect: 'none', maxWidth: 'calc(100vw - 24px)', boxSizing: 'border-box',
    }}>
      <div style={{
        position: 'relative', height: 0, display: 'flex', justifyContent: 'center',
      }}>
        <div role="status" aria-live="polite" aria-label="Luna status" style={{
          transform: 'translateY(-4px)',
          background: luna.interactionStatus === 'providing_help' ? 'rgba(59, 130, 246, 0.9)' : 'rgba(15, 23, 42, 0.9)',
          color: '#fff', padding: '2px 8px', borderRadius: 8, fontSize: '0.68rem',
          whiteSpace: 'nowrap', boxShadow: luna.speechActive ? '0 0 8px rgba(0, 255, 204, 0.6)' : 'none',
        }}>
          {luna.speechActive ? 'Speaking…' : luna.interactionStatus === 'providing_help' ? 'Helping' : 'Idle'}
        </div>
      </div>
      <div role="group" aria-label="Luna telemetry" style={{
        display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center',
        background: 'rgba(30, 41, 59, 0.85)', border: '1px solid rgba(255,255,255,0.1)',
        borderRadius: 8, padding: '5px 12px', fontSize: '0.72rem', color: '#e0e7ff',
      }}>
        <Indicator
          label={luna.isFollowing ? 'Following You' : 'Standing Still'}
          color="#22c55e"
          value={luna.isFollowing ? 'ON' : 'OFF'}
          icon="◉"
        />
        <Indicator label={expressionLabel} color="#3b82f6" value={String(luna.currentExpression).toUpperCase()} icon="◇" />
        <Indicator label={`Zone ${luna.zone || 'unknown'}`} color="#2dd4bf" value={luna.zone || 'unknown'} icon="⌂" />
        <Indicator label="Power" color="#a78bfa" value={`${Math.round(luna.battery)}%`} icon="▣" />
        <BatteryBar level={luna.battery} />
      </div>
      <div style={{
        display: 'flex', gap: 8, flexWrap: 'wrap', background: 'rgba(15, 23, 42, 0.85)',
        border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, padding: '6px 12px',
      }}>
        {(['follow', 'stay', 'status', 'help'] as const).map(cmd => (
          <button key={cmd} type="button" disabled={busy} onClick={() => send(cmd)} aria-label={`Luna ${cmd}`}
            style={{
              background: 'rgba(59, 130, 246, 0.25)', border: '1px solid rgba(59, 130, 246, 0.5)',
              color: '#e0e7ff', padding: '4px 10px', borderRadius: 6, cursor: busy ? 'wait' : 'pointer',
              fontSize: '0.7rem', transition: 'all 0.2s', opacity: busy ? 0.6 : 1,
            }}
            onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(59, 130, 246, 0.4)'}
            onMouseLeave={(e) => e.currentTarget.style.background = 'rgba(59, 130, 246, 0.25)'}
          >
            {cmd.charAt(0).toUpperCase() + cmd.slice(1)}
          </button>
        ))}
        {SpeechRecognitionCtor && (
          <button type="button" disabled={busy || listening} onClick={startVoice} aria-label="Luna voice command"
            style={{
              background: listening ? 'rgba(239, 68, 68, 0.35)' : 'rgba(16, 185, 129, 0.25)',
              border: `1px solid ${listening ? '#ef4444' : '#10b981'}`,
              color: '#e0e7ff', padding: '4px 10px', borderRadius: 6, cursor: busy ? 'wait' : 'pointer',
              fontSize: '0.7rem',
            }}>
            {listening ? 'Listening…' : 'Voice'}
          </button>
        )}
      </div>
      {feedback && <p role="status" aria-label="Luna feedback" style={{
        margin: 0, maxWidth: '100%', fontSize: '0.7rem', color: '#cbd5e1',
        background: 'rgba(15,23,42,0.9)', border: '1px solid #334155', borderRadius: 8, padding: '4px 8px',
      }}>{feedback}</p>}
      {activeCommission && (
        <div role="status" aria-label="Luna commission" style={{
          fontSize: '0.68rem', color: activeCommission.status === 'ready' ? '#a7f3d0' : '#cbd5e1',
          background: 'rgba(15,23,42,0.9)', border: `1px solid ${activeCommission.status === 'ready' ? '#34d399' : '#3b82f6'}`,
          borderRadius: 8, padding: '4px 8px',
        }}>
          <strong>{activeCommission.title}</strong> · {activeCommission.status === 'ready' ? 'Ready to claim in World (O)' : activeCommission.prompt}
        </div>
      )}
    </div>
  )
}
