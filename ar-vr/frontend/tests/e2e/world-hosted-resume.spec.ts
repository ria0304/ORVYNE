import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Hosted venue resume (current shell): a resume save
 * (localStorage ory-save-v1, Pack 11) made while inside a venue remounts
 * that venue's interior over the still-running city on the next load —
 * observed via the __oryPlace dev hook — and leaving through the exit
 * gap returns to the street and clears the saved place on the next
 * resume flush. (The pre-redesign orvyne:world-session + venue dialog
 * contract is gone.)
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('hosted venue resumes inside the city world at its street entrance cell', async ({ page, request }) => {
  test.setTimeout(240000)
  const email = `hosted-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Hosted Check' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string

  // Seed the resume save exactly as a previous venue visit would leave
  // it: street position (24, 0), saved place inside the museum
  // (world coords within the museum bounds west of its entrance).
  const resumeSave = {
    version: 2,
    x: 24, z: 0, yaw: 0,
    missionId: null,
    savedAt: Date.now(),
    vehicle: null, laneSeconds: null, cameraMode: null, pitch: null, seat: null,
    place: {
      destinationId: 'orvyne-museum',
      x: -16, z: -16.5, yaw: 0, pitch: null,
      returnSpot: { x: 24, z: 0, yaw: 0 },
    },
  }
  await page.addInitScript((value: string) => localStorage.setItem('ory-save-v1', value), JSON.stringify(resumeSave))
  await openSignedIn(page, token)
  await enterWorld(page)

  const place = () => page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlace?: string | null }
    return win.__oryPlace ?? null
  })
  await expect.poll(place, { timeout: 60000 }).toBe('orvyne-museum')
  const inside = await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { x: number; z: number } } }
    return { x: win.__oryPlayer.position.x, z: win.__oryPlayer.position.z }
  })
  expect(inside.x).toBeLessThan(-12)

  // Leave through the museum door: step just inside the room's front wall
  // (local +z wall sits 4.4 m behind the street entrance, world x=-13.1),
  // then walk east through the doorway — crossing the room threshold exits
  // the venue (place hook clears, street prompt returns). (Teleporting
  // straight across the threshold also exits, but walking it is the real
  // player path; the exit-gap interact prompt occupies the same doorway.)
  await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } } }
    win.__oryPlayer.position.set(-13.6, 0, -16.5)
  })
  await expect.poll(place, { timeout: 15000 }).toBe('orvyne-museum')
  await page.keyboard.down('d')
  try {
    await expect.poll(place, { timeout: 30000 }).toBeNull()
  } finally {
    await page.keyboard.up('d').catch(() => undefined)
  }
  // Back on the street at the museum door, the enter prompt returns.
  await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } } }
    win.__oryPlayer.position.set(-7.4, 0, -16.5)
  })
  await expect(page.locator('.ory-interact')).toContainText('Enter ORVYNE Museum', { timeout: 15000 })

  // The next resume flush persists the exit (place cleared).
  await expect.poll(async () => {
    const raw = await page.evaluate(() => localStorage.getItem('ory-save-v1'))
    if (!raw) return 'missing'
    try {
      const parsed = JSON.parse(raw) as { place?: unknown }
      return parsed.place ?? null
    } catch {
      return 'unparseable'
    }
  }, { timeout: 25000 }).toBeNull()
})
