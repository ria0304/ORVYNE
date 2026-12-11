import { expect, test, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []
const email = `studio-${Date.now()}@example.com`
const password = 'correct-horse-1'

test.beforeAll(async ({ browser, request }) => {
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password } })
  expect(registration.status()).toBe(201)
  token = (await registration.json()).access_token
  page = await browser.newPage()
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
})

test.afterAll(async () => {
  expect(pageErrors).toEqual([])
  await page.close()
})

test('Studio: explore, build, sell, follow a story and create an album', async () => {
  test.setTimeout(180000)
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible()

  // Explore a destination and persist the discovery.
  const before = await page.getByLabel('World discovery progress').innerText()
  await page.getByRole('button', { name: 'Visit', exact: true }).first().click()
  await expect(page.getByRole('button', { name: 'Visit again' }).first()).toBeVisible()
  await expect(page.getByLabel('World discovery progress')).not.toHaveText(before)
  const visits = await (await page.request.get(`${GATEWAY}/api/world/destinations/visits`, { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(visits.visits.length).toBe(1)

  // Build a scene, transform it, undo, and save it as a creation.
  await page.getByRole('button', { name: 'World editor' }).click()
  await page.getByRole('button', { name: 'Add object' }).click()
  await expect(page.getByRole('option', { name: 'Modern sofa', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'x+' }).click()
  await page.getByRole('button', { name: 'Undo' }).click()
  await page.getByLabel('Creation title').fill(`Studio scene ${Date.now()}`)
  await page.getByRole('button', { name: 'Save creation' }).click()
  await expect(page.getByText('Creation saved')).toBeVisible()

  // The creation is persisted and listed.
  await page.getByRole('button', { name: 'My creations' }).click()
  await expect(page.getByRole('button', { name: 'Open in editor' }).first()).toBeVisible()
  const creations = await (await page.request.get(`${GATEWAY}/api/creations`, { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(creations.creations.length).toBe(1)

  // Submit a marketplace listing (moderation keeps it out of search for now).
  await page.getByRole('button', { name: 'Marketplace' }).click()
  await page.getByLabel('Creation to sell').selectOption({ index: 1 })
  await page.getByRole('button', { name: 'Submit listing' }).click()
  await expect(page.getByText('Listing submitted for moderation')).toBeVisible()

  // Start a story and complete its first objective.
  await page.getByRole('button', { name: 'Stories' }).click()
  await page.getByRole('button', { name: 'Start', exact: true }).first().click()
  await expect(page.getByRole('button', { name: 'Complete objective' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Complete objective' }).first().click()

  // Create a private album.
  await page.getByRole('button', { name: 'Albums' }).click()
  await page.getByLabel('Album title').fill(`Studio album ${Date.now()}`)
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Open' }).first()).toBeVisible()
})

test('Studio: the world editor renders a live 3D viewport', async () => {
  test.setTimeout(120000)
  await page.goto('/studio')
  await page.getByRole('button', { name: 'World editor' }).click()
  const viewport = page.getByTestId('editor-viewport')
  await expect(viewport).toBeVisible()
  await expect(viewport.locator('canvas')).toBeVisible()
  await page.getByRole('button', { name: 'Add object' }).click()
  await expect(page.getByRole('option', { name: 'Modern sofa', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Rotate', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Rotate', exact: true })).toHaveAttribute('aria-pressed', 'true')
})

test('Studio: an entry in the destination catalogue opens its real 3D venue', async () => {
  test.setTimeout(120000)
  await page.goto('/studio')
  await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
  const venue = page.getByTestId('venue-canvas')
  await expect(venue).toBeVisible()
  await expect(venue.locator('canvas')).toBeVisible()
  await expect(page.getByRole('status', { name: 'Venue performance' })).toContainText('fps', { timeout: 20000 })
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(600)
  await page.keyboard.up('KeyW')
  await page.keyboard.press('KeyE')
  await page.getByRole('button', { name: 'Leave venue' }).click()
  await expect(page.getByTestId('venue-canvas')).toHaveCount(0)
})
