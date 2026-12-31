import { describe, expect, it } from 'vitest'
import { bodySpecPatchFromMeasurements, calibrateBodyProportions, measurementDraft, measurementPatch, parseMeasurementCm, tapeMeasurementPatch } from './bodyMeasurements'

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
    expect(patch.build).toBeCloseTo(1.108, 2)
    expect(patch.shoulderWidth).toBeCloseTo(1.044, 2)
    expect(patch.legLength).toBeCloseTo(1.017, 2)
    expect(bodySpecPatchFromMeasurements({})).toEqual({})
  })

  it('calibrates proportions against height-scaled body anchors', () => {
    const average = calibrateBodyProportions({ bust: 86, waist: 68, hip: 92 })
    expect(average.build).toBeCloseTo(1, 2)
    const scaledAverage = calibrateBodyProportions({ height_cm: 180, bust: 86 * 180 / 170, waist: 68 * 180 / 170, hip: 92 * 180 / 170 }, 180)
    expect(scaledAverage.build).toBeCloseTo(1, 2)
    const curvy = calibrateBodyProportions({ bust: 96, waist: 74, hip: 108 })
    const slim = calibrateBodyProportions({ bust: 82, waist: 64, hip: 88 })
    expect(curvy.build).toBeGreaterThan(1)
    expect(slim.build).toBeLessThan(1)
    expect(calibrateBodyProportions({})).toEqual({ bust: 1, waist: 1, hips: 1 })
    expect(bodySpecPatchFromMeasurements({ bust: 82, waist: 64, hip: 88 }).build).toBeLessThan(1)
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
