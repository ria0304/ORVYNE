import { expect, test, type APIRequestContext } from '@playwright/test'

/**
 * Live presence socket. Two real accounts open authenticated sockets in a
 * browser context; only coarse mall presence may cross between them.
 * Needs the gateway on 8001 and the frontend on 5173.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext, name: string): Promise<{ token: string; id: string }> {
  const email = `presence-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status()).toBe(201)
  const body = await res.json()
  return { token: body.access_token, id: body.user?.id ?? body.user_id ?? '' }
}

test('two users in the mall exchange coarse presence, never private data', async ({ page, request }) => {
  const a = await createAccount(request, 'Presence Alice')
  const b = await createAccount(request, 'Presence Bob')
  await page.goto('/')

  const result = await page.evaluate(async ({ gateway, tokenA, tokenB }) => {
    const url = (token: string, scope: string) =>
      `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${scope}`
    const open = (target: string) => new Promise<WebSocket>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('socket open timed out')), 10000)
      ws.onopen = () => { clearTimeout(timer); resolve(ws) }
      ws.onerror = () => { clearTimeout(timer); reject(new Error('socket failed')) }
    })
    // Buffer incoming frames so a join arriving between awaits is never lost.
    const watch = (ws: WebSocket) => {
      const queue: any[] = []
      const waiters: Array<(value: any) => void> = []
      ws.onmessage = event => {
        const message = JSON.parse(String(event.data))
        const waiter = waiters.shift()
        if (waiter) waiter(message)
        else queue.push(message)
      }
      return () => new Promise<any>((resolve, reject) => {
        const queued = queue.shift()
        if (queued) { resolve(queued); return }
        const timer = setTimeout(() => reject(new Error('message timed out')), 10000)
        waiters.push(value => { clearTimeout(timer); resolve(value) })
      })
    }

    const socketA = await open(url(tokenA, 'mall'))
    const nextA = watch(socketA)
    const welcomeA = await nextA()
    const socketB = await open(url(tokenB, 'mall'))
    const nextB = watch(socketB)
    const welcomeB = await nextB()
    let joined: any = null
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const message = await nextA()
      if (message.type === 'join' && message.player?.user_id === welcomeB.self.user_id) {
        joined = message
        break
      }
    }
    if (!joined) throw new Error('Bob join was not observed')

    socketB.send(JSON.stringify({
      type: 'update',
      position: { x: 4, y: 0, z: -2 },
      yaw: 0.5,
      room: 'mall-ground',
      avatar: { type: 'elf', primary: 123, secondary: 456 },
    }))
    let update: any = null
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const message = await nextA()
      if (message.type === 'update' && message.player?.user_id === welcomeB.self.user_id) {
        update = message
        break
      }
    }
    if (!update) throw new Error('Bob update was not observed')
    socketA.close()
    socketB.close()
    return { welcomeA, welcomeB, joined, update }
  }, { gateway: GATEWAY, tokenA: a.token, tokenB: b.token })

  expect(result.welcomeA.type).toBe('welcome')
  expect(result.welcomeA.players.map((p: any) => p.user_id)).not.toContain(result.welcomeA.self.user_id)
  expect(result.welcomeA.players.every((p: any) => p.user_id && !('email' in p))).toBe(true)
  expect(result.welcomeB.players.map((p: any) => p.user_id)).toContain(result.welcomeA.self.user_id)
  expect(result.joined.type).toBe('join')
  expect(result.joined.player.user_id).toBe(result.welcomeB.self.user_id)
  expect(result.joined.player.display_name).toBe('Presence Bob')
  expect(result.update.type).toBe('update')
  expect(result.update.player.position).toEqual({ x: 4, y: 0, z: -2 })
  expect(result.update.player.room).toBe('mall-ground')
  expect(result.update.player.avatar).toEqual({ type: 'elf', primary: 123, secondary: 456 })
  expect(result.update.player).not.toHaveProperty('email')
  expect(result.update.player.avatar).not.toHaveProperty('full_body_image')
})

test('presence rejects a missing or private scope', async ({ page, request }) => {
  const account = await createAccount(request, 'Presence Scope')
  await page.goto('/')
  const closed = await page.evaluate(async ({ gateway, token }) => {
    const base = `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}`
    const expectClose = (target: string) => new Promise<number>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('socket was not closed')), 10000)
      ws.onclose = event => { clearTimeout(timer); resolve(event.code) }
      ws.onerror = () => { /* close follows */ }
    })
    return [
      await expectClose(base),
      await expectClose(`${base}&scope=private-home`),
    ]
  }, { gateway: GATEWAY, token: account.token })

  // Closing before the WebSocket upgrade completes is surfaced as 1006 by browsers.
  expect(closed).toEqual([1006, 1006])
})
