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
  // Presence avatars are server-resolved from the saved profile (clients
  // render them, they don't assert them): seed Bob's saved avatar, then
  // prove the socket carries that canonical spec — not the client-sent one.
  const seeded = await request.put(`${GATEWAY}/api/identity/avatar`, {
    headers: { Authorization: `Bearer ${b.token}` },
    data: { display_name: 'Presence Bob', avatar_type: 'elf', primary_color: '#00007b', secondary_color: '#0001c8' },
  })
  expect(seeded.status()).toBe(200)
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
  // Server-resolved from Bob's saved profile (#00007b/#0001c8 as ints),
  // carrying the canonical appearance version — never the raw client claim.
  expect(result.update.player.avatar).toMatchObject({ type: 'elf', primary: 123, secondary: 456 })
  expect(typeof result.update.player.avatar.appearance_version).toBe('string')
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

test('two users complete a server-authoritative shared activity', async ({ page, request }) => {
  const a = await createAccount(request, 'Activity Alice')
  const b = await createAccount(request, 'Activity Bob')
  await page.goto('/')

  const result = await page.evaluate(async ({ gateway, tokenA, tokenB }) => {
    const url = (token: string) =>
      `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=mall`
    const open = (target: string) => new Promise<WebSocket>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('socket open timed out')), 10000)
      ws.onopen = () => { clearTimeout(timer); resolve(ws) }
      ws.onerror = () => { clearTimeout(timer); reject(new Error('socket failed')) }
    })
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
    const waitFor = async (next: () => Promise<any>, predicate: (message: any) => boolean) => {
      for (let attempt = 0; attempt < 30; attempt += 1) {
        const message = await next()
        if (predicate(message)) return message
      }
      throw new Error('expected message was not observed')
    }

    const socketA = await open(url(tokenA))
    const nextA = watch(socketA)
    const welcomeA = await nextA()
    socketA.send(JSON.stringify({ type: 'update', position: { x: 2, y: 0, z: 2 }, room: 'mall-ground' }))

    const socketB = await open(url(tokenB))
    const nextB = watch(socketB)
    const welcomeB = await nextB()
    socketB.send(JSON.stringify({ type: 'update', position: { x: 3, y: 0, z: 2 }, room: 'mall-ground' }))
    await waitFor(nextA, message => message.type === 'join' && message.player?.user_id === welcomeB.self.user_id)
    await waitFor(nextA, message => message.type === 'update' && message.player?.user_id === welcomeB.self.user_id)

    socketA.send(JSON.stringify({ type: 'activity_start', activity: 'dance_circle' }))
    const startA = await waitFor(nextA, message => message.type === 'activity')
    const startB = await waitFor(nextB, message => message.type === 'activity')
    const activityId = startA.activity.activity_id
    if (startB.activity.activity_id !== activityId) throw new Error('activity ids diverged')

    socketB.send(JSON.stringify({ type: 'activity_join', activity_id: activityId }))
    const joinA = await waitFor(nextA, message => message.type === 'activity' && message.activity?.state === 'active')
    const joinB = await waitFor(nextB, message => message.type === 'activity' && message.activity?.state === 'active')
    if (joinA.activity.participants.length !== 2 || joinB.activity.participants.length !== 2) {
      throw new Error('activity did not accept both participants')
    }

    socketA.send(JSON.stringify({ type: 'activity_finish', activity_id: activityId }))
    const doneA = await waitFor(nextA, message => message.type === 'activity' && message.event === 'completed')
    const doneB = await waitFor(nextB, message => message.type === 'activity' && message.event === 'completed')
    socketA.close()
    socketB.close()
    return { welcomeA, welcomeB, startA, startB, joinA, joinB, doneA, doneB }
  }, { gateway: GATEWAY, tokenA: a.token, tokenB: b.token })

  expect(result.startA.activity.kind).toBe('dance_circle')
  expect(result.startA.activity.state).toBe('lobby')
  expect(result.joinA.activity.state).toBe('active')
  expect(result.joinA.activity.participants.map((p: any) => p.user_id).sort()).toEqual(
    [result.welcomeA.self.user_id, result.welcomeB.self.user_id].sort(),
  )
  expect(result.doneA.activity.state).toBe('complete')
  expect(result.doneB.activity.state).toBe('complete')
  expect(result.doneA.activity.completed_at).not.toBeNull()

  for (const token of [a.token, b.token]) {
    const recent = await request.get(`${GATEWAY}/api/social/activities/recent`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(recent.ok()).toBe(true)
    const records = (await recent.json()).activities
    expect(records).toHaveLength(1)
    expect(records[0]).toMatchObject({ activity_id: result.startA.activity.activity_id, kind: 'dance_circle' })
    expect(records[0].participants).toHaveLength(2)
  }
})
