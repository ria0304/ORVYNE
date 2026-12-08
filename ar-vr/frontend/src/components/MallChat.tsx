import { useState, type FormEvent } from 'react'
import {
  PRESENCE_EMOTES,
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
  connected,
  onSendChat,
  onSendEmote,
}: {
  messages: PresenceSocialMessage[]
  connected: boolean
  onSendChat: (text: string) => boolean
  onSendEmote: (emote: PresenceEmote) => boolean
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
      data-testid="mall-chat"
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
        Mall chat{messages.length > 0 ? ` · ${messages.length}` : ''}
        {!connected && <span style={{ opacity: 0.65 }}> · connecting</span>}
      </summary>
      <div style={{ padding: '0 10px 10px', display: 'grid', gap: 7 }}>
        <p style={{ margin: 0, opacity: 0.75, fontSize: '0.68rem' }}>Shared public mall space. Messages/emotes are visible to nearby signed-in users in the mall.</p>
        <div
          role="log"
          aria-label="Mall chat messages"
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
            <p style={{ margin: 0, opacity: 0.7 }}>Say hello, wave, or dance with nearby shoppers.</p>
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
