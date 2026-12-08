import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  const email = `world-${Date.now()}@example.com`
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

test('world overview assigns rooms, tracks discovery and persists weather', async () => {
  test.setTimeout(180000)
  await enterWorld()
  await expect(page.getByRole('img', { name: /Minimap: \d+ of \d+ rooms discovered/ })).toBeVisible()

  await page.keyboard.press('KeyO')
  const world = page.getByRole('dialog', { name: 'World overview' })
  await expect(world).toBeVisible()
  await expect(world.getByRole('progressbar', { name: 'Rooms discovered' })).toBeVisible()
  await expect(world.getByRole('status', { name: 'Next room' })).toBeVisible()
  const roomFunction = world.getByRole('combobox', { name: /Room function for/ }).first()
  await expect(roomFunction).toBeVisible()
  await roomFunction.selectOption('wardrobe')
  const weather = world.getByRole('combobox', { name: 'World weather' })
  await weather.selectOption('rain')
  await expect(weather).toHaveValue('rain')
  await world.getByRole('combobox', { name: 'World season' }).selectOption('autumn')
  const door = world.getByRole('button', { name: /Close door for/ }).first()
  await door.click()
  await expect(world.getByRole('button', { name: /Open door for/ }).first()).toBeVisible()
  await page.keyboard.press('Escape')

  const auth = { Authorization: `Bearer ${token}` }
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/world/state`, { headers: auth })
    return res.ok() ? (await res.json()).weather : null
  }).toBe('rain')
  const saved = await (await page.request.get(`${GATEWAY}/api/world/state`, { headers: auth })).json()
  expect(saved.visited_rooms.length).toBeGreaterThan(0)
  expect(saved.season).toBe('autumn')
  await expect.poll(async () => {
    const state = await (await page.request.get(`${GATEWAY}/api/world/state`, { headers: auth })).json()
    return Object.values(state.door_states ?? {})
  }).toContain(false)
  const assignments = await (await page.request.get(`${GATEWAY}/api/integrate/room-assignments`, { headers: auth })).json()
  expect(Object.values(assignments.assignments)).toContain('wardrobe')

  await page.reload()
  await enterWorld()
  await page.keyboard.press('KeyO')
  const restored = page.getByRole('dialog', { name: 'World overview' })
  await expect(restored.getByRole('combobox', { name: /Room function for/ }).first()).toHaveValue('wardrobe')
  await expect(restored.getByRole('combobox', { name: 'World weather' })).toHaveValue('rain')
  await expect(restored.getByRole('combobox', { name: 'World season' })).toHaveValue('autumn')
  await expect(restored.getByRole('button', { name: /Open door for/ }).first()).toBeVisible()

  await restored.getByRole('button', { name: 'Talk to Orin' }).click()
  await expect(restored.getByRole('status', { name: 'Conversation reply' })).toContainText('There is always time for tea.')
  await restored.getByLabel('Mia present').uncheck()
  await expect(restored.getByRole('button', { name: 'Talk to Mia' })).toBeDisabled()
  await restored.getByLabel('Mia present').check()

  const npcs = await (await page.request.get(`${GATEWAY}/api/npcs?hour=8`, { headers: auth })).json()
  const orin = npcs.npcs.find((npc: { npc_id: string }) => npc.npc_id === 'orin')
  expect(orin.history.length).toBeGreaterThan(0)
  expect(orin.offset).toEqual([-0.7, 0, 0.4])
})
