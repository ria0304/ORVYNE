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
const sessionCookie = async () => (await page.context().cookies(GATEWAY)).find(c => c.name === 'orvyne_session')
const navState = async () => {
  const res = await page.request.get(`${GATEWAY}/api/navigation/state`)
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
  expect((await sessionCookie())?.value).toBeTruthy()
  expect(await token()).toBeNull()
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
  const originalCookie = await sessionCookie()
  expect(originalCookie?.value).toBeTruthy()
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('Could not restore your session')
  expect((await sessionCookie())?.value).toBe(originalCookie?.value)
  await expect(page.getByRole('button', { name: 'Create an account' })).toHaveCount(0)
  fail = false
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(signedInTitle()).toBeVisible()
  expect(attempts).toBeGreaterThanOrEqual(3)
  await page.unroute(route)
})

test('an expired auth restore clears the session and returns to login', async () => {
  const route = '**/api/auth/me'
  await page.context().clearCookies()
  await page.route(route, r => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"expired"}' }))
  await page.reload()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  expect(await token()).toBeNull()
  expect(await sessionCookie()).toBeUndefined()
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

test('keyboard walking moves the player and the position is saved for resume', async () => {
  // Current persistence contract (Pack 11): walking updates the live player
  // and the resume save in localStorage (flushed every 8s in play), which
  // restores the position after a reload. (The pre-redesign shell autosaved
  // to /api/navigation/state from the client; the backend endpoints remain
  // for legacy callers.)
  await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number } }
    win.__oryPlayer.position.set(0, 0, -2)
    win.__oryPlayer.yaw = 0
  })
  const livePos = () => page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { x: number; z: number } } }
    return { x: win.__oryPlayer.position.x, z: win.__oryPlayer.position.z }
  })
  const start = await livePos()
  await page.locator('canvas').first().click()
  await page.keyboard.down('w')
  try {
    await expect.poll(async () => {
      const now = await livePos()
      return Math.hypot(now.x - start.x, now.z - start.z)
    }, { timeout: 30000 }).toBeGreaterThan(1.5)
  } finally {
    await page.keyboard.up('w').catch(() => undefined)
  }
  const walked = await livePos()
  await expect.poll(async () => {
    const raw = await page.evaluate(() => localStorage.getItem('ory-save-v1'))
    if (!raw) return 0
    try {
      const parsed = JSON.parse(raw) as { x?: number; z?: number }
      if (typeof parsed.x !== 'number' || typeof parsed.z !== 'number') return 0
      return Math.hypot(parsed.x - start.x, parsed.z - start.z)
    } catch {
      return 0
    }
  }, { timeout: 20000 }).toBeGreaterThan(1.0)
  await page.screenshot({ path: 'test-results/walking.png' })

  await page.reload()
  await enterWorld(page)
  const restored = await livePos()
  expect(Math.hypot(restored.x - walked.x, restored.z - walked.z)).toBeLessThan(2.5)
})

test('wardrobe page: real WYA data when linked, an honest failure when not', async () => {
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel).toBeVisible()
  const me = await (await page.request.get(`${GATEWAY}/api/auth/me`)).json()
  if (me.services.wya === 'linked') {
    await expect(panel.getByText('Your WYA wardrobe is empty.')).toBeVisible()
  } else {
    await expect(panel.getByRole('alert')).toContainText('still works')
  }
})

test('sign out returns to the one login, and bad credentials are refused', async () => {
  await page.locator('.ory-drawer header button[aria-label="Close"]').click().catch(() => undefined)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  expect(await token()).toBeNull()
  expect(await sessionCookie()).toBeUndefined()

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
