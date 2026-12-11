import { useEffect, useMemo, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { OBJECT_INTERACTIONS, applyInteraction, interactionHint, type WorldObjectKind } from '../lib/interactions'
import { interactWithObject, listInteractiveObjects, type InteractiveObjectState } from '../lib/studio'

const KINDS = Object.keys(OBJECT_INTERACTIONS) as WorldObjectKind[]

export function WorldObjectsPanel({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const [objects, setObjects] = useState<InteractiveObjectState[]>([])
  const [kind, setKind] = useState<WorldObjectKind>('door')
  const [objectKey, setObjectKey] = useState('home:door:1')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [wallet, setWallet] = useState<{ credits?: number; currency?: string } | null>(null)

  useEffect(() => {
    let alive = true
    listInteractiveObjects()
      .then(data => { if (alive) setObjects(data.objects) })
      .catch(reason => { if (alive) setError(reason instanceof Error ? reason.message : 'Objects could not be loaded') })
    return () => { alive = false }
  }, [])

  const definition = OBJECT_INTERACTIONS[kind]
  const current = useMemo(() => objects.find(object => object.object_key === objectKey), [objects, objectKey])
  const state = current?.state ?? definition.defaults

  const interact = async (action: string) => {
    setBusy(true)
    setError(null)
    const optimistic = applyInteraction(kind, state, action, { item: 'orvyne-token' })
    setMessage(optimistic.message)
    try {
      const result = await interactWithObject(objectKey, kind, action, 'home', action === 'dispense' ? { item: 'orvyne-token' } : {})
      setObjects(previous => {
        const next = previous.filter(object => object.object_key !== result.object_key)
        return [...next, result]
      })
      if (result.wallet && typeof result.wallet === 'object') setWallet(result.wallet as { credits?: number; currency?: string })
      if (result.note) setMessage(String(result.note))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Interaction failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      ref={ref}
      role="dialog"
      aria-modal="true"
      aria-label="Interactive world objects"
      tabIndex={-1}
      className="ory-studio-card"
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(560px, 94%)', maxHeight: '86vh', overflow: 'auto', zIndex: 25, background: 'var(--ory-glass-strong)', borderColor: 'var(--ory-gold)' }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>World objects</strong>
        <button type="button" onClick={onClose} aria-label="Close world objects" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <p className="ory-studio-muted">Doors, elevators, benches, ATMs and streetlights keep their state per user across visits.</p>
      <div className="ory-studio-row">
        <select aria-label="Object kind" value={kind} onChange={event => {
          const next = event.target.value as WorldObjectKind
          setKind(next)
          setObjectKey(`home:${next}:1`)
        }}>
          {KINDS.map(entry => <option key={entry} value={entry}>{OBJECT_INTERACTIONS[entry].label}</option>)}
        </select>
        <input aria-label="Object key" value={objectKey} onChange={event => setObjectKey(event.target.value)} />
      </div>
      <p className="ory-studio-muted">{interactionHint(kind)}</p>
      <div className="ory-studio-row">
        {definition.actions.map(action => (
          <button key={action} type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void interact(action)}>
            {action.replaceAll('_', ' ')}
          </button>
        ))}
      </div>
      <pre className="ory-studio-ai">{JSON.stringify(state, null, 2)}</pre>
      {wallet && <p className="ory-studio-muted">Orvyne credits: {wallet.credits} {wallet.currency ?? 'ORV'} (virtual currency, not money)</p>}
      {message && <p className="ory-studio-muted" role="status">{message}</p>}
      {error && <p className="ory-studio-error" role="alert">{error}</p>}
    </div>
  )
}
