import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

/**
 * Single-login journey in a real browser against a live gateway + BATISSE.
 * Needs: BATISSE on 9001, ORVYNE gateway on 8001, frontend on 5173.
 * WYA / TryOn are optional here; the test asserts the honest "not linked" state when they are down.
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

test('the only login: register once and land signed in', async () => {
  await page.goto('/')
  await expect(page.getByRole('form', { name: 'Sign in' })).toBeVisible()
  await page.getByRole('button', { name: /Create an account/ }).click()
  await page.getByLabel('Name').fill('E2E User')
  await page.getByLabel('Full body photo (for your avatar)').setInputFiles({
    name: 'body.png',
    mimeType: 'image/png',
    buffer: Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c63f80f0000000101005be6d5b30000000049454e44ae426082', 'hex'),
  })
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText(email)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  expect(await token()).toBeTruthy()
})

test('the session survives a reload without asking again', async () => {
  await page.reload()
  await expect(page.getByText(email)).toBeVisible()
  await expect(page.getByRole('form', { name: 'Sign in' })).toHaveCount(0)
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
  await expect(page.getByRole('alert', { name: 'Session restore' })).toContainText('Could not restore your session')
  expect(await token()).toBe(originalToken)
  await expect(page.getByRole('form', { name: 'Sign in' })).toHaveCount(0)
  fail = false
  await page.getByRole('button', { name: 'Retry session restore' }).click()
  await expect(page.getByText(email)).toBeVisible()
  expect(attempts).toBeGreaterThanOrEqual(3)
  await page.unroute(route)
})

test('an expired auth restore clears the session and returns to login', async () => {
  const route = '**/api/auth/me'
  await page.route(route, r => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"expired"}' }))
  await page.reload()
  await expect(page.getByRole('form', { name: 'Sign in' })).toBeVisible()
  expect(await token()).toBeNull()
  await page.unroute(route)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(email)).toBeVisible()
})

test('floor plan upload -> scale -> 3D home built from BATISSE geometry', async () => {
  await page.getByRole('link', { name: 'World' }).click()
  await expect(page.getByText(/Starter home · \d+ Orvyne Lane/)).toBeVisible()

  await page.getByLabel('Floor plan file').setInputFiles(PLAN)

  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()

  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(page.getByText(/geometry derived · 3 rooms/)).toBeVisible()
  await expect(page.locator('canvas').first()).toBeVisible()
  await page.screenshot({ path: 'test-results/home-generated.png' })
})

test('keyboard walking moves the player and the position is saved by the backend', async () => {
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) {
    await welcome.getByRole('button', { name: 'Got it' }).click()
  }
  const before = await navState()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await page.locator('canvas').first().hover()
  await page.keyboard.down('KeyW')
  try {
    await expect.poll(async () => {
      const state = await navState()
      if (!state.saved) return 0
      return before.saved
        ? Math.hypot(state.position.x - before.position.x, state.position.z - before.position.z)
        : Math.hypot(state.position.x, state.position.z) // first save: compare with the default origin
    }, { timeout: 15000 }).toBeGreaterThan(0.5)
  } finally {
    await page.keyboard.up('KeyW')
  }

  const after = await navState()
  expect(after.saved).toBe(true)
  await page.screenshot({ path: 'test-results/walking.png' })
})

test('wardrobe page: real WYA data when linked, an honest failure when not', async () => {
  await page.getByRole('link', { name: 'WYA' }).click()
  const me = await (await page.request.get(`${GATEWAY}/api/auth/me`, { headers: { Authorization: `Bearer ${await token()}` } })).json()
  await page.getByRole('button', { name: /Browse Wardrobe/ }).click()
  if (me.services.wya === 'linked') {
    await expect(page.getByText('Your WYA wardrobe is empty.')).toBeVisible()   // a brand-new WYA account has no garments
  } else {
    await expect(page.getByRole('status')).toContainText('Wardrobe browse failed')
  }
})

test('sign out returns to the one login, and bad credentials are refused', async () => {
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('form', { name: 'Sign in' })).toBeVisible()
  expect(await token()).toBeNull()

  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('wrong-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid email or password')

  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(email)).toBeVisible()
})

test('no uncaught page errors during the journey', async () => {
  expect(pageErrors).toEqual([])
})
