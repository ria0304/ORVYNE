import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const FIXTURE = fileURLToPath(new URL('../../src/lib/__fixtures__/batisse-door-geometry.json', import.meta.url))
const GEOMETRY = JSON.parse(readFileSync(FIXTURE, 'utf8'))

test('player enters the parked cruiser, drives with steering and exits safely', async ({ page, request }) => {
  test.setTimeout(120000)
  const registration = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: `vehicle-${Date.now()}@example.com`, password: 'correct-horse-1' },
  })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string
  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), token)
  await page.route('**/api/batisse/geometry', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ ready_for_3d: true, geometry: GEOMETRY }),
  }))

  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/batisse')
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  await page.keyboard.press('F3')
  const coordinates = page.getByRole('status', { name: 'Coordinates' })
  await expect(coordinates).toContainText('XYZ')
  const position = async () => {
    const match = (await coordinates.innerText()).match(/XYZ\s+(-?[\d.]+)\s+\/\s+[-\d.]+\s+\/\s+(-?[\d.]+)/)
    expect(match, 'player coordinate status').not.toBeNull()
    return { x: Number(match![1]), z: Number(match![2]) }
  }

  const walkToward = async (target: { x: number; z: number }, attempts: number) => {
    for (let attempt = 0; attempt < attempts; attempt++) {
      const current = await position()
      if (Math.hypot(current.x - target.x, current.z - target.z) <= 0.8) return
      const key = Math.abs(current.x - target.x) > 0.5
        ? (current.x < target.x ? 'KeyD' : 'KeyA')
        : (current.z < target.z ? 'KeyS' : 'KeyW')
      await page.keyboard.down(key)
      await page.waitForTimeout(250)
      await page.keyboard.up(key)
    }
  }
  // The fixture's exterior exit is centred on the z=4 wall at x=3.
  await walkToward({ x: 3, z: 5.5 }, 12)
  await walkToward({ x: 11, z: 12 }, 24)
  const parkedPosition = await position()
  expect(Math.hypot(parkedPosition.x - 11, parkedPosition.z - 12)).toBeLessThanOrEqual(4.2)
  await page.keyboard.press('KeyE')
  await expect(page.getByText(/Cruiser \(W accelerate/)).toBeVisible()

  const beforeDrive = await position()
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1000)
  await page.keyboard.up('KeyW')
  const afterDrive = await position()
  expect(Math.hypot(afterDrive.x - beforeDrive.x, afterDrive.z - beforeDrive.z)).toBeGreaterThan(0.8)

  await page.keyboard.down('KeyA')
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(700)
  await page.keyboard.up('KeyW')
  await page.keyboard.up('KeyA')
  const afterSteering = await position()
  expect(Math.abs(afterSteering.x - afterDrive.x)).toBeGreaterThan(0.1)

  await page.keyboard.press('KeyE')
  await expect(page.getByText(/Cruiser \(W accelerate/)).toHaveCount(0)
  expect(errors).toEqual([])
})
