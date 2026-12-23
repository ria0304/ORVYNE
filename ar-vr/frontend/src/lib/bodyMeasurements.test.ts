import { describe, expect, it } from 'vitest'
import { measurementDraft, measurementPatch, parseMeasurementCm } from './bodyMeasurements'

describe('body measurement helpers', () => {
  it('accepts only plausible centimetre values', () => {
    expect(parseMeasurementCm('86.4')).toBe(86.4)
    expect(parseMeasurementCm('40')).toBe(40)
    expect(parseMeasurementCm('220')).toBe(220)
    expect(parseMeasurementCm('39.9')).toBeNull()
    expect(parseMeasurementCm('221')).toBeNull()
    expect(parseMeasurementCm('wide')).toBeNull()
  })

  it('builds a patch from the filled fields and rejects one bad field', () => {
    expect(measurementPatch({ bust: '86.4', waist: '', hip: '94' })).toEqual({ bust: 86.4, hip: 94 })
    expect(measurementPatch({ bust: '86', waist: 'nope' })).toBeNull()
    expect(measurementPatch({})).toBeNull()
  })

  it('round-trips saved measurements into editable strings', () => {
    expect(measurementDraft({ bust: 86, waist: 68, hip: 92 })).toEqual({ bust: '86', waist: '68', hip: '92' })
    expect(measurementDraft({})).toEqual({ bust: '', waist: '', hip: '' })
  })
})
