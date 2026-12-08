import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const FIXTURE = fileURLToPath(new URL('../../src/lib/__fixtures__/batisse-door-geometry.json', import.meta.url))
const GEOMETRY = JSON.parse(readFileSync(FIXTURE, 'utf8'))

test('NPC walks from a home room through the exterior connector to a venue and returns', async ({ page, request }) => {
  test.setTimeout(300_000)
  const email = `npc-navigation-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string
  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), token)
  await page.route('**/api/batisse/geometry', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ ready_for_3d: true, geometry: GEOMETRY }),
  }))
  await page.route('**/api/npcs**', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ npcs: [{
      npc_id: 'traveler', name: 'Traveler', role: 'guide', color: '#22c55e', room_id: 'room-a',
      activity: 'walking', dialogue: 'On my way.', offset: [0, 0, 0], enabled: true, history: [],
    }] }),
  }))

  await page.goto('/batisse')
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await page.keyboard.press('KeyO')
  const world = page.getByRole('dialog', { name: 'World overview' })
  const destination = world.getByRole('combobox', { name: 'Traveler destination' })
  await expect(destination).toBeVisible()
  await destination.selectOption('velaris-atelier')
  const status = world.getByRole('status', { name: 'Traveler navigation' })
  await expect(status).toHaveAttribute('data-state', 'moving')
  const initialPosition = await status.getAttribute('data-position')
  await expect.poll(() => status.getAttribute('data-location'), { timeout: 15000 }).toBe('district:entry')
  await expect.poll(() => status.getAttribute('data-position'), { timeout: 10000 }).not.toBe(initialPosition)
  await expect(status).toHaveAttribute('data-location', 'velaris-atelier', { timeout: 90000 })
  await expect(status).toHaveAttribute('data-state', 'idle')

  await destination.selectOption('')
  await expect.poll(() => status.getAttribute('data-location'), { timeout: 150000 }).toBe('room-a')
  await expect(status).toHaveAttribute('data-state', 'idle')

  const closeDoor = world.getByRole('button', { name: /Close door for Room A/ })
  await closeDoor.click()
  await expect(world.getByRole('button', { name: /Open door for Room A/ })).toBeVisible()
  await destination.selectOption('velaris-atelier')
  await expect(status).toHaveAttribute('data-state', 'unreachable')
  const blockedAt = await status.getAttribute('data-position')
  await page.waitForTimeout(1200)
  expect(await status.getAttribute('data-position')).toBe(blockedAt)
  await expect(page.locator('canvas').first()).toBeVisible()
})
