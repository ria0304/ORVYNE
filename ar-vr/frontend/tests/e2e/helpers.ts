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
export async function openSignedIn(page: Page, token: string): Promise<void> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/')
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
