import { describeDue, type LunaReminder } from '../lib/lunaReminders'

const buttonStyle = {
  padding: '0.2rem 0.5rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
  background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer', fontSize: '0.68rem',
} as const

/** Luna's personal reminder list, shown beside her companion controls. */
export function LunaRemindersPanel({ reminders, busy, note, onComplete, onDelete }: {
  reminders: LunaReminder[]
  busy: boolean
  note?: string
  onComplete: (reminderId: string) => void
  onDelete: (reminderId: string) => void
}) {
  return (
    <section aria-label="Luna reminders" style={{ margin: '0.5rem 0', padding: '0.6rem', border: '1px solid var(--ory-line)', borderRadius: 8, background: 'rgba(6, 7, 10, 0.42)' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8 }}>
        <strong style={{ fontSize: '0.8rem', color: 'var(--ory-domain-luna)' }}>Reminders</strong>
        <small style={{ color: 'var(--ory-muted)', fontSize: '0.66rem' }}>“remind me to water the plants in 10 minutes”</small>
      </div>
      {note && <p role="status" style={{ color: 'var(--ory-warn)', fontSize: '0.72rem', margin: '6px 0' }}>{note}</p>}
      {reminders.length === 0 ? (
        <p style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', margin: '6px 0 0' }}>Nothing scheduled. Ask Luna to remind you.</p>
      ) : (
        <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, display: 'grid', gap: 4 }}>
          {reminders.map(reminder => (
            <li key={reminder.reminderId} style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', fontSize: '0.74rem' }}>
              <span style={{ flex: 1, minWidth: 120 }}>{reminder.text}</span>
              <small data-overdue={reminder.overdue} style={{ color: reminder.overdue ? 'var(--ory-danger)' : 'var(--ory-muted)' }}>
                {describeDue(reminder.dueAt)}
              </small>
              <button type="button" style={buttonStyle} disabled={busy} aria-label={`Complete reminder ${reminder.text}`} onClick={() => onComplete(reminder.reminderId)}>Done</button>
              <button type="button" style={buttonStyle} disabled={busy} aria-label={`Delete reminder ${reminder.text}`} onClick={() => onDelete(reminder.reminderId)}>Delete</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
