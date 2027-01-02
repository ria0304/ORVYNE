import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorldWithPlan, sampleWorldStats } from './helpers'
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
  await page.goto('/')
  await enterWorldWithPlan(page, PLAN)
  const stats = await sampleWorldStats(page, 1000)
  expect(stats.fps).toBeGreaterThan(0)
  expect(stats.drawCalls).toBeGreaterThan(0)
}

async function moveAround(page: Page, ms: number): Promise<void> {
  const canvas = page.locator('canvas').first()
  // Best-effort focus click only: HUD overlays can cover the canvas, and an
  // unbounded click waits for actionability until the whole test times out.
  await canvas.click({ position: { x: 200, y: 160 }, timeout: 3000 }).catch(() => undefined)
  await page.keyboard.down('w')
  await page.waitForTimeout(ms / 2)
  await page.keyboard.up('w')
  await page.keyboard.down('s')
  await page.waitForTimeout(ms / 2)
  await page.keyboard.up('s')
}

async function worldStats(page: Page) {
  const stats = await sampleWorldStats(page, 1000)
  return {
    fps: stats.fps,
    frameMs: stats.averageFrameMs,
    p95Ms: stats.p95FrameMs,
    drawCalls: stats.drawCalls,
    heapBytes: stats.heapBytes ?? 0,
  }
}

test('three clients explore the whole world concurrently with live frame stats', async ({ browser, request }) => {
  // Three sequential plan uploads + full world builds in software GL exceed
  // a 240 s budget on slower CI machines; the perf assertions inside are the
  // actual gate, this is only the wall-clock ceiling for setup.
  test.setTimeout(600000)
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
