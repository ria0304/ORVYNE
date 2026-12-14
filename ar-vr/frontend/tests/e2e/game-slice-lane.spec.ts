import { expect, test, type Page } from '@playwright/test'
import {
  DAY_LENGTH_SECONDS, START_ELAPSED_SECONDS, clockState, weatherForDay,
} from '../../src/game/world/laneClock'

/**
 * Pack 1 living-Lane browser coverage.
 *
 * Test 1 (smoke): register -> title -> avatar -> arrive -> play; canvas
 * mounts, HUD clock ticks in, fps readout leaves its placeholder.
 * Test 2 (limitation fix): uses the dev-only `__orySeekLane` hook to reach
 * a rainy night instantly (instead of waiting minutes of real time) and
 * the `__oryPlayer` hook to stand next to Mara for a real
 * prompt -> E key -> speech interaction. Needs the dev server (the
 * playwright config's webServer) and the gateway on :8001; downstream
 * services may be down — the slice uses gateway endpoints only.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `lane-pack1-${Date.now()}@example.test`
  await page.goto('/?debug=1')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Lane Tester')
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()

  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()

  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  return pageErrors
}

test('living lane: register, enter the world, clock and canvas are alive', async ({ page }) => {
  const pageErrors = await enterWorld(page)

  await expect(page.locator('.ory-clock')).toContainText(/\d{2}:\d{2}/, { timeout: 30000 })
  await expect(page.locator('.ory-fps')).not.toHaveText('— fps', { timeout: 30000 })

  // Walk a little; movement must not throw. (No canvas click: HUD
  // overlays legitimately intercept pointer events over the canvas,
  // and WorldCanvas listens for keys on window.)
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1200)
  await page.keyboard.up('KeyW')

  await page.screenshot({ path: '/tmp/opencode/orvyne-lane-smoke.png' })
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('living lane: NPC talk prompt and rainy-night clock via dev seek', async ({ page }) => {
  const pageErrors = await enterWorld(page)

  // The seek hook exists only against the dev server.
  const hasSeek = await page.evaluate(
    () => typeof (globalThis as unknown as { __orySeekLane?: unknown }).__orySeekLane === 'function',
  )
  expect(hasSeek).toBe(true)
  const seek = (seconds: number) => page.evaluate(
    value => (globalThis as unknown as { __orySeekLane: (s: number) => void }).__orySeekLane(value),
    seconds,
  )

  // --- NPC talk: 10:00 world time puts Mara at the café (07-15 segment).
  // Loop elapsed for day-0 10:00 = 10h * 10s/h - START offset.
  await seek(10 * 10 - START_ELAPSED_SECONDS)
  await expect(page.locator('.ory-clock')).toContainText('10:', { timeout: 15000 })

  // Stand just west of Mara's café spot (6.9, -12) using the player hook.
  await page.evaluate(() => {
    const player = (globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } }
    }).__oryPlayer
    player.position.set(5.4, 0, -12)
  })
  await expect(page.locator('.ory-interact')).toContainText('Talk to Mara', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText('Mara:', { timeout: 15000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-lane-npc-talk.png' })

  // --- Rainy night: find the first rainy day index, seek its 21:00.
  let rainDay = -1
  for (let day = 0; day < 90 && rainDay < 0; day++) {
    if (weatherForDay(day) === 'rain') rainDay = day
  }
  expect(rainDay).toBeGreaterThanOrEqual(0)
  const nightSeconds = rainDay * DAY_LENGTH_SECONDS + 21 * 10 - START_ELAPSED_SECONDS
  const expected = clockState(nightSeconds)
  expect(expected.isNight).toBe(true)
  expect(expected.weather).toBe('rain')

  await seek(nightSeconds)
  await expect(page.locator('.ory-clock')).toContainText('☾', { timeout: 15000 })
  await expect(page.locator('.ory-clock')).toContainText(expected.label, { timeout: 15000 })
  await expect(page.locator('.ory-clock')).toContainText('rain', { timeout: 15000 })
  await expect(page.locator('.ory-clock')).toContainText(`Day ${expected.dayIndex + 1}`, { timeout: 15000 })
  // A mission-intro modal may be up by now (added by concurrent work);
  // dismiss it so the night screenshot actually shows the Lane at night.
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(600)
  }
  await page.screenshot({ path: '/tmp/opencode/orvyne-lane-night.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
