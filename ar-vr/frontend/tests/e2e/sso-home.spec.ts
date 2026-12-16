import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'
import { enterWorld } from './helpers'

/**
 * Single-login journey in a real browser against a live gateway + BATISSE.
 * Current shell: the login gate is the LoginPanel card (no form role, no
 * photo upload at register — avatar photos live in the avatar creator),
 * and a restored session lands on the title screen. Product assertions
 * (session persistence, transient-failure retry keeping the token,
 * expired-session clearing, plan upload, walking persistence, honest
 * wardrobe states, bad-credential refusal) are unchanged.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const email = `e2e-${Date.now()}@example.com`
const password = 'correct-horse-1'

test.describe.configure({ mode: 'serial' })

let page: Page
const pageErrors: string[] = []

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
})
test.afterAll(async () => {
  await page.close()
})

const token = () => page.evaluate(() => localStorage.getItem('orvyne_token'))
const navState = async () => {
  const res = await page.request.get(`${GATEWAY}/api/navigation/state`, { headers: { Authorization: `Bearer ${await token()}` } })
  return res.json()
}
const signedInTitle = () => page.getByRole('button', { name: 'New Game' })

test('the only login: register once and land signed in', async () => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Name').fill('E2E User')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(signedInTitle()).toBeVisible()
  expect(await token()).toBeTruthy()
})

test('the session survives a reload without asking again', async () => {
  await page.reload()
  await expect(signedInTitle()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Create an account' })).toHaveCount(0)
})

test('a transient auth restore failure keeps the stored session until retry', async () => {
  const route = '**/api/auth/me'
  let attempts = 0
  let fail = true
  await page.route(route, async r => {
    attempts += 1
    if (fail) await r.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"temporary"}' })
    else await r.continue()
  })
  const originalToken = await token()
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('Could not restore your session')
  expect(await token()).toBe(originalToken)
  await expect(page.getByRole('button', { name: 'Create an account' })).toHaveCount(0)
  fail = false
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(signedInTitle()).toBeVisible()
  expect(attempts).toBeGreaterThanOrEqual(3)
  await page.unroute(route)
})

test('an expired auth restore clears the session and returns to login', async () => {
  const route = '**/api/auth/me'
  await page.route(route, r => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"expired"}' }))
  await page.reload()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  expect(await token()).toBeNull()
  await page.unroute(route)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(signedInTitle()).toBeVisible()
})

test('floor plan upload -> 3D home built from BATISSE geometry', async () => {
  await enterWorld(page)
  await page.getByRole('button', { name: 'Home Build' }).click()
  await page.getByLabel('Upload floor plan').setInputFiles(PLAN)
  await expect(page.getByRole('status').filter({ hasText: 'Plan applied' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.locator('canvas').first()).toBeVisible()
  await page.screenshot({ path: 'test-results/home-generated.png' })
  await page.locator('.ory-drawer header button[aria-label="Close"]').click().catch(() => undefined)
})

test('keyboard walking moves the player and the position is saved by the backend', async () => {
  // Stand in the open street first: the generated-plan spawn can face a
  // wall of the detected rooms, which would block every direction.
  await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number } }
    win.__oryPlayer.position.set(0, 0, -2)
    win.__oryPlayer.yaw = 0
  })
  const before = await navState()
  await page.locator('canvas').first().click()
  // Walk forward, strafing/turning if the spawn faces a wall in the
  // generated plan: any real keyboard movement must persist server-side.
  const keys = ['w', 'a', 's', 'd']
  await page.keyboard.down('w')
  try {
    await expect.poll(async () => {
      const state = await navState()
      if (!state.saved) return 0
      return before.saved
        ? Math.hypot(state.position.x - before.position.x, state.position.z - before.position.z)
        : Math.hypot(state.position.x, state.position.z) // first save: compare with the default origin
    }, { timeout: 20000 }).toBeGreaterThan(0.5)
  } catch {
    await page.keyboard.up('w')
    for (const key of keys) {
      await page.keyboard.down(key)
      await page.waitForTimeout(800)
      await page.keyboard.up(key)
      const state = await navState()
      if (state.saved && (!before.saved || Math.hypot(state.position.x - before.position.x, state.position.z - before.position.z) > 0.5)) break
    }
    await expect.poll(async () => {
      const state = await navState()
      if (!state.saved) return 0
      return before.saved
        ? Math.hypot(state.position.x - before.position.x, state.position.z - before.position.z)
        : Math.hypot(state.position.x, state.position.z)
    }, { timeout: 15000 }).toBeGreaterThan(0.5)
  } finally {
    await page.keyboard.up('w').catch(() => undefined)
  }

  const after = await navState()
  expect(after.saved).toBe(true)
  await page.screenshot({ path: 'test-results/walking.png' })
})

test('wardrobe page: real WYA data when linked, an honest failure when not', async () => {
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel).toBeVisible()
  const me = await (await page.request.get(`${GATEWAY}/api/auth/me`, { headers: { Authorization: `Bearer ${await token()}` } })).json()
  if (me.services.wya === 'linked') {
    await expect(panel.getByText('Your WYA wardrobe is empty.')).toBeVisible()
  } else {
    await expect(panel.getByRole('alert')).toContainText('still works')
  }
})

test('sign out returns to the one login, and bad credentials are refused', async () => {
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  expect(await token()).toBeNull()

  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('wrong-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid email or password')

  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(signedInTitle()).toBeVisible()
})

test('no uncaught page errors during the journey', async () => {
  expect(pageErrors).toEqual([])
})
