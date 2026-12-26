/**
 * Natural-language game actions Luna can execute through the gateway tool
 * registry. Parsing is pure and deliberately conservative: only explicit
 * imperative phrases ("wear …", "buy …", "place …") become actions, so an
 * ordinary question is still answered by chat instead of mutating the world.
 */

export type LunaGameActionKind = 'wear' | 'buy' | 'place' | 'paint' | 'lighting'

export interface LunaGameAction {
  kind: LunaGameActionKind
  /** Garment/product/furniture/colour words after the verb. */
  query: string
  /** Quantity for purchases (defaults to 1). */
  qty: number
  /** Furniture room words for placement. */
  room?: string
  /** Canonical furniture kind when the phrase names one. */
  furnitureKind?: string
  raw: string
}

const FURNITURE_KINDS = ['sofa', 'table', 'chair', 'lamp', 'plant', 'frame', 'desk', 'shelf', 'rug', 'wardrobe'] as const

const NUMBER_WORDS: Record<string, number> = {
  a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5,
  six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
}

function quantity(value: string): number {
  const word = value.trim().toLowerCase()
  if (/^\d+$/.test(word)) return Math.max(1, Math.min(99, Number(word)))
  return NUMBER_WORDS[word] ?? 1
}

/** Parse an explicit world action; null means "leave this to normal Luna chat". */
export function parseLunaGameAction(text: string): LunaGameAction | null {
  const raw = (text ?? '').trim()
  if (!raw) return null
  const value = raw.replace(/[.!?]+$/, '').trim()
  const lower = value.toLowerCase()

  const wear = lower.match(/^(?:wear|put on|dress me in)\s+(?:the\s+|my\s+|a\s+|an\s+)?(.+)$/)
  if (wear) return { kind: 'wear', query: wear[1].trim(), qty: 1, raw }

  const buy = lower.match(/^(?:buy|purchase|get me|order)\s+(?:me\s+)?(\d+|one|two|three|four|five|six|seven|eight|nine|ten|a|an)?\s*(?:x\s+)?(?:the\s+|a\s+|an\s+)?(.+?)(?:\s+from\s+the\s+mall|\s+for\s+me)?$/)
  if (buy) {
    const qty = quantity(buy[1] || '1')
    const query = buy[2].trim()
    if (query && !/^(?:it|that|this)$/.test(query)) return { kind: 'buy', query, qty, raw }
  }

  const place = lower.match(/^(?:place|put|add)\s+(?:a\s+|an\s+|the\s+)?(.+?)\s+(?:in|into|at)\s+(?:the\s+|my\s+)?(.+)$/)
  if (place) {
    const query = place[1].trim()
    const room = place[2].trim()
    const kind = FURNITURE_KINDS.find(candidate => query.includes(candidate))
    if (kind) return { kind: 'place', query, qty: 1, room, furnitureKind: kind, raw }
  }

  const paint = lower.match(/^(?:paint|colour|color)\s+(?:the\s+|my\s+)?(?:walls?|rooms?|home)?\s*(?:in\s+|with\s+)?([a-z#0-9 -]{2,40})$/)
  if (paint) return { kind: 'paint', query: paint[1].trim(), qty: 1, raw }

  const lighting = lower.match(/^(?:set|make|style|light)\s+(?:my\s+|the\s+)?home\s+(?:lighting\s+)?(warm|bright|romantic|studio)$/)
  if (lighting) return { kind: 'lighting', query: lighting[1], qty: 1, raw }

  return null
}

/** Map a wardrobe category to the shared avatar's equipment slot. */
export function slotForCategory(category: string | undefined): string | null {
  const value = (category ?? '').toLowerCase().trim()
  const map: Record<string, string> = {
    top: 'top', shirt: 'top', blouse: 'top', knitwear: 'top',
    outer: 'outer', outerwear: 'outer', jacket: 'outer', coat: 'outer',
    dress: 'dress', bottom: 'bottom', trousers: 'bottom', skirt: 'bottom',
    shoes: 'shoes', bag: 'bag', necklace: 'necklace', ring: 'ring',
    earrings: 'earrings', bracelet: 'bracelet', watch: 'watch',
  }
  return map[value] ?? null
}

const COLOUR_HEX: Record<string, string> = {
  cream: '#e9dcc6', ivory: '#f1e6d4', white: '#f4f1ea', beige: '#d8c7a8',
  camel: '#c49a6c', sand: '#d8b98a', gold: '#c9a24a', amber: '#d99a3d',
  blush: '#e6b7ae', rose: '#d98fa2', burgundy: '#8d3f3a', red: '#a33b32',
  olive: '#6b7a4b', sage: '#8fae99', green: '#3f6b56', emerald: '#2f6b55',
  teal: '#33524f', blue: '#4a6b8a', navy: '#2e3b53', lavender: '#a79ac9',
  violet: '#6c5ce7', plum: '#5b4059', brown: '#8f6448', charcoal: '#2e2a33',
  black: '#1c1b20', grey: '#6b6f78', gray: '#6b6f78',
}

/** Resolve a colour word (or passthrough #hex) for a home-paint action. */
export function colourForPaint(query: string): string | null {
  const value = (query ?? '').trim().toLowerCase()
  if (/^#[0-9a-f]{6}$/.test(value)) return value
  const word = Object.keys(COLOUR_HEX)
    .sort((a, b) => b.length - a.length)
    .find(candidate => value.includes(candidate))
  return word ? COLOUR_HEX[word] : null
}

/** Pick the best catalogue match by name, category or colour. */
export function matchByName<T extends { name?: string; category?: string; color?: string; colour?: string }>(
  rows: readonly T[],
  query: string,
): T | null {
  const words = query.toLowerCase().split(/\s+/).filter(word => word.length > 1)
  let best: { row: T; score: number } | null = null
  for (const row of rows) {
    const haystack = `${row.name ?? ''} ${row.category ?? ''} ${row.color ?? ''} ${row.colour ?? ''}`.toLowerCase()
    const score = words.filter(word => haystack.includes(word)).length
    if (score > 0 && (!best || score > best.score)) best = { row, score }
  }
  return best?.row ?? null
}
