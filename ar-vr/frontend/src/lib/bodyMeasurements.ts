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

/**
 * Calibration reference: a 170 cm adult with the shared avatar's neutral body
 * proportions (matches backend `fashion/wardrobe/body.py` derive_measurements).
 * Tape measurements are compared to these height-scaled references, then mapped
 * through the body-preset anchors below instead of a single raw average.
 */
export const BODY_CALIBRATION_REFERENCE_CM = {
  height: 170,
  bust: 86,
  waist: 68,
  hip: 92,
  shoulder: 38,
  inseam: 78,
} as const

interface BodyCalibrationAnchor {
  name: string
  bust: number
  waist: number
  hips: number
  shoulderWidth: number
  build: number
  legLength: number
}

/** Mirrors backend BODY_PRESETS so tape measurements and presets agree. */
const BODY_CALIBRATION_ANCHORS: readonly BodyCalibrationAnchor[] = [
  { name: 'default', bust: 1, waist: 1, hips: 1, shoulderWidth: 1, build: 1, legLength: 1 },
  { name: 'petite', bust: 0.9, waist: 0.9, hips: 0.95, shoulderWidth: 0.86, build: 0.85, legLength: 0.9 },
  { name: 'athletic', bust: 1.05, waist: 0.9, hips: 1, shoulderWidth: 1.18, build: 1.15, legLength: 1.05 },
  { name: 'curvy', bust: 1.25, waist: 1.1, hips: 1.3, shoulderWidth: 1, build: 1.3, legLength: 1 },
  { name: 'tall', bust: 1, waist: 0.98, hips: 1, shoulderWidth: 1.1, build: 1, legLength: 1.18 },
  { name: 'willow', bust: 0.9, waist: 0.85, hips: 0.9, shoulderWidth: 0.9, build: 0.75, legLength: 1.12 },
  { name: 'broad', bust: 1.15, waist: 1.15, hips: 1.1, shoulderWidth: 1.32, build: 1.4, legLength: 1 },
]

interface TorsoFeature {
  bust?: number
  waist?: number
  hip?: number
}

function anchorTorsoFeature(anchor: BodyCalibrationAnchor): TorsoFeature {
  return {
    bust: anchor.bust * (0.85 + 0.15 * anchor.build),
    waist: anchor.waist,
    hip: anchor.hips,
  }
}

function torsoDistance(measured: TorsoFeature, anchor: TorsoFeature): number {
  let sum = 0
  let dimensions = 0
  for (const key of ['bust', 'waist', 'hip'] as const) {
    const left = measured[key]
    const right = anchor[key]
    if (left === undefined || right === undefined) continue
    sum += (left - right) ** 2
    dimensions += 1
  }
  return dimensions ? Math.sqrt(sum) : 0
}

/**
 * Inverse-distance interpolation over the presets' body anchors. With no torso
 * measurements it returns neutral proportions; with a single measurement it
 * still ranks anchors along that dimension instead of ignoring the tape.
 */
export function calibrateBodyProportions(
  measurements: Record<string, number>,
  heightCm?: number | null,
): { build?: number; shoulderWidth?: number; legLength?: number; bust: number; waist: number; hips: number } {
  const number = (value: unknown): number | null => {
    const parsed = Number(value)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null
  }
  const referenceHeight = BODY_CALIBRATION_REFERENCE_CM.height
  const scale = (heightCm && heightCm > 0 ? heightCm : referenceHeight) / referenceHeight
  const bust = number(measurements.bust)
  const waist = number(measurements.waist)
  const hip = number(measurements.hip)
  const measured: TorsoFeature = {
    ...(bust ? { bust: bust / (BODY_CALIBRATION_REFERENCE_CM.bust * scale) } : {}),
    ...(waist ? { waist: waist / (BODY_CALIBRATION_REFERENCE_CM.waist * scale) } : {}),
    ...(hip ? { hip: hip / (BODY_CALIBRATION_REFERENCE_CM.hip * scale) } : {}),
  }

  const ranked = BODY_CALIBRATION_ANCHORS.map(anchor => ({
    anchor,
    distance: torsoDistance(measured, anchorTorsoFeature(anchor)),
  })).sort((a, b) => a.distance - b.distance)

  if (!Object.keys(measured).length) {
    return { bust: 1, waist: 1, hips: 1 }
  }
  if (ranked[0] && ranked[0].distance < 1e-9) {
    const anchor = ranked[0].anchor
    return {
      build: clampValue(anchor.build, 0.8, 1.25),
      shoulderWidth: clampValue(anchor.shoulderWidth, 0.8, 1.25),
      legLength: clampValue(anchor.legLength, 0.85, 1.2),
      bust: anchor.bust,
      waist: anchor.waist,
      hips: anchor.hips,
    }
  }

  const nearest = ranked.slice(0, 3)
  const weights = nearest.map(entry => 1 / (entry.distance * entry.distance + 1e-9))
  const total = weights.reduce((sum, weight) => sum + weight, 0)
  const blend = (pick: (anchor: BodyCalibrationAnchor) => number) =>
    nearest.reduce((sum, entry, index) => sum + pick(entry.anchor) * weights[index], 0) / total

  return {
    build: clampValue(blend(anchor => anchor.build), 0.8, 1.25),
    shoulderWidth: clampValue(blend(anchor => anchor.shoulderWidth), 0.8, 1.25),
    legLength: clampValue(blend(anchor => anchor.legLength), 0.85, 1.2),
    bust: blend(anchor => anchor.bust),
    waist: blend(anchor => anchor.waist),
    hips: blend(anchor => anchor.hips),
  }
}

/** Map validated tape measurements onto the shared 3D body spec. */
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
  const scale = (heightCm ? heightCm : BODY_CALIBRATION_REFERENCE_CM.height) / BODY_CALIBRATION_REFERENCE_CM.height
  const bust = number(measurements.bust)
  const waist = number(measurements.waist)
  const hip = number(measurements.hip)
  const shoulder = number(measurements.shoulder)
  const inseam = number(measurements.inseam)
  const patch: { height_m?: number; build?: number; shoulderWidth?: number; legLength?: number } = {}
  if (heightCm) patch.height_m = clampValue(heightCm / 100, 1.4, 2.1)
  if (bust || waist || hip) {
    patch.build = calibrateBodyProportions(measurements, heightCm).build
  }
  if (shoulder) {
    patch.shoulderWidth = clampValue(shoulder / (BODY_CALIBRATION_REFERENCE_CM.shoulder * scale), 0.8, 1.25)
  }
  if (inseam) {
    patch.legLength = clampValue(inseam / (BODY_CALIBRATION_REFERENCE_CM.inseam * scale), 0.85, 1.2)
  }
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
