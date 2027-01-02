/** Luna's cross-system daily briefing: shared types and pure helpers. */

export interface BriefingSection {
  key: string
  title: string
  count: number
  lines: string[]
}

export interface LunaBriefing {
  greeting: string
  headline: string
  sections: BriefingSection[]
  generatedAt: string
}

const asRecord = (value: unknown): Record<string, unknown> =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}

const str = (value: unknown, fallback = ''): string => (typeof value === 'string' ? value : fallback)

function normalizeSection(raw: unknown): BriefingSection | null {
  const value = asRecord(raw)
  const key = str(value.key).trim()
  if (!key) return null
  const lines = Array.isArray(value.lines) ? value.lines.filter((line): line is string => typeof line === 'string').slice(0, 8) : []
  const count = Number(value.count)
  return {
    key,
    title: str(value.title, key),
    count: Number.isFinite(count) ? Math.max(0, count) : 0,
    lines: lines.map(line => line.slice(0, 240)),
  }
}

export function normalizeBriefing(raw: unknown): LunaBriefing | null {
  const value = asRecord(raw)
  if (!Array.isArray(value.sections)) return null
  return {
    greeting: str(value.greeting, 'Hello'),
    headline: str(value.headline, ''),
    sections: value.sections.map(normalizeSection).filter((section): section is BriefingSection => !!section),
    generatedAt: str(value.generated_at),
  }
}

/** A short spoken summary; the full briefing stays visible in the card. */
export function briefingSpeech(briefing: LunaBriefing, maxLength = 420): string {
  const parts = [`${briefing.greeting}. ${briefing.headline}`.trim()]
  for (const section of briefing.sections) {
    if (section.count <= 0) continue
    parts.push(`${section.title}: ${section.lines.join('; ')}.`)
  }
  const speech = parts.join(' ')
  return speech.length <= maxLength ? speech : `${speech.slice(0, maxLength - 1)}…`
}

export const EMPTY_BRIEFING_FALLBACK =
  'Luna has gathered your day: check Missions for the next chapter and the Lane for weather.'

export const BRIEFING_ERROR_FALLBACK =
  'The briefing could not be loaded right now — your missions and Codex are up to date on the other drawers.'

/** Full, readable briefing for the Luna panel; accepts structured or flat payloads. */
export function formatLunaBriefing(raw: unknown): string {
  const value = asRecord(raw)
  const flat = str(value.body).trim() || str(value.text).trim()
    || str(value.summary).trim() || str(value.briefing).trim()
  if (flat) return flat
  const briefing = normalizeBriefing(raw)
  if (!briefing) return ''
  const header = briefing.headline
    ? `${briefing.greeting} — ${briefing.headline}`
    : briefing.greeting
  const lines = [header]
  for (const section of briefing.sections) {
    const body = section.lines.map(line => line.trim()).filter(Boolean)
    if (body.length > 0) lines.push(`${section.title}: ${body.join(' · ')}`)
    else if (section.title) lines.push(section.title)
  }
  return lines.filter(Boolean).join('\n')
}
