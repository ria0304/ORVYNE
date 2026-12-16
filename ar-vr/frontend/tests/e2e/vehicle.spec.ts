import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Current-shell personal cruiser journey: the parked Lane car is entered
 * through the HUD prompt (E / click), driven with the shared vehicle
 * integrator, parked, and its server session persists the parked pose.
 * The second test proves two live clients see the owner's remote car while
 * driving and the car disappear again after parking.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const CAR = { x: 3.4, z: -7 }
const NEAR_CAR = { x: 3.4, z: -4.5 }

interface Hooks {
  __oryPlayer: {
    position: {
      x: number; y: number; z: number
      set: (x: number, y: number, z: number) => void
    }
  }
  __oryScene?: { getObjectByName: (name: string) => any }
}

async function register(request: APIRequestContext, name: string): Promise<{ token: string; id: string }> {
  const email = `vehicle-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status()).toBe(201)
  const body = await res.json()
  return { token: body.access_token, id: body.user?.id ?? body.user_id ?? '' }
}

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => (globalThis as unknown as Hooks).__oryPlayer.position.set(px, 0, pz),
  [x, z],
)

const playerPos = (page: Page) => page.evaluate(() => {
  const p = (globalThis as unknown as Hooks).__oryPlayer.position
  return { x: p.x, z: p.z }
})

test.describe.configure({ timeout: 180_000 })

test('player enters the parked cruiser, drives with steering, parks and persists the session', async ({ page, request }) => {
  const account = await register(request, 'Vehicle Driver')
  const auth = { Authorization: `Bearer ${account.token}` }
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))

  await openSignedIn(page, account.token)
  await enterWorld(page)

  await setPlayer(page, NEAR_CAR.x, NEAR_CAR.z)
  const prompt = page.locator('.ory-interact')
  await expect(prompt).toContainText('Drive the car', { timeout: 20000 })
  await prompt.click()
  await expect(prompt).toContainText('Park the car', { timeout: 15000 })

  const beforeDrive = await playerPos(page)
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1100)
  await page.keyboard.up('KeyW')
  const afterDrive = await playerPos(page)
  expect(Math.hypot(afterDrive.x - beforeDrive.x, afterDrive.z - beforeDrive.z)).toBeGreaterThan(0.8)

  await page.keyboard.down('KeyA')
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(800)
  await page.keyboard.up('KeyW')
  await page.keyboard.up('KeyA')
  const afterSteering = await playerPos(page)
  expect(Math.abs(afterSteering.x - afterDrive.x)).toBeGreaterThan(0.1)

  // While driving, the server session is reported as active.
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, { headers: auth })
    return (await res.json()).session?.parked
  }, { timeout: 10000 }).toBe(false)

  await page.keyboard.press('KeyE')
  await expect(prompt).not.toContainText('Park the car', { timeout: 15000 })

  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, { headers: auth })
    return (await res.json()).session?.parked
  }, { timeout: 10000 }).toBe(true)
  const parkedRes = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, { headers: auth })
  const session = (await parkedRes.json()).session as { parked: boolean; position?: number[] }
  expect(session.parked).toBe(true)
  expect(Array.isArray(session.position)).toBe(true)
  expect(Math.hypot(session.position![0] - afterSteering.x, session.position![2] - afterSteering.z)).toBeLessThan(3)

  // Reload: the server session restores the car parked at its new pose.
  await page.reload()
  await expect(page.getByRole('button', { name: 'Continue' })).toBeVisible({ timeout: 20000 })
  await enterWorld(page)
  await expect.poll(async () => {
    const restored = await page.evaluate(() => {
      const scene = (globalThis as unknown as Hooks).__oryScene
      const car = scene?.getObjectByName('player-car')
      return car ? { x: car.position.x, z: car.position.z } : null
    })
    if (!restored) return 999
    return Math.hypot(restored.x - session.position![0], restored.z - session.position![2])
  }, { timeout: 15000 }).toBeLessThan(3)
  expect(errors, errors.join('\n')).toEqual([])
})

test('a second client sees the owner drive the shared Lane car and park it again', async ({ browser, request }) => {
  const alice = await register(request, 'Car Alice')
  const bob = await register(request, 'Car Bob')
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  const alicePage = await aliceContext.newPage()
  const bobPage = await bobContext.newPage()
  try {
    await openSignedIn(alicePage, alice.token)
    await enterWorld(alicePage)
    await openSignedIn(bobPage, bob.token)
    await enterWorld(bobPage)

    await setPlayer(alicePage, NEAR_CAR.x, NEAR_CAR.z)
    await setPlayer(bobPage, 0, -6)
    const alicePrompt = alicePage.locator('.ory-interact')
    await expect(alicePrompt).toContainText('Drive the car', { timeout: 20000 })
    await alicePrompt.click()
    await expect(alicePrompt).toContainText('Park the car', { timeout: 15000 })

    const remoteCarPos = (page: Page) => page.evaluate(ownerId => {
      const scene = (globalThis as unknown as Hooks).__oryScene
      const car = scene?.getObjectByName(`remote-car:${ownerId}`)
      return car ? { x: car.position.x, z: car.position.z } : null
    }, alice.id)

    await expect.poll(() => remoteCarPos(bobPage), { timeout: 30000 }).not.toBeNull()
    const before = await remoteCarPos(bobPage)

    await alicePage.keyboard.down('KeyW')
    await alicePage.waitForTimeout(1400)
    await alicePage.keyboard.up('KeyW')
    await expect.poll(async () => {
      const now = await remoteCarPos(bobPage)
      if (!now || !before) return 0
      return Math.hypot(now.x - before.x, now.z - before.z)
    }, { timeout: 30000 }).toBeGreaterThan(0.5)

    await alicePage.keyboard.press('KeyE')
    await expect(alicePrompt).not.toContainText('Park the car', { timeout: 15000 })
    await expect.poll(() => remoteCarPos(bobPage), { timeout: 30000 }).toBeNull()
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
