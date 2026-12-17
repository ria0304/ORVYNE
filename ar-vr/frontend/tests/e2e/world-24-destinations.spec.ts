import { expect, test, type Page } from '@playwright/test'
import { DESTINATIONS } from '../../src/lib/worldDestinations'
import { getVenueBlueprint } from '../../src/lib/venues3d'
import { localToWorld, siteForDestination } from '../../src/game/world/destinations'

/**
 * Priority 1 continuous-world regression: make the complete journey through all
 * 24 catalogue destinations from inside the live world (not the Studio preview),
 * one after another, without reloading the page or remounting the renderer.
 *
 * Every hop must stream a real interior, report the right place id, keep the
 * camera/vehicle/companions/Lane clock intact, and finally walk back out onto
 * the street. A single broken venue or a state reset fails the journey.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `world-journey-${Date.now()}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Journey Tester')
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()

  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 60000 })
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
  __oryPlayer?: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }; pitch: number }
  __oryPlace?: string | null
  __oryTransition?: { continuous: boolean; lost: string[]; to: { destinationId: string | null } }
}

async function openMap(page: Page): Promise<void> {
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  await expect(page.locator('.ory-codex-item').first()).toBeVisible()
}

test('continuous world: the full 24-destination journey keeps one player, car, companions and clock', async ({ page }) => {
  test.setTimeout(300000)
  const pageErrors = await enterWorld(page)

  // Give the player a distinctive look angle; entering a door must not snap it.
  await page.evaluate(() => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    player.pitch = 0.31
  })

  const visited: string[] = []
  for (const destination of DESTINATIONS) {
    await openMap(page)
    const row = page.locator('.ory-codex-item').filter({ hasText: destination.name })
    await expect(row, destination.name).toHaveCount(1)
    await row.getByRole('button', { name: 'Visit' }).click()

    await expect(page.locator('.ory-luna-speech p')).toContainText(`Welcome to ${destination.name}`, { timeout: 20000 })
    const placeId = await page.evaluate(() => (globalThis as unknown as Hooks).__oryPlace ?? null)
    expect(placeId, destination.id).toBe(destination.id)
    expect(visited, `${destination.id} must be visited once`).not.toContain(placeId)
    visited.push(placeId!)

    // The interior stands at this destination's own street lot, and the player
    // is placed at that venue's real spawn rather than reset to the street.
    const site = siteForDestination(destination.id)!
    const blueprint = getVenueBlueprint(destination.id)!
    const expectedSpawn = localToWorld(site, blueprint.size, blueprint.spawn)
    const inside = await page.evaluate(() => {
      const player = (globalThis as unknown as Hooks).__oryPlayer!
      return { x: player.position.x, z: player.position.z }
    })
    expect(Math.hypot(inside.x - expectedSpawn.x, inside.z - expectedSpawn.z), `${destination.id} spawn`).toBeLessThan(2)

    // Continuity contract: no camera/vehicle/companion/clock reset on the swap.
    const transition = await page.evaluate(() => (globalThis as unknown as Hooks).__oryTransition ?? null)
    expect(transition, `${destination.id} recorded a transition`).not.toBeNull()
    expect(transition!.to.destinationId).toBe(destination.id)
    expect(transition!.lost, `${destination.id} dropped ${transition!.lost.join(', ')}`).toEqual([])
  }

  expect(visited).toHaveLength(24)
  expect(new Set(visited).size).toBe(24)

  // Walk back out of the last venue through its exit doorway, exactly as the
  // player would on foot, and land on that venue's street return spot. The
  // exit gap is just inside the front wall (local +z = depth/2); E there
  // triggers the guided door move back out to the site's returnSpot.
  const last = DESTINATIONS[DESTINATIONS.length - 1]
  const lastSite = siteForDestination(last.id)!
  const lastBlueprint = getVenueBlueprint(last.id)!
  const exitGap = localToWorld(lastSite, lastBlueprint.size, {
    x: 0,
    z: lastBlueprint.size.depth / 2 - 0.4,
  })
  await page.evaluate(([x, z]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    player.position.set(x, 0, z)
  }, [exitGap.x, exitGap.z])

  await expect(page.locator('.ory-interact')).toContainText(/Exit/, { timeout: 15000 })
  await page.keyboard.press('KeyE')

  await expect.poll(
    () => page.evaluate(() => (globalThis as unknown as Hooks).__oryPlace ?? null),
    { timeout: 20000 },
  ).toBeNull()
  const back = await page.evaluate(() => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    return { x: player.position.x, z: player.position.z }
  })
  expect(Math.hypot(back.x - lastSite.returnSpot.x, back.z - lastSite.returnSpot.z)).toBeLessThan(2)

  await expect.poll(
    () => page.evaluate(() => {
      const transition = (globalThis as unknown as Hooks).__oryTransition
      return transition ? transition.to.destinationId : 'missing'
    }),
    { timeout: 10000 },
  ).toBeNull()
  const exitTransition = await page.evaluate(() => (globalThis as unknown as Hooks).__oryTransition ?? null)
  expect(exitTransition!.lost).toEqual([])

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
