import { describe, expect, it } from 'vitest'
import {
  CITY_ROAD_W, cityColliders, createCity, daylightAt, planCity, roundedRectLoop, sampleLoop,
} from './city'

const HALF = CITY_ROAD_W / 2
const LIMIT = 36

describe('planCity', () => {
  const plan = planCity(LIMIT)

  it('is deterministic for a seed and differs across seeds', () => {
    expect(planCity(LIMIT)).toEqual(plan)
    expect(planCity(LIMIT, 7).lots.map(l => l.h)).not.toEqual(plan.lots.map(l => l.h))
  })

  it('builds a populated city with a landmark, a park and no block over the district', () => {
    expect(plan.lots.length).toBeGreaterThan(100)
    expect(plan.lots.filter(l => l.kind === 'landmark')).toHaveLength(1)
    expect(plan.blocks.filter(b => b.kind === 'park')).toHaveLength(1)
    expect(plan.landmark.h).toBeGreaterThan(Math.max(...plan.lots.filter(l => l.kind !== 'landmark').map(l => l.h)))
    expect(plan.blocks.some(b => b.x0 < 0 && b.x1 > 0 && b.z0 < 0 && b.z1 > 0)).toBe(false)
  })

  it('keeps every building outside the district bounds', () => {
    for (const lot of plan.lots) {
      const inside = Math.abs(lot.cx) - lot.w / 2 < LIMIT && Math.abs(lot.cz) - lot.d / 2 < LIMIT
      expect(inside, lot.id).toBe(false)
    }
  })

  it('never places a building on a road', () => {
    for (const lot of plan.lots) {
      for (const line of plan.lines) {
        expect(lot.cx + lot.w / 2 <= line - HALF || lot.cx - lot.w / 2 >= line + HALF, `${lot.id} x vs ${line}`).toBe(true)
        expect(lot.cz + lot.d / 2 <= line - HALF || lot.cz - lot.d / 2 >= line + HALF, `${lot.id} z vs ${line}`).toBe(true)
      }
    }
  })

  it('never overlaps buildings', () => {
    const lots = plan.lots
    for (let i = 0; i < lots.length; i++) {
      for (let j = i + 1; j < lots.length; j++) {
        const a = lots[i], b = lots[j]
        const overlap = Math.abs(a.cx - b.cx) < (a.w + b.w) / 2 && Math.abs(a.cz - b.cz) < (a.d + b.d) / 2
        expect(overlap, `${a.id} / ${b.id}`).toBe(false)
      }
    }
  })

  it('keeps lane dashes out of intersections', () => {
    expect(plan.dashes.length).toBeGreaterThan(100)
    for (const d of plan.dashes) {
      const along = d.yaw === 0 ? d.z : d.x
      expect(plan.lines.some(l => Math.abs(along - l) < HALF + 2.4)).toBe(false)
    }
  })

  it('scales the city outward for larger homes', () => {
    const big = planCity(60)
    expect(big.inner).toBeGreaterThan(plan.inner)
    expect(big.lots.every(l => Math.abs(l.cx) - l.w / 2 >= 60 || Math.abs(l.cz) - l.d / 2 >= 60)).toBe(true)
  })

  it('keeps every car lane on a road, including the corners', () => {
    for (const { loop } of plan.carLoops) {
      for (const p of loop.points) {
        const onRoad = plan.lines.some(l => Math.abs(p.x - l) <= HALF + 0.01) || plan.lines.some(l => Math.abs(p.z - l) <= HALF + 0.01)
        expect(onRoad, `${loop.id} ${p.x.toFixed(1)},${p.z.toFixed(1)}`).toBe(true)
      }
    }
  })

  it('keeps ambient walkers out of buildings', () => {
    for (const { loop } of plan.walkLoops) {
      for (const p of loop.points) {
        const hit = plan.lots.some(l => Math.abs(p.x - l.cx) < l.w / 2 + 0.3 && Math.abs(p.z - l.cz) < l.d / 2 + 0.3)
        expect(hit, `${loop.id} ${p.x.toFixed(1)},${p.z.toFixed(1)}`).toBe(false)
      }
    }
  })
})

describe('loops', () => {
  it('are closed and continuous', () => {
    const loop = roundedRectLoop('t', 40, 8)
    const a = sampleLoop(loop, 0), b = sampleLoop(loop, loop.length)
    expect(Math.hypot(a.x - b.x, a.z - b.z)).toBeLessThan(1e-6)
    let prev = sampleLoop(loop, 0)
    for (let s = 0.5; s < loop.length; s += 0.5) {
      const cur = sampleLoop(loop, s)
      expect(Math.hypot(cur.x - prev.x, cur.z - prev.z)).toBeLessThan(0.75)
      prev = cur
    }
  })

  it('reverses direction', () => {
    const fwd = sampleLoop(roundedRectLoop('f', 40, 8), 5)
    const rev = sampleLoop(roundedRectLoop('r', 40, 8, true), 5)
    expect(Math.cos(fwd.yaw - rev.yaw)).toBeLessThan(0)
  })
})

describe('cityColliders', () => {
  it('gives each building one capsule that covers its footprint centre line', () => {
    const plan = planCity(LIMIT)
    const colliders = cityColliders(plan)
    expect(colliders).toHaveLength(plan.lots.length)
    colliders.forEach((c, i) => {
      const lot = plan.lots[i]
      expect(c.r).toBeCloseTo(Math.min(lot.w, lot.d) / 2, 6)
      expect((c.ax + c.bx) / 2).toBeCloseTo(lot.cx, 6)
      expect((c.az + c.bz) / 2).toBeCloseTo(lot.cz, 6)
    })
  })
})

describe('createCity ambient simulation', () => {
  it('builds without a DOM and reports honest stats', () => {
    const city = createCity(LIMIT)
    expect(city.stats.buildings).toBe(city.plan.lots.length)
    expect(city.stats.cars).toBeGreaterThan(10)
    expect(city.stats.pedestrians).toBeGreaterThan(10)
    expect(city.colliders).toHaveLength(city.plan.lots.length + city.venues.length * 5) // lots plus street-shop walls
    city.dispose()
  })

  it('keeps headway between cars on the same lane over two simulated minutes', () => {
    const city = createCity(LIMIT)
    const cars = city.group.children.filter(o => o.name === 'ambient-car')
    for (let step = 0; step < 1200; step++) {
      city.update({ timeOfDay: 0.5, weather: 'clear', season: 'summer', dt: 0.1, elapsed: step * 0.1 })
    }
    for (let i = 0; i < cars.length; i++) {
      for (let j = i + 1; j < cars.length; j++) {
        const d = cars[i].position.distanceTo(cars[j].position)
        expect(Number.isFinite(d)).toBe(true)
        expect(d, `car ${i} / ${j}`).toBeGreaterThan(1.5)
      }
    }
    city.dispose()
  })

  it('stops a car that has the player directly in front of it', () => {
    const city = createCity(LIMIT)
    const plan = city.plan
    const { loop } = plan.carLoops[0]
    const first = city.group.children.find(o => o.name === 'ambient-car')!
    city.update({ timeOfDay: 0.5, weather: 'clear', season: 'summer', dt: 0.1, elapsed: 0 })
    const start = first.position.clone()
    const ahead = sampleLoop(loop, 0 + 5.5)
    for (let step = 1; step <= 40; step++) {
      city.update({ timeOfDay: 0.5, weather: 'clear', season: 'summer', dt: 0.1, elapsed: step * 0.1, player: { x: ahead.x, z: ahead.z } })
    }
    expect(first.position.distanceTo(start)).toBeLessThan(1.2)
    city.dispose()
  })

  it('animates walkers and keeps positions finite', () => {
    const city = createCity(LIMIT)
    const walkers = city.group.children.filter(o => o.name === 'ambient-pedestrian')
    const before = walkers.map(w => w.position.clone())
    for (let step = 0; step < 100; step++) city.update({ timeOfDay: 0.1, weather: 'rain', season: 'autumn', dt: 0.1, elapsed: step * 0.1 })
    walkers.forEach((w, i) => {
      expect(Number.isFinite(w.position.x + w.position.z)).toBe(true)
      expect(w.position.distanceTo(before[i])).toBeGreaterThan(5)
    })
    city.dispose()
  })
})

describe('daylightAt', () => {
  it('is bright at noon, dark at midnight and periodic', () => {
    expect(daylightAt(0.5)).toBe(1)
    expect(daylightAt(0)).toBe(0)
    expect(daylightAt(1.5)).toBeCloseTo(daylightAt(0.5), 9)
  })
})

describe('ambient car colliders', () => {
  it('start on the road network, not at the origin, and track their cars', () => {
    const city = createCity(LIMIT)
    const cars = city.group.children.filter(o => o.name === 'ambient-car')
    expect(city.carColliders).toHaveLength(cars.length)
    for (const c of city.carColliders) expect(Math.hypot((c.ax + c.bx) / 2, (c.az + c.bz) / 2)).toBeGreaterThan(LIMIT)
    for (let step = 0; step < 50; step++) city.update({ timeOfDay: 0.5, weather: 'clear', season: 'spring', dt: 0.1, elapsed: step * 0.1 })
    city.carColliders.forEach((c, i) => {
      expect((c.ax + c.bx) / 2).toBeCloseTo(cars[i].position.x, 6)
      expect((c.az + c.bz) / 2).toBeCloseTo(cars[i].position.z, 6)
      expect(c.kind).toBe('vehicle')
    })
    city.dispose()
  })
})

describe('ambient pedestrian reactions in the city', () => {
  const frame = (city: ReturnType<typeof createCity>, step: number, extra: Record<string, unknown> = {}) =>
    city.update({ timeOfDay: 0.5, weather: 'clear', season: 'spring', dt: 0.1, elapsed: step * 0.1, ...extra })

  it('greets a player who stands beside a walker, then moves on after the cooldown', () => {
    const city = createCity(LIMIT)
    frame(city, 0)
    const target = city.inspectWalkers()[0]
    const player = { x: target.x, z: target.z + 1.2 }
    for (let step = 1; step <= 30; step++) frame(city, step, { player })
    const greeting = city.inspectWalkers().filter(w => w.mood === 'greeting')
    expect(greeting.length).toBeGreaterThan(0)
    expect(greeting.every(w => w.speedScale < 0.2)).toBe(true)
    for (let step = 31; step <= 400; step++) frame(city, step, { player: { x: 999, z: 999 } })
    expect(city.inspectWalkers().every(w => w.mood === 'walking')).toBe(true)
    city.dispose()
  })

  it('leaves everyone walking when no player is supplied', () => {
    const city = createCity(LIMIT)
    for (let step = 0; step < 100; step++) frame(city, step)
    expect(city.inspectWalkers().every(w => w.mood === 'walking')).toBe(true)
    city.dispose()
  })

  it('sends half the crowd indoors at night and brings them back by day', () => {
    const city = createCity(LIMIT)
    city.update({ timeOfDay: 0, weather: 'clear', season: 'spring', dt: 0.1, elapsed: 0 })
    const night = city.inspectWalkers().filter(w => w.visible).length
    city.update({ timeOfDay: 0.5, weather: 'clear', season: 'spring', dt: 0.1, elapsed: 0.1 })
    const day = city.inspectWalkers().filter(w => w.visible).length
    expect(day).toBe(city.stats.pedestrians)
    expect(night).toBeLessThan(day)
    expect(night).toBeGreaterThanOrEqual(Math.floor(day / 2))
    city.dispose()
  })
})
