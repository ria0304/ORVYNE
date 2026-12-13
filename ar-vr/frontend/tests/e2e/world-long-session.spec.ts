import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import {
  DEFAULT_SESSION_TREND_OPTIONS,
  analyseWorldSessionTrend,
  formatWorldSessionTrend,
  type WorldPerfSample,
} from '../../src/lib/worldPerformance'

/**
 * Long-session trend harness.
 *
 * The budget harness answers "was every sample inside the limits?". This one
 * answers the slower question - "is the world getting worse over time?" - by
 * comparing the first and second halves of a longer walk and fitting a heap
 * slope. Headless software GL is noisy, so the thresholds are a
 * catastrophic-regression floor, not a hardware claim.
 */

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

const CI_TREND_OPTIONS = {
  ...DEFAULT_SESSION_TREND_OPTIONS,
  minSamples: 8,
  maxFpsDriftPct: 80,
  maxDrawCallDriftPct: 200,
  maxHeapBytesPerMinute: 1024 * 1024 * 1024,
}

test('a sustained city walk does not degrade or leak', async ({ browser, request }) => {
  test.setTimeout(240000)
  const email = `world-long-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string
  const context = await browser.newContext()
  const page = await context.newPage()
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  try {
    await page.goto('/batisse')
    await page.getByLabel('Floor plan file').setInputFiles(PLAN)
    const scale = page.getByRole('group', { name: 'Set plan scale' })
    await expect(scale).toBeVisible({ timeout: 30000 })
    await scale.getByLabel(/longest wall/).fill('10')
    await scale.getByRole('button', { name: 'Set scale' }).click()
    await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
    const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
    if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
    await page.getByRole('button', { name: 'Walk inside' }).click()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()

    await expect.poll(
      () => page.evaluate(() => Boolean((window as unknown as { __ORVYNE_WORLD_STATS__?: unknown }).__ORVYNE_WORLD_STATS__)),
      { timeout: 30000 },
    ).toBe(true)

    const guide = page.locator('#city-guide-destination')
    if (await guide.count()) {
      const options = await guide.locator('option').evaluateAll(items => items.map(item => (item as HTMLOptionElement).value))
      if (options.length > 1) await guide.selectOption(options[1])
    }

    const samples: WorldPerfSample[] = []
    const startedAt = Date.now()
    await page.keyboard.down('KeyW')
    while (Date.now() - startedAt < 24000) {
      const raw = await page.evaluate(() => {
        const stats = (window as unknown as { __ORVYNE_WORLD_STATS__?: {
          fps?: number; averageFrameMs?: number; p95FrameMs?: number; heapBytes?: number | null
          counters?: { drawCalls?: number } | null
        } }).__ORVYNE_WORLD_STATS__
        if (!stats) return null
        return {
          fps: stats.fps ?? 0,
          averageFrameMs: stats.averageFrameMs ?? 0,
          p95FrameMs: stats.p95FrameMs ?? 0,
          drawCalls: stats.counters?.drawCalls ?? 0,
          heapBytes: typeof stats.heapBytes === 'number' ? stats.heapBytes : null,
        }
      })
      if (raw) samples.push({ atMs: Date.now() - startedAt, ...raw })
      await page.waitForTimeout(500)
    }
    await page.keyboard.up('KeyW')

    const trend = analyseWorldSessionTrend(samples, CI_TREND_OPTIONS)
    console.log(`WORLD_SESSION_TREND ${formatWorldSessionTrend(trend)}`)
    console.log(`WORLD_SESSION_TREND_JSON ${JSON.stringify(trend)}`)

    expect(trend.verdict).not.toBe('insufficient')
    expect(trend.samples).toBeGreaterThanOrEqual(CI_TREND_OPTIONS.minSamples)
    expect(trend.leakSuspected, formatWorldSessionTrend(trend)).toBe(false)
    expect(trend.verdict, formatWorldSessionTrend(trend)).toBe('stable')
    expect(pageErrors).toEqual([])
  } finally {
    await context.close()
  }
})
