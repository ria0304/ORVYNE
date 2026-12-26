import { describe, expect, it } from 'vitest'
import { BUILD_HISTORY_LIMIT, emptyHistory, recordStep, redoStep, undoStep } from './buildHistory'

describe('build history', () => {
  it('records steps and clears redo when a new edit lands after an undo', () => {
    let history = recordStep(emptyHistory(), 'a')
    history = recordStep(history, 'b')
    const undone = undoStep(history, 'c')
    expect(undone?.present).toBe('b')
    expect(undone?.history.future).toEqual(['c'])
    history = recordStep(undone!.history, 'b')
    expect(history.future).toEqual([])
  })

  it('undo returns the previous present and redo returns it again', () => {
    const history = recordStep(recordStep(emptyHistory(), 'a'), 'b')
    const undone = undoStep(history, 'c')!
    expect(undone.present).toBe('b')
    const redone = redoStep(undone.history, undone.present)!
    expect(redone.present).toBe('c')
  })

  it('returns null at the ends instead of throwing', () => {
    expect(undoStep(emptyHistory<string>(), 'a')).toBeNull()
    expect(redoStep(emptyHistory<string>(), 'a')).toBeNull()
  })

  it('keeps at most the configured number of steps', () => {
    let history = emptyHistory<number>()
    for (let i = 0; i < BUILD_HISTORY_LIMIT + 10; i++) history = recordStep(history, i)
    expect(history.past).toHaveLength(BUILD_HISTORY_LIMIT)
    expect(history.past[0]).toBe(10)
    expect(history.past[history.past.length - 1]).toBe(BUILD_HISTORY_LIMIT + 9)
  })

  it('honours a custom limit', () => {
    let history = emptyHistory<number>()
    for (let i = 0; i < 5; i++) history = recordStep(history, i, 2)
    expect(history.past).toEqual([3, 4])
  })
})
