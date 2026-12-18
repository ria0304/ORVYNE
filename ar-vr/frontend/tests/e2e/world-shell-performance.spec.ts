import { expect, test, type Page } from '@playwright/test'
import { getVenueBlueprint } from '../../src/lib/venues3d'
import { localToWorld, siteForDestination } from '../../src/game/world/destinations'

/**
 * Priority 6 performance budget for the current game shell (the older
 * venue/city perf specs target the retired Studio/Batisse routes). Loads the
 * street with the debug overlay on, records live fps/draw calls, cycles into
 * the Museum and back out, and requires the frame stats to stay readable and
 * the JS heap growth to stay bounded. Headless software-GL numbers are a
 * floor, not a GPU claim; physical-device results remain separate.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `shell-perf-${Date.now()}@example.test`
  await page.goto('/?debug')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Perf Tester')
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()

  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(500)
  }
  return pageErrors
}

interface PerfHooks {
  __oryPlayer?: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }; yaw: number }
}

async function readStats(page: Page): Promise<{ fps: number; calls: number }> {
  const fpsText = await page.locator('.ory-fps').textContent()
  const fps = Number.parseInt(fpsText?.match(/(\d+)/)?.[1] ?? '0', 10)
  const debug = await page.locator('.ory-debug-overlay').textContent()
  const calls = Number.parseInt(debug?.match(/calls (\d+)/)?.[1] ?? '0', 10)
  return { fps, calls }
}

const heapMb = (page: Page) => page.evaluate(() => {
  const memory = (globalThis.performance as unknown as { memory?: { usedJSHeapSize: number } }).memory
  return memory ? memory.usedJSHeapSize / (1024 * 1024) : null
})

test('current shell sustains readable frame stats on the street and in a venue cycle', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  await expect.poll(async () => (await readStats(page)).fps, { timeout: 30000 }).toBeGreaterThan(0)
  const street = await readStats(page)
  expect(street.calls).toBeGreaterThan(0)
  const heapBefore = await heapMb(page)

  // Cycle into the Museum through its real door and back out the threshold.
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  const row = page.locator('.ory-codex-item').filter({ hasText: 'ORVYNE Museum' })
  await row.getByRole('button', { name: 'Visit' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to ORVYNE Museum', { timeout: 20000 })
  await page.waitForTimeout(1500)
  // Venue streaming can hitch rAF briefly on entry; require readable stats
  // within a poll window (same pattern as the street leg above).
  await expect.poll(async () => (await readStats(page)).fps, { timeout: 30000 }).toBeGreaterThan(0)
  const inside = await readStats(page)
  expect(inside.calls).toBeGreaterThan(0)

  const site = siteForDestination('orvyne-museum')!
  const blueprint = getVenueBlueprint('orvyne-museum')!
  const exitPoint = localToWorld(site, blueprint.size, { x: 0, z: blueprint.size.depth / 2 - 0.2 })
  await page.evaluate(([x, z]) => {
    const player = (globalThis as unknown as PerfHooks).__oryPlayer!
    player.position.set(x, 0, z)
  }, [exitPoint.x, exitPoint.z])
  // Walk out through the entrance gap on foot (continuous city: exiting is
  // walking, not a teleport-triggered transition) — face east (+x ⇒ yaw
  // -π/2, the Museum fronts the Lane) and hold W through both door gaps
  // until back near the street return spot just east of the facade.
  await page.evaluate(() => {
    ;(globalThis as unknown as PerfHooks).__oryPlayer!.yaw = -Math.PI / 2
  })
  await page.keyboard.down('KeyW')
  await expect.poll(async () => page.evaluate(() => {
    const player = (globalThis as unknown as PerfHooks).__oryPlayer!
    return Math.hypot(player.position.x - -7.0, player.position.z - -16.5)
  }), { timeout: 20000 }).toBeLessThan(2.5)
  await page.keyboard.up('KeyW')

  await page.waitForTimeout(1500)
  await expect.poll(async () => (await readStats(page)).fps, { timeout: 30000 }).toBeGreaterThan(0)

  const heapAfter = await heapMb(page)
  if (heapBefore !== null && heapAfter !== null) {
    expect(heapAfter - heapBefore, 'heap growth across one venue cycle (MB)').toBeLessThan(150)
  }

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
