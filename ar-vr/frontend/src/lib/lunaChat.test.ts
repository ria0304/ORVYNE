import { describe, expect, it } from 'vitest'
import { lunaSourceLabel } from './lunaChat'

describe('lunaSourceLabel', () => {
  it('labels fixture-backed chats explicitly', () => {
    expect(lunaSourceLabel('mock', 'mock-fixture')).toBe('Mock fixture')
    expect(lunaSourceLabel(undefined, 'mock-fixture')).toBe('Mock fixture')
  })

  it('labels live WYA chats explicitly', () => {
    expect(lunaSourceLabel('live', 'wya-luna-router')).toBe('Live WYA Luna router')
  })

  it('does not claim a source when it is unknown', () => {
    expect(lunaSourceLabel(undefined, undefined)).toBe('Unknown source')
  })
})
