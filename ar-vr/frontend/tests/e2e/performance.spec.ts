import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { enterWorldWithPlan, sampleWorldStats, waitForWorldStats } from './helpers'

/**
 * Measured performance baseline for the 3D world.
 *
 * The numbers are printed as one JSON line so they can be compared between
 * runs; the assertions are deliberately lenient floors that only catch
 * catastrophic regressions (headless software GL is far slower than a real GPU).
 */

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test('world renders at a usable frame rate and stays bounded in memory', async ({ browser, request }) => {
  test.setTimeout(180000)
  const email = `perf-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string

  const context = await browser.newContext()
  const page = await context.newPage()
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  try {
    const startedAt = Date.now()
    await page.goto('/')
    await enterWorldWithPlan(page, PLAN)
    const worldReadyMs = Date.now() - startedAt

    await waitForWorldStats(page)
    const stats = await sampleWorldStats(page, 5000)
    const sample = { fps: stats.fps, heapBytes: stats.heapBytes }
    const probe = {
      fps: stats.fps,
      frameMs: stats.averageFrameMs,
      p95Ms: stats.p95FrameMs,
      drawCalls: stats.drawCalls,
      heapBytes: stats.heapBytes ?? 0,
    }
    const report = { worldReadyMs, ...sample, probe }
    console.log(`PERFORMANCE ${JSON.stringify(report)}`)
    expect(probe.fps).toBeGreaterThan(0)
    expect(probe.drawCalls).toBeGreaterThan(0)
    expect(worldReadyMs).toBeLessThan(60000)
    expect(sample.fps).toBeGreaterThan(5)
    if (sample.heapBytes !== null) expect(sample.heapBytes).toBeLessThan(1024 * 1024 * 1024)
  } finally {
    await context.close()
  }
})
