import { describe, expect, it } from 'vitest'
import {
  savedVenueStates, venueInteractionRequest, type VenueObjectRow,
} from './venueObjects'

describe('venueInteractionRequest', () => {
  it('maps a closed door to open and an open door to close', () => {
    expect(venueInteractionRequest('museum', 'museum:entrance-door', 'door', {})).toEqual({
      object_key: 'museum:entrance-door', kind: 'door', action: 'open', location_id: 'museum', shared: true,
    })
    expect(venueInteractionRequest('museum', 'museum:entrance-door', 'door', { open: true })).toMatchObject({
      action: 'close',
    })
  })

  it('maps lights to toggle and climate to cycle', () => {
    expect(venueInteractionRequest('wellness', 'wellness:gallery-light', 'streetlight')).toMatchObject({
      action: 'toggle',
    })
    expect(venueInteractionRequest('wellness', 'wellness:climate-control', 'environmental_control')).toMatchObject({
      action: 'cycle',
    })
  })

  it('does not invent server writes for local-only interactives', () => {
    for (const kind of ['bench', 'furniture', 'service', 'info_display']) {
      expect(venueInteractionRequest('museum', `museum:${kind}`, kind)).toBeNull()
    }
  })

  it('rejects blank keys or destinations', () => {
    expect(venueInteractionRequest('', 'museum:door', 'door')).toBeNull()
    expect(venueInteractionRequest('museum', '  ', 'door')).toBeNull()
  })
})

describe('savedVenueStates', () => {
  const rows: VenueObjectRow[] = [
    { object_key: 'museum:entrance-door', location_id: 'museum', kind: 'door', state: { open: true } },
    { object_key: 'museum:gallery-light', location_id: 'museum', kind: 'streetlight', state: { on: false } },
    { object_key: 'wellness:pool-light', location_id: 'wellness', kind: 'streetlight', state: { on: true } },
    { object_key: 'museum:bench', location_id: 'museum', kind: 'bench', state: { occupied: true } },
  ]

  it('keeps only the requested destination and persistable kinds', () => {
    const states = savedVenueStates(rows, 'museum')
    expect([...states.keys()].sort()).toEqual(['museum:entrance-door', 'museum:gallery-light'])
    expect(states.get('museum:entrance-door')).toEqual({ open: true })
    expect(states.has('wellness:pool-light')).toBe(false)
    expect(states.has('museum:bench')).toBe(false)
  })

  it('returns a detached copy so callers cannot mutate the wire rows', () => {
    const states = savedVenueStates(rows, 'museum')
    const door = states.get('museum:entrance-door')!
    door.open = false
    expect(rows[0].state).toEqual({ open: true })
  })

  it('tolerates missing data', () => {
    expect(savedVenueStates(undefined, 'museum').size).toBe(0)
    expect(savedVenueStates(null, '').size).toBe(0)
  })
})
