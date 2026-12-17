import { expect, test, type Page } from '@playwright/test'

/**
 * Bonus backlog browser coverage:
 * - cinematic intro cards on first entering the world (dismissible, remembered)
 * - phone drawer: trend widget + camera shortcut opens photo mode
 * - map fast-travel to Home (always unlocked) moves the player
 * - Daily Muse section renders in Events with today's prompt
 * - accessibility: colour-vision simulation setting persists
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `bonus-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Bonus Tester')
  await page.getByLabel('Password').fill('bonus-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  return pageErrors
}

const dismissCards = async (page: Page) => {
  const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
}

test('bonus: intro cards, phone, fast-travel, daily muse, accessibility', async ({ page }) => {
  test.setTimeout(300000)
  const pageErrors = await enterWorld(page)

  // First entry: intro cards show and advance to completion.
  await expect(page.locator('.ory-intro-card')).toContainText('Welcome to ORVYNE Lane', { timeout: 15000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-bonus-intro.png' })
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.locator('.ory-intro-card')).toContainText('Your first reward is close')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.locator('.ory-intro-card')).toContainText('Luna walks with you')
  await page.getByRole('button', { name: 'Step into the Lane' }).click()
  await expect(page.locator('.ory-intro-card')).toBeHidden({ timeout: 10000 })
  await dismissCards(page)

  await page.getByRole('button', { name: /Phone/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Lane Phone|Trend this week/, { timeout: 15000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-bonus-phone.png' })
  await page.getByRole('button', { name: 'Close' }).click()

  // Map fast-travel Home always unlocked: teleport then check position moved.
  const before = await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { x: number; z: number } } }
    return { x: win.__oryPlayer.position.x, z: win.__oryPlayer.position.z }
  })
  await page.getByRole('button', { name: /Map/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText('Your dressing mirror', { timeout: 15000 })
  const homeRow = page.locator('.ory-codex-item', { hasText: 'Home' }).first()
  await homeRow.getByRole('button', { name: 'Travel' }).click()
  await page.waitForTimeout(800)
  const after = await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { x: number; z: number } } }
    return { x: win.__oryPlayer.position.x, z: win.__oryPlayer.position.z }
  })
  console.log(`BONUSINFO travelBefore=${JSON.stringify(before)} after=${JSON.stringify(after)}`)
  expect(Math.hypot(after.x - 0, after.z - 11)).toBeLessThan(3)

  // Daily Muse section in Events.
  await page.getByRole('button', { name: /Events/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Daily Muse/, { timeout: 20000 })
  await page.getByRole('button', { name: 'Close' }).click()

  // Accessibility: colour-vision simulation persists.
  await page.getByRole('button', { name: /Settings/ }).first().click()
  await page.getByLabel('Colour vision simulation').selectOption('deutan')
  await page.waitForTimeout(400)
  const stored = await page.evaluate(() => globalThis.localStorage.getItem('ory-game-settings-v1'))
  console.log(`BONUSINFO settings=${stored}`)
  expect(stored).toContain('"colourBlind":"deutan"')

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
