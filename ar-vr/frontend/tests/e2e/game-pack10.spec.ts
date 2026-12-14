import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 10 (Living City) browser coverage for this session's additions:
 * pet adoption + care, secret garden chest claim, photo filter/sticker
 * controls in photo mode, Stories (Book of Fate) panel, map places with
 * live distances, and the Events side-quest/travel/mini-game sections.
 * Backend contracts live in tests/test_game_pack7.py (Pack 10 additions).
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack10-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack10 Tester')
  await page.getByLabel('Password').fill('pack10-password-1')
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

const teleport = (page: Page, x: number, z: number, yaw = 0) => page.evaluate(
  ([px, pz, pyaw]) => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__oryPlayer.position.set(px, 0, pz)
    win.__oryPlayer.yaw = pyaw
  },
  [x, z, yaw] as const,
)

test('pack10: adopt a pet, claim the garden secret, photo filters', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Adopt in the Friends drawer pet section (real gateway pets service).
  await page.getByRole('button', { name: /Friends/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Companion pet/, { timeout: 20000 })
  await page.getByRole('button', { name: /Adopt/ }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/adopted/, { timeout: 20000 })
  await page.getByRole('button', { name: 'Close' }).click()

  // Secret garden chest behind the café.
  await teleport(page, 6.9, -17.7)
  await expect(page.locator('.ory-interact')).toContainText(/hidden chest/i, { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText(/garden chest|scarf/i, { timeout: 20000 })

  // Photo mode: filter + sticker controls, then capture saves to the album.
  await teleport(page, 0, -2)
  await page.keyboard.press('KeyP')
  await expect(page.locator('.ory-photo-bar')).toBeVisible({ timeout: 10000 })
  await page.getByLabel('Photo filter').selectOption('warm')
  await page.getByLabel('Photo sticker').selectOption('★')
  await page.getByRole('button', { name: 'Capture' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText(/Captured/, { timeout: 20000 })
  await page.keyboard.press('KeyP')
  await expect(page.locator('.ory-photo-bar')).toBeHidden({ timeout: 10000 })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('pack10: stories book + map places + events side quests', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Map: live distances to Lane places.
  await page.getByRole('button', { name: /Map/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Studio 12/, { timeout: 15000 })
  await expect(page.locator('.ory-drawer')).toContainText(/metres away/)
  await page.getByRole('button', { name: 'Close' }).click()

  // Stories: Book of Fate chapters from live signals.
  await page.getByRole('button', { name: /Stories/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/chapters written/, { timeout: 15000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Prologue/)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack10-stories.png' })
  await page.getByRole('button', { name: 'Close' }).click()

  // Events: quest card + mini-games section render.
  await page.getByRole('button', { name: /Events/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/errand/i, { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Mini-games/)
  await expect(page.locator('.ory-drawer')).toContainText(/Colour match/)

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
