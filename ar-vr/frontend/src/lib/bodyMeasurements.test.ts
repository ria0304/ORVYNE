import { describe, expect, it } from 'vitest'
import { bodySpecPatchFromMeasurements, measurementDraft, measurementPatch, parseMeasurementCm, tapeMeasurementPatch } from './bodyMeasurements'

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

  it('maps tape measurements onto the shared 3D body controls', () => {
    const patch = bodySpecPatchFromMeasurements({
      height_cm: 180, bust: 96, waist: 80, hip: 104, shoulder: 42, inseam: 84,
    })
    expect(patch.height_m).toBeCloseTo(1.8, 3)
    expect(patch.build).toBeCloseTo(1.078, 2)
    expect(patch.shoulderWidth).toBeCloseTo(1.044, 2)
    expect(patch.legLength).toBeCloseTo(1.017, 2)
    expect(bodySpecPatchFromMeasurements({})).toEqual({})
  })

  it('validates tape drafts per zone', () => {
    expect(tapeMeasurementPatch({ bust: '96', waist: '', hip: '104', shoulder: '42', inseam: '84' }))
      .toEqual({ bust: 96, hip: 104, shoulder: 42, inseam: 84 })
    expect(tapeMeasurementPatch({ bust: '39' })).toBeNull()
    expect(tapeMeasurementPatch({ shoulder: '81' })).toBeNull()
    expect(tapeMeasurementPatch({ waist: 'wide' })).toBeNull()
    expect(tapeMeasurementPatch({})).toBeNull()
  })

  it('round-trips saved measurements into editable strings', () => {
    expect(measurementDraft({ bust: 86, waist: 68, hip: 92 })).toEqual({ bust: '86', waist: '68', hip: '92' })
    expect(measurementDraft({})).toEqual({ bust: '', waist: '', hip: '' })
  })
})
