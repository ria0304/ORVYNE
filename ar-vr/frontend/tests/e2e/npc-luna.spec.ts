import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/** Agent 2 (A3/A4): NPC depth across simulated hours + Luna portal recovery. */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function register(request: APIRequestContext): Promise<string> {
  const email = `a2npc-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1', full_name: 'A2 NPC Tester' } })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token
}
const auth = (t: string) => ({ Authorization: `Bearer ${t}` })

test.describe.configure({ timeout: 180_000 })

test('24 personas, day-cycle behaviour is distinct, state-driven and persisted', async ({ request }) => {
  const token = await register(request)
  let r = await request.get(`${GATEWAY}/api/npc-depth/personas`, { headers: auth(token) })
  expect(r.status()).toBe(200)
  const body = await r.json()
  expect(body.count).toBe(24)
  const archetypes = new Set(body.personas.map((p: any) => p.archetype))
  expect([...archetypes].sort()).toEqual(['shopkeeper', 'shopper', 'socialiser'])

  const seen: string[] = []
  for (const hour of [8, 13, 19, 23]) {
    r = await request.post(`${GATEWAY}/api/npc-depth/interact?npc_id=ines`, {
      headers: auth(token), data: { kind: 'chat', hour, weather: hour === 19 ? 'rain' : 'clear' },
    })
    expect(r.status()).toBe(200)
    const s = await r.json()
    seen.push(`${s.schedule.activity}|${s.shop_open}|${s.dialogue}`)
    expect(s.llm_used).toBe(false)
    // Echoes may already hold district trends from other residents; either
    // the neutral fallback or the live provider is honest deterministic input.
    expect(['neutral-default', 'echoes-district-trends']).toContain(s.world_signals.source)
  }
  // distinct schedule states across the day, shop honestly closed at 23h
  expect(seen[0]).toContain('open_shop')
  expect(seen[1]).toContain('serve_customers')
  expect(seen[3]).toContain('close_shop')
  expect(seen[3]).toContain('closed')
  expect(new Set(seen).size).toBe(4)
  // persisted: re-read keeps interaction count
  r = await request.get(`${GATEWAY}/api/npc-depth/state?npc_id=ines&hour=10`, { headers: auth(token) })
  expect((await r.json()).interactions).toBe(4)
  // Luna context differs by activity and stays honest
  r = await request.post(`${GATEWAY}/api/luna/autonomy/context`, { headers: auth(token), data: { activity: 'driving', location: 'lane' } })
  const luna = await r.json()
  expect(luna.behaviour.mode).toBe('ride')
})

test('Luna recovers after a portal-style teleport (no stall)', async ({ page, request }) => {
  const token = await register(request)
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await openSignedIn(page, token)
  await enterWorld(page)
  await expect.poll(async () => page.evaluate(() => {
    const g = globalThis as any
    const luna = g.__oryScene?.getObjectByName?.('luna')
    return luna ? { x: luna.position.x, z: luna.position.z } : null
  }), { timeout: 20000 }).not.toBeNull()
  // teleport player far away (simulates portal/threshold arrival)
  await page.evaluate(() => { (globalThis as any).__oryPlayer.position.set(20, 0, 20) })
  await expect.poll(async () => page.evaluate(() => {
    const g = globalThis as any
    const luna = g.__oryScene?.getObjectByName?.('luna')
    const p = g.__oryPlayer?.position
    if (!luna || !p) return 999
    return Math.hypot(luna.position.x - p.x, luna.position.z - p.z)
  }), { timeout: 20000 }).toBeLessThan(6)
  expect(errors).toEqual([])
})
