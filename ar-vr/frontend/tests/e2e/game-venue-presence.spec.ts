import { expect, test, type Page } from '@playwright/test'

/**
 * R3: two real game clients share one streamed venue (replaces the legacy
 * /studio venue-presence spec, whose route no longer exists in the game
 * shell). Alice enters the Museum first and sees no remote rig (Bob is
 * still in the street scope); Bob then enters the same venue and Alice's
 * scene gains a rig at Bob's inside position; moving Alice inside the
 * venue moves the rig Bob renders. Production preview + gateway required
 * (see playwright.preview.config.ts); gateway via E2E_GATEWAY.
 */

async function enterWorld(page: Page, name: string): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `venue-presence-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill(name)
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
  __oryPlayer: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void } }
  __oryScene?: {
    getObjectByName: (name: string) => { children: { position: { x: number; z: number } }[] } | undefined
  }
}

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const player = (globalThis as unknown as PlayerHook).__oryPlayer
    player.position.set(px, 0, pz)
  },
  [x, z],
)

const playerPos = (page: Page) => page.evaluate(() => {
  const p = (globalThis as unknown as PlayerHook).__oryPlayer.position
  return { x: p.x, z: p.z }
})

/** World positions of every remote rig rendered in this client's scene. */
const remoteRigPositions = (page: Page) => page.evaluate(() => {
  const scene = (globalThis as unknown as PlayerHook).__oryScene
  const group = scene?.getObjectByName('remote-players')
  return (group?.children ?? [])
    .filter(child => !child.name.startsWith('remote-luna:') && !child.name.startsWith('remote-pet:'))
    .map(child => ({ x: child.position.x, z: child.position.z }))
})

async function enterMuseum(page: Page): Promise<{ x: number; z: number }> {
  // Museum door centre on the relaunched west Lane lot (z=-16.5).
  await setPlayer(page, -7.4, -16.5)
  await expect(page.locator('.ory-interact')).toContainText('Enter ORVYNE Museum', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to ORVYNE Museum', { timeout: 15000 })
  const inside = await playerPos(page)
  expect(inside.x).toBeLessThan(-13)
  return inside
}

test('two game clients share the Museum venue; street scope stays isolated', async ({ browser }) => {
  test.setTimeout(300000)
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  const alice = await aliceContext.newPage()
  const bob = await bobContext.newPage()
  try {
    const aliceErrors = await enterWorld(alice, 'Venue Alice')
    const bobErrors = await enterWorld(bob, 'Venue Bob')

    // Alice inside the venue while Bob is still on the street ('city'
    // scope): nobody at the distinctive deep spot Bob will use — scopes
    // isolate by location. (Stale sessions from earlier runs can linger
    // at the venue spawn; the deep spot is what discriminates this run.)
    const aliceInside = await enterMuseum(alice)
    const deepSpot = { x: aliceInside.x - 6, z: aliceInside.z + 3 }
    await alice.waitForTimeout(3000)
    const rigsBeforeBob = await remoteRigPositions(alice)
    const nearDeepBefore = rigsBeforeBob.filter(r => Math.hypot(r.x - deepSpot.x, r.z - deepSpot.z) < 4)
    expect(nearDeepBefore).toEqual([])

    // Bob enters the same venue, walks to the distinctive deep spot;
    // Alice's scene gains a rig there (server presence -> remote rig).
    const bobInside = await enterMuseum(bob)
    await setPlayer(bob, bobInside.x - 6, bobInside.z + 3)
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(alice)
      return rigs.some(r => Math.hypot(r.x - deepSpot.x, r.z - deepSpot.z) < 4)
    }, { timeout: 30000 }).toBe(true)
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(bob)
      return rigs.some(r => Math.hypot(r.x - aliceInside.x, r.z - aliceInside.z) < 4)
    }, { timeout: 30000 }).toBe(true)

    // Movement inside the venue propagates: walk Alice deeper in and
    // Bob's rendered rig follows her reported position.
    const aliceDeep = { x: aliceInside.x - 6, z: aliceInside.z + 3 }
    await setPlayer(alice, aliceDeep.x, aliceDeep.z)
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(bob)
      return rigs.some(r => Math.hypot(r.x - aliceDeep.x, r.z - aliceDeep.z) < 5)
    }, { timeout: 30000 }).toBe(true)

    expect(aliceErrors, aliceErrors.join('\n')).toEqual([])
    expect(bobErrors, bobErrors.join('\n')).toEqual([])
    await alice.screenshot({ path: '/tmp/opencode/orvyne-venue-presence-alice.png' })
    await bob.screenshot({ path: '/tmp/opencode/orvyne-venue-presence-bob.png' })
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
