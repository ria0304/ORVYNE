import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { enterWorldWithPlan, sampleWorldStats, waitForWorldStats } from './helpers'
import {
  DEFAULT_WORLD_BUDGET,
  evaluateWorldPerformance,
  formatWorldPerformance,
  summariseWorldPerformance,
  type WorldPerfSample,
} from '../../src/lib/worldPerformance'

/**
 * Whole-world performance harness.
 *
 * Unlike the venue baseline (one scene) this loads the entire world - home,
 * district, mall, the 24-destination city network, NPCs and streaming - then
 * samples the live frame stats over a sustained session while the player walks
 * with a city route guide active. It applies the same budget evaluator used by
 * the unit tests, so the rules are not duplicated here.
 *
 * Headless software GL is far slower than a real GPU, so the budget below is a
 * catastrophic-regression floor, not a hardware claim.
 */

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

const CI_BUDGET = {
  ...DEFAULT_WORLD_BUDGET,
  minFps: 5,
  maxP95FrameMs: 250,
  maxDrawCalls: 4000,
  maxHeapBytes: 1024 * 1024 * 1024,
  maxHeapGrowthBytes: 256 * 1024 * 1024,
}

test('whole city sustains a frame rate and bounded memory', async ({ browser, request }) => {
  test.setTimeout(240000)
  const email = `world-perf-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string
  const context = await browser.newContext()
  const page = await context.newPage()
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  try {
    await page.goto('/')
    await enterWorldWithPlan(page, PLAN)

    // The whole city scene is mounted with the home, so its draw calls are live here.
    await waitForWorldStats(page)

    // Drive the new city route guide so the session exercises streaming/LOD, not a static frame.
    const guide = page.locator('#city-guide-destination')
    if (await guide.count()) {
      const options = await guide.locator('option').evaluateAll(items => items.map(item => (item as HTMLOptionElement).value))
      if (options.length > 1) {
        await guide.selectOption(options[1])
        await expect(page.getByRole('status').filter({ hasText: /m ·|Plotting route/ }).first()).toBeVisible({ timeout: 15000 }).catch(() => undefined)
      }
    }

    const samples: WorldPerfSample[] = []
    const startedAt = Date.now()
    await page.keyboard.down('KeyW')
    while (Date.now() - startedAt < 12000) {
      const raw = await sampleWorldStats(page, 500)
      if (raw) samples.push({ atMs: Date.now() - startedAt, ...raw })
      await page.waitForTimeout(400)
    }
    await page.keyboard.up('KeyW')

    const summary = summariseWorldPerformance(samples)
    expect(summary).not.toBeNull()
    expect(summary!.samples).toBeGreaterThan(5)
    expect(summary!.maxDrawCalls).toBeGreaterThan(0)

    const evaluation = evaluateWorldPerformance(summary!, CI_BUDGET)
    console.log(`WORLD_PERFORMANCE ${formatWorldPerformance(evaluation)}`)
    console.log(`WORLD_PERFORMANCE_JSON ${JSON.stringify({ summary: evaluation.summary, violations: evaluation.violations })}`)
    expect(pageErrors).toEqual([])
    expect(evaluation.ok, formatWorldPerformance(evaluation)).toBe(true)
  } finally {
    await context.close()
  }
})
