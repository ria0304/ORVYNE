/** Presentation rules for persistent player-NPC relationship records. */

export const BOND_STEPS = ['stranger', 'acquaintance', 'friend', 'close_friend'] as const

export function bondLabel(kind: string): string {
  const key = (kind || 'stranger').replaceAll('_', ' ')
  return key.charAt(0).toUpperCase() + key.slice(1)
}

export function bondLevel(kind: string): number {
  const index = BOND_STEPS.indexOf(kind as typeof BOND_STEPS[number])
  if (index >= 0) return index + 1
  return kind === 'rival' || kind === 'enemy' ? 0 : 1
}

export function bondHearts(kind: string): string {
  const filled = Math.max(0, Math.min(5, bondLevel(kind)))
  return `${'♥'.repeat(filled)}${'♡'.repeat(5 - filled)}`
}

export function latestMilestoneLabel(milestones: Array<{ kind?: string; day?: number }>): string {
  const latest = milestones[milestones.length - 1]
  if (!latest || !latest.kind) return ''
  const day = Number(latest.day)
  return Number.isFinite(day) ? `${bondLabel(latest.kind)} since day ${Math.floor(day)}` : bondLabel(latest.kind)
}
