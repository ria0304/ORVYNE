import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import {
  DEFAULT_WORLD_BUDGET,
  evaluateWorldPerformance,
  formatWorldPerformance,
  summariseWorldPerformance,
} from '../../src/lib/worldPerformance'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const password = 'correct-horse-1'

// Headless software GL with three clients: a catastrophic-regression floor.
const MULTIPLAYER_BUDGET = {
  ...DEFAULT_WORLD_BUDGET,
  minFps: 5,
  maxP95FrameMs: 250,
  maxDrawCalls: 4000,
  maxHeapBytes: 1024 * 1024 * 1024,
  maxHeapGrowthBytes: 256 * 1024 * 1024,
}

// Each client lives in its own window; without these flags Chromium throttles
// requestAnimationFrame in the non-focused windows, so their frame stats freeze.
test.use({
  launchOptions: {
    args: [
      '--enable-gpu', '--use-angle=gl',
      '--disable-background-timer-throttling',
      '--disable-backgrounding-occluded-windows',
      '--disable-renderer-backgrounding',
    ],
  },
})

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `world-load-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token as string
}

async function openWorld(page: Page, token: string): Promise<void> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/batisse')
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 60000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.locator('[data-testid="world-performance"]')).toHaveAttribute('data-fps', /\d+/, { timeout: 60000 })
}

async function moveAround(page: Page, ms: number): Promise<void> {
  const canvas = page.locator('canvas').first()
  await canvas.click({ position: { x: 200, y: 160 } }).catch(() => undefined)
  await page.keyboard.down('w')
  await page.waitForTimeout(ms / 2)
  await page.keyboard.up('w')
  await page.keyboard.down('s')
  await page.waitForTimeout(ms / 2)
  await page.keyboard.up('s')
}

async function worldStats(page: Page) {
  const node = page.locator('[data-testid="world-performance"]')
  const dataset = await node.evaluate((element: HTMLElement) => ({ ...element.dataset }))
  return {
    fps: Number(dataset.fps ?? 0),
    frameMs: Number(dataset.frameMs ?? 0),
    p95Ms: Number(dataset.p95Ms ?? 0),
    drawCalls: Number(dataset.drawCalls ?? 0),
    heapBytes: Number(dataset.heapBytes ?? 0),
  }
}

test('three clients explore the whole world concurrently with live frame stats', async ({ browser, request }) => {
  test.setTimeout(240000)
  const tokens = await Promise.all([
    register(request, 'World Alice'),
    register(request, 'World Bob'),
    register(request, 'World Cara'),
  ])
  const contexts = await Promise.all(tokens.map(() => browser.newContext()))
  const pages = await Promise.all(contexts.map(context => context.newPage()))
  try {
    for (let index = 0; index < pages.length; index += 1) {
      await pages[index].bringToFront()
      await openWorld(pages[index], tokens[index])
    }
    await Promise.all(pages.map(page => moveAround(page, 8000)))
    const samples = await Promise.all(pages.map(worldStats))
    for (const stats of samples) {
      expect(stats.fps).toBeGreaterThan(0)
      expect(stats.frameMs).toBeGreaterThan(0)
      expect(stats.p95Ms).toBeGreaterThanOrEqual(stats.frameMs)
      expect(stats.drawCalls).toBeGreaterThan(0)
      const summary = summariseWorldPerformance([{
        atMs: 0,
        fps: stats.fps,
        averageFrameMs: stats.frameMs,
        p95FrameMs: stats.p95Ms,
        drawCalls: stats.drawCalls,
        heapBytes: stats.heapBytes || null,
      }])
      expect(summary).not.toBeNull()
      const evaluation = evaluateWorldPerformance(summary!, MULTIPLAYER_BUDGET)
      console.log(`WORLD_MULTIPLAYER ${formatWorldPerformance(evaluation)}`)
      expect(evaluation.ok, formatWorldPerformance(evaluation)).toBe(true)
    }
    // Surfaced in the test log as the whole-world multiplayer baseline.
    console.log('whole-world multiplayer frame samples:', samples)
  } finally {
    await Promise.all(contexts.map(context => context.close()))
  }
})
