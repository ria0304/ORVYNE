/**
 * Pure helpers for the style-life features (Style Passport, Colour Season,
 * forecast, thrift, magazine, dance floor, costume, photo match).
 *
 * The gateway is authoritative for scoring; these mirrors exist so the UI can
 * tint the wardrobe instantly and grade dance taps live with exactly the
 * same forgiving windows the server applies (`windows_ms` in the chart).
 */

export const DANCE_WINDOWS_MS = { perfect: 90, good: 180, ok: 300 } as const

export type DanceJudgement = 'perfect' | 'good' | 'ok' | 'miss'

export function danceJudgement(offsetMs: number): DanceJudgement {
  const offset = Math.abs(offsetMs)
  if (offset <= DANCE_WINDOWS_MS.perfect) return 'perfect'
  if (offset <= DANCE_WINDOWS_MS.good) return 'good'
  if (offset <= DANCE_WINDOWS_MS.ok) return 'ok'
  return 'miss'
}

export interface DanceNoteLike { index: number; lane: number }
export interface DanceHitLike { note_index: number; offset_ms: number }

/** Mirror of backend grade_dance_hits: points 100/70/40/0, grade S..D. */
export function scoreDanceHits(
  notes: DanceNoteLike[],
  hits: DanceHitLike[],
): { percent: number; grade: 'S' | 'A' | 'B' | 'C' | 'D'; counts: Record<DanceJudgement, number>; maxCombo: number } {
  const best = new Map<number, number>()
  for (const hit of hits) {
    const offset = Math.abs(Math.round(hit.offset_ms))
    const current = best.get(hit.note_index)
    if (current === undefined || offset < current) best.set(hit.note_index, offset)
  }
  const counts: Record<DanceJudgement, number> = { perfect: 0, good: 0, ok: 0, miss: 0 }
  let combo = 0
  let maxCombo = 0
  let points = 0
  for (const note of notes) {
    const offset = best.get(note.index)
    const judgement = offset === undefined ? 'miss' : danceJudgement(offset)
    counts[judgement] += 1
    if (judgement === 'miss') {
      combo = 0
      continue
    }
    points += judgement === 'perfect' ? 100 : judgement === 'good' ? 70 : 40
    combo += 1
    maxCombo = Math.max(maxCombo, combo)
  }
  const percent = notes.length ? Math.round((points / (notes.length * 100)) * 100) : 0
  const grade = percent >= 90 ? 'S' : percent >= 75 ? 'A' : percent >= 60 ? 'B' : percent >= 40 ? 'C' : 'D'
  return { percent, grade, counts, maxCombo }
}

export function parseHex(value: string | undefined | null): [number, number, number] | null {
  if (!value) return null
  const text = value.trim().replace(/^#/, '')
  if (/^[0-9a-f]{6}$/i.test(text)) {
    return [parseInt(text.slice(0, 2), 16), parseInt(text.slice(2, 4), 16), parseInt(text.slice(4, 6), 16)]
  }
  if (/^[0-9a-f]{3}$/i.test(text)) {
    return [parseInt(text[0] + text[0], 16), parseInt(text[1] + text[1], 16), parseInt(text[2] + text[2], 16)]
  }
  return null
}

/** Euclidean RGB distance between two hex colours (0..~442). */
export function colourDistance(a: string, b: string): number {
  const ra = parseHex(a)
  const rb = parseHex(b)
  if (!ra || !rb) return 442
  return Math.sqrt((ra[0] - rb[0]) ** 2 + (ra[1] - rb[1]) ** 2 + (ra[2] - rb[2]) ** 2)
}

/**
 * Colour families for a hex colour — mirrors backend
 * `game_scoring.classify_colour` hex branch so wardrobe tinting matches
 * the gateway's palette verdicts.
 */
export function classifyHex(value: string | undefined | null): string[] {
  const rgb = parseHex(value)
  if (!rgb) return []
  const [r, g, b] = rgb
  const tags: string[] = []
  if (r - b >= 18 && r >= g - 10) tags.push('warm')
  if (b - r >= 18 && b >= g - 10) tags.push('cool')
  if (g - r >= 18 && g >= b - 15) tags.push('cool')
  if (Math.max(r, g, b) - Math.min(r, g, b) <= 30) tags.push('neutral')
  if (Math.min(r, g, b) >= 150 && Math.max(r, g, b) - Math.min(r, g, b) <= 110) tags.push('pale')
  if (Math.max(r, g, b) - Math.min(r, g, b) >= 55) tags.push('bright')
  if (Math.max(r, g, b) <= 110) tags.push('dark')
  return [...new Set(tags.length ? tags : ['neutral'])]
}

/** 0..100 share of colours whose families intersect the palette tags. */
export function paletteMatchPercent(colours: (string | undefined | null)[], tags: string[]): number {
  const rows = colours.filter(Boolean) as string[]
  if (!rows.length || !tags.length) return 0
  const tagSet = new Set(tags)
  const matched = rows.filter(c => classifyHex(c).some(f => tagSet.has(f))).length
  return Math.round((matched / rows.length) * 100)
}

export function isInPalette(colour: string | undefined | null, tags: string[]): boolean {
  if (!colour || !tags.length) return false
  const tagSet = new Set(tags)
  return classifyHex(colour).some(f => tagSet.has(f))
}

export const WEEKDAY_MARKET_LABEL = 'day 6 of the Lane week'
