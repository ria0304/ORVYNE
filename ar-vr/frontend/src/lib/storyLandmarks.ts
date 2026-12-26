/**
 * Matches server-owned story objectives to in-world landmarks.
 *
 * The gateway remains authoritative: these helpers only decide whether the
 * player is plausibly standing at (or using) the place an objective names, and
 * the advance endpoint still validates that it is the *current* objective.
 *
 * Interaction matching (redesigned): a structured id match is primary —
 * the target exactly equals the object key, or its venue:object segments
 * line up with the key's segments token-for-token. Failing that, ALL
 * meaningful tokens of the target must appear in the key/label, so a
 * one-word target needs its single token, a two-word target needs both, and
 * an unrelated interaction can never advance a story by sharing one word.
 * (The previous `matches >= 2` rule made single-token targets unmatchable
 * and let two coincidental words advance multi-word objectives.)
 */

const singular = (token: string): string => {
  if (token.endsWith('ies')) return `${token.slice(0, -3)}y`
  if (token.endsWith('es') && token.length > 4) return token.slice(0, -2)
  if (token.endsWith('s') && token.length > 3) return token.slice(0, -1)
  return token
}

const tokens = (value: string): string[] =>
  value.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).map(singular)

/** Meaningful tokens: longer than 2 chars; short targets fall back to every token. */
const meaningfulTokens = (value: string): string[] => {
  const all = tokens(value)
  const meaningful = all.filter(token => token.length > 2)
  return meaningful.length ? meaningful : all
}

/** True when a story target such as `food-markets` or `waterfront:desk` names this venue. */
export function storyTargetMatchesVenue(target: string, venueId: string): boolean {
  if (!target || !venueId) return false
  if (target === venueId || target.split(':')[0] === venueId) return true
  const targetTokens = tokens(target.split(':')[0])
  const venueTokens = new Set(tokens(venueId))
  return targetTokens.some(token => token.length > 3 && venueTokens.has(token))
}

/**
 * Structured segment match: `venue:object` target against a `venue:object`
 * key. The venue segment must match exactly (when both sides name one) and
 * every object-segment token of the target must appear in the key's object
 * segment. A target without a colon matches on its whole token set.
 */
function structuredInteractionMatch(target: string, key: string): boolean {
  if (target === key) return true
  const [targetVenue, ...targetObjectParts] = target.split(':')
  const [keyVenue, ...keyObjectParts] = key.split(':')
  if (!targetObjectParts.length) return false
  if (targetVenue && keyVenue && singular(targetVenue.toLowerCase()) !== singular(keyVenue.toLowerCase())) {
    return false
  }
  const keyObjectTokens = new Set(tokens(keyObjectParts.join(':')))
  const wanted = meaningfulTokens(targetObjectParts.join(':'))
  return wanted.length > 0 && wanted.every(token => keyObjectTokens.has(token))
}

/** True when an interaction objective names this interactive object. */
export function storyTargetMatchesInteraction(target: string, key: string, label: string): boolean {
  if (!target) return false
  if (structuredInteractionMatch(target, key)) return true
  const wanted = meaningfulTokens(target)
  if (!wanted.length) return false
  const combined = new Set([...tokens(key), ...tokens(label)])
  return wanted.every(token => combined.has(token))
}
