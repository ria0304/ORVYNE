import { expect, test, type Page } from '@playwright/test'
import { DESTINATIONS } from '../../src/lib/worldDestinations'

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

    // The streamed interior is a real cell, not the same camera on the street.
    const inside = await page.evaluate(() => {
      const player = (globalThis as unknown as Hooks).__oryPlayer!
      return { x: player.position.x, z: player.position.z }
    })
    expect(inside.x, `${destination.id} has a streamed interior cell`).toBeGreaterThan(300)

    // Continuity contract: no camera/vehicle/companion/clock reset on the swap.
    const transition = await page.evaluate(() => (globalThis as unknown as Hooks).__oryTransition ?? null)
    expect(transition, `${destination.id} recorded a transition`).not.toBeNull()
    expect(transition!.to.destinationId).toBe(destination.id)
    expect(transition!.lost, `${destination.id} dropped ${transition!.lost.join(', ')}`).toEqual([])
  }

  expect(visited).toHaveLength(24)
  expect(new Set(visited).size).toBe(24)

  // Walk back out of the last venue through the exit threshold, exactly as the
  // player would on foot, and land on the street in the same world session.
  const inside = await page.evaluate(() => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    return { x: player.position.x, z: player.position.z }
  })
  await page.evaluate(([x, z]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    player.position.set(x, 0, z + 100)
  }, [inside.x, inside.z])

  await expect.poll(
    () => page.evaluate(() => (globalThis as unknown as Hooks).__oryPlace ?? null),
    { timeout: 20000 },
  ).toBeNull()
  const back = await page.evaluate(() => {
    const player = (globalThis as unknown as Hooks).__oryPlayer!
    return { x: player.position.x, z: player.position.z }
  })
  expect(back.x).toBeLessThan(300)

  const exitTransition = await page.evaluate(() => (globalThis as unknown as Hooks).__oryTransition ?? null)
  expect(exitTransition!.to.destinationId).toBeNull()
  expect(exitTransition!.lost).toEqual([])

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
