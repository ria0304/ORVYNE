import { expect, test, type Page } from '@playwright/test'
import { getVenueBlueprint } from '../../src/lib/venues3d'
import { localToWorld, siteForDestination } from '../../src/game/world/destinations'
import type { WorldServiceId } from '../../src/lib/worldServices'

/**
 * Priority 2 lifestyle services: the WYA wardrobe and TryOn fitting room are
 * physical service doors inside the Luxury Shopping Avenue. Using one opens
 * the real service drawer over the still-live world — the player stays in the
 * venue, with avatar/companion/world state untouched — and closing it returns
 * to exactly that spot.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `world-services-${Date.now()}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Service Tester')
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

interface Hooks {
  __oryPlayer?: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void } }
  __oryPlace?: string | null
}

async function useServiceDoor(page: Page, service: WorldServiceId, drawerLabel: string): Promise<void> {
  const site = siteForDestination('luxury-shopping-avenue')!
  const blueprint = getVenueBlueprint('luxury-shopping-avenue')!
  const spec = blueprint.interactives.find(entry => entry.service === service)
  expect(spec, `${service} door exists in the avenue`).toBeTruthy()
  const world = localToWorld(site, blueprint.size, spec!.position)

  await page.evaluate(([x, z]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    player.position.set(x, 0, z)
  }, [world.x, world.z])
  await expect(page.locator('.ory-interact')).toContainText(spec!.label, { timeout: 15000 })
  await page.keyboard.press('KeyE')

  const drawer = page.getByRole('complementary', { name: drawerLabel })
  await expect(drawer).toBeVisible({ timeout: 15000 })
  // The world never unmounted: the player is still standing in the avenue.
  const place = await page.evaluate(() => (globalThis as unknown as Hooks).__oryPlace ?? null)
  expect(place).toBe('luxury-shopping-avenue')

  await drawer.getByRole('button', { name: 'Close' }).click()
  await expect(drawer).toBeHidden()
  const placeAfter = await page.evaluate(() => (globalThis as unknown as Hooks).__oryPlace ?? null)
  expect(placeAfter).toBe('luxury-shopping-avenue')
}

test('in-world service doors open the real service without leaving the world', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Travel into the Luxury Shopping Avenue, where the WYA and TryOn doors stand.
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  const row = page.locator('.ory-codex-item').filter({ hasText: 'Luxury Shopping Avenue' })
  await expect(row).toHaveCount(1)
  await row.getByRole('button', { name: 'Visit' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to Luxury Shopping Avenue', { timeout: 20000 })

  await useServiceDoor(page, 'wya', 'Wardrobe')
  await useServiceDoor(page, 'tryon', 'Fitting room')

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
