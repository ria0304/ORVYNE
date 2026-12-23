/** Validation for the editable body-measurement fields (shared with tests). */

export const MEASUREMENT_ZONES = ['bust', 'waist', 'hip'] as const
export type MeasurementZone = typeof MEASUREMENT_ZONES[number]

export const MEASUREMENT_RANGE_CM = { min: 40, max: 220 } as const

export function parseMeasurementCm(raw: string): number | null {
  const value = Number(raw)
  if (!Number.isFinite(value)) return null
  if (value < MEASUREMENT_RANGE_CM.min || value > MEASUREMENT_RANGE_CM.max) return null
  return Math.round(value * 10) / 10
}

/** Build the backend patch only when every entered measurement is valid. */
export function measurementPatch(
  draft: Partial<Record<MeasurementZone, string>>,
): Record<string, number> | null {
  const patch: Record<string, number> = {}
  for (const zone of MEASUREMENT_ZONES) {
    const raw = draft[zone]
    if (raw === undefined || raw.trim() === '') continue
    const value = parseMeasurementCm(raw)
    if (value === null) return null
    patch[zone] = value
  }
  return Object.keys(patch).length ? patch : null
}

export function measurementDraft(measurements: Record<string, number>): Record<MeasurementZone, string> {
  return {
    bust: measurements.bust === undefined ? '' : String(measurements.bust),
    waist: measurements.waist === undefined ? '' : String(measurements.waist),
    hip: measurements.hip === undefined ? '' : String(measurements.hip),
  }
}
