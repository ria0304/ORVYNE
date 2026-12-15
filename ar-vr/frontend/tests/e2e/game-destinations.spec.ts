import { expect, test, type Page } from '@playwright/test'

/**
 * Priority 1 persistent world — destination portal smoke coverage.
 *
 * Start at home, walk to a destination door on the Lane (Museum facade at
 * the west lot), E through it into the streamed interior (same canvas,
 * standing physically behind the facade, vehicle/avatar/Luna untouched), walk back out of
 * the venue entrance gap, and land on the exact street return spot.
 * Re-enter by walking through the lobby. Gateway on :8001 + dev server
 * (playwright config webServer) required; downstream services may be down.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `destinations-${Date.now()}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Destination Tester')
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

interface PlayerHook {
  __oryPlayer: {
    yaw: number
    position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }
  }
}

const setPlayerYaw = (page: Page, yaw: number) => page.evaluate(
  value => { (globalThis as unknown as PlayerHook).__oryPlayer.yaw = value },
  yaw,
)

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const player = (globalThis as unknown as PlayerHook).__oryPlayer
    player.position.set(px, 0, pz)
  },
  [x, z] as const,
)

const playerPos = (page: Page) => page.evaluate(() => {
  const player = (globalThis as unknown as PlayerHook).__oryPlayer
  return { x: player.position.x, z: player.position.z }
})

test('destinations: enter the Museum through its street door and return to the same spot', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Stand on the pavement at the Museum door (west Lane lot, front x=-8.7,
  // door centre z=-16.5 since the R3 district relayout): prompt names it, E steps inside.
  await setPlayer(page, -7.4, -16.5)
  await expect(page.locator('.ory-interact')).toContainText('Enter ORVYNE Museum', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to ORVYNE Museum', { timeout: 15000 })

  // Same world/session: the player is inside the room standing behind the
  // Museum facade (front wall x≈-13.1, spawn x≈-16.6 at the same z).
  const inside = await playerPos(page)
  expect(inside.x).toBeLessThan(-13)
  expect(Math.abs(inside.z - -16.5)).toBeLessThan(6)
  await page.screenshot({ path: '/tmp/opencode/orvyne-destination-inside.png' })

  // Walk out through the venue entrance gap on foot (continuous city: no
  // teleport — face east (+x ⇒ yaw -π/2) and hold W through both door gaps).
  await setPlayerYaw(page, -Math.PI / 2)
  await page.keyboard.down('KeyW')
  await expect.poll(async () => (await playerPos(page)).x, { timeout: 15000 }).toBeGreaterThan(-9)
  await page.keyboard.up('KeyW')
  const back = await playerPos(page)
  // Street return spot for the Museum door: just east of the facade.
  expect(Math.abs(back.x - -7.0)).toBeLessThan(2.5)
  expect(Math.abs(back.z - -16.5)).toBeLessThan(2.5)
  await page.screenshot({ path: '/tmp/opencode/orvyne-destination-return.png' })

  // Walk-through entry: stand in the lobby already built behind the facade,
  // face west into the room (yaw +π/2 ⇒ forward -x) and walk through the
  // venue's own entrance gap — streaming happens on approach, walking is
  // the transition.
  await setPlayer(page, -11.4, -16.5)
  await setPlayerYaw(page, Math.PI / 2)
  await page.keyboard.down('KeyW')
  await expect.poll(async () => (await playerPos(page)).x, { timeout: 15000 }).toBeLessThan(-13)
  await page.keyboard.up('KeyW')

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
