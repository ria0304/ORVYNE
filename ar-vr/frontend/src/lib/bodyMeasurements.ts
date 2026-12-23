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


function clampValue(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value))
}

/** Approximate the shared 3D body spec from tape measurements. */
export function bodySpecPatchFromMeasurements(measurements: Record<string, number>): {
  height_m?: number
  build?: number
  shoulderWidth?: number
  legLength?: number
} {
  const number = (value: unknown): number | null => {
    const parsed = Number(value)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null
  }
  const heightCm = number(measurements.height_cm)
  const scale = heightCm ? heightCm / 170 : 1
  const bust = number(measurements.bust)
  const waist = number(measurements.waist)
  const hip = number(measurements.hip)
  const shoulder = number(measurements.shoulder)
  const inseam = number(measurements.inseam)
  const patch: { height_m?: number; build?: number; shoulderWidth?: number; legLength?: number } = {}
  if (heightCm) patch.height_m = clampValue(heightCm / 100, 1.4, 2.1)
  const buildSignals = [
    bust ? bust / (86 * scale) : null,
    waist ? waist / (68 * scale) : null,
    hip ? hip / (92 * scale) : null,
  ].filter((value): value is number => value !== null)
  if (buildSignals.length) {
    patch.build = clampValue(buildSignals.reduce((total, value) => total + value, 0) / buildSignals.length, 0.8, 1.25)
  }
  if (shoulder) patch.shoulderWidth = clampValue(shoulder / (38 * scale), 0.8, 1.25)
  if (inseam) patch.legLength = clampValue(inseam / (78 * scale), 0.85, 1.2)
  return patch
}


export const TAPE_ZONES = [
  { key: 'bust', label: 'Bust', min: 40, max: 220 },
  { key: 'waist', label: 'Waist', min: 40, max: 220 },
  { key: 'hip', label: 'Hip', min: 40, max: 220 },
  { key: 'shoulder', label: 'Shoulder', min: 25, max: 80 },
  { key: 'inseam', label: 'Inseam', min: 40, max: 120 },
] as const

export type TapeZone = typeof TAPE_ZONES[number]['key']

/** Validate a free-form tape draft; blanks are skipped, any bad value rejects it. */
export function tapeMeasurementPatch(
  draft: Partial<Record<TapeZone, string>>,
): Record<string, number> | null {
  const patch: Record<string, number> = {}
  for (const zone of TAPE_ZONES) {
    const raw = draft[zone.key]
    if (raw === undefined || raw.trim() === '') continue
    const value = Number(raw)
    if (!Number.isFinite(value) || value < zone.min || value > zone.max) return null
    patch[zone.key] = Math.round(value * 10) / 10
  }
  return Object.keys(patch).length ? patch : null
}
