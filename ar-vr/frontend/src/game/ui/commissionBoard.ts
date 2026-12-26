import type { CommissionStreak, ExplorerRoute } from '../../world/worldGateway'

export interface HistoryEntry {
  dayIndex: number
  status: string
  solvedRounds: number
  roundsTotal: number
  rewardCredits: number
  rewardPaid: boolean
  completedAt: string | null
}

export interface LeaderboardEntry {
  userId: string
  solved: number
}

export const numberOr = (value: unknown, fallback = 0): number =>
  typeof value === 'number' && Number.isFinite(value) ? value : fallback

export const textOr = (value: unknown, fallback = ''): string =>
  typeof value === 'string' ? value : fallback

export function parseHistory(rows: Record<string, unknown>[]): HistoryEntry[] {
  return rows.slice(0, 10).map(row => ({
    dayIndex: numberOr(row.day_index),
    status: textOr(row.status, 'unknown'),
    solvedRounds: numberOr(row.solved_rounds),
    roundsTotal: numberOr(row.rounds_total),
    rewardCredits: numberOr(row.reward_credits),
    rewardPaid: row.reward_paid === true,
    completedAt: typeof row.completed_at === 'string' ? row.completed_at : null,
  }))
}

export function parseLeaderboard(rows: Record<string, unknown>[]): LeaderboardEntry[] {
  return rows.slice(0, 20).map(row => ({
    userId: textOr(row.user_id, 'unknown'),
    solved: numberOr(row.solved_commissions),
  }))
}

export function streakMilestoneSummary(streak: CommissionStreak): string {
  const reached = streak.milestones.filter(item => item.reached).length
  const next = streak.next_milestone
  const nextText = next
    ? ` Next: ${next.streak} days for +${next.bonus_credits} credits.`
    : ' All milestones reached.'
  return `${streak.current_streak}-day active streak · best ${streak.best_streak} · ${reached}/${streak.milestones.length} milestones.${nextText}`
}

export function formatExplorerRoute(route: ExplorerRoute): string {
  if (route.reward_paid) return `Route complete — +${route.bonus_credits} credits claimed today.`
  if (route.completed) return `All ${route.target} stops reached — claim +${route.bonus_credits} credits.`
  return `${route.visited_count}/${route.target} stops visited today · +${route.bonus_credits} credits on completion.`
}
