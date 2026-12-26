import { describe, expect, it } from 'vitest'
import {
  explorationProgress, isRoomDiscovered, markRoomVisited,
  nextRoomToExplore, normaliseVisitedRooms,
} from './exploration'

describe('exploration', () => {
  it('marks rooms once and normalizes saved ids', () => {
    expect(markRoomVisited(['a'], 'b')).toEqual(['a', 'b'])
    expect(markRoomVisited(['a', 'b'], 'b')).toEqual(['a', 'b'])
    expect(normaliseVisitedRooms([' a ', 'a', 3, ''])).toEqual(['a'])
  })

  it('computes discovery progress from known rooms only', () => {
    expect(explorationProgress(['a', 'b', 'c'], ['a'])).toEqual({ visited: 1, total: 3, percent: 33 })
    expect(explorationProgress([], ['a'])).toEqual({ visited: 0, total: 0, percent: 0 })
  })

  it('finds the nearest unvisited room through the graph', () => {
    const graph = { a: ['b'], b: ['a', 'c'], c: ['b'] }
    expect(nextRoomToExplore(graph, 'a', ['a'])).toBe('b')
    expect(nextRoomToExplore(graph, 'a', ['a', 'b'])).toBe('c')
    expect(nextRoomToExplore(graph, 'a', ['a', 'b', 'c'])).toBeNull()
    expect(nextRoomToExplore(graph, null, [])).toBeNull()
  })

  it('reveals the current room even before it is saved as visited', () => {
    expect(isRoomDiscovered([], 'a', 'a')).toBe(true)
    expect(isRoomDiscovered([], 'b', 'a')).toBe(false)
    expect(isRoomDiscovered(['b'], 'b', 'a')).toBe(true)
  })
})
