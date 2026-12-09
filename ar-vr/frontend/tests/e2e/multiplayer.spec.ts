import { expect, test, type APIRequestContext } from '@playwright/test'

/**
 * Sprint 89: two-user multiplayer journey across friends, home visits,
 * shared activities, chat/emotes and revocation.
 *
 * Uses two independent accounts and two independent browser contexts for the
 * UI parts, plus authenticated WebSockets opened from the browser for the
 * real-time protocol. Needs the gateway on 8001 and the frontend on 5173.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

test.describe.configure({ timeout: 300_000 })

interface Account { token: string; id: string; headers: Record<string, string>; email: string }

async function register(request: APIRequestContext, name: string): Promise<Account> {
  const email = `mp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(res.status()).toBe(201)
  const body = await res.json()
  const id = body.user?.id ?? body.user_id ?? ''
  expect(id).toBeTruthy()
  return { token: body.access_token, id, headers: { Authorization: `Bearer ${body.access_token}` }, email }
}

async function befriend(request: APIRequestContext, a: Account, b: Account): Promise<void> {
  const req = await request.post(`${GATEWAY}/api/social/friend-requests`, {
    headers: a.headers, data: { user_id: b.id },
  })
  expect(req.ok()).toBe(true)
  const requestId = (await req.json()).request_id
  const acc = await request.post(`${GATEWAY}/api/social/friend-requests/accept`, {
    headers: b.headers, data: { request_id: requestId },
  })
  expect(acc.ok()).toBe(true)
}

async function setPolicy(request: APIRequestContext, host: Account, policy: string): Promise<void> {
  const res = await request.put(`${GATEWAY}/api/social/me/profile`, {
    headers: host.headers, data: { home_visit_policy: policy },
  })
  expect(res.ok()).toBe(true)
}

async function inviteAndAccept(request: APIRequestContext, host: Account, guest: Account): Promise<string> {
  const invite = await request.post(`${GATEWAY}/api/social/home-invites`, {
    headers: host.headers, data: { invitee_user_id: guest.id },
  })
  expect(invite.ok()).toBe(true)
  const inviteId = (await invite.json()).invite_id
  const accepted = await request.post(`${GATEWAY}/api/social/home-invites/accept`, {
    headers: guest.headers, data: { invite_id: inviteId },
  })
  expect(accepted.ok()).toBe(true)
  return (await accepted.json()).session_id as string
}

test('two users: friends, home visit, shared activity, chat, emote, revocation and isolation', async ({ page, request }) => {
  const host = await register(request, 'Host Multiplayer')
  const guest = await register(request, 'Guest Multiplayer')
  await befriend(request, guest, host)
  await setPolicy(request, host, 'invite')
  const sessionId = await inviteAndAccept(request, host, guest)

  await page.goto('/')
  const result = await page.evaluate(async ({ gateway, hostToken, guestToken, hostId, sessionId }) => {
    const url = (token: string, scope: string) =>
      `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(scope)}`
    const homeScope = `home:${hostId}`
    const open = (target: string) => new Promise<WebSocket>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('socket open timed out')), 10000)
      ws.onopen = () => { clearTimeout(timer); resolve(ws) }
      ws.onerror = () => { clearTimeout(timer); reject(new Error('socket failed')) }
    })
    const watch = (ws: WebSocket) => {
      const queue: any[] = []
      const waiters: Array<(value: any) => void> = []
      let closed: number | null = null
      ws.onmessage = event => {
        const message = JSON.parse(String(event.data))
        const waiter = waiters.shift()
        if (waiter) waiter(message)
        else queue.push(message)
      }
      ws.onclose = event => { closed = event.code }
      return {
        next: () => new Promise<any>((resolve, reject) => {
          const queued = queue.shift()
          if (queued) { resolve(queued); return }
          const timer = setTimeout(() => reject(new Error('message timed out')), 10000)
          waiters.push(value => { clearTimeout(timer); resolve(value) })
        }),
        closedCode: () => closed,
      }
    }
    const waitFor = async (next: () => Promise<any>, predicate: (m: any) => boolean) => {
      for (let attempt = 0; attempt < 40; attempt += 1) {
        const message = await next()
        if (predicate(message)) return message
      }
      throw new Error('expected message not observed')
    }
    const waitClosed = (watcher: { closedCode: () => number | null }) => new Promise<number>((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('socket did not close')), 10000)
      const poll = () => {
        const code = watcher.closedCode()
        if (code !== null) { clearTimeout(timer); resolve(code); return }
        setTimeout(poll, 50)
      }
      poll()
    })

    const hostSocket = await open(url(hostToken, homeScope))
    const hostWatch = watch(hostSocket)
    const hostWelcome = await hostWatch.next()
    const guestSocket = await open(url(guestToken, homeScope))
    const guestWatch = watch(guestSocket)
    const guestWelcome = await guestWatch.next()

    // Both see each other's coarse presence.
    const guestJoinAtHost = await waitFor(hostWatch.next, m => m.type === 'join' && m.player?.user_id === guestWelcome.self.user_id)

    // Positions close enough for activity proximity.
    hostSocket.send(JSON.stringify({ type: 'update', position: { x: 0, y: 0, z: 0 }, room: 'living' }))
    guestSocket.send(JSON.stringify({ type: 'update', position: { x: 1, y: 0, z: 0 }, room: 'living' }))
    const hostUpdate = await waitFor(hostWatch.next, m => m.type === 'update' && m.player?.user_id === guestWelcome.self.user_id)

    // Shared activity scoped to the home.
    hostSocket.send(JSON.stringify({ type: 'activity_start', activity: 'dance_circle' }))
    const startHost = await waitFor(hostWatch.next, m => m.type === 'activity' && m.event === 'started')
    const startGuest = await waitFor(guestWatch.next, m => m.type === 'activity' && m.activity?.activity_id === startHost.activity.activity_id)
    const activityId = startHost.activity.activity_id
    guestSocket.send(JSON.stringify({ type: 'activity_join', activity_id: activityId }))
    const activeHost = await waitFor(hostWatch.next, m => m.type === 'activity' && m.activity?.state === 'active')
    const activeGuest = await waitFor(guestWatch.next, m => m.type === 'activity' && m.activity?.state === 'active')
    hostSocket.send(JSON.stringify({ type: 'activity_finish', activity_id: activityId }))
    const doneHost = await waitFor(hostWatch.next, m => m.type === 'activity' && m.event === 'completed')
    const doneGuest = await waitFor(guestWatch.next, m => m.type === 'activity' && m.event === 'completed')

    // Chat and emote inside the home scope.
    guestSocket.send(JSON.stringify({ type: 'chat', text: 'Thanks for having me!' }))
    const chatAtHost = await waitFor(hostWatch.next, m => m.type === 'chat')
    hostSocket.send(JSON.stringify({ type: 'emote', emote: 'wave' }))
    const emoteAtGuest = await waitFor(guestWatch.next, m => m.type === 'emote')

    // Revocation: the host ends the session, then the guest's next message is refused.
    const revoke = await fetch(`${gateway}/api/social/home-visits/revoke`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${hostToken}` },
      body: JSON.stringify({ session_id: sessionId }),
    })
    if (!revoke.ok) throw new Error(`revoke failed ${revoke.status}`)
    guestSocket.send(JSON.stringify({ type: 'ping' }))
    const guestCloseCode = await waitClosed(guestWatch)

    // Reconnect with the revoked session is denied at the handshake.
    const reconnectCode = await new Promise<number>((resolve, reject) => {
      const ws = new WebSocket(url(guestToken, homeScope))
      const timer = setTimeout(() => reject(new Error('reconnect was not closed')), 10000)
      ws.onclose = event => { clearTimeout(timer); resolve(event.code) }
      ws.onerror = () => { /* close follows */ }
    })

    hostSocket.close()
    return {
      hostWelcome, guestWelcome, guestJoinAtHost, hostUpdate,
      startHost, startGuest, activeHost, activeGuest, doneHost, doneGuest,
      chatAtHost, emoteAtGuest, guestCloseCode, reconnectCode,
    }
  }, { gateway: GATEWAY, hostToken: host.token, guestToken: guest.token, hostId: host.id, sessionId })

  expect(result.hostWelcome.type).toBe('welcome')
  expect(result.guestWelcome.type).toBe('welcome')
  expect(result.guestJoinAtHost.player.user_id).toBe(result.guestWelcome.self.user_id)
  expect(result.hostUpdate.player.position.x).toBe(1)
  expect(result.startHost.activity.kind).toBe('dance_circle')
  expect(result.activeHost.activity.state).toBe('active')
  expect(result.activeHost.activity.participants.map((p: any) => p.user_id).sort()).toEqual(
    [result.hostWelcome.self.user_id, result.guestWelcome.self.user_id].sort(),
  )
  expect(result.activeGuest.activity.participants).toHaveLength(2)
  expect(result.doneHost.activity.state).toBe('complete')
  expect(result.doneGuest.activity.state).toBe('complete')
  expect(result.chatAtHost.user_id).toBe(result.guestWelcome.self.user_id)
  expect(result.chatAtHost.text).toBe('Thanks for having me!')
  expect(result.emoteAtGuest.emote).toBe('wave')
  expect([1006, 1008]).toContain(result.guestCloseCode)
  expect(result.reconnectCode).toBe(1006)
})

test('revoked visitor cannot read host private data', async ({ request }) => {
  const host = await register(request, 'Host Private')
  const guest = await register(request, 'Guest Private')
  await befriend(request, guest, host)
  await setPolicy(request, host, 'invite')
  const sessionId = await inviteAndAccept(request, host, guest)

  const allowed = await request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: { ...guest.headers, 'X-Visit-Host-Id': host.id },
  })
  expect(allowed.ok()).toBe(true)

  const revoke = await request.post(`${GATEWAY}/api/social/home-visits/revoke`, {
    headers: host.headers, data: { session_id: sessionId },
  })
  expect(revoke.ok()).toBe(true)

  const denied = await request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: { ...guest.headers, 'X-Visit-Host-Id': host.id },
  })
  expect(denied.status()).toBe(403)

  // Public profile never exposes the host's email (the field is explicitly null).
  const profile = await request.get(`${GATEWAY}/api/social/users/${host.id}`, { headers: guest.headers })
  expect(profile.ok()).toBe(true)
  const profileBody = await profile.json()
  expect(profileBody.email ?? null).toBeNull()
  expect(JSON.stringify(profileBody)).not.toContain(host.email)
})

test('duplicate friend requests are rejected without creating a second request', async ({ request }) => {
  const a = await register(request, 'Dup A')
  const b = await register(request, 'Dup B')
  const first = await request.post(`${GATEWAY}/api/social/friend-requests`, { headers: a.headers, data: { user_id: b.id } })
  expect(first.ok()).toBe(true)
  const second = await request.post(`${GATEWAY}/api/social/friend-requests`, { headers: a.headers, data: { user_id: b.id } })
  expect(second.ok()).toBe(false)
  const list = await request.get(`${GATEWAY}/api/social/friend-requests`, { headers: b.headers })
  const body = await list.json()
  const incoming = body.incoming ?? body.requests ?? []
  expect(incoming.filter((r: any) => r.sender_id === a.id)).toHaveLength(1)
})

test('a stranger cannot join a home presence scope', async ({ page, request }) => {
  const host = await register(request, 'Host Stranger')
  const stranger = await register(request, 'Stranger')
  await page.goto('/')
  const closeCode = await page.evaluate(async ({ gateway, token, hostId }) => {
    const target = `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(`home:${hostId}`)}`
    return await new Promise<number>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('socket was not closed')), 10000)
      ws.onclose = event => { clearTimeout(timer); resolve(event.code) }
      ws.onerror = () => { /* close follows */ }
    })
  }, { gateway: GATEWAY, token: stranger.token, hostId: host.id })
  expect(closeCode).toBe(1006)
})

test('host disconnect ends the shared home activity for the visitor', async ({ page, request }) => {
  const host = await register(request, 'Host Disconnect')
  const guest = await register(request, 'Guest Disconnect')
  await befriend(request, guest, host)
  await setPolicy(request, host, 'friends')

  await page.goto('/')
  const result = await page.evaluate(async ({ gateway, hostToken, guestToken, hostId }) => {
    const url = (token: string) => `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(`home:${hostId}`)}`
    const open = (target: string) => new Promise<WebSocket>((resolve, reject) => {
      const ws = new WebSocket(target)
      const timer = setTimeout(() => reject(new Error('open timeout')), 10000)
      ws.onopen = () => { clearTimeout(timer); resolve(ws) }
      ws.onerror = () => { clearTimeout(timer); reject(new Error('open failed')) }
    })
    const watch = (ws: WebSocket) => {
      const queue: any[] = []
      const waiters: Array<(v: any) => void> = []
      ws.onmessage = e => { const m = JSON.parse(String(e.data)); const w = waiters.shift(); if (w) w(m); else queue.push(m) }
      return () => new Promise<any>((resolve, reject) => {
        const q = queue.shift(); if (q) { resolve(q); return }
        const t = setTimeout(() => reject(new Error('msg timeout')), 10000)
        waiters.push(v => { clearTimeout(t); resolve(v) })
      })
    }
    const waitFor = async (next: () => Promise<any>, pred: (m: any) => boolean) => {
      for (let i = 0; i < 40; i += 1) { const m = await next(); if (pred(m)) return m }
      throw new Error('not observed')
    }
    const hostSocket = await open(url(hostToken))
    const nextHost = watch(hostSocket)
    await nextHost()
    const guestSocket = await open(url(guestToken))
    const nextGuest = watch(guestSocket)
    await nextGuest()
    await waitFor(nextHost, m => m.type === 'join')
    hostSocket.send(JSON.stringify({ type: 'update', position: { x: 0, y: 0, z: 0 } }))
    guestSocket.send(JSON.stringify({ type: 'update', position: { x: 1, y: 0, z: 0 } }))
    await waitFor(nextHost, m => m.type === 'update')
    hostSocket.send(JSON.stringify({ type: 'activity_start', activity: 'high_five' }))
    const started = await waitFor(nextGuest, m => m.type === 'activity' && m.event === 'started')
    guestSocket.send(JSON.stringify({ type: 'activity_join', activity_id: started.activity.activity_id }))
    await waitFor(nextGuest, m => m.type === 'activity' && m.activity?.state === 'active')
    hostSocket.close()
    const ended = await waitFor(nextGuest, m => m.type === 'activity' && m.event === 'ended')
    guestSocket.close()
    return ended
  }, { gateway: GATEWAY, hostToken: host.token, guestToken: guest.token, hostId: host.id })
  expect(result.event).toBe('ended')
})
