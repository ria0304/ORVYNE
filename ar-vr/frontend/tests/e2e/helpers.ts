import { expect, type Page } from '@playwright/test'

/**
 * Shared entry helpers for the current game shell.
 *
 * The shell's signed-in flow is: title screen → Continue (saved avatar →
 * arrival card; no saved avatar yet → avatar creator) → "Enter ORVYNE"
 * → arrival card → "Step inside" → living world. Specs that seed an API
 * token use this instead of the pre-redesign `/batisse` wizard entry
 * ('Walk inside'), which no longer exists.
 */
/**
 * Seed the gateway session cookie for this browser context (no navigation).
 *
 * Browser sessions live in the gateway's httpOnly cookie; the legacy
 * localStorage token is no longer sent by api.ts. The cookie value is the
 * access JWT.
 */
export async function seedSessionCookie(page: Page, token: string): Promise<void> {
  const gateway = new URL(process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001')
  await page.context().addCookies([{
    name: process.env.ORVYNE_AUTH_COOKIE_NAME || 'orvyne_session',
    value: token,
    domain: gateway.hostname,
    path: '/',
    httpOnly: true,
    sameSite: 'Lax',
  }])
}

export async function openSignedIn(page: Page, token: string): Promise<void> {
  await seedSessionCookie(page, token)
  await page.goto('/')
}

export interface UiRegistration {
  email: string
  pageErrors: string[]
}

/**
 * Submit the create-account form and wait for the title screen.
 *
 * Waits on what the UI actually depends on instead of an arbitrary
 * "20 s should be enough" expect: the POST /api/auth/register response, then
 * hydration finishing (the loading overlay clearing), then the title. Cold
 * WYA/TryOn links can legitimately take longer; when they do, the failure
 * names the HTTP status, the form error and any page errors instead of a
 * bare "button not visible".
 */
export async function submitRegistrationAndWaitForTitle(page: Page, pageErrors: string[] = []): Promise<void> {
  const registerResponse = page.waitForResponse(
    response => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/auth/register',
    { timeout: 60000 },
  ).catch(() => null)
  await page.getByRole('button', { name: 'Create account' }).click()

  const response = await registerResponse
  if (!response) {
    const formError = await page.locator('.ory-error').textContent().catch(() => null)
    throw new Error(
      `Registration never reached the gateway. Form error: ${formError ?? 'none'}. ` +
      `Page errors: ${pageErrors.join(' | ') || 'none'}`,
    )
  }
  if (!response.ok()) {
    const body = await response.text().catch(() => '')
    throw new Error(`Registration failed with ${response.status()}: ${body}`)
  }

  // The title renders underneath the hydration overlay, so wait for the
  // overlay to clear before asserting the title: that is the real condition.
  await expect(page.locator('.ory-loading')).toHaveCount(0, { timeout: 60000 })
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 60000 })
}

/**
 * Create an account through the sign-in UI and wait for the title screen.
 *
 * This waits on what the UI actually depends on instead of an arbitrary
 * "20 s should be enough" expect: the POST /api/auth/register response, then
 * hydration finishing (the loading overlay clearing), then the title.
 * Cold WYA/TryOn links can legitimately take longer than 20 s; when they do,
 * the failure names the HTTP status, the form error and any page errors
 * instead of a bare "button not visible".
 */
export async function registerThroughUi(
  page: Page,
  name: string,
  options: { email?: string; password?: string } = {},
): Promise<UiRegistration> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = options.email ?? `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const password = options.password ?? 'lane-password-1'

  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Password').fill(password)

  await submitRegistrationAndWaitForTitle(page, pageErrors)
  return { email, pageErrors }
}

export async function enterWorld(page: Page): Promise<void> {
  const titleReady = page.getByRole('button', { name: 'New Game' })
  await expect(titleReady).toBeVisible({ timeout: 30000 })
  const continueBtn = page.getByRole('button', { name: /^Continue/ })
  if (await continueBtn.isEnabled().catch(() => false)) {
    await continueBtn.click()
  } else {
    await titleReady.click()
  }
  // Avatar creator (fresh account) or arrival card (saved avatar) follows.
  const enterBtn = page.getByRole('button', { name: 'Enter ORVYNE' })
  const stepBtn = page.getByRole('button', { name: 'Step inside' })
  await expect.poll(async () => {
    if (await enterBtn.isVisible().catch(() => false)) return 'enter'
    if (await stepBtn.isVisible().catch(() => false)) return 'step'
    return 'wait'
  }, { timeout: 30000 }).not.toBe('wait')
  if (await enterBtn.isVisible().catch(() => false)) {
    await enterBtn.click()
  }
  await expect(stepBtn).toBeVisible({ timeout: 30000 })
  await stepBtn.click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(500)
  }
}

/**
 * Enter the world, then generate the home from a floor-plan image through
 * the Home Build drawer (BATISSE upload → draft → Save home). This is the
 * current-shell equivalent of the pre-redesign /batisse wizard preamble
 * several specs share. Subsequent entries in the same spec should use
 * plain enterWorld(): the saved build persists.
 */
export async function enterWorldWithPlan(page: Page, planPath: string): Promise<void> {
  await enterWorld(page)
  await page.getByRole('button', { name: 'Home Build' }).click()
  await page.getByLabel('Upload floor plan').setInputFiles(planPath)
  await expect(page.getByRole('status').filter({ hasText: 'Plan applied' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Home saved|saved' })).toBeVisible({ timeout: 30000 }).catch(() => undefined)
  await page.locator('.ory-drawer header button[aria-label="Close"]').click().catch(() => undefined)
  await page.waitForTimeout(400)
}

/**
 * Stand beside the parked Lane cruiser until the HUD prompt resolves to
 * "Drive the car". Scheduled Lane neighbours regularly walk within talk
 * range of any fixed spot near the car and nearest-prompt-wins then shows
 * "Talk to …" instead, so circle the car's actual rig position (8 angles,
 * inside the car interact radius) until the car prompt is the one shown.
 * Returns the prompt locator (already containing "Drive the car").
 */
export async function standByCarUntilPrompt(page: Page) {
  const prompt = page.locator('.ory-interact')
  await expect.poll(async () => page.evaluate(async () => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { x: number; z: number; set: (x: number, y: number, z: number) => void }; yaw: number }
      __oryScene?: { getObjectByName: (name: string) => { position: { x: number; z: number } } | undefined }
    }
    const car = win.__oryScene?.getObjectByName('player-car')
    if (!car) return 'no-car'
    const attempt = ((globalThis as any).__carAttempt = ((globalThis as any).__carAttempt ?? 0) + 1)
    const angle = (attempt % 8) * (Math.PI / 4)
    win.__oryPlayer.position.set(car.position.x + Math.cos(angle) * 2.6, 0, car.position.z + Math.sin(angle) * 2.6)
    win.__oryPlayer.yaw = 0
    await new Promise<void>(resolve => {
      let frames = 0
      const tick = () => (++frames >= 2 ? resolve() : requestAnimationFrame(tick))
      requestAnimationFrame(tick)
    })
    return document.querySelector('.ory-interact')?.textContent ?? null
  }), { timeout: 30000 }).toContain('Drive the car')
  return prompt
}

export interface WorldStatsSample {
  fps: number
  averageFrameMs: number
  p95FrameMs: number
  drawCalls: number
  heapBytes: number | null
}

/** Poll until the renderer stats hook reports a live frame. */
export async function waitForWorldStats(page: Page): Promise<void> {
  await expect.poll(() => page.evaluate(() => {
    const stats = (globalThis as unknown as { __oryPerfStats?: () => { calls: number } }).__oryPerfStats?.()
    return stats ? stats.calls : 0
  }), { timeout: 30000 }).toBeGreaterThan(0)
}

/**
 * Measure live frame stats over a short in-page window: fps/avg/p95 from rAF
 * timestamps, draw calls from the renderer stats hook, heap from
 * performance.memory when available. Current-shell replacement for the
 * retired world-performance probe element.
 */
export async function sampleWorldStats(page: Page, windowMs = 1000): Promise<WorldStatsSample> {
  return page.evaluate(async (ms) => {
    const g = globalThis as unknown as {
      __oryPerfStats?: () => { calls: number }
      performance: Performance & { memory?: { usedJSHeapSize: number } }
    }
    const stamps: number[] = []
    await new Promise<void>(resolve => {
      const step = (t: number) => {
        stamps.push(t)
        if (t - stamps[0] >= ms) resolve()
        else requestAnimationFrame(step)
      }
      requestAnimationFrame(step)
    })
    const diffs = stamps.slice(1).map((t, i) => t - stamps[i]).filter(v => v > 0)
    const sorted = [...diffs].sort((a, b) => a - b)
    const p95 = sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] : 0
    const duration = stamps.length > 1 ? stamps[stamps.length - 1] - stamps[0] : 0
    return {
      fps: duration > 0 ? Math.round(((stamps.length - 1) / duration) * 1000 * 100) / 100 : 0,
      averageFrameMs: diffs.length ? Math.round((diffs.reduce((a, b) => a + b, 0) / diffs.length) * 100) / 100 : 0,
      p95FrameMs: Math.round(p95 * 100) / 100,
      drawCalls: g.__oryPerfStats?.().calls ?? 0,
      heapBytes: g.performance.memory ? g.performance.memory.usedJSHeapSize : null,
    }
  }, windowMs)
}
