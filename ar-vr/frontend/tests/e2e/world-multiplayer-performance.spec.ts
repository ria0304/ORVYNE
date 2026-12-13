import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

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
  await expect(page.getByRole('status', { name: 'World performance' })).toHaveAttribute('data-fps', /\d+/, { timeout: 60000 })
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
  const node = page.getByRole('status', { name: 'World performance' })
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
    await Promise.all(pages.map((page, index) => openWorld(page, tokens[index])))
    await Promise.all(pages.map(page => moveAround(page, 8000)))
    const samples = await Promise.all(pages.map(worldStats))
    for (const stats of samples) {
      expect(stats.fps).toBeGreaterThan(0)
      expect(stats.frameMs).toBeGreaterThan(0)
      expect(stats.p95Ms).toBeGreaterThanOrEqual(stats.frameMs)
      expect(stats.drawCalls).toBeGreaterThan(0)
    }
    // Surfaced in the test log as the whole-world multiplayer baseline.
    console.log('whole-world multiplayer frame samples:', samples)
  } finally {
    await Promise.all(contexts.map(context => context.close()))
  }
})
