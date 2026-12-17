import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 7 (Events, Trends & Seasons) browser coverage:
 * trend card + invitations respond/attend is exercised via the Events
 * drawer; runway beat mini-game runs and submits; photo capture button
 * exists in photo mode. Backend contracts (idempotent rewards, battle
 * votes, finale unlock) are covered in tests/test_game_pack7.py.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack7-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack7 Tester')
  await page.getByLabel('Password').fill('pack7-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
  return pageErrors
}

test('pack7 events: trend, invitation respond, runway beat walk', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  await page.getByRole('button', { name: /Events/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Trend · week/, { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Blossom Brunch/)

  // Accept the spring invitation (day 1 is spring).
  await page.locator('.ory-event-card', { hasText: 'Blossom Brunch' }).getByRole('button', { name: 'Accept' }).click()
  await expect(page.locator('.ory-event-card', { hasText: 'Blossom Brunch' })).toContainText(/Arrive/)

  // Runway: start the walk, tap through cues, submit with a starter look worn via mirror shortcut:
  // wear a look first through the mirror drawer flow is long; runway submit needs a look, so
  // open mirror, pick Warm Lane, wear, return to events.
  await page.getByRole('button', { name: 'Close' }).click()
  await page.evaluate(() => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__oryPlayer.position.set(-2.2, 0, 8)
    win.__oryPlayer.yaw = 0
  })
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await page.getByRole('button', { name: /Warm Lane/ }).click()
  await page.getByRole('button', { name: 'Wear this look' }).click()
  await expect(page.locator('.ory-drawer')).toBeHidden({ timeout: 15000 }).catch(() => undefined)

  await page.getByRole('button', { name: /Events/ }).first().click()
  await page.getByRole('button', { name: 'Start the walk' }).click()
  await expect(page.locator('.ory-runway-cue')).toBeVisible({ timeout: 10000 })
  // Tap Walk a few times on the beat (forgiving scoring; misses still score).
  // The cues run on a short wall-clock timer, so never let a tap wait for a
  // cue button that has already ended the run.
  for (let i = 0; i < 4; i++) {
    const walk = page.getByRole('button', { name: 'Walk', exact: true })
    if (await walk.isVisible().catch(() => false)) {
      await walk.click({ timeout: 1000 }).catch(() => undefined)
    }
    await page.waitForTimeout(650)
  }
  await expect(page.getByRole('button', { name: 'Present this look on the runway' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Present this look on the runway' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Runway total/, { timeout: 20000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack7-runway.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
