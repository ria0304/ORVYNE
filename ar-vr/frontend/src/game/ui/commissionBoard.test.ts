import { describe, expect, it } from 'vitest'
import type { CommissionStreak, ExplorerRoute } from '../../world/worldGateway'
import { formatExplorerRoute, parseHistory, parseLeaderboard, streakMilestoneSummary } from './commissionBoard'

describe('commission board parsing', () => {
  it('normalises history rows and bounds the list', () => {
    const rows = Array.from({ length: 15 }, (_, index) => ({
      day_index: index,
      status: index % 2 ? 'solved' : 'failed',
      solved_rounds: index,
      rounds_total: 3,
      reward_credits: 4,
      reward_paid: index % 2 === 1,
      completed_at: '2026-12-22T00:00:00Z',
    }))
    const parsed = parseHistory(rows)
    expect(parsed).toHaveLength(10)
    expect(parsed[1]).toMatchObject({ dayIndex: 1, status: 'solved', solvedRounds: 1, rewardPaid: true })
  })

  it('falls back safely on malformed leaderboard rows', () => {
    const parsed = parseLeaderboard([
      { user_id: 'u1', solved_commissions: 4 },
      { user_id: 42, solved_commissions: 'NaN' },
    ])
    expect(parsed).toEqual([
      { userId: 'u1', solved: 4 },
      { userId: 'unknown', solved: 0 },
    ])
  })

  it('summarises streak milestones and the next target', () => {
    const streak: CommissionStreak = {
      user_id: 'u1',
      day_index: 3,
      clock_anchored: true,
      current_streak: 3,
      best_streak: 3,
      solved_days: 3,
      solved_commissions: 4,
      milestones: [
        { streak: 3, bonus_credits: 6, reached: true },
        { streak: 7, bonus_credits: 15, reached: false },
      ],
      next_milestone: { streak: 7, bonus_credits: 15, reached: false },
    }
    expect(streakMilestoneSummary(streak)).toBe(
      '3-day active streak · best 3 · 1/2 milestones. Next: 7 days for +15 credits.',
    )
    expect(streakMilestoneSummary({ ...streak, next_milestone: null })).toContain('All milestones reached.')
  })

  it('formats explorer route progress, completion and payout states', () => {
    const route: ExplorerRoute = {
      user_id: 'u1', day_index: 2, clock_anchored: true, target: 3,
      visited: ['a', 'b'], visited_count: 2, completed: false, bonus_credits: 8, reward_paid: false,
    }
    expect(formatExplorerRoute(route)).toBe('2/3 stops visited today · +8 credits on completion.')
    expect(formatExplorerRoute({ ...route, completed: true, visited_count: 3 }))
      .toBe('All 3 stops reached — claim +8 credits.')
    expect(formatExplorerRoute({ ...route, completed: true, visited_count: 3, reward_paid: true }))
      .toBe('Route complete — +8 credits claimed today.')
  })
})
