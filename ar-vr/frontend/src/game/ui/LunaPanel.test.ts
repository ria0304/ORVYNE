import { describe, expect, it } from 'vitest'
import { bondLevelForTurns, parseNavigateCommand } from './LunaPanel'

describe('bond level (Pack 8)', () => {
  it('starts at 1 and grows every 4 user turns, capped at 5', () => {
    expect(bondLevelForTurns(0)).toBe(1)
    expect(bondLevelForTurns(3)).toBe(1)
    expect(bondLevelForTurns(4)).toBe(2)
    expect(bondLevelForTurns(8)).toBe(3)
    expect(bondLevelForTurns(100)).toBe(5)
    expect(bondLevelForTurns(Number.NaN)).toBe(1)
  })
})

describe('navigate commands', () => {
  it('parses take-me-to commands', () => {
    expect(parseNavigateCommand('Take me to the café')).toBe('lane-cafe')
    expect(parseNavigateCommand('please take me to the boutique.')).toBe('lane-boutique')
    expect(parseNavigateCommand('take me to the mall')).toBe('lane-boutique')
    expect(parseNavigateCommand('take me to the mirror')).toBe('home-mirror')
    expect(parseNavigateCommand('hello Luna')).toBeNull()
    expect(parseNavigateCommand('take me somewhere nice')).toBeNull()
  })
})
