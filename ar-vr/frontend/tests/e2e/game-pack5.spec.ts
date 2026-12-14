import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 5 (Fashion Core) browser coverage for the gaps this session added:
 * - 3D walk-in wardrobe rail in the bedroom opens the WYA wardrobe drawer
 * - wardrobe sort control + honest service-down error (route abort)
 * - Smart Mirror: harmony wheel + Check this look (score-preview endpoint)
 * - Jewellery workshop: generate a parametric VELARIS mesh in the viewer
 * - Inherited forecast tab (concurrent style-features work) still opens
 * Needs the dev server and gateway on :8001 (VELARIS mesh is gateway-local).
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack5-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack5 Tester')
  await page.getByLabel('Password').fill('pack5-password-1')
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

test('pack5 wardrobe rail + smart mirror check', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Bedroom wardrobe rail: face the rail (west wall), screenshot, open drawer with E.
  await teleport(page, -2.2, 14.3, Math.PI / 2)
  await page.waitForTimeout(700)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack5-wardrobe-rail.png' })
  await expect(page.locator('.ory-interact')).toContainText('wardrobe', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-drawer')).toContainText(/Wearing now|wardrobe/i, { timeout: 15000 })
  await expect(page.getByLabel('Sort wardrobe')).toBeVisible()
  await page.getByLabel('Sort wardrobe').selectOption('colour')
  await page.getByRole('button', { name: 'Close' }).click()

  // Smart Mirror: harmony wheel + score check against the gateway preview judge.
  await teleport(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-mirror-wheel-meta')).toContainText('colour harmony', { timeout: 15000 })
  await page.getByRole('button', { name: 'Check this look' }).click()
  await expect(page.locator('.ory-mirror-score')).toContainText(/Theme match/, { timeout: 20000 })
  await expect(page.locator('.ory-mirror-score')).toContainText(/preview only/)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack5-mirror.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('pack5 jewellery workshop + inherited forecast tab', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // VELARIS catalogue + workshop: authored pieces are priced; generate a mesh too.
  await page.getByRole('button', { name: /Jewellery/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/VELARIS catalogue/i, { timeout: 15000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Solitaire diamond ring/i, { timeout: 15000 })
  await page.getByRole('button', { name: 'Generate 3D piece' }).click()
  await expect(page.locator('.ory-jewellery-viewer canvas')).toBeVisible({ timeout: 60000 })
  await page.waitForTimeout(1200)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack5-jewellery.png' })
  await page.getByRole('button', { name: 'Close' }).click()

  // Inherited style-features hub: Forecast tab renders today's guidance.
  await page.getByRole('button', { name: /Style Passport/ }).first().click()
  await expect(page.locator('.ory-drawer')).toBeVisible({ timeout: 15000 })
  await page.getByRole('tab', { name: /Forecast/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/wear|weather|today/i, { timeout: 20000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack5-forecast.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('pack5 wardrobe service-down is honest, starter capsule still works', async ({ page }) => {
  test.setTimeout(240000)
  await page.route('**/api/wardrobe**', route => route.abort('failed'))
  const pageErrors = await enterWorld(page)

  await page.getByRole('button', { name: /Wardrobe/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/starter capsule below still works/i, { timeout: 20000 })
  // Starter capsule remains wearable while WYA is down.
  await expect(page.getByRole('button', { name: /Warm Lane/ })).toBeVisible()

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
