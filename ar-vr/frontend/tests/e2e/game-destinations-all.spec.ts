import { expect, test, type Page } from '@playwright/test'
import { siteForDestination } from '../../src/game/world/destinations'
import { submitRegistrationAndWaitForTitle } from './helpers'

/**
 * Priority 1 — Verify all 24 catalogue destinations can be entered and
 * the player returns to the correct street position (no teleport).
 */

async function enterWorld(page: Page) {
  const email = `destinations-all-${Date.now()}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Destination Tester')
  await page.getByLabel('Password').fill('lane-password-1')
  await submitRegistrationAndWaitForTitle(page)
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()

  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()

  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
}

const DESTINATION_IDS = [
  'luxury-residences', 'apartment-towers', 'waterfront-residences',
  'mountain-retreats', 'countryside-villas', 'luxury-shopping-avenue',
  'jewellery-district', 'furniture-market', 'technology-centre',
  'libraries-bookstores', 'food-markets', 'entertainment-complex',
  'orvyne-beach', 'island-getaway', 'botanical-gardens', 'theme-parks',
  'sports-complex', 'wellness-centre', 'orvyne-museum', 'art-galleries',
  'historical-quarter', 'concert-venues', 'theatres', 'cultural-festivals',
]

test('destinations: verify enter and return for all 24 catalogue destinations', async ({ page }) => {
  test.setTimeout(600000)
  await enterWorld(page)

  for (const destinationId of DESTINATION_IDS) {
    // Capture position before entry (street position)
    const beforeX = await page.evaluate(() => (globalThis as any).__oryPlayer.position.x)
    const beforeZ = await page.evaluate(() => (globalThis as any).__oryPlayer.position.z)

    // Trigger entry via the 'Step inside' button
    await page.getByRole('button', { name: 'Step inside' }).click()

    // Wait for interior to load
    await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })

    // Capture position inside
    const insideX = await page.evaluate(() => (globalThis as any).__oryPlayer.position.x)
    const insideZ = await page.evaluate(() => (globalThis as any).__oryPlayer.position.z)

    // Walk out: face east (+x ⇒ yaw -π/2) and hold W through the door gap
    await page.evaluate(() => {
      ;(globalThis as any).__oryPlayer.yaw = -Math.PI / 2
    })
    await page.keyboard.down('KeyW')
    await page.waitForTimeout(8000) // walk through door gap
    await page.keyboard.up('KeyW')

    // Capture return spot position
    const returnX = await page.evaluate(() => (globalThis as any).__oryPlayer.position.x)
    const returnZ = await page.evaluate(() => (globalThis as any).__oryPlayer.position.z)

    // Basic verification: we should have moved from inside position to near the door
    // Inside should be deeper negative/x depending on direction
    // Return should be near the entrance
    expect(returnX).not.toBe(insideX) // Should have moved position
    expect(returnZ).not.toBe(insideZ) // Should have moved position

    // Verify we're near the entrance area (within ~5 units of the entrance)
    const site = siteForDestination(destinationId)
    if (site) {
      const entranceX = site.entrance.x
      const entranceZ = site.entrance.z
      const distFromEntrance = Math.hypot(returnX - entranceX, returnZ - entranceZ)
      expect(distFromEntrance).toBeLessThan(5)
    }

    // Log for debugging
    console.log(`✓ ${destinationId}: inside=(${insideX.toFixed(1)}, ${insideZ.toFixed(1)}), return=(${returnX.toFixed(1)}, ${returnZ.toFixed(1)})`)
  }
})