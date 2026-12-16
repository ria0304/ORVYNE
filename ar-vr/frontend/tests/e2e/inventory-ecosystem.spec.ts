import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'
import { enterWorld as sharedEnterWorld, enterWorldWithPlan } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  const email = `inventory-${Date.now()}@example.com`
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

// Current-shell entry: title flow via shared helpers; the plan-generated
// home is uploaded once (Home Build drawer) and saved, then reused.
let homeGenerated = false
const enterWorld = async () => {
  await page.goto('/')
  if (!homeGenerated) {
    await enterWorldWithPlan(page, PLAN)
    homeGenerated = true
  } else {
    await sharedEnterWorld(page)
  }
}

// Current shell: the inventory manager lives in the Shop & Inventory
// drawer (below the mall catalogue), opened from the sidebar.
const openInventory = async () => {
  const skipTour = page.getByRole('button', { name: 'Skip tour' })
  if (await skipTour.isVisible().catch(() => false)) await skipTour.click()
  const briefing = page.getByRole('dialog', { name: 'New mission' })
  if (await briefing.isVisible().catch(() => false)) {
    await briefing.getByRole('button', { name: 'Explore first' }).click()
  }
  await page.getByRole('button', { name: 'Shop & Inventory' }).click()
  const inv = page.locator('.ory-drawer')
  await expect(inv.getByRole('region', { name: 'Inventory manager' })).toBeVisible({ timeout: 30000 })
  return inv
}

const closeInventory = async () => {
  await page.locator('.ory-drawer header button[aria-label="Close"]').click()
}

test('inventory exposes searchable categories, quantities and storage', async () => {
  await enterWorld()
  const inv = await openInventory()
  await expect(inv.getByRole('region', { name: 'Storage slots' }).getByRole('button')).toHaveCount(24)
  await inv.getByRole('textbox', { name: 'Search items' }).fill('wya')
  await expect(inv.getByRole('button', { name: 'Add wya-garment to slot' })).toBeVisible()
  await expect(inv.getByRole('button', { name: 'Add lamp to slot' })).toHaveCount(0)
  const search = inv.getByRole('textbox', { name: 'Search items' })
  await search.press('ControlOrMeta+A')
  await search.press('Backspace')
  await expect(search).toHaveValue('')
  await inv.getByRole('combobox', { name: 'Item category' }).selectOption('clothing')
  await expect(inv.getByRole('button', { name: 'Add tryon-preview to slot' })).toBeVisible()
  await expect(inv.getByRole('button', { name: 'Add lamp to slot' })).toHaveCount(0)
  await inv.getByRole('combobox', { name: 'Item category' }).selectOption('all')
  await inv.getByRole('button', { name: 'Add wya-garment to slot' }).click()
  await inv.getByRole('button', { name: 'Add wya-garment to slot' }).click()
  await expect(inv.getByRole('status', { name: 'Selected item' })).toContainText('WYA garment ×2')
  await expect(inv.getByRole('button', { name: 'Inventory slot 1: wya-garment' })).toContainText('×2')
  await inv.getByRole('button', { name: 'Move to storage' }).click()
  await expect(inv.getByRole('button', { name: 'Storage slot 1: wya-garment' })).toContainText('×2')
  await expect(inv.getByRole('status', { name: 'Selected item' })).toContainText('Saved')
  await closeInventory()
})

test('inventory stacks survive a reload and can be taken back from storage', async () => {
  await page.reload()
  await enterWorld()
  const inv = await openInventory()
  await expect(inv.getByRole('button', { name: 'Storage slot 1: wya-garment' })).toContainText('×2')
  await inv.getByRole('button', { name: 'Storage slot 1: wya-garment' }).click()
  await inv.getByRole('button', { name: 'Take from storage' }).click()
  await expect(inv.getByRole('button', { name: 'Inventory slot 1: wya-garment' })).toContainText('×2')
  await expect(inv.getByRole('button', { name: 'Storage slot 1: empty' })).toBeVisible()
  await inv.getByRole('button', { name: 'Remove one' }).click()
  await expect(inv.getByRole('button', { name: 'Inventory slot 1: wya-garment' })).not.toContainText('×2')
  await closeInventory()
})
