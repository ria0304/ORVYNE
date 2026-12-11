import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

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
    const worldReadyMs = Date.now() - startedAt

    const sample = await page.evaluate(async () => {
      let frames = 0
      const start = performance.now()
      await new Promise<void>(resolve => {
        const step = () => {
          frames += 1
          if (performance.now() - start >= 5000) resolve()
          else requestAnimationFrame(step)
        }
        requestAnimationFrame(step)
      })
      const seconds = (performance.now() - start) / 1000
      const memory = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory
      return {
        fps: frames / seconds,
        heapBytes: memory ? memory.usedJSHeapSize : null,
      }
    })

    const probeNode = page.locator('[data-testid="world-performance"]')
    await expect.poll(async () => probeNode.getAttribute('data-fps'), { timeout: 30000 }).not.toBeNull()
    const probe = await probeNode.evaluate(node => ({
      text: node.textContent ?? '',
      fps: Number((node as HTMLElement).dataset.fps ?? 0),
      frameMs: Number((node as HTMLElement).dataset.frameMs ?? 0),
      p95Ms: Number((node as HTMLElement).dataset.p95Ms ?? 0),
      drawCalls: Number((node as HTMLElement).dataset.drawCalls ?? 0),
      heapBytes: Number((node as HTMLElement).dataset.heapBytes || 0),
    }))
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
