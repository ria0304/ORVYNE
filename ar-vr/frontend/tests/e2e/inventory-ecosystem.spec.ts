import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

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

const openInventory = async () => {
  await page.keyboard.press('KeyI')
  return page.getByRole('dialog', { name: 'Inventory' })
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
  await page.keyboard.press('Escape')
})

test('inventory stacks survive a reload and can be taken back from storage', async () => {
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  const inv = await openInventory()
  await expect(inv.getByRole('button', { name: 'Storage slot 1: wya-garment' })).toContainText('×2')
  await inv.getByRole('button', { name: 'Storage slot 1: wya-garment' }).click()
  await inv.getByRole('button', { name: 'Take from storage' }).click()
  await expect(inv.getByRole('button', { name: 'Inventory slot 1: wya-garment' })).toContainText('×2')
  await expect(inv.getByRole('button', { name: 'Storage slot 1: empty' })).toBeVisible()
  await inv.getByRole('button', { name: 'Remove one' }).click()
  await expect(inv.getByRole('button', { name: 'Inventory slot 1: wya-garment' })).not.toContainText('×2')
  await page.keyboard.press('Escape')
})
