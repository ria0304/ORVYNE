import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Presence reconnect proof: two residents share the Lane, one client loses
 * connectivity (offline) and disappears from the peer's scene, then comes
 * back online. usePresence reconnects on its own, re-announces the player,
 * and subsequent movement propagates again to the other client.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

interface Hooks {
  __oryPlayer: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void } }
}

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `reconnect-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token as string
}

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    (globalThis as unknown as Hooks).__oryPlayer.position.set(px, 0, pz)
  },
  [x, z],
)

const remoteRigPositions = (page: Page) => page.evaluate(() => {
  const win = globalThis as unknown as {
    __oryScene?: { getObjectByName: (name: string) => { children: any[] } | undefined }
  }
  const group = win.__oryScene?.getObjectByName('remote-players')
  return (group?.children ?? [])
    .filter((child: any) => !child.name.startsWith('remote-luna:') && !child.name.startsWith('remote-pet:'))
    .filter((child: any) => !child.name.startsWith('remote-car:'))
    .map((child: any) => ({ x: child.position.x, z: child.position.z }))
})

test.describe.configure({ timeout: 180_000 })

test('a peer reconnects after losing its presence socket and movement resumes', async ({ browser, request }) => {
  const aliceToken = await register(request, 'Reconnect Alice')
  const bobToken = await register(request, 'Reconnect Bob')
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  const alice = await aliceContext.newPage()
  const bob = await bobContext.newPage()

  let blockReconnect = false
  let connections = 0
  // React StrictMode mounts effects twice in dev, so the first socket is
  // replaced by a second one; drop the latest live socket, not the first.
  let dropActive: (() => void) | null = null
  await bobContext.routeWebSocket(/\/api\/world\/presence/, ws => {
    connections += 1
    if (blockReconnect) {
      void ws.close({ code: 1012, reason: 'simulated offline' })
      return
    }
    ws.connectToServer()
    dropActive = () => { void ws.close({ code: 1012, reason: 'simulated drop' }) }
  })

  try {
    await openSignedIn(alice, aliceToken)
    await enterWorld(alice)
    await openSignedIn(bob, bobToken)
    await enterWorld(bob)

    await setPlayer(alice, 0, -2)
    await setPlayer(bob, 0.8, -2.2)

    // Initial live presence: Alice sees Bob's rig near the shared spot.
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(alice)
      return rigs.some(rig => Math.hypot(rig.x - 0.8, rig.z + 2.2) < 2.5)
    }, { timeout: 30000 }).toBe(true)
    expect(dropActive).not.toBeNull()

    // Simulate losing the socket; the next reconnect attempt also fails while
    // offline, so Alice's scene drops the stale rig.
    blockReconnect = true
    dropActive!()
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(alice)
      return rigs.filter(rig => Math.hypot(rig.x - 0.8, rig.z + 2.2) < 3).length
    }, { timeout: 20000 }).toBe(0)

    // Back online: usePresence's exponential retry reconnects and re-announces.
    const beforeReconnect = connections
    blockReconnect = false
    await expect.poll(() => connections, { timeout: 30000 }).toBeGreaterThan(beforeReconnect)
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(alice)
      return rigs.some(rig => Math.hypot(rig.x - 0.8, rig.z + 2.2) < 3)
    }, { timeout: 30000 }).toBe(true)

    // Movement after reconnect propagates again.
    await setPlayer(bob, 6.5, -5)
    await expect.poll(async () => {
      const rigs = await remoteRigPositions(alice)
      return rigs.some(rig => Math.hypot(rig.x - 6.5, rig.z + 5) < 3)
    }, { timeout: 30000 }).toBe(true)
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
