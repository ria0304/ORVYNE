import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'
import { LANE_NPCS } from '../../src/game/world/npcSchedule'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('diag mara rigs', async ({ page, request }) => {
  test.setTimeout(180000)
  const reg = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: `maradiag-${Date.now()}@example.com`, password: 'correct-horse-1', full_name: 'Mara Diag' },
  })
  expect(reg.status()).toBe(201)
  const token = (await reg.json()).access_token as string
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.evaluate(() => {
    const win = globalThis as unknown as { __orySeekLane: (s: number) => void }
    win.__orySeekLane(0)
  })
  await page.waitForTimeout(3000)
  const rigs = await page.evaluate(() => {
    const win = globalThis as unknown as {
      __oryScene?: { getObjectByName: (n: string) => { children: Array<{ position: { x: number; z: number } }> } | undefined }
    }
    const group = win.__oryScene?.getObjectByName('lane-npcs')
    return (group?.children ?? []).map((c, i) => ({ i, x: c.position.x, z: c.position.z }))
  })
  const maraIdx = LANE_NPCS.findIndex(n => n.id === 'mara')
  const noorIdx = LANE_NPCS.findIndex(n => n.id === 'noor')
  console.log('MARAIDX', maraIdx, 'NOORIDX', noorIdx, 'TOTAL', rigs.length)
  console.log('MARA RIG', JSON.stringify(rigs[maraIdx]))
  console.log('NOOR RIG', JSON.stringify(rigs[noorIdx]))
  console.log('NEAR CAFE', JSON.stringify(rigs.filter(r => Math.hypot(r.x - 6.9, r.z + 12) < 5)))
  for (const idx of [maraIdx, noorIdx]) {
    await page.evaluate((i: number) => {
      const win = globalThis as unknown as {
        __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
        __oryScene?: { getObjectByName: (n: string) => { children: Array<{ position: { x: number; z: number } }> } | undefined }
      }
      const rig = win.__oryScene?.getObjectByName('lane-npcs')?.children[i]
      if (rig) win.__oryPlayer.position.set(rig.position.x - 1.2, 0, rig.position.z)
    }, idx)
    await page.waitForTimeout(1500)
    const prompt = await page.locator('.ory-interact').innerText().catch(() => '(none)')
    console.log(`PROMPT idx=${idx} (${LANE_NPCS[idx]?.id}):`, prompt)
  }
})
