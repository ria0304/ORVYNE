import { describe, expect, it } from 'vitest'
import { OBJECT_INTERACTIONS, applyInteraction, defaultObjectState, interactionHint } from './interactions'

describe('interactive object behaviour', () => {
  it('defines every kind with actions and defaults', () => {
    for (const definition of Object.values(OBJECT_INTERACTIONS)) {
      expect(definition.actions.length).toBeGreaterThan(0)
      expect(definition.actions).toContain('inspect')
      expect(definition.label.length).toBeGreaterThan(0)
    }
  })

  it('opens and locks a door, refusing to open a locked door', () => {
    let state = defaultObjectState('door')
    let result = applyInteraction('door', state, 'open')
    expect(result.state.open).toBe(true)
    state = result.state
    result = applyInteraction('door', state, 'lock')
    expect(result.state).toMatchObject({ open: false, locked: true })
    result = applyInteraction('door', result.state, 'open')
    expect(result.changed).toBe(false)
    expect(result.message).toContain('locked')
  })

  it('moves an elevator within its bounds', () => {
    let state: Record<string, string | number | boolean | null> = { ...defaultObjectState('elevator'), floor: 3, max_floor: 3 }
    const up = applyInteraction('elevator', state, 'ride_up')
    expect(up.state.floor).toBe(3)
    state = applyInteraction('elevator', state, 'ride_down').state
    expect(state.floor).toBe(2)
  })

  it('requires an item before dispensing', () => {
    const empty = applyInteraction('vending_machine', defaultObjectState('vending_machine'), 'dispense')
    expect(empty.changed).toBe(false)
    const filled = applyInteraction('vending_machine', defaultObjectState('vending_machine'), 'dispense', { item: 'iced tea' })
    expect(filled.state.last_item).toBe('iced tea')
    expect(filled.state.dispensed).toBe(1)
  })

  it('cycles environmental presets', () => {
    const result = applyInteraction('environmental_control', { preset: 'day' }, 'cycle')
    expect(result.state.preset).toBe('evening')
  })

  it('rejects unknown actions', () => {
    const result = applyInteraction('bench', defaultObjectState('bench'), 'explode')
    expect(result.changed).toBe(false)
    expect(result.message).toContain('Unsupported')
  })

  it('describes the available interactions', () => {
    expect(interactionHint('door')).toContain('open')
    expect(interactionHint('door')).not.toContain('inspect')
  })
})
