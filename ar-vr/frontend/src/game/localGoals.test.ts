import { describe, expect, it } from 'vitest'
import {
  applyProgress, freshLocalGoals, goalsForDate, levelForXp, loadLocalGoals,
  rollToDate, sanitiseLocalGoals, saveLocalGoals, titleForLevel, type LocalGoalsState,
} from './localGoals'

const DATE = '2026-12-18'

describe('daily goal selection', () => {
  it('is deterministic for a date and picks three distinct goals', () => {
    const a = goalsForDate(DATE)
    const b = goalsForDate(DATE)
    expect(a).toEqual(b)
    expect(a).toHaveLength(3)
    expect(new Set(a.map(g => `${g.kind}:${g.target}`)).size).toBe(3)
  })

  it('varies across dates', () => {
    const picks = new Set(['2026-12-18', '2026-12-19', '2026-12-20', '2027-01-01'].map(d => goalsForDate(d).map(g => g.kind).join(',')))
    expect(picks.size).toBeGreaterThan(1)
  })
})

describe('progress and rewards', () => {
  it('claims a completed goal exactly once', () => {
    const goals = goalsForDate(DATE)
    const goal = goals.find(g => g.kind === 'photo') ?? goals[0]
    const index = goals.indexOf(goal)
    let state = freshLocalGoals(DATE)
    state = applyProgress(state, goal.kind, goal.target, DATE)
    const afterFirst = state
    expect(afterFirst.claimed).toContain(index)
    // Every goal of the applied kind whose target the amount reaches pays out.
    const expectedXp = goals.filter(g => g.kind === goal.kind && goal.target >= g.target).reduce((sum, g) => sum + g.xp, 0)
    expect(afterFirst.xp).toBe(expectedXp)
    state = applyProgress(state, goal.kind, goal.target, DATE)
    expect(state.xp).toBe(afterFirst.xp)
    expect(state.credits).toBe(afterFirst.credits)
    expect(state.goalsCompleted).toBe(afterFirst.claimed.length)
  })

  it('clamps progress at the target and ignores other kinds', () => {
    let state = freshLocalGoals(DATE)
    const before = state
    state = applyProgress(state, 'photo', 99, DATE)
    const goals = goalsForDate(DATE)
    goals.forEach((goal, index) => {
      if (goal.kind === 'photo') expect(state.progress[index]).toBe(goal.target)
      else expect(state.progress[index] ?? 0).toBe(0)
    })
    expect(before.progress).toEqual({})
  })

  it('rolls over to a new day keeping lifetime totals', () => {
    const state: LocalGoalsState = { ...freshLocalGoals(DATE), xp: 120, credits: 40, daysActive: 3, progress: { 0: 5 }, claimed: [0] }
    const rolled = rollToDate(state, '2026-12-19')
    expect(rolled.date).toBe('2026-12-19')
    expect(rolled.progress).toEqual({})
    expect(rolled.claimed).toEqual([])
    expect(rolled.xp).toBe(120)
    expect(rolled.daysActive).toBe(4)
    expect(rollToDate(state, DATE)).toBe(state)
  })
})

describe('levels and persistence', () => {
  it('levels up on a curve with titles', () => {
    expect(levelForXp(0)).toBe(1)
    expect(levelForXp(99)).toBe(1)
    expect(levelForXp(100)).toBe(2)
    expect(levelForXp(400)).toBe(3)
    expect(titleForLevel(1)).toBe('First Steps')
    expect(titleForLevel(10)).toBe('Lane Legend')
  })

  it('round-trips through storage and sanitises junk', () => {
    const store = new Map<string, string>()
    const storage = {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
    }
    const state = { ...freshLocalGoals(DATE), xp: 55, progress: { 1: 2 } }
    saveLocalGoals(state, storage)
    expect(loadLocalGoals(storage, DATE)).toMatchObject({ xp: 55, progress: { 1: 2 } })
    expect(loadLocalGoals(storage, '2026-12-25').progress).toEqual({})
    expect(sanitiseLocalGoals({ date: DATE, xp: -5, credits: 'lots', claimed: [0, 0, 9, 'x'], progress: { 0: 3, 7: 1 } }, DATE))
      .toMatchObject({ xp: 0, credits: 0, claimed: [0], progress: { 0: 3 } })
    expect(sanitiseLocalGoals(null, DATE).xp).toBe(0)
  })
})
