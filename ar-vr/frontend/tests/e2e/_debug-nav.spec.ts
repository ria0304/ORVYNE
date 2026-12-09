import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const FIXTURE = fileURLToPath(new URL('../../src/lib/__fixtures__/batisse-door-geometry.json', import.meta.url))
const GEOMETRY = JSON.parse(readFileSync(FIXTURE, 'utf8'))

test('debug nav', async ({ page, request }) => {
  test.setTimeout(240_000)
  const email = `dbg-nav-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  const token = (await registration.json()).access_token as string
  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), token)
  await page.route('**/api/batisse/geometry', route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ready_for_3d: true, geometry: GEOMETRY }) }))
  await page.route('**/api/npcs**', route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ npcs: [{ npc_id: 'traveler', name: 'Traveler', role: 'guide', color: '#22c55e', room_id: 'room-a', activity: 'walking', dialogue: 'On my way.', offset: [0,0,0], enabled: true, history: [] }] }) }))
  const errs: string[] = []
  page.on('pageerror', e => { errs.push(e.message); console.log('PAGEERROR', e.message, '\nSTACK', e.stack) })
  page.on('console', async m => { if (m.type() === 'error') { try { const vals = await Promise.all(m.args().map(a => a.jsonValue())); console.log('CONSOLE', ...vals) } catch { console.log('CONSOLE', m.text()) } } })
  await page.goto('/batisse')
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await page.keyboard.press('KeyO')
  const world = page.getByRole('dialog', { name: 'World overview' })
  const destination = world.getByRole('combobox', { name: 'Traveler destination' })
  await expect(destination).toBeVisible()
  await destination.selectOption('velaris-atelier')
  const status = world.getByRole('status', { name: 'Traveler navigation' })
  for (let i = 0; i < 120; i++) {
    const state = await status.getAttribute('data-state')
    const loc = await status.getAttribute('data-location')
    const pos = await status.getAttribute('data-position')
    if (i % 2 === 0) console.log(i, state, loc, pos)
    if (state === 'idle' && loc === 'velaris-atelier') { console.log('ARRIVED at', i); break }
    await page.waitForTimeout(500)
  }
  console.log('errors', errs)
})
