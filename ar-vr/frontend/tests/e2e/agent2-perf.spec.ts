import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/** Agent 2 (A5): constrained-device simulation + multi-client load.
 *  Headless software GL is far slower than a real GPU; fps floors here are
 *  catastrophic-regression checks (same approach as existing perf specs),
 *  while draw calls/heap are bounded by the low-end budget. */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function register(request: APIRequestContext): Promise<string> {
  const email = `a2perf-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1', full_name: 'A2 Perf' } })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token
}

async function sampleWorld(page: Page): Promise<{ fps: number; drawCalls: number; geometries: number; textures: number; heapBytes: number | null }> {
  return page.evaluate(async () => {
    const g = globalThis as any
    const stats = () => (typeof g.__oryPerfStats === 'function' ? g.__oryPerfStats() : { calls: 0, geometries: 0, textures: 0 })
    let frames = 0
    const start = performance.now()
    await new Promise<void>(resolve => {
      const step = () => {
        frames++
        if (performance.now() - start >= 4000) resolve()
        else requestAnimationFrame(step)
      }
      requestAnimationFrame(step)
    })
    const mem = (performance as any).memory
    const s = stats()
    return {
      fps: frames / ((performance.now() - start) / 1000),
      drawCalls: s.calls ?? 0,
      geometries: s.geometries ?? 0,
      textures: s.textures ?? 0,
      heapBytes: mem ? mem.usedJSHeapSize : null,
    }
  })
}

test.describe.configure({ timeout: 240_000 })

test('low-end preset under 4x CPU throttle + mobile touch viewport stays bounded', async ({ browser, request }) => {
  test.setTimeout(240_000)
  const token = await register(request)
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36',
  })
  const cdp = await context.newCDPSession((await context.pages())[0] ?? await context.newPage())
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 })
  const page = context.pages()[0]
  await page.addInitScript((value: string) => {
    localStorage.setItem('orvyne_token', value)
    localStorage.setItem('ory-quality-tier', 'low')
  }, token)
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await page.goto('/')
  await enterWorld(page)
  const sample = await sampleWorld(page)
  console.log(`A2_PERF ${JSON.stringify(sample)}`)
  expect(sample.fps).toBeGreaterThan(3) // headless+throttled floor; real-device budget checked manually (see AGENT2_STATE)
  expect(sample.drawCalls).toBeGreaterThan(0)
  expect(sample.drawCalls).toBeLessThan(4000)
  if (sample.heapBytes !== null) expect(sample.heapBytes).toBeLessThan(1024 * 1024 * 1024)
  // touch smoke: tap toggles nothing fatal; touchstart on canvas must not error
  await page.touchscreen.tap(195, 400)
  await page.waitForTimeout(800)
  expect(errors).toEqual([])
  await context.close()
})

test('multi-client load: 10 simulated API clients + 2 watching browsers', async ({ browser, request }) => {
  test.setTimeout(240_000)
  const tokens: string[] = []
  for (let i = 0; i < 10; i++) tokens.push(await register(request))
  const started = Date.now()
  const results = await Promise.all(tokens.map(async token => {
    const t0 = Date.now()
    const r = await request.get(`${GATEWAY}/api/npc-depth/personas`, { headers: { Authorization: `Bearer ${token}` } })
    return { status: r.status(), latency: Date.now() - t0 }
  }))
  for (const r of results) expect(r.status).toBe(200)
  const latencies = results.map(r => r.latency).sort((a, b) => a - b)
  const p95 = latencies[Math.min(latencies.length - 1, Math.floor(latencies.length * 0.95))]
  console.log(`A2_LOAD clients=10 p95Ms=${p95} totalMs=${Date.now() - started}`)
  expect(p95).toBeLessThan(5000)
  // two watching browsers render the world simultaneously without page errors
  const contexts = []
  const pages: Page[] = []
  for (const token of tokens.slice(0, 2)) {
    const ctx = await browser.newContext()
    contexts.push(ctx)
    const page = await ctx.newPage()
    pages.push(page)
    await openSignedIn(page, token)
    await enterWorld(page)
  }
  for (const page of pages) {
    const sample = await sampleWorld(page)
    console.log(`A2_WATCHER ${JSON.stringify(sample)}`)
    expect(sample.fps).toBeGreaterThan(2)
    expect(sample.drawCalls).toBeGreaterThan(0)
  }
  for (const ctx of contexts) await ctx.close()
})
