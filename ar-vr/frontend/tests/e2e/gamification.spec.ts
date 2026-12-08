import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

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

const enterWorld = async () => {
  await page.goto('/batisse')
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
}

test('N27-N30 mastery, room harmony, and offline-safe commission journey', async () => {
  await enterWorld()

  // Open World overview (O)
  await page.keyboard.press('KeyO')
  const world = page.getByRole('dialog', { name: 'World overview' })
  await expect(world).toBeVisible()

  // 1. Lifestyle Mastery & Title selector
  await expect(world.getByText(/Lifestyle Mastery · Lv \d+/)).toBeVisible()
  await expect(world.getByLabel('Active mastery title')).toHaveValue('Newcomer')

  // 2. Assign a room function and verify Room Harmony updates
  const roomFn = world.getByRole('combobox', { name: /Room function for/ }).first()
  await roomFn.selectOption('living')
  await expect(world.getByText(/Home Harmony avg:/)).toBeVisible()

  // 3. Accept an offline-safe commission (Cozy Room Glow-Up -> place furniture)
  const commissionsSection = world.getByRole('region', { name: 'Commissions' })
  await expect(commissionsSection).toBeVisible()
  await commissionsSection.getByRole('button', { name: 'Accept' }).first().click()
  await page.keyboard.press('Escape')

  // Place starter lamp (slot 1) with F
  await page.keyboard.press('Digit1')
  await page.keyboard.press('KeyF')

  // Reopen World overview, claim reward if ready, and verify persistence across reload
  await page.keyboard.press('KeyO')
  const worldAfter = page.getByRole('dialog', { name: 'World overview' })
  const claimBtn = worldAfter.getByRole('button', { name: 'Claim reward' })
  if (await claimBtn.count()) {
    await claimBtn.first().click()
  }

  const auth = { Authorization: `Bearer ${token}` }
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/identity/progress`, { headers: auth })
    return res.ok() ? (await res.json()).mastery?.global_xp ?? 0 : 0
  }).toBeGreaterThan(0)

  await page.reload()
  await enterWorld()
  await page.keyboard.press('KeyO')
  const restored = page.getByRole('dialog', { name: 'World overview' })
  await expect(restored.getByText(/Lifestyle Mastery · Lv \d+/)).toBeVisible()
  await expect(restored.getByText(/Home Harmony avg:/)).toBeVisible()
})
