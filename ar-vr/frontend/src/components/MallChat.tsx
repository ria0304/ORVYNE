import { useState, type CSSProperties, type FormEvent } from 'react'
import {
  PRESENCE_ACTIVITIES,
  PRESENCE_EMOTES,
  type PresenceActivity,
  type PresenceActivityKind,
  type PresenceEmote,
  type PresenceSocialMessage,
} from '../lib/presence'

const EMOTE_LABELS: Record<PresenceEmote, string> = {
  wave: 'Wave',
  dance: 'Dance',
  bow: 'Bow',
  clap: 'Clap',
  cheer: 'Cheer',
  laugh: 'Laugh',
}

const EMOTE_VERBS: Record<PresenceEmote, string> = {
  wave: 'waves',
  dance: 'dances',
  bow: 'bows',
  clap: 'claps',
  cheer: 'cheers',
  laugh: 'laughs',
}

const ACTIVITY_LABELS: Record<PresenceActivityKind, string> = {
  dance_circle: 'Dance circle',
  fountain_photo: 'Fountain photo',
  high_five: 'High five',
  outfit_swaps: 'Outfit swaps',
  decorating_together: 'Decorating together',
  co_shopping: 'Co-shopping',
}

const buttonStyle = {
  padding: '3px 8px',
  borderRadius: 999,
  border: '1px solid var(--ory-line-strong)',
  background: 'transparent',
  color: 'var(--ory-ivory)',
  fontSize: '0.68rem',
  cursor: 'pointer',
} as const

export function MallChat({
  messages,
  activity,
  selfId,
  activityError,
  connected,
  onSendChat,
  onSendEmote,
  onStartActivity,
  onJoinActivity,
  onLeaveActivity,
  onFinishActivity,
  onClearActivityError,
  title = 'Mall chat',
  testId = 'mall-chat',
  emptyHint = 'Say hello, wave, or dance with nearby shoppers.',
  style,
}: {
  messages: PresenceSocialMessage[]
  activity: PresenceActivity | null
  selfId: string | null
  activityError: string
  connected: boolean
  onSendChat: (text: string) => boolean
  onSendEmote: (emote: PresenceEmote) => boolean
  onStartActivity: (kind: PresenceActivityKind) => boolean
  onJoinActivity: (activityId: string) => boolean
  onLeaveActivity: (activityId: string) => boolean
  onFinishActivity: (activityId: string) => boolean
  onClearActivityError: () => void
  /** Panel caption, e.g. "Mall chat" or "Venue chat". */
  title?: string
  /** Stable test id for the expanded panel. */
  testId?: string
  /** Prompt shown before any messages arrive. */
  emptyHint?: string
  /** Optional position/size overrides for non-mall surfaces. */
  style?: CSSProperties
}) {
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const text = draft.trim()
    if (!text) return
    if (onSendChat(text)) {
      setDraft('')
      setError('')
    } else {
      setError('Chat is reconnecting. Try again in a moment.')
    }
  }

  return (
    <details
      data-testid={testId}
      style={{
        position: 'absolute',
        left: 'calc(var(--ory-dock-w) + 12px)',
        bottom: 150,
        zIndex: 61,
        width: 'min(320px, calc(100vw - var(--ory-dock-w) - 24px))',
        background: 'var(--ory-glass-strong)',
        border: '1px solid var(--ory-line-strong)',
        borderRadius: 12,
        color: 'var(--ory-ivory)',
        fontSize: '0.72rem',
        backdropFilter: 'blur(8px)',
        overflow: 'hidden',
        ...style,
      }}
    >
      <summary
        style={{
          cursor: 'pointer',
          padding: '7px 10px',
          fontWeight: 600,
          listStylePosition: 'inside',
          userSelect: 'none',
        }}
      >
        {title}{messages.length > 0 ? ` · ${messages.length}` : ''}
        {!connected && <span style={{ opacity: 0.65 }}> · connecting</span>}
      </summary>
      <div style={{ padding: '0 10px 10px', display: 'grid', gap: 7 }}>
        <p style={{ margin: 0, opacity: 0.75, fontSize: '0.68rem' }}>Shared public space. Messages/emotes and activities are visible to nearby signed-in users.</p>
        <section
          data-testid="mall-activity"
          data-state={activity?.state ?? 'idle'}
          aria-label="Shared activity"
          style={{ display: 'grid', gap: 5, padding: 7, borderRadius: 8, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.03)' }}
        >
          {!activity ? (
            <>
              <span style={{ fontWeight: 600 }}>Shared activities</span>
              <div role="group" aria-label="Start a shared activity" style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {PRESENCE_ACTIVITIES.map(kind => (
                  <button
                    key={kind}
                    type="button"
                    aria-label={`Start ${ACTIVITY_LABELS[kind]}`}
                    disabled={!connected}
                    onClick={() => {
                      onClearActivityError()
                      if (!onStartActivity(kind)) setError('Chat is reconnecting. Try again in a moment.')
                    }}
                    style={{ ...buttonStyle, opacity: connected ? 1 : 0.55 }}
                  >
                    Start {ACTIVITY_LABELS[kind]}
                  </button>
                ))}
              </div>
            </>
          ) : (
            <>
              <span style={{ fontWeight: 600 }}>{ACTIVITY_LABELS[activity.kind]} · {activity.state === 'active' ? 'in progress' : activity.state}</span>
              <span style={{ opacity: 0.8 }}>
                {activity.participants.map(p => p.displayName).join(', ') || 'Nobody yet'} · {activity.participants.length}/{activity.minParticipants}
              </span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {!activity.participants.some(p => p.userId === selfId) && activity.state !== 'complete' && (
                  <button type="button" onClick={() => { onClearActivityError(); if (!onJoinActivity(activity.activityId)) setError('Chat is reconnecting. Try again in a moment.') }} style={buttonStyle}>
                    Join activity
                  </button>
                )}
                {activity.participants.some(p => p.userId === selfId) && activity.state === 'active' && (
                  <button type="button" aria-label="Finish shared activity" onClick={() => onFinishActivity(activity.activityId)} style={buttonStyle}>
                    Finish activity
                  </button>
                )}
                {activity.participants.some(p => p.userId === selfId) && (
                  <button type="button" aria-label="Leave shared activity" onClick={() => onLeaveActivity(activity.activityId)} style={buttonStyle}>
                    Leave
                  </button>
                )}
                {activity.state === 'lobby' && activity.participants.some(p => p.userId === selfId) && (
                  <span style={{ opacity: 0.75 }}>Waiting for another neighbour…</span>
                )}
              </div>
            </>
          )}
          {activityError && <span role="alert" style={{ color: 'var(--ory-gold)' }}>{activityError}</span>}
        </section>
        <div
          role="log"
          aria-label={`${title} messages`}
          aria-live="polite"
          data-testid="mall-chat-messages"
          style={{
            minHeight: 44,
            maxHeight: 132,
            overflowY: 'auto',
            display: 'grid',
            alignContent: 'start',
            gap: 3,
          }}
        >
          {messages.length === 0 ? (
            <p style={{ margin: 0, opacity: 0.7 }}>{emptyHint}</p>
          ) : messages.slice(-8).map(message => (
            <p key={message.id} style={{ margin: 0, lineHeight: 1.35 }}>
              <strong>{message.displayName}</strong>{' '}
              {message.kind === 'chat' ? message.text : EMOTE_VERBS[message.emote ?? 'wave']}
            </p>
          ))}
        </div>
        <div role="group" aria-label="Emotes" style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {PRESENCE_EMOTES.map(emote => (
            <button
              key={emote}
              type="button"
              aria-label={`Emote: ${EMOTE_LABELS[emote]}`}
              disabled={!connected}
              onClick={() => {
                if (!onSendEmote(emote)) setError('Chat is reconnecting. Try again in a moment.')
                else setError('')
              }}
              style={{ ...buttonStyle, opacity: connected ? 1 : 0.55 }}
            >
              {EMOTE_LABELS[emote]}
            </button>
          ))}
        </div>
        <form onSubmit={submit} style={{ display: 'flex', gap: 5 }}>
          <input
            aria-label="Message nearby shoppers"
            maxLength={280}
            value={draft}
            onChange={event => setDraft(event.target.value)}
            placeholder="Message nearby shoppers"
            style={{
              minWidth: 0,
              flex: 1,
              padding: '5px 8px',
              borderRadius: 7,
              border: '1px solid var(--ory-line-strong)',
              background: 'var(--ory-bg)',
              color: 'var(--ory-text)',
              fontSize: '0.72rem',
            }}
          />
          <button type="submit" disabled={!connected} style={{ ...buttonStyle, opacity: connected ? 1 : 0.55 }}>
            Send
          </button>
        </form>
        {error && <span role="status" style={{ color: 'var(--ory-gold)' }}>{error}</span>}
      </div>
    </details>
  )
}
