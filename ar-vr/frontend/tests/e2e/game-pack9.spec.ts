import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 9 (Social & Creator) browser coverage for the game-shell surfaces:
 * Friends drawer gains real-friends/swap/safety sections with honest
 * empty states, Studio drawer becomes the creator hub (careers,
 * commissions, communities), and Memories gains the garment diary.
 * Backend contracts (swap copies, diary aggregation, friendship gates)
 * are covered in tests/test_game_pack9.py; visit session lifecycle uses
 * the existing gateway social endpoints.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack9-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack9 Tester')
  await page.getByLabel('Password').fill('pack9-password-1')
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

test('pack9 surfaces: friends+swap, creator hub, garment diary', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Friends drawer: NPC friendships plus real-friends/social sections.
  await page.getByRole('button', { name: /Friends/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText('Friends on the Lane', { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText('Closet swap')
  await expect(page.locator('.ory-drawer')).toContainText(/cosmetic|copy/i)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack9-friends.png' })
  await page.getByRole('button', { name: 'Close' }).click()

  // Studio drawer is now the creator hub.
  await page.getByRole('button', { name: /Studio/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Careers/, { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Commissions/)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack9-creator.png' })
  await page.getByRole('button', { name: 'Close' }).click()

  // Memories: Codex plus the garment diary (honest empty state pre-mission).
  await page.getByRole('button', { name: /Memories/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Your Codex/, { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/garment diary|Garment diary/i, { timeout: 20000 })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
