/** Personal Luna reminders: natural-language parsing and display helpers. */

export interface LunaReminder {
  reminderId: string
  text: string
  dueAt: string
  completedAt: string | null
  createdAt: string | null
  overdue: boolean
}

export interface ParsedReminder {
  text: string
  dueAt: Date
}

const MAX_AHEAD_MINUTES = 365 * 24 * 60

const UNIT_MINUTES: Record<string, number> = {
  minute: 1, minutes: 1, min: 1, mins: 1, m: 1,
  hour: 60, hours: 60, hr: 60, hrs: 60, h: 60,
  day: 1440, days: 1440, d: 1440,
}

const RELATIVE = /\bin\s+(\d{1,4})\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d)\b/i
const ABSOLUTE = /\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/i

const cleanTask = (raw: string): string => raw
  .replace(/^\s*(?:to|that)\s+/i, '')
  .replace(/\s+/g, ' ')
  .replace(/[\s,.!?;:]+$/g, '')
  .trim()
  .slice(0, 200)

export function isReminderRequest(input: string): boolean {
  return /^\s*remind me\b/i.test(input)
}

/**
 * Parse "remind me to X in N minutes", "remind me in N hours to X",
 * "remind me at 18:30 to X" or "remind me to X at 7pm".
 * Returns null when there is no usable future time or no task text.
 */
export function parseReminderCommand(input: string, now: Date = new Date()): ParsedReminder | null {
  const value = (input ?? '').trim()
  if (!isReminderRequest(value)) return null

  const relative = RELATIVE.exec(value)
  const absolute = ABSOLUTE.exec(value)
  if (relative && absolute) return null
  if (!relative && !absolute) return null

  let dueAt: Date | null = null
  let withoutTime = value
  if (relative) {
    const amount = Number(relative[1])
    const unit = UNIT_MINUTES[relative[2].toLowerCase()]
    if (!Number.isFinite(amount) || amount <= 0 || !unit) return null
    const minutes = amount * unit
    if (minutes > MAX_AHEAD_MINUTES) return null
    dueAt = new Date(now.getTime() + minutes * 60_000)
    withoutTime = value.replace(relative[0], ' ')
  } else if (absolute) {
    let hours = Number(absolute[1])
    const minutes = Number(absolute[2] ?? 0)
    const meridiem = (absolute[3] ?? '').toLowerCase()
    if (!Number.isFinite(hours) || !Number.isFinite(minutes) || minutes > 59) return null
    if (meridiem) {
      if (hours < 1 || hours > 12) return null
      hours = hours % 12 + (meridiem === 'pm' ? 12 : 0)
    }
    if (hours > 23) return null
    dueAt = new Date(now)
    dueAt.setHours(hours, minutes, 0, 0)
    if (dueAt.getTime() <= now.getTime()) dueAt = new Date(dueAt.getTime() + 24 * 60 * 60_000)
    withoutTime = value.replace(absolute[0], ' ')
  }
  if (!dueAt) return null

  const task = cleanTask(withoutTime.replace(/^\s*remind me\b/i, ' '))
  if (!task) return null
  return { text: task, dueAt }
}

export function normalizeReminder(raw: unknown): LunaReminder | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const reminderId = typeof value.reminder_id === 'string' ? value.reminder_id.trim() : ''
  const text = typeof value.text === 'string' ? value.text.trim() : ''
  const dueAt = typeof value.due_at === 'string' ? value.due_at : ''
  if (!reminderId || !text || !dueAt || Number.isNaN(new Date(dueAt).getTime())) return null
  return {
    reminderId,
    text: text.slice(0, 200),
    dueAt,
    completedAt: typeof value.completed_at === 'string' ? value.completed_at : null,
    createdAt: typeof value.created_at === 'string' ? value.created_at : null,
    overdue: value.overdue === true,
  }
}

export function normalizeReminders(raw: unknown): LunaReminder[] {
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  const reminders: LunaReminder[] = []
  for (const entry of raw) {
    const reminder = normalizeReminder(entry)
    if (!reminder || seen.has(reminder.reminderId)) continue
    seen.add(reminder.reminderId)
    reminders.push(reminder)
  }
  return reminders
}

/** Pending reminders whose time has arrived and which have not been announced yet. */
export function dueReminders(
  reminders: readonly LunaReminder[],
  now: Date,
  announced: ReadonlySet<string> = new Set(),
): LunaReminder[] {
  const timestamp = now.getTime()
  return reminders
    .filter(reminder => !reminder.completedAt && !announced.has(reminder.reminderId))
    .filter(reminder => new Date(reminder.dueAt).getTime() <= timestamp)
    .sort((a, b) => new Date(a.dueAt).getTime() - new Date(b.dueAt).getTime())
}

export function describeDue(dueAt: string | Date, now: Date = new Date()): string {
  const due = typeof dueAt === 'string' ? new Date(dueAt) : dueAt
  if (Number.isNaN(due.getTime())) return 'unknown time'
  const diffMinutes = Math.round((due.getTime() - now.getTime()) / 60_000)
  if (diffMinutes < -1) return `overdue by ${Math.abs(diffMinutes)} min`
  if (diffMinutes <= 1) return 'now'
  if (diffMinutes < 60) return `in ${diffMinutes} min`
  if (diffMinutes < 24 * 60) {
    const hours = Math.floor(diffMinutes / 60)
    const rest = diffMinutes % 60
    return rest ? `in ${hours} h ${rest} min` : `in ${hours} h`
  }
  return `on ${due.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} at ${due.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`
}
