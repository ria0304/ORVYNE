import { expect, test, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []
const email = `venue-${Date.now()}@example.com`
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

test('venue exploration and the venue editor share one persisted scene', async ({ request }) => {
  test.setTimeout(180000)
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible()

  await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
  const venue = page.getByRole('dialog', { name: /venue$/ })
  await expect(venue).toBeVisible({ timeout: 30000 })
  const venueId = await venue.getAttribute('data-venue-id')
  expect(venueId).toBeTruthy()
  await expect(page.getByTestId('venue-canvas')).toBeVisible()
  await expect(page.getByRole('status', { name: 'Venue performance' })).toContainText('fps', { timeout: 30000 })
  await expect(venue).toHaveAttribute('data-custom-objects', '0')

  await page.getByRole('button', { name: 'Edit venue' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Editing venue:' })).toBeVisible()
  await expect(page.getByTestId('editor-viewport')).toBeVisible()

  await page.getByRole('button', { name: 'Add object' }).click()
  await expect(page.getByRole('option', { name: 'Modern sofa', exact: true })).toHaveAttribute('aria-selected', 'true')

  // Real marquee selection: drag a rectangle across the viewport while in marquee mode.
  await page.getByRole('button', { name: 'Marquee select' }).click()
  const viewport = page.getByTestId('editor-viewport')
  const box = await viewport.boundingBox()
  if (!box) throw new Error('viewport has no box')
  await page.mouse.move(box.x + 8, box.y + 8)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width - 8, box.y + box.height - 8, { steps: 6 })
  await page.mouse.up()
  await expect(page.getByRole('option', { name: 'Modern sofa', exact: true })).toHaveAttribute('aria-selected', 'true')

  await page.getByRole('button', { name: 'Save creation' }).click()
  await expect(page.getByText('Venue layout saved')).toBeVisible({ timeout: 30000 })

  const returned = page.getByRole('dialog', { name: /venue$/ })
  await expect(returned).toBeVisible({ timeout: 30000 })
  await expect(returned).toHaveAttribute('data-custom-objects', '1')

  const mine = await (await request.get(`${GATEWAY}/api/creations?venue_id=${venueId}`, { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(mine.creations).toHaveLength(1)
  expect(mine.creations[0].venue_id).toBe(venueId)
  const detail = await (await request.get(`${GATEWAY}/api/creations/${mine.creations[0].creation_id}`, { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(detail.data.objects).toHaveLength(1)
  expect(detail.data.objects[0].asset_id).toBe('sofa-modern')

  // A second account cannot see the first user's private venue layout.
  const other = await request.post(`${GATEWAY}/api/auth/register`, { data: { email: `venue-other-${Date.now()}@example.com`, password } })
  const otherToken = (await other.json()).access_token
  const theirs = await (await request.get(`${GATEWAY}/api/creations?venue_id=${venueId}`, { headers: { Authorization: `Bearer ${otherToken}` } })).json()
  expect(theirs.creations).toHaveLength(0)

  await page.getByRole('button', { name: 'Leave venue' }).click()
  await expect(returned).toBeHidden()
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible()
})

test('every catalogue destination offers a real 3D venue', async () => {
  await page.getByRole('button', { name: 'Explore' }).click()
  const available = page.getByText('3D venue available')
  const unavailable = page.getByText('Discovery catalogue only · no 3D venue built yet')
  await expect(available.first()).toBeVisible()
  expect(await available.count()).toBe(await page.getByRole('button', { name: 'Enter 3D venue' }).count())
  expect(await unavailable.count()).toBe(0)
})
