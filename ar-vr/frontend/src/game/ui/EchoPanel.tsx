/**
 * ECHOES panel — inspect a ghost moment, try its look with your own items,
 * save to Inspiration, report it, or forget every echo you left.
 *
 * The panel never grants items: owned pieces feed the normal TryOn preview,
 * missing pieces show the real shop and price the server resolved.
 */
import type { EchoInspect } from '../world/echoes'

const overlay: React.CSSProperties = {
  position: 'absolute', right: 24, bottom: 110, width: 330, maxHeight: '62vh', overflowY: 'auto',
  background: 'rgba(12,18,28,0.94)', border: '1px solid rgba(159,232,255,0.35)',
  borderRadius: 14, padding: '14px 16px', color: '#e6f4ff', zIndex: 40,
  boxShadow: '0 18px 44px rgba(0,0,0,0.5)', backdropFilter: 'blur(6px)',
}
const button: React.CSSProperties = {
  border: '1px solid rgba(159,232,255,0.4)', background: 'rgba(159,232,255,0.12)',
  color: '#dff6ff', borderRadius: 8, padding: '5px 10px', cursor: 'pointer', fontSize: 12,
}
const rowStyle: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', gap: 8, padding: '4px 0' }

export function EchoPanel({
  inspect, onClose, onTryLook, onSave, onReport,
}: {
  inspect: EchoInspect
  onClose: () => void
  onTryLook: (inspect: EchoInspect) => void
  onSave: (echoId: string) => void
  onReport: (echoId: string) => void
}) {
  const all = [...inspect.outfit, ...(inspect.jewellery ?? [])]
  const missingById = new Map(inspect.missing.map(item => [item.item_id, item]))
  return (
    <div style={overlay} role="dialog" aria-label="Echo details" data-testid="echo-panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong style={{ fontSize: 14 }}>An Echo on the Lane</strong>
        <button style={button} onClick={onClose} aria-label="Close echo">Close</button>
      </div>
      <p style={{ margin: '8px 0 4px', color: '#9fd8ea', fontSize: 12 }}>
        {inspect.owner_label} · {inspect.age_label} · {inspect.activity_id.replace(/_/g, ' ')}
      </p>
      <div style={{ margin: '8px 0' }}>
        {all.length === 0 && <p style={{ fontSize: 12, opacity: 0.7 }}>This echo left no outfit record.</p>}
        {all.map(item => {
          const resolved = missingById.get(item.item_id) ?? item
          return (
          <div key={`${item.slot}:${item.item_id}`} style={rowStyle}>
            <span style={{ fontSize: 12 }}>{item.name || item.item_id}</span>
            <span style={{ fontSize: 11, opacity: 0.75 }}>
              {resolved.owned ? 'owned' : resolved.shop ? `${resolved.shop.price ?? '—'} ${resolved.shop.currency} · ${resolved.shop.location}` : 'not sold here'}
            </span>
          </div>
          )
        })}
      </div>
      {inspect.missing.length > 0 && (
        <p style={{ fontSize: 11, color: '#ffd18a', margin: '4px 0 10px' }}>
          {inspect.missing.length} piece{inspect.missing.length === 1 ? '' : 's'} not in your wardrobe — visit the listed shop to buy them. Echoes never gift items.
        </p>
      )}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <button style={button} onClick={() => onTryLook(inspect)} data-testid="echo-try-look">Try this look</button>
        <button style={button} onClick={() => onSave(inspect.echo_id)} data-testid="echo-save">
          {inspect.saved_to_inspiration ? 'Saved ✓' : 'Save to Inspiration'}
        </button>
        <button style={button} onClick={() => onReport(inspect.echo_id)}>Report</button>
      </div>
    </div>
  )
}
