import { VEHICLE_BOOST_SPEED, VEHICLE_MAX_SPEED } from './player'

export type VehicleGear = 'R' | 'N' | 'D'
export interface VehicleReadout {
  /** Whole km/h, always non-negative. */
  kmh: number
  gear: VehicleGear
  /** 0..1 of boost top speed, for a gauge bar. */
  fraction: number
  /** True while above normal top speed (boost held). */
  boost: boolean
}

/** Convert the simulation's signed speed (m/s) into what the cruiser HUD shows. */
export function describeVehicleSpeed(speed: number): VehicleReadout {
  const s = Number.isFinite(speed) ? speed : 0
  const abs = Math.abs(s)
  return {
    kmh: Math.round(abs * 3.6),
    gear: s < -0.05 ? 'R' : s > 0.05 ? 'D' : 'N',
    fraction: Math.min(1, abs / VEHICLE_BOOST_SPEED),
    boost: s > VEHICLE_MAX_SPEED + 0.05,
  }
}
