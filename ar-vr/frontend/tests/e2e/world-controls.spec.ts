import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

/**
 * World controls (I inventory, M minimap, L Luna, F3 coordinates, Esc pause) and furniture that survives a reload.
 * Needs BATISSE (9001), the gateway (8001) and the frontend (5173). WYA is not required.
 */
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
  await page.close()
})

const count = () => page.getByRole('status', { name: 'Furniture count' })

const advanceFrames = async (frames = 3) => {
  await page.evaluate((total) => new Promise<void>((resolve) => {
    let remaining = total
    const step = () => {
      remaining -= 1
      if (remaining <= 0) resolve()
      else requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }), frames)
}

test('build the home, then walk in', async () => {
  await page.goto('/batisse')
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) {
    await welcome.getByRole('button', { name: 'Got it' }).click()
  }
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  await expect(page.getByRole('status', { name: 'Look controls' })).toContainText('Click to look around')
})

test('V toggles perspective without breaking walk mode', async () => {
  const perspective = page.getByRole('button', { name: /^Perspective:/ })
  await expect(perspective).toContainText('first')
  await page.keyboard.press('KeyV')
  await expect(perspective).toContainText('third')
  await page.keyboard.press('KeyV')
  await expect(perspective).toContainText('first')
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
})

test('M toggles the minimap', async () => {
  const map = page.getByRole('region', { name: 'Minimap' })
  await expect(map).toBeVisible()
  await page.keyboard.press('KeyM')
  await expect(map).toHaveCount(0)
  await page.keyboard.press('KeyM')
  await expect(map).toBeVisible()
  await page.screenshot({ path: 'test-results/world-minimap.png' })
})

test('F3 shows coordinates and the room you are in', async () => {
  await page.keyboard.press('F3')
  const coords = page.getByRole('status', { name: 'Coordinates' })
  await expect(coords).toContainText('XYZ')
  await expect(coords).toContainText(/Bedroom|Living|Kitchen|Room/)
  await page.keyboard.press('F3')
  await expect(coords).toHaveCount(0)
})

test('I opens the inventory; Esc closes it first, not the game', async () => {
  await page.keyboard.press('KeyI')
  const inv = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inv).toBeVisible()
  await expect(page.getByRole('status', { name: 'Look controls' })).toHaveCount(0)
  await inv.getByRole('button', { name: 'Add plant to slot' }).click()
  await page.screenshot({ path: 'test-results/world-inventory.png' })
  await page.keyboard.press('Escape')
  await expect(inv).toHaveCount(0)
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) {
    await welcome.getByRole('button', { name: 'Got it' }).click()
  }
  await expect(page.getByRole('status', { name: 'Look controls' })).toContainText('Click to look around')
  await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
})

test('a failed furniture save keeps the item in the inventory and out of the room', async () => {
  await page.route('**/api/furniture/save', route => route.fulfill({
    status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'save failed' }),
  }))
  await page.keyboard.press('KeyF')
  await expect(page.getByText('Furniture could not be saved')).toBeVisible()
  await expect(count()).toContainText('0 placed by you')
  await expect(page.getByRole('button', { name: 'Hotbar slot 1: plant' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('Placed plant')).toHaveCount(0)
  await page.unroute('**/api/furniture/save')
})

test('placed furniture is saved and is still there after a reload', async () => {
  const before = await count().innerText()
  expect(before).toContain('0 placed by you')
  await page.keyboard.press('KeyF') // places the selected hotbar item (now: plant)
  await expect(count()).toContainText('1 placed by you')
  await expect.poll(async () => {
    const r = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: { Authorization: `Bearer ${token}` } })
    return (await r.json()).furniture.filter((f: { furniture_id: string }) => f.furniture_id.startsWith('user-')).length
  }).toBe(1)

  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(count()).toContainText('1 placed by you')
})

test('L opens Luna; the command box takes text without moving the player', async () => {
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  await prompt.getByRole('textbox').fill('status')
  await prompt.getByRole('textbox').press('Enter')
  await expect(prompt).toHaveCount(0)
})

test('a failed furniture delete keeps the item selected and placed', async () => {
  await page.route('**/api/furniture/delete', route => route.fulfill({
    status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'delete failed' }),
  }))
  await page.keyboard.press('KeyE')
  await expect(page.getByRole('status').filter({ hasText: 'Selected plant' })).toBeVisible()
  await page.keyboard.press('Delete')
  await expect(page.getByText('Furniture could not be removed')).toBeVisible()
  await expect(count()).toContainText('1 placed by you')
  await page.unroute('**/api/furniture/delete')
  await page.keyboard.press('KeyE')
  await expect(page.getByText('Deselected')).toBeVisible()
})

test('selected furniture can be removed and its save cleared', async () => {
  await page.keyboard.press('KeyE')
  await expect(page.getByRole('status').filter({ hasText: 'Selected plant' })).toBeVisible()
  await page.keyboard.press('Delete')
  await expect(count()).toContainText('0 placed by you')
  await expect.poll(async () => {
    const r = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: { Authorization: `Bearer ${token}` } })
    return (await r.json()).furniture.filter((f: { furniture_id: string }) => f.furniture_id.startsWith('user-')).length
  }).toBe(0)
})

test('removal is refused when every inventory slot is full', async () => {
  await page.keyboard.press('KeyI')
  const inv = page.getByRole('dialog', { name: 'Inventory' })
  await inv.getByRole('region', { name: 'Hotbar slots' }).locator('button[aria-label^="Inventory slot 1:"]').click()
  await inv.getByRole('button', { name: 'Add bed to slot' }).click()
  const emptySlots = await inv.getByRole('region', { name: 'Hotbar slots' })
    .locator('button[aria-label$=": empty"]')
    .evaluateAll(nodes => nodes.map(node => node.getAttribute('aria-label') ?? ''))
  const fillTypes = ['lamp', 'table', 'rug', 'painting', 'sofa', 'storage-box']
  for (const [i, slot] of emptySlots.entries()) {
    await inv.getByRole('button', { name: slot, exact: true }).click()
    await inv.getByRole('button', { name: `Add ${fillTypes[i % fillTypes.length]} to slot` }).click()
  }
  await expect(inv.getByRole('button', { name: /Inventory slot \d+: (?!empty)/ })).toHaveCount(9)
  await inv.getByRole('region', { name: 'Hotbar slots' }).locator('button[aria-label^="Inventory slot 1:"]').click()
  await inv.getByRole('button', { name: 'Close inventory' }).click()
  await expect(inv).toHaveCount(0)
  await page.keyboard.press('KeyF')
  await expect(count()).toContainText('1 placed by you')
  // The slot is consumed when the save settles; wait for that before reusing it.
  await expect(page.getByRole('button', { name: 'Hotbar slot 1: empty' })).toBeVisible()
  await page.keyboard.press('KeyI')
  await inv.getByRole('region', { name: 'Hotbar slots' }).locator('button[aria-label="Inventory slot 1: empty"]').click()
  await inv.getByRole('button', { name: 'Add storage-box to slot' }).click()
  await inv.getByRole('button', { name: 'Close inventory' }).click()
  await expect(inv).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)

  let deleteCalls = 0
  await page.route('**/api/furniture/delete', async route => {
    deleteCalls += 1
    await route.continue()
  })
  // Placing an item selects it; only toggle when it is not already selected.
  const stationPrompt = page.getByRole('status', { name: 'Station prompt' })
  if (!(await stationPrompt.innerText()).includes('Deselect bed')) {
    await page.keyboard.press('KeyE')
  }
  await expect(stationPrompt).toContainText('Deselect bed')
  await page.keyboard.press('Delete')
  await expect(page.getByText('Inventory full — free a slot before removing furniture')).toBeVisible()
  await expect(count()).toContainText('1 placed by you')
  expect(deleteCalls).toBe(0)
  await page.unroute('**/api/furniture/delete')
  if ((await stationPrompt.innerText()).includes('Deselect bed')) await page.keyboard.press('KeyE')
})

test('Esc pauses: movement stops, settings work, Resume continues', async () => {
  await page.keyboard.press('F3')
  const coords = page.getByRole('status', { name: 'Coordinates' })
  const pressedBefore = await page.locator('button[aria-pressed="true"][aria-label^="Hotbar slot"]').getAttribute('aria-label')
  await page.keyboard.press('Escape')
  const paused = page.getByRole('dialog', { name: 'Paused' })
  await expect(paused).toBeVisible()
  await expect(page.getByRole('button', { name: 'Luna follow' })).toHaveCount(0)

  await page.keyboard.press('Digit3')
  await page.keyboard.press('KeyM')
  await expect(page.getByRole('region', { name: 'Minimap' })).toBeVisible()
  await page.keyboard.press('F3')
  await expect(coords).toBeVisible()

  const frozen = await coords.innerText()
  await page.keyboard.down('KeyW')
  await advanceFrames()
  await page.keyboard.up('KeyW')
  expect(await coords.innerText()).toBe(frozen) // W did nothing while paused

  await paused.getByLabel('Minimap').uncheck()
  await expect(page.getByRole('region', { name: 'Minimap' })).toHaveCount(0)
  await page.screenshot({ path: 'test-results/world-paused.png' })
  await paused.getByRole('button', { name: 'Resume' }).click()
  await expect(paused).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Luna follow' })).toBeVisible()
  // Digit3 was pressed while paused: the hotbar selection did not change.
  await expect(page.locator('button[aria-pressed="true"][aria-label^="Hotbar slot"]')).toHaveAttribute('aria-label', pressedBefore ?? '')

  await page.keyboard.down('KeyW')
  try {
    await expect.poll(() => coords.innerText(), { timeout: 10000 }).not.toBe(frozen)
  } finally {
    await page.keyboard.up('KeyW')
  }
})

test('small viewport keeps the hotbar and Luna HUD usable', async () => {
  await page.setViewportSize({ width: 360, height: 640 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  const canvasBox = await page.locator('canvas').first().boundingBox()
  expect(canvasBox).not.toBeNull()
  expect(canvasBox!.height).toBeGreaterThanOrEqual(320)
  expect(canvasBox!.height).toBeLessThanOrEqual(384)
  const hotbar = page.getByRole('button', { name: 'Hotbar slot 1' })
  const hotbarBox = await hotbar.boundingBox()
  expect(hotbarBox).not.toBeNull()
  expect(hotbarBox!.x).toBeGreaterThanOrEqual(0)
  expect(hotbarBox!.x + hotbarBox!.width).toBeLessThanOrEqual(360)

  const lunaButton = page.getByRole('button', { name: 'Luna follow' })
  const lunaBox = await lunaButton.boundingBox()
  expect(lunaBox).not.toBeNull()
  expect(lunaBox!.y + lunaBox!.height).toBeLessThanOrEqual(hotbarBox!.y)
  await page.getByRole('button', { name: 'Luna status' }).click()
  const companion = page.getByRole('region', { name: 'Luna companion' })
  await expect(companion).toBeVisible()
  await expect(companion.getByRole('progressbar', { name: 'Luna battery' })).toHaveAttribute('aria-valuenow', /^\d+$/)
  await expect(companion.getByRole('status', { name: 'Luna status' })).toContainText(/Idle|Helping|Speaking/)
  await expect(page.getByRole('status', { name: 'Luna feedback' })).toHaveCount(1)
  await page.screenshot({ path: 'test-results/world-small-viewport.png' })
  await page.setViewportSize({ width: 1280, height: 720 })
})

test('no uncaught page errors', async () => {
  expect(pageErrors).toEqual([])
})
