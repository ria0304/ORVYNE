import { describe, expect, it } from 'vitest'
import { createTrafficCar, stepTrafficCar, TRAFFIC_LOOP } from './traffic'

const run = (
  car: ReturnType<typeof createTrafficCar>,
  seconds: number,
  player = null as null | { x: number; z: number },
  pedestrians: { x: number; z: number }[] = [],
) => {
  let state = car
  const steps = Math.round(seconds / 0.05)
  for (let i = 0; i < steps; i++) state = stepTrafficCar(state, 0.05, player, pedestrians)
  return state
}

describe('ambient traffic', () => {
  it('drives the loop: advances waypoints and covers the street', () => {
    const start = createTrafficCar(0, 0x33524f)
    const car = run(start, 12)
    expect(car.waypointIndex).not.toBe(start.waypointIndex)
    const travelled = Math.abs(car.z - start.z) + Math.abs(car.x - start.x)
    expect(travelled).toBeGreaterThan(10)
    // Stays on the road lanes.
    expect(Math.abs(car.x)).toBeLessThanOrEqual(2.3)
    expect(car.z).toBeLessThanOrEqual(6.1)
    expect(car.z).toBeGreaterThanOrEqual(-23.1)
  })

  it('completes the full circuit back to its first lane', () => {
    let car = createTrafficCar(0, 0x33524f)
    const seen = new Set<number>([car.waypointIndex])
    for (let i = 0; i < 4000 && seen.size < TRAFFIC_LOOP.length; i++) {
      car = stepTrafficCar(car, 0.05, null)
      seen.add(car.waypointIndex)
    }
    expect(seen.size).toBe(TRAFFIC_LOOP.length)
  })

  it('brakes to a stop when the player steps out in front', () => {
    const car = { ...createTrafficCar(0, 0x33524f), x: 2.2, z: -4, yaw: 0, speed: 4.2, waypointIndex: 1 }
    // Player 3m ahead (yaw 0 faces -z, so ahead is smaller z).
    const stopped = run(car, 2, { x: 2.2, z: -7 })
    expect(stopped.speed).toBeLessThan(0.6)
    expect(stopped.z).toBeGreaterThan(-7.2) // stopped before reaching the player
  })

  it('does not brake for a player behind the car', () => {
    const car = { ...createTrafficCar(0, 0x33524f), x: 2.2, z: -4, yaw: 0, speed: 4.2, waypointIndex: 1 }
    const flowing = run(car, 1, { x: 2.2, z: -1 }) // 3m behind
    expect(flowing.speed).toBeGreaterThan(3)
    expect(flowing.z).toBeLessThan(-4)
  })

  it('brakes for a pedestrian ahead and flows past one behind', () => {
    const car = { ...createTrafficCar(0, 0x33524f), x: 2.2, z: -4, yaw: 0, speed: 4.2, waypointIndex: 1 }
    const stopped = run(car, 2, null, [{ x: 2.2, z: -7 }])
    expect(stopped.speed).toBeLessThan(0.6)
    expect(stopped.z).toBeGreaterThan(-7.2)
    const flowing = run(car, 1, null, [{ x: 2.2, z: -1 }])
    expect(flowing.speed).toBeGreaterThan(3)
  })

  it('accelerates back to cruise once the way is clear', () => {
    const held = { ...createTrafficCar(0, 0x33524f), x: 2.2, z: -4, yaw: 0, speed: 0, waypointIndex: 1 }
    const rolling = run(held, 2)
    expect(rolling.speed).toBeGreaterThan(3)
  })
})
