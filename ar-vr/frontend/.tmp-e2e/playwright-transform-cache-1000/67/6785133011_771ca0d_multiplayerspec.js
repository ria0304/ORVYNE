// 2a1acaf43df59ad9c05c7489c455975d208e4b43
var _process$env$E2E_GATE;
import { expect, test } from '@playwright/test';

/**
 * Sprint 89: two-user multiplayer journey across friends, home visits,
 * shared activities, chat/emotes and revocation.
 *
 * Uses two independent accounts and two independent browser contexts for the
 * UI parts, plus authenticated WebSockets opened from the browser for the
 * real-time protocol. Needs the gateway on 8001 and the frontend on 5173.
 */
const GATEWAY = (_process$env$E2E_GATE = process.env.E2E_GATEWAY) !== null && _process$env$E2E_GATE !== void 0 ? _process$env$E2E_GATE : 'http://127.0.0.1:8001';
const password = 'correct-horse-1';
test.describe.configure({
  timeout: 300000
});
async function register(request, name) {
  var _ref, _body$user$id, _body$user;
  const email = `mp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: {
      email,
      password,
      full_name: name
    }
  });
  expect(res.status()).toBe(201);
  const body = await res.json();
  const id = (_ref = (_body$user$id = (_body$user = body.user) === null || _body$user === void 0 ? void 0 : _body$user.id) !== null && _body$user$id !== void 0 ? _body$user$id : body.user_id) !== null && _ref !== void 0 ? _ref : '';
  expect(id).toBeTruthy();
  return {
    token: body.access_token,
    id,
    headers: {
      Authorization: `Bearer ${body.access_token}`
    },
    email
  };
}
async function befriend(request, a, b) {
  const req = await request.post(`${GATEWAY}/api/social/friend-requests`, {
    headers: a.headers,
    data: {
      user_id: b.id
    }
  });
  expect(req.ok()).toBe(true);
  const requestId = (await req.json()).request_id;
  const acc = await request.post(`${GATEWAY}/api/social/friend-requests/accept`, {
    headers: b.headers,
    data: {
      request_id: requestId
    }
  });
  expect(acc.ok()).toBe(true);
}
async function setPolicy(request, host, policy) {
  const res = await request.put(`${GATEWAY}/api/social/me/profile`, {
    headers: host.headers,
    data: {
      home_visit_policy: policy
    }
  });
  expect(res.ok()).toBe(true);
}
async function inviteAndAccept(request, host, guest) {
  const invite = await request.post(`${GATEWAY}/api/social/home-invites`, {
    headers: host.headers,
    data: {
      invitee_user_id: guest.id
    }
  });
  expect(invite.ok()).toBe(true);
  const inviteId = (await invite.json()).invite_id;
  const accepted = await request.post(`${GATEWAY}/api/social/home-invites/accept`, {
    headers: guest.headers,
    data: {
      invite_id: inviteId
    }
  });
  expect(accepted.ok()).toBe(true);
  return (await accepted.json()).session_id;
}
test('two users: friends, home visit, shared activity, chat, emote, revocation and isolation', async ({
  page,
  request
}) => {
  const host = await register(request, 'Host Multiplayer');
  const guest = await register(request, 'Guest Multiplayer');
  await befriend(request, guest, host);
  await setPolicy(request, host, 'invite');
  const sessionId = await inviteAndAccept(request, host, guest);
  await page.goto('/');
  const result = await page.evaluate(async ({
    gateway,
    hostToken,
    guestToken,
    hostId,
    sessionId
  }) => {
    const url = (token, scope) => `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(scope)}`;
    const homeScope = `home:${hostId}`;
    const open = target => new Promise((resolve, reject) => {
      const ws = new WebSocket(target);
      const timer = setTimeout(() => reject(new Error('socket open timed out')), 10000);
      ws.onopen = () => {
        clearTimeout(timer);
        resolve(ws);
      };
      ws.onerror = () => {
        clearTimeout(timer);
        reject(new Error('socket failed'));
      };
    });
    const watch = ws => {
      const queue = [];
      const waiters = [];
      let closed = null;
      ws.onmessage = event => {
        const message = JSON.parse(String(event.data));
        const waiter = waiters.shift();
        if (waiter) waiter(message);else queue.push(message);
      };
      ws.onclose = event => {
        closed = event.code;
      };
      return {
        next: () => new Promise((resolve, reject) => {
          const queued = queue.shift();
          if (queued) {
            resolve(queued);
            return;
          }
          const timer = setTimeout(() => reject(new Error('message timed out')), 10000);
          waiters.push(value => {
            clearTimeout(timer);
            resolve(value);
          });
        }),
        closedCode: () => closed
      };
    };
    const waitFor = async (next, predicate) => {
      for (let attempt = 0; attempt < 40; attempt += 1) {
        const message = await next();
        if (predicate(message)) return message;
      }
      throw new Error('expected message not observed');
    };
    const waitClosed = watcher => new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('socket did not close')), 10000);
      const poll = () => {
        const code = watcher.closedCode();
        if (code !== null) {
          clearTimeout(timer);
          resolve(code);
          return;
        }
        setTimeout(poll, 50);
      };
      poll();
    });
    const hostSocket = await open(url(hostToken, homeScope));
    const hostWatch = watch(hostSocket);
    const hostWelcome = await hostWatch.next();
    const guestSocket = await open(url(guestToken, homeScope));
    const guestWatch = watch(guestSocket);
    const guestWelcome = await guestWatch.next();

    // Both see each other's coarse presence.
    const guestJoinAtHost = await waitFor(hostWatch.next, m => {
      var _m$player;
      return m.type === 'join' && ((_m$player = m.player) === null || _m$player === void 0 ? void 0 : _m$player.user_id) === guestWelcome.self.user_id;
    });

    // Positions close enough for activity proximity.
    hostSocket.send(JSON.stringify({
      type: 'update',
      position: {
        x: 0,
        y: 0,
        z: 0
      },
      room: 'living'
    }));
    guestSocket.send(JSON.stringify({
      type: 'update',
      position: {
        x: 1,
        y: 0,
        z: 0
      },
      room: 'living'
    }));
    const hostUpdate = await waitFor(hostWatch.next, m => {
      var _m$player2;
      return m.type === 'update' && ((_m$player2 = m.player) === null || _m$player2 === void 0 ? void 0 : _m$player2.user_id) === guestWelcome.self.user_id;
    });

    // Shared activity scoped to the home.
    hostSocket.send(JSON.stringify({
      type: 'activity_start',
      activity: 'dance_circle'
    }));
    const startHost = await waitFor(hostWatch.next, m => m.type === 'activity' && m.event === 'started');
    const startGuest = await waitFor(guestWatch.next, m => {
      var _m$activity;
      return m.type === 'activity' && ((_m$activity = m.activity) === null || _m$activity === void 0 ? void 0 : _m$activity.activity_id) === startHost.activity.activity_id;
    });
    const activityId = startHost.activity.activity_id;
    guestSocket.send(JSON.stringify({
      type: 'activity_join',
      activity_id: activityId
    }));
    const activeHost = await waitFor(hostWatch.next, m => {
      var _m$activity2;
      return m.type === 'activity' && ((_m$activity2 = m.activity) === null || _m$activity2 === void 0 ? void 0 : _m$activity2.state) === 'active';
    });
    const activeGuest = await waitFor(guestWatch.next, m => {
      var _m$activity3;
      return m.type === 'activity' && ((_m$activity3 = m.activity) === null || _m$activity3 === void 0 ? void 0 : _m$activity3.state) === 'active';
    });
    hostSocket.send(JSON.stringify({
      type: 'activity_finish',
      activity_id: activityId
    }));
    const doneHost = await waitFor(hostWatch.next, m => m.type === 'activity' && m.event === 'completed');
    const doneGuest = await waitFor(guestWatch.next, m => m.type === 'activity' && m.event === 'completed');

    // Chat and emote inside the home scope.
    guestSocket.send(JSON.stringify({
      type: 'chat',
      text: 'Thanks for having me!'
    }));
    const chatAtHost = await waitFor(hostWatch.next, m => m.type === 'chat');
    hostSocket.send(JSON.stringify({
      type: 'emote',
      emote: 'wave'
    }));
    const emoteAtGuest = await waitFor(guestWatch.next, m => m.type === 'emote');

    // Revocation: the host ends the session, then the guest's next message is refused.
    const revoke = await fetch(`${gateway}/api/social/home-visits/revoke`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${hostToken}`
      },
      body: JSON.stringify({
        session_id: sessionId
      })
    });
    if (!revoke.ok) throw new Error(`revoke failed ${revoke.status}`);
    guestSocket.send(JSON.stringify({
      type: 'ping'
    }));
    const guestCloseCode = await waitClosed(guestWatch);

    // Reconnect with the revoked session is denied at the handshake.
    const reconnectCode = await new Promise((resolve, reject) => {
      const ws = new WebSocket(url(guestToken, homeScope));
      const timer = setTimeout(() => reject(new Error('reconnect was not closed')), 10000);
      ws.onclose = event => {
        clearTimeout(timer);
        resolve(event.code);
      };
      ws.onerror = () => {/* close follows */};
    });
    hostSocket.close();
    return {
      hostWelcome,
      guestWelcome,
      guestJoinAtHost,
      hostUpdate,
      startHost,
      startGuest,
      activeHost,
      activeGuest,
      doneHost,
      doneGuest,
      chatAtHost,
      emoteAtGuest,
      guestCloseCode,
      reconnectCode
    };
  }, {
    gateway: GATEWAY,
    hostToken: host.token,
    guestToken: guest.token,
    hostId: host.id,
    sessionId
  });
  expect(result.hostWelcome.type).toBe('welcome');
  expect(result.guestWelcome.type).toBe('welcome');
  expect(result.guestJoinAtHost.player.user_id).toBe(result.guestWelcome.self.user_id);
  expect(result.hostUpdate.player.position.x).toBe(1);
  expect(result.startHost.activity.kind).toBe('dance_circle');
  expect(result.activeHost.activity.state).toBe('active');
  expect(result.activeHost.activity.participants.map(p => p.user_id).sort()).toEqual([result.hostWelcome.self.user_id, result.guestWelcome.self.user_id].sort());
  expect(result.activeGuest.activity.participants).toHaveLength(2);
  expect(result.doneHost.activity.state).toBe('complete');
  expect(result.doneGuest.activity.state).toBe('complete');
  expect(result.chatAtHost.user_id).toBe(result.guestWelcome.self.user_id);
  expect(result.chatAtHost.text).toBe('Thanks for having me!');
  expect(result.emoteAtGuest.emote).toBe('wave');
  expect([1006, 1008]).toContain(result.guestCloseCode);
  expect(result.reconnectCode).toBe(1006);
});
test('revoked visitor cannot read host private data', async ({
  request
}) => {
  var _profileBody$email;
  const host = await register(request, 'Host Private');
  const guest = await register(request, 'Guest Private');
  await befriend(request, guest, host);
  await setPolicy(request, host, 'invite');
  const sessionId = await inviteAndAccept(request, host, guest);
  const allowed = await request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: {
      ...guest.headers,
      'X-Visit-Host-Id': host.id
    }
  });
  expect(allowed.ok()).toBe(true);
  const revoke = await request.post(`${GATEWAY}/api/social/home-visits/revoke`, {
    headers: host.headers,
    data: {
      session_id: sessionId
    }
  });
  expect(revoke.ok()).toBe(true);
  const denied = await request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: {
      ...guest.headers,
      'X-Visit-Host-Id': host.id
    }
  });
  expect(denied.status()).toBe(403);

  // Public profile never exposes the host's email (the field is explicitly null).
  const profile = await request.get(`${GATEWAY}/api/social/users/${host.id}`, {
    headers: guest.headers
  });
  expect(profile.ok()).toBe(true);
  const profileBody = await profile.json();
  expect((_profileBody$email = profileBody.email) !== null && _profileBody$email !== void 0 ? _profileBody$email : null).toBeNull();
  expect(JSON.stringify(profileBody)).not.toContain(host.email);
});
test('duplicate friend requests are rejected without creating a second request', async ({
  request
}) => {
  var _ref2, _body$incoming;
  const a = await register(request, 'Dup A');
  const b = await register(request, 'Dup B');
  const first = await request.post(`${GATEWAY}/api/social/friend-requests`, {
    headers: a.headers,
    data: {
      user_id: b.id
    }
  });
  expect(first.ok()).toBe(true);
  const second = await request.post(`${GATEWAY}/api/social/friend-requests`, {
    headers: a.headers,
    data: {
      user_id: b.id
    }
  });
  expect(second.ok()).toBe(false);
  const list = await request.get(`${GATEWAY}/api/social/friend-requests`, {
    headers: b.headers
  });
  const body = await list.json();
  const incoming = (_ref2 = (_body$incoming = body.incoming) !== null && _body$incoming !== void 0 ? _body$incoming : body.requests) !== null && _ref2 !== void 0 ? _ref2 : [];
  expect(incoming.filter(r => r.sender_id === a.id)).toHaveLength(1);
});
test('a stranger cannot join a home presence scope', async ({
  page,
  request
}) => {
  const host = await register(request, 'Host Stranger');
  const stranger = await register(request, 'Stranger');
  await page.goto('/');
  const closeCode = await page.evaluate(async ({
    gateway,
    token,
    hostId
  }) => {
    const target = `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(`home:${hostId}`)}`;
    return await new Promise((resolve, reject) => {
      const ws = new WebSocket(target);
      const timer = setTimeout(() => reject(new Error('socket was not closed')), 10000);
      ws.onclose = event => {
        clearTimeout(timer);
        resolve(event.code);
      };
      ws.onerror = () => {/* close follows */};
    });
  }, {
    gateway: GATEWAY,
    token: stranger.token,
    hostId: host.id
  });
  expect(closeCode).toBe(1006);
});
test('host disconnect ends the shared home activity for the visitor', async ({
  page,
  request
}) => {
  const host = await register(request, 'Host Disconnect');
  const guest = await register(request, 'Guest Disconnect');
  await befriend(request, guest, host);
  await setPolicy(request, host, 'friends');
  await page.goto('/');
  const result = await page.evaluate(async ({
    gateway,
    hostToken,
    guestToken,
    hostId
  }) => {
    const url = token => `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(`home:${hostId}`)}`;
    const open = target => new Promise((resolve, reject) => {
      const ws = new WebSocket(target);
      const timer = setTimeout(() => reject(new Error('open timeout')), 10000);
      ws.onopen = () => {
        clearTimeout(timer);
        resolve(ws);
      };
      ws.onerror = () => {
        clearTimeout(timer);
        reject(new Error('open failed'));
      };
    });
    const watch = ws => {
      const queue = [];
      const waiters = [];
      ws.onmessage = e => {
        const m = JSON.parse(String(e.data));
        const w = waiters.shift();
        if (w) w(m);else queue.push(m);
      };
      return () => new Promise((resolve, reject) => {
        const q = queue.shift();
        if (q) {
          resolve(q);
          return;
        }
        const t = setTimeout(() => reject(new Error('msg timeout')), 10000);
        waiters.push(v => {
          clearTimeout(t);
          resolve(v);
        });
      });
    };
    const waitFor = async (next, pred) => {
      for (let i = 0; i < 40; i += 1) {
        const m = await next();
        if (pred(m)) return m;
      }
      throw new Error('not observed');
    };
    const hostSocket = await open(url(hostToken));
    const nextHost = watch(hostSocket);
    await nextHost();
    const guestSocket = await open(url(guestToken));
    const nextGuest = watch(guestSocket);
    await nextGuest();
    await waitFor(nextHost, m => m.type === 'join');
    hostSocket.send(JSON.stringify({
      type: 'update',
      position: {
        x: 0,
        y: 0,
        z: 0
      }
    }));
    guestSocket.send(JSON.stringify({
      type: 'update',
      position: {
        x: 1,
        y: 0,
        z: 0
      }
    }));
    await waitFor(nextHost, m => m.type === 'update');
    hostSocket.send(JSON.stringify({
      type: 'activity_start',
      activity: 'high_five'
    }));
    const started = await waitFor(nextGuest, m => m.type === 'activity' && m.event === 'started');
    guestSocket.send(JSON.stringify({
      type: 'activity_join',
      activity_id: started.activity.activity_id
    }));
    await waitFor(nextGuest, m => {
      var _m$activity4;
      return m.type === 'activity' && ((_m$activity4 = m.activity) === null || _m$activity4 === void 0 ? void 0 : _m$activity4.state) === 'active';
    });
    hostSocket.close();
    const ended = await waitFor(nextGuest, m => m.type === 'activity' && m.event === 'ended');
    guestSocket.close();
    return ended;
  }, {
    gateway: GATEWAY,
    hostToken: host.token,
    guestToken: guest.token,
    hostId: host.id
  });
  expect(result.event).toBe('ended');
});
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJleHBlY3QiLCJ0ZXN0IiwiR0FURVdBWSIsIl9wcm9jZXNzJGVudiRFMkVfR0FURSIsInByb2Nlc3MiLCJlbnYiLCJFMkVfR0FURVdBWSIsInBhc3N3b3JkIiwiZGVzY3JpYmUiLCJjb25maWd1cmUiLCJ0aW1lb3V0IiwicmVnaXN0ZXIiLCJyZXF1ZXN0IiwibmFtZSIsIl9yZWYiLCJfYm9keSR1c2VyJGlkIiwiX2JvZHkkdXNlciIsImVtYWlsIiwiRGF0ZSIsIm5vdyIsIk1hdGgiLCJyYW5kb20iLCJ0b1N0cmluZyIsInNsaWNlIiwicmVzIiwicG9zdCIsImRhdGEiLCJmdWxsX25hbWUiLCJzdGF0dXMiLCJ0b0JlIiwiYm9keSIsImpzb24iLCJpZCIsInVzZXIiLCJ1c2VyX2lkIiwidG9CZVRydXRoeSIsInRva2VuIiwiYWNjZXNzX3Rva2VuIiwiaGVhZGVycyIsIkF1dGhvcml6YXRpb24iLCJiZWZyaWVuZCIsImEiLCJiIiwicmVxIiwib2siLCJyZXF1ZXN0SWQiLCJyZXF1ZXN0X2lkIiwiYWNjIiwic2V0UG9saWN5IiwiaG9zdCIsInBvbGljeSIsInB1dCIsImhvbWVfdmlzaXRfcG9saWN5IiwiaW52aXRlQW5kQWNjZXB0IiwiZ3Vlc3QiLCJpbnZpdGUiLCJpbnZpdGVlX3VzZXJfaWQiLCJpbnZpdGVJZCIsImludml0ZV9pZCIsImFjY2VwdGVkIiwic2Vzc2lvbl9pZCIsInBhZ2UiLCJzZXNzaW9uSWQiLCJnb3RvIiwicmVzdWx0IiwiZXZhbHVhdGUiLCJnYXRld2F5IiwiaG9zdFRva2VuIiwiZ3Vlc3RUb2tlbiIsImhvc3RJZCIsInVybCIsInNjb3BlIiwicmVwbGFjZSIsImVuY29kZVVSSUNvbXBvbmVudCIsImhvbWVTY29wZSIsIm9wZW4iLCJ0YXJnZXQiLCJQcm9taXNlIiwicmVzb2x2ZSIsInJlamVjdCIsIndzIiwiV2ViU29ja2V0IiwidGltZXIiLCJzZXRUaW1lb3V0IiwiRXJyb3IiLCJvbm9wZW4iLCJjbGVhclRpbWVvdXQiLCJvbmVycm9yIiwid2F0Y2giLCJxdWV1ZSIsIndhaXRlcnMiLCJjbG9zZWQiLCJvbm1lc3NhZ2UiLCJldmVudCIsIm1lc3NhZ2UiLCJKU09OIiwicGFyc2UiLCJTdHJpbmciLCJ3YWl0ZXIiLCJzaGlmdCIsInB1c2giLCJvbmNsb3NlIiwiY29kZSIsIm5leHQiLCJxdWV1ZWQiLCJ2YWx1ZSIsImNsb3NlZENvZGUiLCJ3YWl0Rm9yIiwicHJlZGljYXRlIiwiYXR0ZW1wdCIsIndhaXRDbG9zZWQiLCJ3YXRjaGVyIiwicG9sbCIsImhvc3RTb2NrZXQiLCJob3N0V2F0Y2giLCJob3N0V2VsY29tZSIsImd1ZXN0U29ja2V0IiwiZ3Vlc3RXYXRjaCIsImd1ZXN0V2VsY29tZSIsImd1ZXN0Sm9pbkF0SG9zdCIsIm0iLCJfbSRwbGF5ZXIiLCJ0eXBlIiwicGxheWVyIiwic2VsZiIsInNlbmQiLCJzdHJpbmdpZnkiLCJwb3NpdGlvbiIsIngiLCJ5IiwieiIsInJvb20iLCJob3N0VXBkYXRlIiwiX20kcGxheWVyMiIsImFjdGl2aXR5Iiwic3RhcnRIb3N0Iiwic3RhcnRHdWVzdCIsIl9tJGFjdGl2aXR5IiwiYWN0aXZpdHlfaWQiLCJhY3Rpdml0eUlkIiwiYWN0aXZlSG9zdCIsIl9tJGFjdGl2aXR5MiIsInN0YXRlIiwiYWN0aXZlR3Vlc3QiLCJfbSRhY3Rpdml0eTMiLCJkb25lSG9zdCIsImRvbmVHdWVzdCIsInRleHQiLCJjaGF0QXRIb3N0IiwiZW1vdGUiLCJlbW90ZUF0R3Vlc3QiLCJyZXZva2UiLCJmZXRjaCIsIm1ldGhvZCIsImd1ZXN0Q2xvc2VDb2RlIiwicmVjb25uZWN0Q29kZSIsImNsb3NlIiwia2luZCIsInBhcnRpY2lwYW50cyIsIm1hcCIsInAiLCJzb3J0IiwidG9FcXVhbCIsInRvSGF2ZUxlbmd0aCIsInRvQ29udGFpbiIsIl9wcm9maWxlQm9keSRlbWFpbCIsImFsbG93ZWQiLCJnZXQiLCJkZW5pZWQiLCJwcm9maWxlIiwicHJvZmlsZUJvZHkiLCJ0b0JlTnVsbCIsIm5vdCIsIl9yZWYyIiwiX2JvZHkkaW5jb21pbmciLCJmaXJzdCIsInNlY29uZCIsImxpc3QiLCJpbmNvbWluZyIsInJlcXVlc3RzIiwiZmlsdGVyIiwiciIsInNlbmRlcl9pZCIsInN0cmFuZ2VyIiwiY2xvc2VDb2RlIiwiZSIsInciLCJxIiwidCIsInYiLCJwcmVkIiwiaSIsIm5leHRIb3N0IiwibmV4dEd1ZXN0Iiwic3RhcnRlZCIsIl9tJGFjdGl2aXR5NCIsImVuZGVkIl0sInNvdXJjZXMiOlsibXVsdGlwbGF5ZXIuc3BlYy50cyJdLCJzb3VyY2VzQ29udGVudCI6WyJpbXBvcnQgeyBleHBlY3QsIHRlc3QsIHR5cGUgQVBJUmVxdWVzdENvbnRleHQgfSBmcm9tICdAcGxheXdyaWdodC90ZXN0J1xuXG4vKipcbiAqIFNwcmludCA4OTogdHdvLXVzZXIgbXVsdGlwbGF5ZXIgam91cm5leSBhY3Jvc3MgZnJpZW5kcywgaG9tZSB2aXNpdHMsXG4gKiBzaGFyZWQgYWN0aXZpdGllcywgY2hhdC9lbW90ZXMgYW5kIHJldm9jYXRpb24uXG4gKlxuICogVXNlcyB0d28gaW5kZXBlbmRlbnQgYWNjb3VudHMgYW5kIHR3byBpbmRlcGVuZGVudCBicm93c2VyIGNvbnRleHRzIGZvciB0aGVcbiAqIFVJIHBhcnRzLCBwbHVzIGF1dGhlbnRpY2F0ZWQgV2ViU29ja2V0cyBvcGVuZWQgZnJvbSB0aGUgYnJvd3NlciBmb3IgdGhlXG4gKiByZWFsLXRpbWUgcHJvdG9jb2wuIE5lZWRzIHRoZSBnYXRld2F5IG9uIDgwMDEgYW5kIHRoZSBmcm9udGVuZCBvbiA1MTczLlxuICovXG5jb25zdCBHQVRFV0FZID0gcHJvY2Vzcy5lbnYuRTJFX0dBVEVXQVkgPz8gJ2h0dHA6Ly8xMjcuMC4wLjE6ODAwMSdcbmNvbnN0IHBhc3N3b3JkID0gJ2NvcnJlY3QtaG9yc2UtMSdcblxudGVzdC5kZXNjcmliZS5jb25maWd1cmUoeyB0aW1lb3V0OiAzMDBfMDAwIH0pXG5cbmludGVyZmFjZSBBY2NvdW50IHsgdG9rZW46IHN0cmluZzsgaWQ6IHN0cmluZzsgaGVhZGVyczogUmVjb3JkPHN0cmluZywgc3RyaW5nPjsgZW1haWw6IHN0cmluZyB9XG5cbmFzeW5jIGZ1bmN0aW9uIHJlZ2lzdGVyKHJlcXVlc3Q6IEFQSVJlcXVlc3RDb250ZXh0LCBuYW1lOiBzdHJpbmcpOiBQcm9taXNlPEFjY291bnQ+IHtcbiAgY29uc3QgZW1haWwgPSBgbXAtJHtEYXRlLm5vdygpfS0ke01hdGgucmFuZG9tKCkudG9TdHJpbmcoMzYpLnNsaWNlKDIsIDgpfUBleGFtcGxlLmNvbWBcbiAgY29uc3QgcmVzID0gYXdhaXQgcmVxdWVzdC5wb3N0KGAke0dBVEVXQVl9L2FwaS9hdXRoL3JlZ2lzdGVyYCwge1xuICAgIGRhdGE6IHsgZW1haWwsIHBhc3N3b3JkLCBmdWxsX25hbWU6IG5hbWUgfSxcbiAgfSlcbiAgZXhwZWN0KHJlcy5zdGF0dXMoKSkudG9CZSgyMDEpXG4gIGNvbnN0IGJvZHkgPSBhd2FpdCByZXMuanNvbigpXG4gIGNvbnN0IGlkID0gYm9keS51c2VyPy5pZCA/PyBib2R5LnVzZXJfaWQgPz8gJydcbiAgZXhwZWN0KGlkKS50b0JlVHJ1dGh5KClcbiAgcmV0dXJuIHsgdG9rZW46IGJvZHkuYWNjZXNzX3Rva2VuLCBpZCwgaGVhZGVyczogeyBBdXRob3JpemF0aW9uOiBgQmVhcmVyICR7Ym9keS5hY2Nlc3NfdG9rZW59YCB9LCBlbWFpbCB9XG59XG5cbmFzeW5jIGZ1bmN0aW9uIGJlZnJpZW5kKHJlcXVlc3Q6IEFQSVJlcXVlc3RDb250ZXh0LCBhOiBBY2NvdW50LCBiOiBBY2NvdW50KTogUHJvbWlzZTx2b2lkPiB7XG4gIGNvbnN0IHJlcSA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvc29jaWFsL2ZyaWVuZC1yZXF1ZXN0c2AsIHtcbiAgICBoZWFkZXJzOiBhLmhlYWRlcnMsIGRhdGE6IHsgdXNlcl9pZDogYi5pZCB9LFxuICB9KVxuICBleHBlY3QocmVxLm9rKCkpLnRvQmUodHJ1ZSlcbiAgY29uc3QgcmVxdWVzdElkID0gKGF3YWl0IHJlcS5qc29uKCkpLnJlcXVlc3RfaWRcbiAgY29uc3QgYWNjID0gYXdhaXQgcmVxdWVzdC5wb3N0KGAke0dBVEVXQVl9L2FwaS9zb2NpYWwvZnJpZW5kLXJlcXVlc3RzL2FjY2VwdGAsIHtcbiAgICBoZWFkZXJzOiBiLmhlYWRlcnMsIGRhdGE6IHsgcmVxdWVzdF9pZDogcmVxdWVzdElkIH0sXG4gIH0pXG4gIGV4cGVjdChhY2Mub2soKSkudG9CZSh0cnVlKVxufVxuXG5hc3luYyBmdW5jdGlvbiBzZXRQb2xpY3kocmVxdWVzdDogQVBJUmVxdWVzdENvbnRleHQsIGhvc3Q6IEFjY291bnQsIHBvbGljeTogc3RyaW5nKTogUHJvbWlzZTx2b2lkPiB7XG4gIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QucHV0KGAke0dBVEVXQVl9L2FwaS9zb2NpYWwvbWUvcHJvZmlsZWAsIHtcbiAgICBoZWFkZXJzOiBob3N0LmhlYWRlcnMsIGRhdGE6IHsgaG9tZV92aXNpdF9wb2xpY3k6IHBvbGljeSB9LFxuICB9KVxuICBleHBlY3QocmVzLm9rKCkpLnRvQmUodHJ1ZSlcbn1cblxuYXN5bmMgZnVuY3Rpb24gaW52aXRlQW5kQWNjZXB0KHJlcXVlc3Q6IEFQSVJlcXVlc3RDb250ZXh0LCBob3N0OiBBY2NvdW50LCBndWVzdDogQWNjb3VudCk6IFByb21pc2U8c3RyaW5nPiB7XG4gIGNvbnN0IGludml0ZSA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvc29jaWFsL2hvbWUtaW52aXRlc2AsIHtcbiAgICBoZWFkZXJzOiBob3N0LmhlYWRlcnMsIGRhdGE6IHsgaW52aXRlZV91c2VyX2lkOiBndWVzdC5pZCB9LFxuICB9KVxuICBleHBlY3QoaW52aXRlLm9rKCkpLnRvQmUodHJ1ZSlcbiAgY29uc3QgaW52aXRlSWQgPSAoYXdhaXQgaW52aXRlLmpzb24oKSkuaW52aXRlX2lkXG4gIGNvbnN0IGFjY2VwdGVkID0gYXdhaXQgcmVxdWVzdC5wb3N0KGAke0dBVEVXQVl9L2FwaS9zb2NpYWwvaG9tZS1pbnZpdGVzL2FjY2VwdGAsIHtcbiAgICBoZWFkZXJzOiBndWVzdC5oZWFkZXJzLCBkYXRhOiB7IGludml0ZV9pZDogaW52aXRlSWQgfSxcbiAgfSlcbiAgZXhwZWN0KGFjY2VwdGVkLm9rKCkpLnRvQmUodHJ1ZSlcbiAgcmV0dXJuIChhd2FpdCBhY2NlcHRlZC5qc29uKCkpLnNlc3Npb25faWQgYXMgc3RyaW5nXG59XG5cbnRlc3QoJ3R3byB1c2VyczogZnJpZW5kcywgaG9tZSB2aXNpdCwgc2hhcmVkIGFjdGl2aXR5LCBjaGF0LCBlbW90ZSwgcmV2b2NhdGlvbiBhbmQgaXNvbGF0aW9uJywgYXN5bmMgKHsgcGFnZSwgcmVxdWVzdCB9KSA9PiB7XG4gIGNvbnN0IGhvc3QgPSBhd2FpdCByZWdpc3RlcihyZXF1ZXN0LCAnSG9zdCBNdWx0aXBsYXllcicpXG4gIGNvbnN0IGd1ZXN0ID0gYXdhaXQgcmVnaXN0ZXIocmVxdWVzdCwgJ0d1ZXN0IE11bHRpcGxheWVyJylcbiAgYXdhaXQgYmVmcmllbmQocmVxdWVzdCwgZ3Vlc3QsIGhvc3QpXG4gIGF3YWl0IHNldFBvbGljeShyZXF1ZXN0LCBob3N0LCAnaW52aXRlJylcbiAgY29uc3Qgc2Vzc2lvbklkID0gYXdhaXQgaW52aXRlQW5kQWNjZXB0KHJlcXVlc3QsIGhvc3QsIGd1ZXN0KVxuXG4gIGF3YWl0IHBhZ2UuZ290bygnLycpXG4gIGNvbnN0IHJlc3VsdCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKHsgZ2F0ZXdheSwgaG9zdFRva2VuLCBndWVzdFRva2VuLCBob3N0SWQsIHNlc3Npb25JZCB9KSA9PiB7XG4gICAgY29uc3QgdXJsID0gKHRva2VuOiBzdHJpbmcsIHNjb3BlOiBzdHJpbmcpID0+XG4gICAgICBgJHtnYXRld2F5LnJlcGxhY2UoL15odHRwLywgJ3dzJyl9L2FwaS93b3JsZC9wcmVzZW5jZT90b2tlbj0ke2VuY29kZVVSSUNvbXBvbmVudCh0b2tlbil9JnNjb3BlPSR7ZW5jb2RlVVJJQ29tcG9uZW50KHNjb3BlKX1gXG4gICAgY29uc3QgaG9tZVNjb3BlID0gYGhvbWU6JHtob3N0SWR9YFxuICAgIGNvbnN0IG9wZW4gPSAodGFyZ2V0OiBzdHJpbmcpID0+IG5ldyBQcm9taXNlPFdlYlNvY2tldD4oKHJlc29sdmUsIHJlamVjdCkgPT4ge1xuICAgICAgY29uc3Qgd3MgPSBuZXcgV2ViU29ja2V0KHRhcmdldClcbiAgICAgIGNvbnN0IHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiByZWplY3QobmV3IEVycm9yKCdzb2NrZXQgb3BlbiB0aW1lZCBvdXQnKSksIDEwMDAwKVxuICAgICAgd3Mub25vcGVuID0gKCkgPT4geyBjbGVhclRpbWVvdXQodGltZXIpOyByZXNvbHZlKHdzKSB9XG4gICAgICB3cy5vbmVycm9yID0gKCkgPT4geyBjbGVhclRpbWVvdXQodGltZXIpOyByZWplY3QobmV3IEVycm9yKCdzb2NrZXQgZmFpbGVkJykpIH1cbiAgICB9KVxuICAgIGNvbnN0IHdhdGNoID0gKHdzOiBXZWJTb2NrZXQpID0+IHtcbiAgICAgIGNvbnN0IHF1ZXVlOiBhbnlbXSA9IFtdXG4gICAgICBjb25zdCB3YWl0ZXJzOiBBcnJheTwodmFsdWU6IGFueSkgPT4gdm9pZD4gPSBbXVxuICAgICAgbGV0IGNsb3NlZDogbnVtYmVyIHwgbnVsbCA9IG51bGxcbiAgICAgIHdzLm9ubWVzc2FnZSA9IGV2ZW50ID0+IHtcbiAgICAgICAgY29uc3QgbWVzc2FnZSA9IEpTT04ucGFyc2UoU3RyaW5nKGV2ZW50LmRhdGEpKVxuICAgICAgICBjb25zdCB3YWl0ZXIgPSB3YWl0ZXJzLnNoaWZ0KClcbiAgICAgICAgaWYgKHdhaXRlcikgd2FpdGVyKG1lc3NhZ2UpXG4gICAgICAgIGVsc2UgcXVldWUucHVzaChtZXNzYWdlKVxuICAgICAgfVxuICAgICAgd3Mub25jbG9zZSA9IGV2ZW50ID0+IHsgY2xvc2VkID0gZXZlbnQuY29kZSB9XG4gICAgICByZXR1cm4ge1xuICAgICAgICBuZXh0OiAoKSA9PiBuZXcgUHJvbWlzZTxhbnk+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgICAgICBjb25zdCBxdWV1ZWQgPSBxdWV1ZS5zaGlmdCgpXG4gICAgICAgICAgaWYgKHF1ZXVlZCkgeyByZXNvbHZlKHF1ZXVlZCk7IHJldHVybiB9XG4gICAgICAgICAgY29uc3QgdGltZXIgPSBzZXRUaW1lb3V0KCgpID0+IHJlamVjdChuZXcgRXJyb3IoJ21lc3NhZ2UgdGltZWQgb3V0JykpLCAxMDAwMClcbiAgICAgICAgICB3YWl0ZXJzLnB1c2godmFsdWUgPT4geyBjbGVhclRpbWVvdXQodGltZXIpOyByZXNvbHZlKHZhbHVlKSB9KVxuICAgICAgICB9KSxcbiAgICAgICAgY2xvc2VkQ29kZTogKCkgPT4gY2xvc2VkLFxuICAgICAgfVxuICAgIH1cbiAgICBjb25zdCB3YWl0Rm9yID0gYXN5bmMgKG5leHQ6ICgpID0+IFByb21pc2U8YW55PiwgcHJlZGljYXRlOiAobTogYW55KSA9PiBib29sZWFuKSA9PiB7XG4gICAgICBmb3IgKGxldCBhdHRlbXB0ID0gMDsgYXR0ZW1wdCA8IDQwOyBhdHRlbXB0ICs9IDEpIHtcbiAgICAgICAgY29uc3QgbWVzc2FnZSA9IGF3YWl0IG5leHQoKVxuICAgICAgICBpZiAocHJlZGljYXRlKG1lc3NhZ2UpKSByZXR1cm4gbWVzc2FnZVxuICAgICAgfVxuICAgICAgdGhyb3cgbmV3IEVycm9yKCdleHBlY3RlZCBtZXNzYWdlIG5vdCBvYnNlcnZlZCcpXG4gICAgfVxuICAgIGNvbnN0IHdhaXRDbG9zZWQgPSAod2F0Y2hlcjogeyBjbG9zZWRDb2RlOiAoKSA9PiBudW1iZXIgfCBudWxsIH0pID0+IG5ldyBQcm9taXNlPG51bWJlcj4oKHJlc29sdmUsIHJlamVjdCkgPT4ge1xuICAgICAgY29uc3QgdGltZXIgPSBzZXRUaW1lb3V0KCgpID0+IHJlamVjdChuZXcgRXJyb3IoJ3NvY2tldCBkaWQgbm90IGNsb3NlJykpLCAxMDAwMClcbiAgICAgIGNvbnN0IHBvbGwgPSAoKSA9PiB7XG4gICAgICAgIGNvbnN0IGNvZGUgPSB3YXRjaGVyLmNsb3NlZENvZGUoKVxuICAgICAgICBpZiAoY29kZSAhPT0gbnVsbCkgeyBjbGVhclRpbWVvdXQodGltZXIpOyByZXNvbHZlKGNvZGUpOyByZXR1cm4gfVxuICAgICAgICBzZXRUaW1lb3V0KHBvbGwsIDUwKVxuICAgICAgfVxuICAgICAgcG9sbCgpXG4gICAgfSlcblxuICAgIGNvbnN0IGhvc3RTb2NrZXQgPSBhd2FpdCBvcGVuKHVybChob3N0VG9rZW4sIGhvbWVTY29wZSkpXG4gICAgY29uc3QgaG9zdFdhdGNoID0gd2F0Y2goaG9zdFNvY2tldClcbiAgICBjb25zdCBob3N0V2VsY29tZSA9IGF3YWl0IGhvc3RXYXRjaC5uZXh0KClcbiAgICBjb25zdCBndWVzdFNvY2tldCA9IGF3YWl0IG9wZW4odXJsKGd1ZXN0VG9rZW4sIGhvbWVTY29wZSkpXG4gICAgY29uc3QgZ3Vlc3RXYXRjaCA9IHdhdGNoKGd1ZXN0U29ja2V0KVxuICAgIGNvbnN0IGd1ZXN0V2VsY29tZSA9IGF3YWl0IGd1ZXN0V2F0Y2gubmV4dCgpXG5cbiAgICAvLyBCb3RoIHNlZSBlYWNoIG90aGVyJ3MgY29hcnNlIHByZXNlbmNlLlxuICAgIGNvbnN0IGd1ZXN0Sm9pbkF0SG9zdCA9IGF3YWl0IHdhaXRGb3IoaG9zdFdhdGNoLm5leHQsIG0gPT4gbS50eXBlID09PSAnam9pbicgJiYgbS5wbGF5ZXI/LnVzZXJfaWQgPT09IGd1ZXN0V2VsY29tZS5zZWxmLnVzZXJfaWQpXG5cbiAgICAvLyBQb3NpdGlvbnMgY2xvc2UgZW5vdWdoIGZvciBhY3Rpdml0eSBwcm94aW1pdHkuXG4gICAgaG9zdFNvY2tldC5zZW5kKEpTT04uc3RyaW5naWZ5KHsgdHlwZTogJ3VwZGF0ZScsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDAgfSwgcm9vbTogJ2xpdmluZycgfSkpXG4gICAgZ3Vlc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICd1cGRhdGUnLCBwb3NpdGlvbjogeyB4OiAxLCB5OiAwLCB6OiAwIH0sIHJvb206ICdsaXZpbmcnIH0pKVxuICAgIGNvbnN0IGhvc3RVcGRhdGUgPSBhd2FpdCB3YWl0Rm9yKGhvc3RXYXRjaC5uZXh0LCBtID0+IG0udHlwZSA9PT0gJ3VwZGF0ZScgJiYgbS5wbGF5ZXI/LnVzZXJfaWQgPT09IGd1ZXN0V2VsY29tZS5zZWxmLnVzZXJfaWQpXG5cbiAgICAvLyBTaGFyZWQgYWN0aXZpdHkgc2NvcGVkIHRvIHRoZSBob21lLlxuICAgIGhvc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICdhY3Rpdml0eV9zdGFydCcsIGFjdGl2aXR5OiAnZGFuY2VfY2lyY2xlJyB9KSlcbiAgICBjb25zdCBzdGFydEhvc3QgPSBhd2FpdCB3YWl0Rm9yKGhvc3RXYXRjaC5uZXh0LCBtID0+IG0udHlwZSA9PT0gJ2FjdGl2aXR5JyAmJiBtLmV2ZW50ID09PSAnc3RhcnRlZCcpXG4gICAgY29uc3Qgc3RhcnRHdWVzdCA9IGF3YWl0IHdhaXRGb3IoZ3Vlc3RXYXRjaC5uZXh0LCBtID0+IG0udHlwZSA9PT0gJ2FjdGl2aXR5JyAmJiBtLmFjdGl2aXR5Py5hY3Rpdml0eV9pZCA9PT0gc3RhcnRIb3N0LmFjdGl2aXR5LmFjdGl2aXR5X2lkKVxuICAgIGNvbnN0IGFjdGl2aXR5SWQgPSBzdGFydEhvc3QuYWN0aXZpdHkuYWN0aXZpdHlfaWRcbiAgICBndWVzdFNvY2tldC5zZW5kKEpTT04uc3RyaW5naWZ5KHsgdHlwZTogJ2FjdGl2aXR5X2pvaW4nLCBhY3Rpdml0eV9pZDogYWN0aXZpdHlJZCB9KSlcbiAgICBjb25zdCBhY3RpdmVIb3N0ID0gYXdhaXQgd2FpdEZvcihob3N0V2F0Y2gubmV4dCwgbSA9PiBtLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbS5hY3Rpdml0eT8uc3RhdGUgPT09ICdhY3RpdmUnKVxuICAgIGNvbnN0IGFjdGl2ZUd1ZXN0ID0gYXdhaXQgd2FpdEZvcihndWVzdFdhdGNoLm5leHQsIG0gPT4gbS50eXBlID09PSAnYWN0aXZpdHknICYmIG0uYWN0aXZpdHk/LnN0YXRlID09PSAnYWN0aXZlJylcbiAgICBob3N0U29ja2V0LnNlbmQoSlNPTi5zdHJpbmdpZnkoeyB0eXBlOiAnYWN0aXZpdHlfZmluaXNoJywgYWN0aXZpdHlfaWQ6IGFjdGl2aXR5SWQgfSkpXG4gICAgY29uc3QgZG9uZUhvc3QgPSBhd2FpdCB3YWl0Rm9yKGhvc3RXYXRjaC5uZXh0LCBtID0+IG0udHlwZSA9PT0gJ2FjdGl2aXR5JyAmJiBtLmV2ZW50ID09PSAnY29tcGxldGVkJylcbiAgICBjb25zdCBkb25lR3Vlc3QgPSBhd2FpdCB3YWl0Rm9yKGd1ZXN0V2F0Y2gubmV4dCwgbSA9PiBtLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbS5ldmVudCA9PT0gJ2NvbXBsZXRlZCcpXG5cbiAgICAvLyBDaGF0IGFuZCBlbW90ZSBpbnNpZGUgdGhlIGhvbWUgc2NvcGUuXG4gICAgZ3Vlc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICdjaGF0JywgdGV4dDogJ1RoYW5rcyBmb3IgaGF2aW5nIG1lIScgfSkpXG4gICAgY29uc3QgY2hhdEF0SG9zdCA9IGF3YWl0IHdhaXRGb3IoaG9zdFdhdGNoLm5leHQsIG0gPT4gbS50eXBlID09PSAnY2hhdCcpXG4gICAgaG9zdFNvY2tldC5zZW5kKEpTT04uc3RyaW5naWZ5KHsgdHlwZTogJ2Vtb3RlJywgZW1vdGU6ICd3YXZlJyB9KSlcbiAgICBjb25zdCBlbW90ZUF0R3Vlc3QgPSBhd2FpdCB3YWl0Rm9yKGd1ZXN0V2F0Y2gubmV4dCwgbSA9PiBtLnR5cGUgPT09ICdlbW90ZScpXG5cbiAgICAvLyBSZXZvY2F0aW9uOiB0aGUgaG9zdCBlbmRzIHRoZSBzZXNzaW9uLCB0aGVuIHRoZSBndWVzdCdzIG5leHQgbWVzc2FnZSBpcyByZWZ1c2VkLlxuICAgIGNvbnN0IHJldm9rZSA9IGF3YWl0IGZldGNoKGAke2dhdGV3YXl9L2FwaS9zb2NpYWwvaG9tZS12aXNpdHMvcmV2b2tlYCwge1xuICAgICAgbWV0aG9kOiAnUE9TVCcsXG4gICAgICBoZWFkZXJzOiB7ICdDb250ZW50LVR5cGUnOiAnYXBwbGljYXRpb24vanNvbicsIEF1dGhvcml6YXRpb246IGBCZWFyZXIgJHtob3N0VG9rZW59YCB9LFxuICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBzZXNzaW9uX2lkOiBzZXNzaW9uSWQgfSksXG4gICAgfSlcbiAgICBpZiAoIXJldm9rZS5vaykgdGhyb3cgbmV3IEVycm9yKGByZXZva2UgZmFpbGVkICR7cmV2b2tlLnN0YXR1c31gKVxuICAgIGd1ZXN0U29ja2V0LnNlbmQoSlNPTi5zdHJpbmdpZnkoeyB0eXBlOiAncGluZycgfSkpXG4gICAgY29uc3QgZ3Vlc3RDbG9zZUNvZGUgPSBhd2FpdCB3YWl0Q2xvc2VkKGd1ZXN0V2F0Y2gpXG5cbiAgICAvLyBSZWNvbm5lY3Qgd2l0aCB0aGUgcmV2b2tlZCBzZXNzaW9uIGlzIGRlbmllZCBhdCB0aGUgaGFuZHNoYWtlLlxuICAgIGNvbnN0IHJlY29ubmVjdENvZGUgPSBhd2FpdCBuZXcgUHJvbWlzZTxudW1iZXI+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgIGNvbnN0IHdzID0gbmV3IFdlYlNvY2tldCh1cmwoZ3Vlc3RUb2tlbiwgaG9tZVNjb3BlKSlcbiAgICAgIGNvbnN0IHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiByZWplY3QobmV3IEVycm9yKCdyZWNvbm5lY3Qgd2FzIG5vdCBjbG9zZWQnKSksIDEwMDAwKVxuICAgICAgd3Mub25jbG9zZSA9IGV2ZW50ID0+IHsgY2xlYXJUaW1lb3V0KHRpbWVyKTsgcmVzb2x2ZShldmVudC5jb2RlKSB9XG4gICAgICB3cy5vbmVycm9yID0gKCkgPT4geyAvKiBjbG9zZSBmb2xsb3dzICovIH1cbiAgICB9KVxuXG4gICAgaG9zdFNvY2tldC5jbG9zZSgpXG4gICAgcmV0dXJuIHtcbiAgICAgIGhvc3RXZWxjb21lLCBndWVzdFdlbGNvbWUsIGd1ZXN0Sm9pbkF0SG9zdCwgaG9zdFVwZGF0ZSxcbiAgICAgIHN0YXJ0SG9zdCwgc3RhcnRHdWVzdCwgYWN0aXZlSG9zdCwgYWN0aXZlR3Vlc3QsIGRvbmVIb3N0LCBkb25lR3Vlc3QsXG4gICAgICBjaGF0QXRIb3N0LCBlbW90ZUF0R3Vlc3QsIGd1ZXN0Q2xvc2VDb2RlLCByZWNvbm5lY3RDb2RlLFxuICAgIH1cbiAgfSwgeyBnYXRld2F5OiBHQVRFV0FZLCBob3N0VG9rZW46IGhvc3QudG9rZW4sIGd1ZXN0VG9rZW46IGd1ZXN0LnRva2VuLCBob3N0SWQ6IGhvc3QuaWQsIHNlc3Npb25JZCB9KVxuXG4gIGV4cGVjdChyZXN1bHQuaG9zdFdlbGNvbWUudHlwZSkudG9CZSgnd2VsY29tZScpXG4gIGV4cGVjdChyZXN1bHQuZ3Vlc3RXZWxjb21lLnR5cGUpLnRvQmUoJ3dlbGNvbWUnKVxuICBleHBlY3QocmVzdWx0Lmd1ZXN0Sm9pbkF0SG9zdC5wbGF5ZXIudXNlcl9pZCkudG9CZShyZXN1bHQuZ3Vlc3RXZWxjb21lLnNlbGYudXNlcl9pZClcbiAgZXhwZWN0KHJlc3VsdC5ob3N0VXBkYXRlLnBsYXllci5wb3NpdGlvbi54KS50b0JlKDEpXG4gIGV4cGVjdChyZXN1bHQuc3RhcnRIb3N0LmFjdGl2aXR5LmtpbmQpLnRvQmUoJ2RhbmNlX2NpcmNsZScpXG4gIGV4cGVjdChyZXN1bHQuYWN0aXZlSG9zdC5hY3Rpdml0eS5zdGF0ZSkudG9CZSgnYWN0aXZlJylcbiAgZXhwZWN0KHJlc3VsdC5hY3RpdmVIb3N0LmFjdGl2aXR5LnBhcnRpY2lwYW50cy5tYXAoKHA6IGFueSkgPT4gcC51c2VyX2lkKS5zb3J0KCkpLnRvRXF1YWwoXG4gICAgW3Jlc3VsdC5ob3N0V2VsY29tZS5zZWxmLnVzZXJfaWQsIHJlc3VsdC5ndWVzdFdlbGNvbWUuc2VsZi51c2VyX2lkXS5zb3J0KCksXG4gIClcbiAgZXhwZWN0KHJlc3VsdC5hY3RpdmVHdWVzdC5hY3Rpdml0eS5wYXJ0aWNpcGFudHMpLnRvSGF2ZUxlbmd0aCgyKVxuICBleHBlY3QocmVzdWx0LmRvbmVIb3N0LmFjdGl2aXR5LnN0YXRlKS50b0JlKCdjb21wbGV0ZScpXG4gIGV4cGVjdChyZXN1bHQuZG9uZUd1ZXN0LmFjdGl2aXR5LnN0YXRlKS50b0JlKCdjb21wbGV0ZScpXG4gIGV4cGVjdChyZXN1bHQuY2hhdEF0SG9zdC51c2VyX2lkKS50b0JlKHJlc3VsdC5ndWVzdFdlbGNvbWUuc2VsZi51c2VyX2lkKVxuICBleHBlY3QocmVzdWx0LmNoYXRBdEhvc3QudGV4dCkudG9CZSgnVGhhbmtzIGZvciBoYXZpbmcgbWUhJylcbiAgZXhwZWN0KHJlc3VsdC5lbW90ZUF0R3Vlc3QuZW1vdGUpLnRvQmUoJ3dhdmUnKVxuICBleHBlY3QoWzEwMDYsIDEwMDhdKS50b0NvbnRhaW4ocmVzdWx0Lmd1ZXN0Q2xvc2VDb2RlKVxuICBleHBlY3QocmVzdWx0LnJlY29ubmVjdENvZGUpLnRvQmUoMTAwNilcbn0pXG5cbnRlc3QoJ3Jldm9rZWQgdmlzaXRvciBjYW5ub3QgcmVhZCBob3N0IHByaXZhdGUgZGF0YScsIGFzeW5jICh7IHJlcXVlc3QgfSkgPT4ge1xuICBjb25zdCBob3N0ID0gYXdhaXQgcmVnaXN0ZXIocmVxdWVzdCwgJ0hvc3QgUHJpdmF0ZScpXG4gIGNvbnN0IGd1ZXN0ID0gYXdhaXQgcmVnaXN0ZXIocmVxdWVzdCwgJ0d1ZXN0IFByaXZhdGUnKVxuICBhd2FpdCBiZWZyaWVuZChyZXF1ZXN0LCBndWVzdCwgaG9zdClcbiAgYXdhaXQgc2V0UG9saWN5KHJlcXVlc3QsIGhvc3QsICdpbnZpdGUnKVxuICBjb25zdCBzZXNzaW9uSWQgPSBhd2FpdCBpbnZpdGVBbmRBY2NlcHQocmVxdWVzdCwgaG9zdCwgZ3Vlc3QpXG5cbiAgY29uc3QgYWxsb3dlZCA9IGF3YWl0IHJlcXVlc3QuZ2V0KGAke0dBVEVXQVl9L2FwaS9mdXJuaXR1cmUvcmVzdG9yZWAsIHtcbiAgICBoZWFkZXJzOiB7IC4uLmd1ZXN0LmhlYWRlcnMsICdYLVZpc2l0LUhvc3QtSWQnOiBob3N0LmlkIH0sXG4gIH0pXG4gIGV4cGVjdChhbGxvd2VkLm9rKCkpLnRvQmUodHJ1ZSlcblxuICBjb25zdCByZXZva2UgPSBhd2FpdCByZXF1ZXN0LnBvc3QoYCR7R0FURVdBWX0vYXBpL3NvY2lhbC9ob21lLXZpc2l0cy9yZXZva2VgLCB7XG4gICAgaGVhZGVyczogaG9zdC5oZWFkZXJzLCBkYXRhOiB7IHNlc3Npb25faWQ6IHNlc3Npb25JZCB9LFxuICB9KVxuICBleHBlY3QocmV2b2tlLm9rKCkpLnRvQmUodHJ1ZSlcblxuICBjb25zdCBkZW5pZWQgPSBhd2FpdCByZXF1ZXN0LmdldChgJHtHQVRFV0FZfS9hcGkvZnVybml0dXJlL3Jlc3RvcmVgLCB7XG4gICAgaGVhZGVyczogeyAuLi5ndWVzdC5oZWFkZXJzLCAnWC1WaXNpdC1Ib3N0LUlkJzogaG9zdC5pZCB9LFxuICB9KVxuICBleHBlY3QoZGVuaWVkLnN0YXR1cygpKS50b0JlKDQwMylcblxuICAvLyBQdWJsaWMgcHJvZmlsZSBuZXZlciBleHBvc2VzIHRoZSBob3N0J3MgZW1haWwgKHRoZSBmaWVsZCBpcyBleHBsaWNpdGx5IG51bGwpLlxuICBjb25zdCBwcm9maWxlID0gYXdhaXQgcmVxdWVzdC5nZXQoYCR7R0FURVdBWX0vYXBpL3NvY2lhbC91c2Vycy8ke2hvc3QuaWR9YCwgeyBoZWFkZXJzOiBndWVzdC5oZWFkZXJzIH0pXG4gIGV4cGVjdChwcm9maWxlLm9rKCkpLnRvQmUodHJ1ZSlcbiAgY29uc3QgcHJvZmlsZUJvZHkgPSBhd2FpdCBwcm9maWxlLmpzb24oKVxuICBleHBlY3QocHJvZmlsZUJvZHkuZW1haWwgPz8gbnVsbCkudG9CZU51bGwoKVxuICBleHBlY3QoSlNPTi5zdHJpbmdpZnkocHJvZmlsZUJvZHkpKS5ub3QudG9Db250YWluKGhvc3QuZW1haWwpXG59KVxuXG50ZXN0KCdkdXBsaWNhdGUgZnJpZW5kIHJlcXVlc3RzIGFyZSByZWplY3RlZCB3aXRob3V0IGNyZWF0aW5nIGEgc2Vjb25kIHJlcXVlc3QnLCBhc3luYyAoeyByZXF1ZXN0IH0pID0+IHtcbiAgY29uc3QgYSA9IGF3YWl0IHJlZ2lzdGVyKHJlcXVlc3QsICdEdXAgQScpXG4gIGNvbnN0IGIgPSBhd2FpdCByZWdpc3RlcihyZXF1ZXN0LCAnRHVwIEInKVxuICBjb25zdCBmaXJzdCA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvc29jaWFsL2ZyaWVuZC1yZXF1ZXN0c2AsIHsgaGVhZGVyczogYS5oZWFkZXJzLCBkYXRhOiB7IHVzZXJfaWQ6IGIuaWQgfSB9KVxuICBleHBlY3QoZmlyc3Qub2soKSkudG9CZSh0cnVlKVxuICBjb25zdCBzZWNvbmQgPSBhd2FpdCByZXF1ZXN0LnBvc3QoYCR7R0FURVdBWX0vYXBpL3NvY2lhbC9mcmllbmQtcmVxdWVzdHNgLCB7IGhlYWRlcnM6IGEuaGVhZGVycywgZGF0YTogeyB1c2VyX2lkOiBiLmlkIH0gfSlcbiAgZXhwZWN0KHNlY29uZC5vaygpKS50b0JlKGZhbHNlKVxuICBjb25zdCBsaXN0ID0gYXdhaXQgcmVxdWVzdC5nZXQoYCR7R0FURVdBWX0vYXBpL3NvY2lhbC9mcmllbmQtcmVxdWVzdHNgLCB7IGhlYWRlcnM6IGIuaGVhZGVycyB9KVxuICBjb25zdCBib2R5ID0gYXdhaXQgbGlzdC5qc29uKClcbiAgY29uc3QgaW5jb21pbmcgPSBib2R5LmluY29taW5nID8/IGJvZHkucmVxdWVzdHMgPz8gW11cbiAgZXhwZWN0KGluY29taW5nLmZpbHRlcigocjogYW55KSA9PiByLnNlbmRlcl9pZCA9PT0gYS5pZCkpLnRvSGF2ZUxlbmd0aCgxKVxufSlcblxudGVzdCgnYSBzdHJhbmdlciBjYW5ub3Qgam9pbiBhIGhvbWUgcHJlc2VuY2Ugc2NvcGUnLCBhc3luYyAoeyBwYWdlLCByZXF1ZXN0IH0pID0+IHtcbiAgY29uc3QgaG9zdCA9IGF3YWl0IHJlZ2lzdGVyKHJlcXVlc3QsICdIb3N0IFN0cmFuZ2VyJylcbiAgY29uc3Qgc3RyYW5nZXIgPSBhd2FpdCByZWdpc3RlcihyZXF1ZXN0LCAnU3RyYW5nZXInKVxuICBhd2FpdCBwYWdlLmdvdG8oJy8nKVxuICBjb25zdCBjbG9zZUNvZGUgPSBhd2FpdCBwYWdlLmV2YWx1YXRlKGFzeW5jICh7IGdhdGV3YXksIHRva2VuLCBob3N0SWQgfSkgPT4ge1xuICAgIGNvbnN0IHRhcmdldCA9IGAke2dhdGV3YXkucmVwbGFjZSgvXmh0dHAvLCAnd3MnKX0vYXBpL3dvcmxkL3ByZXNlbmNlP3Rva2VuPSR7ZW5jb2RlVVJJQ29tcG9uZW50KHRva2VuKX0mc2NvcGU9JHtlbmNvZGVVUklDb21wb25lbnQoYGhvbWU6JHtob3N0SWR9YCl9YFxuICAgIHJldHVybiBhd2FpdCBuZXcgUHJvbWlzZTxudW1iZXI+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgIGNvbnN0IHdzID0gbmV3IFdlYlNvY2tldCh0YXJnZXQpXG4gICAgICBjb25zdCB0aW1lciA9IHNldFRpbWVvdXQoKCkgPT4gcmVqZWN0KG5ldyBFcnJvcignc29ja2V0IHdhcyBub3QgY2xvc2VkJykpLCAxMDAwMClcbiAgICAgIHdzLm9uY2xvc2UgPSBldmVudCA9PiB7IGNsZWFyVGltZW91dCh0aW1lcik7IHJlc29sdmUoZXZlbnQuY29kZSkgfVxuICAgICAgd3Mub25lcnJvciA9ICgpID0+IHsgLyogY2xvc2UgZm9sbG93cyAqLyB9XG4gICAgfSlcbiAgfSwgeyBnYXRld2F5OiBHQVRFV0FZLCB0b2tlbjogc3RyYW5nZXIudG9rZW4sIGhvc3RJZDogaG9zdC5pZCB9KVxuICBleHBlY3QoY2xvc2VDb2RlKS50b0JlKDEwMDYpXG59KVxuXG50ZXN0KCdob3N0IGRpc2Nvbm5lY3QgZW5kcyB0aGUgc2hhcmVkIGhvbWUgYWN0aXZpdHkgZm9yIHRoZSB2aXNpdG9yJywgYXN5bmMgKHsgcGFnZSwgcmVxdWVzdCB9KSA9PiB7XG4gIGNvbnN0IGhvc3QgPSBhd2FpdCByZWdpc3RlcihyZXF1ZXN0LCAnSG9zdCBEaXNjb25uZWN0JylcbiAgY29uc3QgZ3Vlc3QgPSBhd2FpdCByZWdpc3RlcihyZXF1ZXN0LCAnR3Vlc3QgRGlzY29ubmVjdCcpXG4gIGF3YWl0IGJlZnJpZW5kKHJlcXVlc3QsIGd1ZXN0LCBob3N0KVxuICBhd2FpdCBzZXRQb2xpY3kocmVxdWVzdCwgaG9zdCwgJ2ZyaWVuZHMnKVxuXG4gIGF3YWl0IHBhZ2UuZ290bygnLycpXG4gIGNvbnN0IHJlc3VsdCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKHsgZ2F0ZXdheSwgaG9zdFRva2VuLCBndWVzdFRva2VuLCBob3N0SWQgfSkgPT4ge1xuICAgIGNvbnN0IHVybCA9ICh0b2tlbjogc3RyaW5nKSA9PiBgJHtnYXRld2F5LnJlcGxhY2UoL15odHRwLywgJ3dzJyl9L2FwaS93b3JsZC9wcmVzZW5jZT90b2tlbj0ke2VuY29kZVVSSUNvbXBvbmVudCh0b2tlbil9JnNjb3BlPSR7ZW5jb2RlVVJJQ29tcG9uZW50KGBob21lOiR7aG9zdElkfWApfWBcbiAgICBjb25zdCBvcGVuID0gKHRhcmdldDogc3RyaW5nKSA9PiBuZXcgUHJvbWlzZTxXZWJTb2NrZXQ+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgIGNvbnN0IHdzID0gbmV3IFdlYlNvY2tldCh0YXJnZXQpXG4gICAgICBjb25zdCB0aW1lciA9IHNldFRpbWVvdXQoKCkgPT4gcmVqZWN0KG5ldyBFcnJvcignb3BlbiB0aW1lb3V0JykpLCAxMDAwMClcbiAgICAgIHdzLm9ub3BlbiA9ICgpID0+IHsgY2xlYXJUaW1lb3V0KHRpbWVyKTsgcmVzb2x2ZSh3cykgfVxuICAgICAgd3Mub25lcnJvciA9ICgpID0+IHsgY2xlYXJUaW1lb3V0KHRpbWVyKTsgcmVqZWN0KG5ldyBFcnJvcignb3BlbiBmYWlsZWQnKSkgfVxuICAgIH0pXG4gICAgY29uc3Qgd2F0Y2ggPSAod3M6IFdlYlNvY2tldCkgPT4ge1xuICAgICAgY29uc3QgcXVldWU6IGFueVtdID0gW11cbiAgICAgIGNvbnN0IHdhaXRlcnM6IEFycmF5PCh2OiBhbnkpID0+IHZvaWQ+ID0gW11cbiAgICAgIHdzLm9ubWVzc2FnZSA9IGUgPT4geyBjb25zdCBtID0gSlNPTi5wYXJzZShTdHJpbmcoZS5kYXRhKSk7IGNvbnN0IHcgPSB3YWl0ZXJzLnNoaWZ0KCk7IGlmICh3KSB3KG0pOyBlbHNlIHF1ZXVlLnB1c2gobSkgfVxuICAgICAgcmV0dXJuICgpID0+IG5ldyBQcm9taXNlPGFueT4oKHJlc29sdmUsIHJlamVjdCkgPT4ge1xuICAgICAgICBjb25zdCBxID0gcXVldWUuc2hpZnQoKTsgaWYgKHEpIHsgcmVzb2x2ZShxKTsgcmV0dXJuIH1cbiAgICAgICAgY29uc3QgdCA9IHNldFRpbWVvdXQoKCkgPT4gcmVqZWN0KG5ldyBFcnJvcignbXNnIHRpbWVvdXQnKSksIDEwMDAwKVxuICAgICAgICB3YWl0ZXJzLnB1c2godiA9PiB7IGNsZWFyVGltZW91dCh0KTsgcmVzb2x2ZSh2KSB9KVxuICAgICAgfSlcbiAgICB9XG4gICAgY29uc3Qgd2FpdEZvciA9IGFzeW5jIChuZXh0OiAoKSA9PiBQcm9taXNlPGFueT4sIHByZWQ6IChtOiBhbnkpID0+IGJvb2xlYW4pID0+IHtcbiAgICAgIGZvciAobGV0IGkgPSAwOyBpIDwgNDA7IGkgKz0gMSkgeyBjb25zdCBtID0gYXdhaXQgbmV4dCgpOyBpZiAocHJlZChtKSkgcmV0dXJuIG0gfVxuICAgICAgdGhyb3cgbmV3IEVycm9yKCdub3Qgb2JzZXJ2ZWQnKVxuICAgIH1cbiAgICBjb25zdCBob3N0U29ja2V0ID0gYXdhaXQgb3Blbih1cmwoaG9zdFRva2VuKSlcbiAgICBjb25zdCBuZXh0SG9zdCA9IHdhdGNoKGhvc3RTb2NrZXQpXG4gICAgYXdhaXQgbmV4dEhvc3QoKVxuICAgIGNvbnN0IGd1ZXN0U29ja2V0ID0gYXdhaXQgb3Blbih1cmwoZ3Vlc3RUb2tlbikpXG4gICAgY29uc3QgbmV4dEd1ZXN0ID0gd2F0Y2goZ3Vlc3RTb2NrZXQpXG4gICAgYXdhaXQgbmV4dEd1ZXN0KClcbiAgICBhd2FpdCB3YWl0Rm9yKG5leHRIb3N0LCBtID0+IG0udHlwZSA9PT0gJ2pvaW4nKVxuICAgIGhvc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICd1cGRhdGUnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAwIH0gfSkpXG4gICAgZ3Vlc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICd1cGRhdGUnLCBwb3NpdGlvbjogeyB4OiAxLCB5OiAwLCB6OiAwIH0gfSkpXG4gICAgYXdhaXQgd2FpdEZvcihuZXh0SG9zdCwgbSA9PiBtLnR5cGUgPT09ICd1cGRhdGUnKVxuICAgIGhvc3RTb2NrZXQuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICdhY3Rpdml0eV9zdGFydCcsIGFjdGl2aXR5OiAnaGlnaF9maXZlJyB9KSlcbiAgICBjb25zdCBzdGFydGVkID0gYXdhaXQgd2FpdEZvcihuZXh0R3Vlc3QsIG0gPT4gbS50eXBlID09PSAnYWN0aXZpdHknICYmIG0uZXZlbnQgPT09ICdzdGFydGVkJylcbiAgICBndWVzdFNvY2tldC5zZW5kKEpTT04uc3RyaW5naWZ5KHsgdHlwZTogJ2FjdGl2aXR5X2pvaW4nLCBhY3Rpdml0eV9pZDogc3RhcnRlZC5hY3Rpdml0eS5hY3Rpdml0eV9pZCB9KSlcbiAgICBhd2FpdCB3YWl0Rm9yKG5leHRHdWVzdCwgbSA9PiBtLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbS5hY3Rpdml0eT8uc3RhdGUgPT09ICdhY3RpdmUnKVxuICAgIGhvc3RTb2NrZXQuY2xvc2UoKVxuICAgIGNvbnN0IGVuZGVkID0gYXdhaXQgd2FpdEZvcihuZXh0R3Vlc3QsIG0gPT4gbS50eXBlID09PSAnYWN0aXZpdHknICYmIG0uZXZlbnQgPT09ICdlbmRlZCcpXG4gICAgZ3Vlc3RTb2NrZXQuY2xvc2UoKVxuICAgIHJldHVybiBlbmRlZFxuICB9LCB7IGdhdGV3YXk6IEdBVEVXQVksIGhvc3RUb2tlbjogaG9zdC50b2tlbiwgZ3Vlc3RUb2tlbjogZ3Vlc3QudG9rZW4sIGhvc3RJZDogaG9zdC5pZCB9KVxuICBleHBlY3QocmVzdWx0LmV2ZW50KS50b0JlKCdlbmRlZCcpXG59KVxuIl0sIm1hcHBpbmdzIjoiO0FBQUEsU0FBU0EsTUFBTSxFQUFFQyxJQUFJLFFBQWdDLGtCQUFrQjs7QUFFdkU7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBLE1BQU1DLE9BQU8sSUFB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