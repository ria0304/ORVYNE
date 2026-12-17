/**
 * Matches server-owned story objectives to in-world landmarks.
 *
 * The gateway remains authoritative: these helpers only decide whether the
 * player is plausibly standing at (or using) the place an objective names, and
 * the advance endpoint still validates that it is the *current* objective.
 */

const singular = (token: string): string => {
  if (token.endsWith('ies')) return `${token.slice(0, -3)}y`
  if (token.endsWith('es') && token.length > 4) return token.slice(0, -2)
  if (token.endsWith('s') && token.length > 3) return token.slice(0, -1)
  return token
}

const tokens = (value: string): string[] =>
  value.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).map(singular)

/** True when a story target such as `food-markets` or `waterfront:desk` names this venue. */
export function storyTargetMatchesVenue(target: string, venueId: string): boolean {
  if (!target || !venueId) return false
  const targetTokens = tokens(target.split(':')[0])
  const venueTokens = new Set(tokens(venueId))
  return targetTokens.some(token => token.length > 3 && venueTokens.has(token))
}

/** True when an interaction objective names this interactive object. */
export function storyTargetMatchesInteraction(target: string, key: string, label: string): boolean {
  if (!target) return false
  const wanted = tokens(target)
  const keyTokens = tokens(key)
  const labelTokens = tokens(label)
  // Require at least 2 tokens from the target to appear in the key or label,
  // providing stricter matching than the previous single-token check.
  const combined = new Set([...keyTokens, ...labelTokens])
  let matches = 0
  for (const token of wanted) {
    if (token.length > 2 && combined.has(token)) matches++
  }
  return matches >= 2
}
