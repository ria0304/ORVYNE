export type LunaCommandIntent =
  | 'follow'
  | 'stay'
  | 'closer'
  | 'wardrobe'
  | 'studio'
  | 'come_home'
  | 'go_shopping'
  | 'find_match'
  | 'briefing'
  | 'navigate'
  | 'interact'
  | 'help'
  | 'status'
  | 'unknown'

const stripPoliteness = (value: string) => {
  let text = value
  for (let i = 0; i < 2; i += 1) {
    text = text
      .replace(/^(?:please|can you|could you|would you)\s+/, '')
      .replace(/\s+(?:please|thanks|thank you)$/, '')
  }
  return text
}

export const normalizeLunaCommand = (text: string) => stripPoliteness(
  text.toLowerCase().trim().replace(/_/g, ' ').replace(/[?!.,;:]+$/g, '').replace(/\s+/g, ' '),
)

export function parseLunaCommand(text: string): LunaCommandIntent {
  const value = normalizeLunaCommand(text)
  if (!value) return 'unknown'
  if (/^(?:follow|follow me|following|start following|start following me)$/.test(value)) return 'follow'
  if (/^(?:stay|stay here|stop|stop following|stop following me|wait here)$/.test(value)) return 'stay'
  if (/^(?:come closer|closer)$/.test(value)) return 'closer'
  if (/^(?:wardrobe|open wardrobe|open my wardrobe|show wardrobe|show my wardrobe|list wardrobe)$/.test(value)) return 'wardrobe'
  if (/^(?:studio|go to studio|take me to studio|go to the studio|(?:go to|take me to) (?:the )?(?:jewelry|jewellery) studio)$/.test(value)) return 'studio'
  if (/^(?:come home|go home|take me home|bring me home|head home)$/.test(value)) return 'come_home'
  if (/^(?:go shopping|take me shopping|let's go shopping|lets go shopping|shop|shopping)$/.test(value)) return 'go_shopping'
  if (/^(?:find a match|find match|match this|find an outfit|find outfit match|match my outfit)$/.test(value)) return 'find_match'
  if (/^(?:brief me|briefing|daily briefing|what'?s on today|what is on today|plan my day|what should i do today|what'?s happening today)$/.test(value)) return 'briefing'
  // Act on whatever is in reach: a door, a bench, a shopkeeper, a station.
  if (/^(?:interact|use (?:that|this|it)|open (?:that|this|it(?: now)?|the door)|greet (?:them|him|her)|say hello|talk to (?:them|him|her))$/.test(value)) return 'interact'
  // Generic city navigation: "go to the museum", "take me to the beach".
  // Specific commands above (studio, home, shopping) win by being checked first.
  if (/^(?:go to|take me to|walk to|navigate to|find|where is)\s+\S/.test(value)) return 'navigate'
  if (/^(?:help|what can you do|what are you|what do you do)$/.test(value)) return 'help'
  if (/^(?:status|where are you|what is your battery|what is your zone)$/.test(value)) return 'status'
  return 'unknown'
}

const REMEMBER_REQUEST = /^\s*(?:please\s+)?(?:can you\s+|could you\s+|would you\s+)?(?:remember|note|keep in mind)\b/i
const REMEMBER_CONTENT = /^\s*(?:please\s+)?(?:can you\s+|could you\s+|would you\s+)?(?:remember|note|keep in mind)\s+(?:that\s+|to\s+)?(.+)$/i
const REMEMBER_QUESTION = /^(?:what|how|when|where|why|who|which|can|could|do|did|is|are|was|were)\b/i

/** True for an imperative memory request ("remember ..."), not a question about memory. */
export function isRememberRequest(text: string): boolean {
  const value = (text ?? '').trim()
  if (!value || /^\s*remind me\b/i.test(value)) return false
  return REMEMBER_REQUEST.test(value)
}

/**
 * Extract the fact/task from an explicit memory command. Questions
 * ("remember when we met?"), empty requests, and "remind me" prompts are not
 * memories and return null so callers can answer honestly instead of saving.
 */
export function parseRememberCommand(text: string): string | null {
  const value = (text ?? '').trim()
  if (!value || value.endsWith('?') || /^\s*remind me\b/i.test(value)) return null
  const match = REMEMBER_CONTENT.exec(value)
  if (!match) return null
  const content = match[1]
    .replace(/^["']|["']$/g, '')
    .replace(/\s+/g, ' ')
    .replace(/[\s,.!?;:]+$/g, '')
    .trim()
    .slice(0, 500)
  if (!content || REMEMBER_QUESTION.test(content)) return null
  return content
}

/**
 * The second half of a two-step request ("take me to the museum, then say
 * hello"): when the part after "then" is an in-reach interaction, the caller
 * runs navigation first and the interaction second, so Luna completes whole
 * little errands instead of single verbs.
 */
export function parseCompoundFollowUp(text: string): 'interact' | null {
  const value = normalizeLunaCommand(text)
  const parts = value.split(/\s+(?:and\s+)?then\s+/)
  if (parts.length < 2) return null
  const followUp = parts.slice(1).join(' then ')
  return parseLunaCommand(followUp) === 'interact' ? 'interact' : null
}

export interface LunaNavigationTarget {
  destinationId: string
  label: string
}

/**
 * Resolve "go to <place>" against the destination catalogue. Exact id, then
 * label prefix, then any word overlap, so "take me to the museum" finds the
 * ORVYNE Museum without a rigid phrase list.
 */
export function parseLunaNavigation(
  text: string,
  destinations: ReadonlyArray<{ id: string; name: string }>,
): LunaNavigationTarget | null {
  const value = normalizeLunaCommand(text)
  const match = value.match(/^(?:go to|take me to|walk to|navigate to|find|where is)\s+(.+)$/)
  if (!match) return null
  const query = match[1].replace(/^(?:the|a|an)\s+/, '').trim()
  if (!query) return null
  const byId = destinations.find(destination => destination.id === query)
  if (byId) return { destinationId: byId.id, label: byId.name }
  const exact = destinations.find(destination => destination.name.toLowerCase() === query)
  if (exact) return { destinationId: exact.id, label: exact.name }
  const prefix = destinations.find(destination => destination.name.toLowerCase().startsWith(query))
  if (prefix) return { destinationId: prefix.id, label: prefix.name }
  const words = query.split(/\s+/).filter(word => word.length > 2)
  let best: { destination: { id: string; name: string }; score: number } | null = null
  for (const destination of destinations) {
    const name = destination.name.toLowerCase()
    const score = words.filter(word => name.includes(word)).length
    if (score > 0 && (!best || score > best.score)) best = { destination, score }
  }
  return best ? { destinationId: best.destination.id, label: best.destination.name } : null
}

export interface LunaPlanStep {
  intent: LunaCommandIntent
  /** The normalised clause this step came from. */
  raw: string
  /** Resolved catalogue destination for navigation steps, when known. */
  destinationId?: string
  label?: string
}

/**
 * Parse a multi-step errand ("take me to the museum, then say hello, then
 * follow me") into ordered steps. Splitting is deliberately conservative —
 * only `then`/`and then` sequences and semicolons divide steps, so ordinary
 * sentences stay one step. Navigation steps resolve against the catalogue
 * when the caller supplies it, making the plan context-aware: Luna can say
 * "heading to ORVYNE Beach, then I'll greet them when we arrive".
 */
export function parseLunaPlan(
  text: string,
  destinations: ReadonlyArray<{ id: string; name: string }> = [],
): LunaPlanStep[] {
  const value = normalizeLunaCommand(text)
  if (!value) return []
  const segments = value
    .split(/\s*;\s*|\s*,\s*(?:and\s+)?then\s+|\s+(?:and\s+)?then\s+/)
    .map(segment => segment.trim())
    .filter(Boolean)
  return segments.map(raw => {
    const intent = parseLunaCommand(raw)
    if (intent !== 'navigate') return { intent, raw }
    const target = parseLunaNavigation(raw, destinations)
    return target
      ? { intent, raw, destinationId: target.destinationId, label: target.label }
      : { intent, raw }
  })
}
