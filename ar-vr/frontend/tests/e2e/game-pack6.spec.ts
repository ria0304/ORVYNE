import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 6 (Home Build) browser coverage:
 * build drawer → place furniture on the plan → save (persists via gateway) →
 * mood-board proposal from a local inspiration image → housewarming guests.
 * Needs the dev server and gateway on :8001.
 */

/** Minimal 4x4 uncompressed BMP of one solid colour (valid image bytes). */
function solidBmp(r: number, g: number, b: number): Buffer {
  const w = 4
  const h = 4
  const rowBytes = Math.ceil((w * 3) / 4) * 4
  const pixelBytes = rowBytes * h
  const buf = Buffer.alloc(54 + pixelBytes)
  buf.write('BM', 0, 'ascii')
  buf.writeUInt32LE(buf.length, 2)
  buf.writeUInt32LE(54, 10)
  buf.writeUInt32LE(40, 14)
  buf.writeInt32LE(w, 18)
  buf.writeInt32LE(h, 22)
  buf.writeUInt16LE(1, 26)
  buf.writeUInt16LE(24, 28)
  buf.writeUInt32LE(pixelBytes, 34)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const offset = 54 + y * rowBytes + x * 3
      buf[offset] = b
      buf[offset + 1] = g
      buf[offset + 2] = r
    }
  }
  return buf
}
const RED_BMP = solidBmp(122, 31, 43)
const GOLD_BMP = solidBmp(216, 185, 138)

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack6-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack6 Tester')
  await page.getByLabel('Password').fill('pack6-password-1')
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

test('pack6 build mode: place furniture, save, mood-board, housewarming', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  await page.getByRole('button', { name: /Home Build/ }).first().click()
  await expect(page.locator('.ory-plan-svg')).toBeVisible({ timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Interior harmony/)

  // Place a sofa on the living-room area of the plan, then save.
  await page.getByRole('button', { name: 'Place Sofa' }).click()
  const planBox = await page.locator('.ory-plan-svg').boundingBox()
  expect(planBox).toBeTruthy()
  await page.locator('.ory-plan-svg').click({
    position: { x: planBox!.width * 0.32, y: planBox!.height * 0.3 },
  })
  await expect(page.locator('.ory-drawer')).toContainText(/Selected: sofa/, { timeout: 10000 })
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Home saved/, { timeout: 20000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack6-build.png' })

  // Mood-board: two local inspiration images → Luna proposal → accept.
  await page.locator('input[aria-label="Mood-board inspiration images"]').setInputFiles([
    { name: 'red.bmp', mimeType: 'image/bmp', buffer: RED_BMP },
    { name: 'gold.bmp', mimeType: 'image/bmp', buffer: GOLD_BMP },
  ])
  await expect(page.getByRole('button', { name: 'Accept proposal' })).toBeVisible({ timeout: 20000 })
  await expect(page.locator('.ory-moodboard-proposal')).toContainText(/Luna/)
  await page.getByRole('button', { name: 'Accept proposal' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Mood-board applied/)
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Home saved/, { timeout: 20000 })

  // Housewarming: neighbours react, bonus counted once.
  await page.getByRole('button', { name: 'Invite the neighbours' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Ines:/, { timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Housewarming warm|already counted/)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack6-housewarming.png' })

  // Close and look at the furnished living room in the world.
  await page.getByRole('button', { name: 'Close' }).click()
  await page.evaluate(() => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__oryPlayer.position.set(0, 0, 6)
    win.__oryPlayer.yaw = 0
  })
  await page.waitForTimeout(900)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack6-living.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
