import { test, expect, type Page } from '@playwright/test'
import { enterWorld } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  const email = `gamification-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
})

test.afterAll(async () => {
  expect(pageErrors).toEqual([])
  await page.close()
})

test('progression, Style Passport, room function/harmony, and housewarming XP persist', async () => {
  test.setTimeout(180000)
  await page.goto('/')
  await enterWorld(page)
  const skipTour = page.getByRole('button', { name: 'Skip tour' })
  if (await skipTour.isVisible().catch(() => false)) await skipTour.click()
  const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()

  // Sidebar progression surface (current shell equivalent of the retired
  // KeyO World overview mastery panel).
  await expect(page.locator('.ory-side-profile')).toContainText(/Lv \d+ · /)
  await expect(page.locator('.ory-side-xp')).toContainText(/XP/)

  // Style Daybook opens on its Passport tab; it shows rank, level and title.
  await page.getByRole('button', { name: 'Style Passport' }).click()
  const passport = page.locator('.ory-drawer[aria-label="Style Daybook"]')
  await expect(passport).toBeVisible()
  await expect(passport.locator('.ory-passport-card')).toContainText(/Newcomer · Level \d+ ·/, { timeout: 15000 })
  await passport.getByRole('button', { name: 'Close' }).click()

  // Home Build: assign a room function, save, and verify Interior harmony.
  await page.getByRole('button', { name: 'Home Build' }).click()
  const home = page.locator('.ory-drawer[aria-label="Home build"]')
  await expect(home).toBeVisible()
  const roomFn = home.getByLabel(/Function for /).first()
  await expect(roomFn).toHaveValue(/.+/)
  await roomFn.selectOption('studio')
  await expect(roomFn).toHaveValue('studio')
  await home.getByRole('button', { name: 'Save home' }).click()
  await expect(home.getByRole('status').filter({ hasText: 'Home saved' })).toBeVisible({ timeout: 20000 })
  await expect(home.getByText(/Interior harmony/)).toBeVisible()

  // Invite the neighbours: deterministic housewarming awards Architect XP and
  // reports the harmony score.
  await home.getByRole('button', { name: 'Invite the neighbours' }).click()
  await expect(home.getByRole('status').filter({ hasText: /Housewarming warm \(\+\d+ XP\)\. Harmony \d+\/100\./ }))
    .toBeVisible({ timeout: 20000 })

  const auth = { Authorization: `Bearer ${token}` }
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/identity/progress`, { headers: auth })
    return res.ok() ? (await res.json()).mastery?.global_xp ?? 0 : 0
  }, { timeout: 10000 }).toBeGreaterThan(0)

  // Persistence across reload: Style Passport and the saved room function remain.
  await page.reload()
  await enterWorld(page)
  const skipRestoredTour = page.getByRole('button', { name: 'Skip tour' })
  if (await skipRestoredTour.isVisible().catch(() => false)) await skipRestoredTour.click()
  const dismissRestoredForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissRestoredForecast.isVisible().catch(() => false)) await dismissRestoredForecast.click()
  await page.getByRole('button', { name: 'Style Passport' }).click()
  const restoredPassport = page.locator('.ory-drawer[aria-label="Style Daybook"]')
  await expect(restoredPassport.locator('.ory-passport-card')).toContainText(/Newcomer · Level \d+ ·/, { timeout: 15000 })
  await restoredPassport.getByRole('button', { name: 'Close' }).click()

  await page.getByRole('button', { name: 'Home Build' }).click()
  const restoredHome = page.locator('.ory-drawer[aria-label="Home build"]')
  await expect(restoredHome).toBeVisible()
  await expect(restoredHome.getByLabel(/Function for /).first()).toHaveValue('studio')
  await expect(restoredHome.getByText(/Interior harmony/)).toBeVisible()
})
