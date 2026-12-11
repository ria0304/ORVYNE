import type { LunaBriefing } from '../lib/lunaBriefing'

const buttonStyle = {
  padding: '0.25rem 0.55rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
  background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer', fontSize: '0.68rem',
} as const

/** Luna's cross-system briefing, shown beside her companion controls. */
export function LunaBriefingCard({ briefing, busy, note, onRefresh }: {
  briefing: LunaBriefing | null
  busy: boolean
  note?: string
  onRefresh: () => void
}) {
  return (
    <section aria-label="Luna briefing" style={{ margin: '0.5rem 0', padding: '0.6rem', border: '1px solid var(--ory-line)', borderRadius: 8, background: 'rgba(6, 7, 10, 0.42)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <strong style={{ fontSize: '0.8rem', color: 'var(--ory-domain-luna)' }}>Daily briefing</strong>
        <button type="button" style={buttonStyle} disabled={busy} onClick={onRefresh}>
          {busy ? 'Preparing…' : briefing ? 'Refresh briefing' : 'Brief me'}
        </button>
      </div>
      {note && <p role="status" style={{ color: 'var(--ory-warn)', fontSize: '0.72rem', margin: '6px 0 0' }}>{note}</p>}
      {!briefing && !note && <p style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', margin: '6px 0 0' }}>Ask Luna what needs your attention today.</p>}
      {briefing && (
        <div style={{ marginTop: 6 }}>
          <p style={{ margin: 0, fontSize: '0.76rem' }}><strong>{briefing.greeting}.</strong> {briefing.headline}</p>
          <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, display: 'grid', gap: 4 }}>
            {briefing.sections.map(section => (
              <li key={section.key} style={{ fontSize: '0.72rem' }}>
                <strong data-count={section.count} style={{ color: section.count > 0 ? 'var(--ory-gold-bright)' : 'var(--ory-muted)' }}>
                  {section.title}
                </strong>{' '}
                <span style={{ color: 'var(--ory-muted)' }}>{section.lines.join(' · ')}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
