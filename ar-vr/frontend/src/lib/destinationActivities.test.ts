import { describe, expect, it } from 'vitest'
import { DESTINATIONS } from './worldDestinations'
import {
  ACTIVITY_MECHANICS,
  activityPercent,
  activityStationAnchors,
  allDestinationActivities,
  beginActivity,
  cancelActivity,
  classifyActivity,
  contextualActivityOpportunities,
  destinationActivityProgress,
  activitiesForDestination,
  findActivity,
  isActivityComplete,
  loadCompletions,
  performActivityAction,
  recordCompletion,
  remainingSeconds,
  tickActivity,
} from './destinationActivities'

describe('destination activity catalogue', () => {
  it('turns every advertised activity into a concrete goal', () => {
    for (const destination of DESTINATIONS) {
      const activities = activitiesForDestination(destination.id)
      expect(activities, destination.id).toHaveLength(destination.activities.length)
      for (const activity of activities) {
        expect(activity.destinationId).toBe(destination.id)
        expect(destination.activities).toContain(activity.label)
        expect(activity.goal).toBeGreaterThan(0)
        expect(activity.xp).toBeGreaterThan(0)
        expect(activity.description.length).toBeGreaterThan(activity.label.length)
        expect(activity.progressionEvent).toBe('destination_activity_completed')
        expect(ACTIVITY_MECHANICS[activity.mechanic]).toBeDefined()
      }
    }
  })

  it('keeps activity ids unique across the whole world', () => {
    const ids = allDestinationActivities().map(activity => activity.id)
    expect(new Set(ids).size).toBe(ids.length)
    expect(ids.length).toBe(DESTINATIONS.reduce((sum, destination) => sum + destination.activities.length, 0))
  })

  it('resolves activities by id and reports unknown ids', () => {
    const first = activitiesForDestination('orvyne-beach')[0]
    expect(findActivity(first.id)).toEqual(first)
    expect(findActivity('not-a-real-activity')).toBeUndefined()
  })

  it('classifies signature activities with sensible mechanics', () => {
    expect(classifyActivity('Swim')).toBe('skill')
    expect(classifyActivity('Play an arcade game')).toBe('skill')
    expect(classifyActivity('Photograph the sunset')).toBe('explore')
    expect(classifyActivity('Meet a neighbour')).toBe('social')
    expect(classifyActivity('Soak in the pool')).toBe('relax')
    expect(classifyActivity('Collect a furniture design')).toBe('explore')
  })
})

describe('activity station layout', () => {
  it('places one station per activity inside the venue bounds', () => {
    const anchors = activityStationAnchors({ width: 18, depth: 22 }, { x: 0, z: 8 }, 3)
    expect(anchors).toHaveLength(3)
    for (const anchor of anchors) {
      expect(Math.abs(anchor.x)).toBeLessThanOrEqual(9)
      expect(Math.abs(anchor.z)).toBeLessThanOrEqual(11)
    }
  })

  it('returns no anchors for an empty activity list', () => {
    expect(activityStationAnchors({ width: 10, depth: 10 }, { x: 0, z: 0 }, 0)).toEqual([])
  })
})

describe('activity engine', () => {
  const skill = findActivity('orvyne-beach:swim')!
  const explore = findActivity('orvyne-museum:view-a-collection')!

  it('completes a hit-based activity after the goal is reached', () => {
    let state = beginActivity(skill, 1000)
    expect(state.status).toBe('active')
    for (let hit = 1; hit < skill.goal; hit += 1) {
      state = performActivityAction(skill, state, 1000 + hit * 100)
      expect(state.status).toBe('active')
      expect(state.progress).toBe(hit)
    }
    state = performActivityAction(skill, state, 1000 + skill.goal * 100)
    expect(state.status).toBe('completed')
    expect(activityPercent(state)).toBe(100)
  })

  it('rejects missed skill actions without advancing progress', () => {
    const state = beginActivity(skill, 0)
    const missed = performActivityAction(skill, state, 100, 'miss')
    expect(missed.progress).toBe(0)
    expect(missed.attempts).toBe(1)
    expect(missed.message).toMatch(/Missed/)
    expect(missed.status).toBe('active')
  })

  it('fails a timed activity once the deadline passes', () => {
    const state = beginActivity(skill, 0)
    expect(remainingSeconds(state, 1000)).toBeGreaterThan(0)
    const expired = performActivityAction(skill, state, (skill.timeLimitSeconds ?? 0) * 1000 + 1)
    expect(expired.status).toBe('failed')
  })

  it('ticks a timed activity to failure without taking an action', () => {
    const state = beginActivity(skill, 0)
    const ticked = tickActivity(skill, state, (skill.timeLimitSeconds ?? 0) * 1000 + 1)
    expect(ticked.status).toBe('failed')
  })

  it('ignores actions after completion', () => {
    const done = { ...beginActivity(explore, 0), status: 'completed' as const, progress: explore.goal }
    expect(performActivityAction(explore, done, 10).progress).toBe(explore.goal)
  })

  it('cancels an active activity but leaves a finished one untouched', () => {
    const active = beginActivity(explore, 0)
    expect(cancelActivity(active).status).toBe('cancelled')
    const done = { ...active, status: 'completed' as const }
    expect(cancelActivity(done).status).toBe('completed')
  })
})

describe('contextual activity opportunities', () => {
  const byMechanic = (mechanic: string) => allDestinationActivities().find(activity => activity.mechanic === mechanic)!
  const social = byMechanic('social')
  const relax = byMechanic('relax')
  const explore = byMechanic('explore')
  const skill = byMechanic('skill')
  const idle = { nearNpc: false, nearSeat: false, nearInteractive: false, nearbyVisitors: 0 }

  it('offers a social activity beside a person or when visitors are present', () => {
    expect(contextualActivityOpportunities([social], idle)).toEqual([])
    expect(contextualActivityOpportunities([social], { ...idle, nearNpc: true }))
      .toEqual([{ activity: social, source: 'npc' }])
    expect(contextualActivityOpportunities([social], { ...idle, nearbyVisitors: 2 }))
      .toEqual([{ activity: social, source: 'npc' }])
  })

  it('offers a relax activity at a seat and an explore activity at an interactive', () => {
    expect(contextualActivityOpportunities([relax, explore], { ...idle, nearSeat: true }))
      .toEqual([{ activity: relax, source: 'seat' }])
    expect(contextualActivityOpportunities([relax, explore], { ...idle, nearInteractive: true }))
      .toEqual([{ activity: explore, source: 'interactive' }])
  })

  it('keeps skill and timed challenges on their stations', () => {
    expect(contextualActivityOpportunities([skill], { nearNpc: true, nearSeat: true, nearInteractive: true, nearbyVisitors: 3 }))
      .toEqual([])
  })

  it('hides completed and currently active activities', () => {
    const context = { ...idle, nearNpc: true }
    expect(contextualActivityOpportunities([social], context, { completed: [social.id] })).toEqual([])
    expect(contextualActivityOpportunities([social], context, { activeId: social.id })).toEqual([])
  })
})

describe('activity completion store', () => {
  function memoryStore() {
    const data = new Map<string, string>()
    return {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => { data.set(key, value) },
    }
  }

  it('records completions idempotently and reports progress', () => {
    const store = memoryStore()
    recordCompletion('orvyne-beach', 'orvyne-beach:swim', store)
    recordCompletion('orvyne-beach', 'orvyne-beach:swim', store)
    const completions = loadCompletions(store)
    expect(completions['orvyne-beach']).toEqual(['orvyne-beach:swim'])
    expect(isActivityComplete(completions, 'orvyne-beach', 'orvyne-beach:swim')).toBe(true)
    const progress = destinationActivityProgress('orvyne-beach', completions)
    expect(progress.completed).toBe(1)
    expect(progress.total).toBe(activitiesForDestination('orvyne-beach').length)
  })

  it('survives corrupt or missing storage', () => {
    expect(loadCompletions(null)).toEqual({})
    const broken = { getItem: () => '{not json', setItem: () => undefined }
    expect(loadCompletions(broken)).toEqual({})
  })
})
