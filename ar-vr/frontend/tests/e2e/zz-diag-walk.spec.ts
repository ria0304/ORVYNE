import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('debug keyboard walking', async ({ page, request }) => {
  test.setTimeout(120000)
  const reg = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: `walkdbg-${Date.now()}@example.com`, password: 'correct-horse-1', full_name: 'Walk Dbg' },
  })
  expect(reg.status()).toBe(201)
  const token = (await reg.json()).access_token as string
  await openSignedIn(page, token)
  await enterWorld(page)
  const pos = () => page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { x: number; z: number }; yaw: number } }
    return { x: win.__oryPlayer.position.x, z: win.__oryPlayer.position.z, yaw: win.__oryPlayer.yaw }
  })
  await page.evaluate(() => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number } }
    win.__oryPlayer.position.set(0, 0, -2)
    win.__oryPlayer.yaw = 0
  })
  console.log('POS0', JSON.stringify(await pos()))
  await page.keyboard.down('w')
  await page.waitForTimeout(1500)
  await page.keyboard.up('w')
  console.log('POS1 after playwright w', JSON.stringify(await pos()))
  await page.evaluate(() => {
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'w', code: 'KeyW', bubbles: true }))
  })
  await page.waitForTimeout(1500)
  await page.evaluate(() => {
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'w', code: 'KeyW', bubbles: true }))
  })
  console.log('POS2 after dispatched w', JSON.stringify(await pos()))
  await page.keyboard.press('KeyE')
  await page.waitForTimeout(500)
})
