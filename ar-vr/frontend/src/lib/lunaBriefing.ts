/** Normalises the structured `/api/luna/briefing` payload for display and speech. */

export interface LunaBriefingSection {
  key?: string
  title?: string
  count?: number
  lines?: unknown[]
}

export interface LunaBriefingLike {
  greeting?: unknown
  headline?: unknown
  sections?: unknown
  body?: unknown
  text?: unknown
  summary?: unknown
  briefing?: unknown
}

export const EMPTY_BRIEFING_FALLBACK =
  'Luna has gathered your day: check Missions for the next chapter and the Lane for weather.'

export const BRIEFING_ERROR_FALLBACK =
  'The briefing could not be loaded right now — your missions and Codex are up to date on the other drawers.'

function asText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

export function formatLunaBriefing(payload: unknown): string {
  if (payload === null || typeof payload !== 'object') return ''
  const data = payload as LunaBriefingLike
  const flat = asText(data.body) || asText(data.text) || asText(data.summary) || asText(data.briefing)
  if (flat) return flat

  const greeting = asText(data.greeting)
  const headline = asText(data.headline)
  const intro = [greeting, headline].filter(Boolean)
  const header = intro.length > 0
    ? `${intro[0]}${intro[1] ? ` — ${intro[1]}` : ''}`
    : ''
  const sectionLines: string[] = []
  if (Array.isArray(data.sections)) {
    for (const raw of data.sections) {
      if (raw === null || typeof raw !== 'object') continue
      const section = raw as LunaBriefingSection
      const title = asText(section.title)
      const lines = Array.isArray(section.lines)
        ? section.lines.map(asText).filter(Boolean)
        : []
      if (!title && lines.length === 0) continue
      sectionLines.push(title && lines.length > 0
        ? `${title}: ${lines.join(' · ')}`
        : (title || lines.join(' · ')))
    }
  }
  return [header, ...sectionLines].filter(Boolean).join('\n')
}
