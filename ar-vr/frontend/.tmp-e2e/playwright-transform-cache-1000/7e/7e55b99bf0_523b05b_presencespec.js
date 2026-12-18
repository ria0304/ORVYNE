// 24e9974f025295fd3d657dd0bb6a130430ebade8
var _process$env$E2E_GATE;
import { expect, test } from '@playwright/test';

/**
 * Live presence socket. Two real accounts open authenticated sockets in a
 * browser context; only coarse mall presence may cross between them.
 * Needs the gateway on 8001 and the frontend on 5173.
 */
const GATEWAY = (_process$env$E2E_GATE = process.env.E2E_GATEWAY) !== null && _process$env$E2E_GATE !== void 0 ? _process$env$E2E_GATE : 'http://127.0.0.1:8001';
async function createAccount(request, name) {
  var _ref, _body$user$id, _body$user;
  const email = `presence-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: {
      email,
      password: 'correct-horse-1',
      full_name: name
    }
  });
  expect(res.status()).toBe(201);
  const body = await res.json();
  return {
    token: body.access_token,
    id: (_ref = (_body$user$id = (_body$user = body.user) === null || _body$user === void 0 ? void 0 : _body$user.id) !== null && _body$user$id !== void 0 ? _body$user$id : body.user_id) !== null && _ref !== void 0 ? _ref : ''
  };
}
test('two users in the mall exchange coarse presence, never private data', async ({
  page,
  request
}) => {
  const a = await createAccount(request, 'Presence Alice');
  const b = await createAccount(request, 'Presence Bob');
  // Presence avatars are server-resolved from the saved profile (clients
  // render them, they don't assert them): seed Bob's saved avatar, then
  // prove the socket carries that canonical spec — not the client-sent one.
  const seeded = await request.put(`${GATEWAY}/api/identity/avatar`, {
    headers: {
      Authorization: `Bearer ${b.token}`
    },
    data: {
      display_name: 'Presence Bob',
      avatar_type: 'elf',
      primary_color: '#00007b',
      secondary_color: '#0001c8'
    }
  });
  expect(seeded.status()).toBe(200);
  await page.goto('/');
  const result = await page.evaluate(async ({
    gateway,
    tokenA,
    tokenB
  }) => {
    const url = (token, scope) => `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${scope}`;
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
    // Buffer incoming frames so a join arriving between awaits is never lost.
    const watch = ws => {
      const queue = [];
      const waiters = [];
      ws.onmessage = event => {
        const message = JSON.parse(String(event.data));
        const waiter = waiters.shift();
        if (waiter) waiter(message);else queue.push(message);
      };
      return () => new Promise((resolve, reject) => {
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
      });
    };
    const socketA = await open(url(tokenA, 'mall'));
    const nextA = watch(socketA);
    const welcomeA = await nextA();
    const socketB = await open(url(tokenB, 'mall'));
    const nextB = watch(socketB);
    const welcomeB = await nextB();
    let joined = null;
    for (let attempt = 0; attempt < 20; attempt += 1) {
      var _message$player;
      const message = await nextA();
      if (message.type === 'join' && ((_message$player = message.player) === null || _message$player === void 0 ? void 0 : _message$player.user_id) === welcomeB.self.user_id) {
        joined = message;
        break;
      }
    }
    if (!joined) throw new Error('Bob join was not observed');
    socketB.send(JSON.stringify({
      type: 'update',
      position: {
        x: 4,
        y: 0,
        z: -2
      },
      yaw: 0.5,
      room: 'mall-ground',
      avatar: {
        type: 'elf',
        primary: 123,
        secondary: 456
      }
    }));
    let update = null;
    for (let attempt = 0; attempt < 20; attempt += 1) {
      var _message$player2;
      const message = await nextA();
      if (message.type === 'update' && ((_message$player2 = message.player) === null || _message$player2 === void 0 ? void 0 : _message$player2.user_id) === welcomeB.self.user_id) {
        update = message;
        break;
      }
    }
    if (!update) throw new Error('Bob update was not observed');
    socketA.close();
    socketB.close();
    return {
      welcomeA,
      welcomeB,
      joined,
      update
    };
  }, {
    gateway: GATEWAY,
    tokenA: a.token,
    tokenB: b.token
  });
  expect(result.welcomeA.type).toBe('welcome');
  expect(result.welcomeA.players.map(p => p.user_id)).not.toContain(result.welcomeA.self.user_id);
  expect(result.welcomeA.players.every(p => p.user_id && !('email' in p))).toBe(true);
  expect(result.welcomeB.players.map(p => p.user_id)).toContain(result.welcomeA.self.user_id);
  expect(result.joined.type).toBe('join');
  expect(result.joined.player.user_id).toBe(result.welcomeB.self.user_id);
  expect(result.joined.player.display_name).toBe('Presence Bob');
  expect(result.update.type).toBe('update');
  expect(result.update.player.position).toEqual({
    x: 4,
    y: 0,
    z: -2
  });
  expect(result.update.player.room).toBe('mall-ground');
  // Server-resolved from Bob's saved profile (#00007b/#0001c8 as ints),
  // carrying the canonical appearance version — never the raw client claim.
  expect(result.update.player.avatar).toMatchObject({
    type: 'elf',
    primary: 123,
    secondary: 456
  });
  expect(typeof result.update.player.avatar.appearance_version).toBe('string');
  expect(result.update.player).not.toHaveProperty('email');
  expect(result.update.player.avatar).not.toHaveProperty('full_body_image');
});
test('presence rejects a missing or private scope', async ({
  page,
  request
}) => {
  const account = await createAccount(request, 'Presence Scope');
  await page.goto('/');
  const closed = await page.evaluate(async ({
    gateway,
    token
  }) => {
    const base = `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}`;
    const expectClose = target => new Promise((resolve, reject) => {
      const ws = new WebSocket(target);
      const timer = setTimeout(() => reject(new Error('socket was not closed')), 10000);
      ws.onclose = event => {
        clearTimeout(timer);
        resolve(event.code);
      };
      ws.onerror = () => {/* close follows */};
    });
    return [await expectClose(base), await expectClose(`${base}&scope=private-home`)];
  }, {
    gateway: GATEWAY,
    token: account.token
  });

  // Closing before the WebSocket upgrade completes is surfaced as 1006 by browsers.
  expect(closed).toEqual([1006, 1006]);
});
test('two users complete a server-authoritative shared activity', async ({
  page,
  request
}) => {
  const a = await createAccount(request, 'Activity Alice');
  const b = await createAccount(request, 'Activity Bob');
  await page.goto('/');
  const result = await page.evaluate(async ({
    gateway,
    tokenA,
    tokenB
  }) => {
    const url = token => `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=mall`;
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
      ws.onmessage = event => {
        const message = JSON.parse(String(event.data));
        const waiter = waiters.shift();
        if (waiter) waiter(message);else queue.push(message);
      };
      return () => new Promise((resolve, reject) => {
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
      });
    };
    const waitFor = async (next, predicate) => {
      for (let attempt = 0; attempt < 30; attempt += 1) {
        const message = await next();
        if (predicate(message)) return message;
      }
      throw new Error('expected message was not observed');
    };
    const socketA = await open(url(tokenA));
    const nextA = watch(socketA);
    const welcomeA = await nextA();
    socketA.send(JSON.stringify({
      type: 'update',
      position: {
        x: 2,
        y: 0,
        z: 2
      },
      room: 'mall-ground'
    }));
    const socketB = await open(url(tokenB));
    const nextB = watch(socketB);
    const welcomeB = await nextB();
    socketB.send(JSON.stringify({
      type: 'update',
      position: {
        x: 3,
        y: 0,
        z: 2
      },
      room: 'mall-ground'
    }));
    await waitFor(nextA, message => {
      var _message$player3;
      return message.type === 'join' && ((_message$player3 = message.player) === null || _message$player3 === void 0 ? void 0 : _message$player3.user_id) === welcomeB.self.user_id;
    });
    await waitFor(nextA, message => {
      var _message$player4;
      return message.type === 'update' && ((_message$player4 = message.player) === null || _message$player4 === void 0 ? void 0 : _message$player4.user_id) === welcomeB.self.user_id;
    });
    socketA.send(JSON.stringify({
      type: 'activity_start',
      activity: 'dance_circle'
    }));
    const startA = await waitFor(nextA, message => message.type === 'activity');
    const startB = await waitFor(nextB, message => message.type === 'activity');
    const activityId = startA.activity.activity_id;
    if (startB.activity.activity_id !== activityId) throw new Error('activity ids diverged');
    socketB.send(JSON.stringify({
      type: 'activity_join',
      activity_id: activityId
    }));
    const joinA = await waitFor(nextA, message => {
      var _message$activity;
      return message.type === 'activity' && ((_message$activity = message.activity) === null || _message$activity === void 0 ? void 0 : _message$activity.state) === 'active';
    });
    const joinB = await waitFor(nextB, message => {
      var _message$activity2;
      return message.type === 'activity' && ((_message$activity2 = message.activity) === null || _message$activity2 === void 0 ? void 0 : _message$activity2.state) === 'active';
    });
    if (joinA.activity.participants.length !== 2 || joinB.activity.participants.length !== 2) {
      throw new Error('activity did not accept both participants');
    }
    socketA.send(JSON.stringify({
      type: 'activity_finish',
      activity_id: activityId
    }));
    const doneA = await waitFor(nextA, message => message.type === 'activity' && message.event === 'completed');
    const doneB = await waitFor(nextB, message => message.type === 'activity' && message.event === 'completed');
    socketA.close();
    socketB.close();
    return {
      welcomeA,
      welcomeB,
      startA,
      startB,
      joinA,
      joinB,
      doneA,
      doneB
    };
  }, {
    gateway: GATEWAY,
    tokenA: a.token,
    tokenB: b.token
  });
  expect(result.startA.activity.kind).toBe('dance_circle');
  expect(result.startA.activity.state).toBe('lobby');
  expect(result.joinA.activity.state).toBe('active');
  expect(result.joinA.activity.participants.map(p => p.user_id).sort()).toEqual([result.welcomeA.self.user_id, result.welcomeB.self.user_id].sort());
  expect(result.doneA.activity.state).toBe('complete');
  expect(result.doneB.activity.state).toBe('complete');
  expect(result.doneA.activity.completed_at).not.toBeNull();
  for (const token of [a.token, b.token]) {
    const recent = await request.get(`${GATEWAY}/api/social/activities/recent`, {
      headers: {
        Authorization: `Bearer ${token}`
      }
    });
    expect(recent.ok()).toBe(true);
    const records = (await recent.json()).activities;
    expect(records).toHaveLength(1);
    expect(records[0]).toMatchObject({
      activity_id: result.startA.activity.activity_id,
      kind: 'dance_circle'
    });
    expect(records[0].participants).toHaveLength(2);
  }
});
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJleHBlY3QiLCJ0ZXN0IiwiR0FURVdBWSIsIl9wcm9jZXNzJGVudiRFMkVfR0FURSIsInByb2Nlc3MiLCJlbnYiLCJFMkVfR0FURVdBWSIsImNyZWF0ZUFjY291bnQiLCJyZXF1ZXN0IiwibmFtZSIsIl9yZWYiLCJfYm9keSR1c2VyJGlkIiwiX2JvZHkkdXNlciIsImVtYWlsIiwiRGF0ZSIsIm5vdyIsIk1hdGgiLCJyYW5kb20iLCJ0b1N0cmluZyIsInNsaWNlIiwicmVzIiwicG9zdCIsImRhdGEiLCJwYXNzd29yZCIsImZ1bGxfbmFtZSIsInN0YXR1cyIsInRvQmUiLCJib2R5IiwianNvbiIsInRva2VuIiwiYWNjZXNzX3Rva2VuIiwiaWQiLCJ1c2VyIiwidXNlcl9pZCIsInBhZ2UiLCJhIiwiYiIsInNlZWRlZCIsInB1dCIsImhlYWRlcnMiLCJBdXRob3JpemF0aW9uIiwiZGlzcGxheV9uYW1lIiwiYXZhdGFyX3R5cGUiLCJwcmltYXJ5X2NvbG9yIiwic2Vjb25kYXJ5X2NvbG9yIiwiZ290byIsInJlc3VsdCIsImV2YWx1YXRlIiwiZ2F0ZXdheSIsInRva2VuQSIsInRva2VuQiIsInVybCIsInNjb3BlIiwicmVwbGFjZSIsImVuY29kZVVSSUNvbXBvbmVudCIsIm9wZW4iLCJ0YXJnZXQiLCJQcm9taXNlIiwicmVzb2x2ZSIsInJlamVjdCIsIndzIiwiV2ViU29ja2V0IiwidGltZXIiLCJzZXRUaW1lb3V0IiwiRXJyb3IiLCJvbm9wZW4iLCJjbGVhclRpbWVvdXQiLCJvbmVycm9yIiwid2F0Y2giLCJxdWV1ZSIsIndhaXRlcnMiLCJvbm1lc3NhZ2UiLCJldmVudCIsIm1lc3NhZ2UiLCJKU09OIiwicGFyc2UiLCJTdHJpbmciLCJ3YWl0ZXIiLCJzaGlmdCIsInB1c2giLCJxdWV1ZWQiLCJ2YWx1ZSIsInNvY2tldEEiLCJuZXh0QSIsIndlbGNvbWVBIiwic29ja2V0QiIsIm5leHRCIiwid2VsY29tZUIiLCJqb2luZWQiLCJhdHRlbXB0IiwiX21lc3NhZ2UkcGxheWVyIiwidHlwZSIsInBsYXllciIsInNlbGYiLCJzZW5kIiwic3RyaW5naWZ5IiwicG9zaXRpb24iLCJ4IiwieSIsInoiLCJ5YXciLCJyb29tIiwiYXZhdGFyIiwicHJpbWFyeSIsInNlY29uZGFyeSIsInVwZGF0ZSIsIl9tZXNzYWdlJHBsYXllcjIiLCJjbG9zZSIsInBsYXllcnMiLCJtYXAiLCJwIiwibm90IiwidG9Db250YWluIiwiZXZlcnkiLCJ0b0VxdWFsIiwidG9NYXRjaE9iamVjdCIsImFwcGVhcmFuY2VfdmVyc2lvbiIsInRvSGF2ZVByb3BlcnR5IiwiYWNjb3VudCIsImNsb3NlZCIsImJhc2UiLCJleHBlY3RDbG9zZSIsIm9uY2xvc2UiLCJjb2RlIiwid2FpdEZvciIsIm5leHQiLCJwcmVkaWNhdGUiLCJfbWVzc2FnZSRwbGF5ZXIzIiwiX21lc3NhZ2UkcGxheWVyNCIsImFjdGl2aXR5Iiwic3RhcnRBIiwic3RhcnRCIiwiYWN0aXZpdHlJZCIsImFjdGl2aXR5X2lkIiwiam9pbkEiLCJfbWVzc2FnZSRhY3Rpdml0eSIsInN0YXRlIiwiam9pbkIiLCJfbWVzc2FnZSRhY3Rpdml0eTIiLCJwYXJ0aWNpcGFudHMiLCJsZW5ndGgiLCJkb25lQSIsImRvbmVCIiwia2luZCIsInNvcnQiLCJjb21wbGV0ZWRfYXQiLCJ0b0JlTnVsbCIsInJlY2VudCIsImdldCIsIm9rIiwicmVjb3JkcyIsImFjdGl2aXRpZXMiLCJ0b0hhdmVMZW5ndGgiXSwic291cmNlcyI6WyJwcmVzZW5jZS5zcGVjLnRzIl0sInNvdXJjZXNDb250ZW50IjpbImltcG9ydCB7IGV4cGVjdCwgdGVzdCwgdHlwZSBBUElSZXF1ZXN0Q29udGV4dCB9IGZyb20gJ0BwbGF5d3JpZ2h0L3Rlc3QnXG5cbi8qKlxuICogTGl2ZSBwcmVzZW5jZSBzb2NrZXQuIFR3byByZWFsIGFjY291bnRzIG9wZW4gYXV0aGVudGljYXRlZCBzb2NrZXRzIGluIGFcbiAqIGJyb3dzZXIgY29udGV4dDsgb25seSBjb2Fyc2UgbWFsbCBwcmVzZW5jZSBtYXkgY3Jvc3MgYmV0d2VlbiB0aGVtLlxuICogTmVlZHMgdGhlIGdhdGV3YXkgb24gODAwMSBhbmQgdGhlIGZyb250ZW5kIG9uIDUxNzMuXG4gKi9cbmNvbnN0IEdBVEVXQVkgPSBwcm9jZXNzLmVudi5FMkVfR0FURVdBWSA/PyAnaHR0cDovLzEyNy4wLjAuMTo4MDAxJ1xuXG5hc3luYyBmdW5jdGlvbiBjcmVhdGVBY2NvdW50KHJlcXVlc3Q6IEFQSVJlcXVlc3RDb250ZXh0LCBuYW1lOiBzdHJpbmcpOiBQcm9taXNlPHsgdG9rZW46IHN0cmluZzsgaWQ6IHN0cmluZyB9PiB7XG4gIGNvbnN0IGVtYWlsID0gYHByZXNlbmNlLSR7RGF0ZS5ub3coKX0tJHtNYXRoLnJhbmRvbSgpLnRvU3RyaW5nKDM2KS5zbGljZSgyLCA4KX1AZXhhbXBsZS5jb21gXG4gIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvYXV0aC9yZWdpc3RlcmAsIHtcbiAgICBkYXRhOiB7IGVtYWlsLCBwYXNzd29yZDogJ2NvcnJlY3QtaG9yc2UtMScsIGZ1bGxfbmFtZTogbmFtZSB9LFxuICB9KVxuICBleHBlY3QocmVzLnN0YXR1cygpKS50b0JlKDIwMSlcbiAgY29uc3QgYm9keSA9IGF3YWl0IHJlcy5qc29uKClcbiAgcmV0dXJuIHsgdG9rZW46IGJvZHkuYWNjZXNzX3Rva2VuLCBpZDogYm9keS51c2VyPy5pZCA/PyBib2R5LnVzZXJfaWQgPz8gJycgfVxufVxuXG50ZXN0KCd0d28gdXNlcnMgaW4gdGhlIG1hbGwgZXhjaGFuZ2UgY29hcnNlIHByZXNlbmNlLCBuZXZlciBwcml2YXRlIGRhdGEnLCBhc3luYyAoeyBwYWdlLCByZXF1ZXN0IH0pID0+IHtcbiAgY29uc3QgYSA9IGF3YWl0IGNyZWF0ZUFjY291bnQocmVxdWVzdCwgJ1ByZXNlbmNlIEFsaWNlJylcbiAgY29uc3QgYiA9IGF3YWl0IGNyZWF0ZUFjY291bnQocmVxdWVzdCwgJ1ByZXNlbmNlIEJvYicpXG4gIC8vIFByZXNlbmNlIGF2YXRhcnMgYXJlIHNlcnZlci1yZXNvbHZlZCBmcm9tIHRoZSBzYXZlZCBwcm9maWxlIChjbGllbnRzXG4gIC8vIHJlbmRlciB0aGVtLCB0aGV5IGRvbid0IGFzc2VydCB0aGVtKTogc2VlZCBCb2IncyBzYXZlZCBhdmF0YXIsIHRoZW5cbiAgLy8gcHJvdmUgdGhlIHNvY2tldCBjYXJyaWVzIHRoYXQgY2Fub25pY2FsIHNwZWMg4oCUIG5vdCB0aGUgY2xpZW50LXNlbnQgb25lLlxuICBjb25zdCBzZWVkZWQgPSBhd2FpdCByZXF1ZXN0LnB1dChgJHtHQVRFV0FZfS9hcGkvaWRlbnRpdHkvYXZhdGFyYCwge1xuICAgIGhlYWRlcnM6IHsgQXV0aG9yaXphdGlvbjogYEJlYXJlciAke2IudG9rZW59YCB9LFxuICAgIGRhdGE6IHsgZGlzcGxheV9uYW1lOiAnUHJlc2VuY2UgQm9iJywgYXZhdGFyX3R5cGU6ICdlbGYnLCBwcmltYXJ5X2NvbG9yOiAnIzAwMDA3YicsIHNlY29uZGFyeV9jb2xvcjogJyMwMDAxYzgnIH0sXG4gIH0pXG4gIGV4cGVjdChzZWVkZWQuc3RhdHVzKCkpLnRvQmUoMjAwKVxuICBhd2FpdCBwYWdlLmdvdG8oJy8nKVxuXG4gIGNvbnN0IHJlc3VsdCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKHsgZ2F0ZXdheSwgdG9rZW5BLCB0b2tlbkIgfSkgPT4ge1xuICAgIGNvbnN0IHVybCA9ICh0b2tlbjogc3RyaW5nLCBzY29wZTogc3RyaW5nKSA9PlxuICAgICAgYCR7Z2F0ZXdheS5yZXBsYWNlKC9eaHR0cC8sICd3cycpfS9hcGkvd29ybGQvcHJlc2VuY2U/dG9rZW49JHtlbmNvZGVVUklDb21wb25lbnQodG9rZW4pfSZzY29wZT0ke3Njb3BlfWBcbiAgICBjb25zdCBvcGVuID0gKHRhcmdldDogc3RyaW5nKSA9PiBuZXcgUHJvbWlzZTxXZWJTb2NrZXQ+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgIGNvbnN0IHdzID0gbmV3IFdlYlNvY2tldCh0YXJnZXQpXG4gICAgICBjb25zdCB0aW1lciA9IHNldFRpbWVvdXQoKCkgPT4gcmVqZWN0KG5ldyBFcnJvcignc29ja2V0IG9wZW4gdGltZWQgb3V0JykpLCAxMDAwMClcbiAgICAgIHdzLm9ub3BlbiA9ICgpID0+IHsgY2xlYXJUaW1lb3V0KHRpbWVyKTsgcmVzb2x2ZSh3cykgfVxuICAgICAgd3Mub25lcnJvciA9ICgpID0+IHsgY2xlYXJUaW1lb3V0KHRpbWVyKTsgcmVqZWN0KG5ldyBFcnJvcignc29ja2V0IGZhaWxlZCcpKSB9XG4gICAgfSlcbiAgICAvLyBCdWZmZXIgaW5jb21pbmcgZnJhbWVzIHNvIGEgam9pbiBhcnJpdmluZyBiZXR3ZWVuIGF3YWl0cyBpcyBuZXZlciBsb3N0LlxuICAgIGNvbnN0IHdhdGNoID0gKHdzOiBXZWJTb2NrZXQpID0+IHtcbiAgICAgIGNvbnN0IHF1ZXVlOiBhbnlbXSA9IFtdXG4gICAgICBjb25zdCB3YWl0ZXJzOiBBcnJheTwodmFsdWU6IGFueSkgPT4gdm9pZD4gPSBbXVxuICAgICAgd3Mub25tZXNzYWdlID0gZXZlbnQgPT4ge1xuICAgICAgICBjb25zdCBtZXNzYWdlID0gSlNPTi5wYXJzZShTdHJpbmcoZXZlbnQuZGF0YSkpXG4gICAgICAgIGNvbnN0IHdhaXRlciA9IHdhaXRlcnMuc2hpZnQoKVxuICAgICAgICBpZiAod2FpdGVyKSB3YWl0ZXIobWVzc2FnZSlcbiAgICAgICAgZWxzZSBxdWV1ZS5wdXNoKG1lc3NhZ2UpXG4gICAgICB9XG4gICAgICByZXR1cm4gKCkgPT4gbmV3IFByb21pc2U8YW55PigocmVzb2x2ZSwgcmVqZWN0KSA9PiB7XG4gICAgICAgIGNvbnN0IHF1ZXVlZCA9IHF1ZXVlLnNoaWZ0KClcbiAgICAgICAgaWYgKHF1ZXVlZCkgeyByZXNvbHZlKHF1ZXVlZCk7IHJldHVybiB9XG4gICAgICAgIGNvbnN0IHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiByZWplY3QobmV3IEVycm9yKCdtZXNzYWdlIHRpbWVkIG91dCcpKSwgMTAwMDApXG4gICAgICAgIHdhaXRlcnMucHVzaCh2YWx1ZSA9PiB7IGNsZWFyVGltZW91dCh0aW1lcik7IHJlc29sdmUodmFsdWUpIH0pXG4gICAgICB9KVxuICAgIH1cblxuICAgIGNvbnN0IHNvY2tldEEgPSBhd2FpdCBvcGVuKHVybCh0b2tlbkEsICdtYWxsJykpXG4gICAgY29uc3QgbmV4dEEgPSB3YXRjaChzb2NrZXRBKVxuICAgIGNvbnN0IHdlbGNvbWVBID0gYXdhaXQgbmV4dEEoKVxuICAgIGNvbnN0IHNvY2tldEIgPSBhd2FpdCBvcGVuKHVybCh0b2tlbkIsICdtYWxsJykpXG4gICAgY29uc3QgbmV4dEIgPSB3YXRjaChzb2NrZXRCKVxuICAgIGNvbnN0IHdlbGNvbWVCID0gYXdhaXQgbmV4dEIoKVxuICAgIGxldCBqb2luZWQ6IGFueSA9IG51bGxcbiAgICBmb3IgKGxldCBhdHRlbXB0ID0gMDsgYXR0ZW1wdCA8IDIwOyBhdHRlbXB0ICs9IDEpIHtcbiAgICAgIGNvbnN0IG1lc3NhZ2UgPSBhd2FpdCBuZXh0QSgpXG4gICAgICBpZiAobWVzc2FnZS50eXBlID09PSAnam9pbicgJiYgbWVzc2FnZS5wbGF5ZXI/LnVzZXJfaWQgPT09IHdlbGNvbWVCLnNlbGYudXNlcl9pZCkge1xuICAgICAgICBqb2luZWQgPSBtZXNzYWdlXG4gICAgICAgIGJyZWFrXG4gICAgICB9XG4gICAgfVxuICAgIGlmICgham9pbmVkKSB0aHJvdyBuZXcgRXJyb3IoJ0JvYiBqb2luIHdhcyBub3Qgb2JzZXJ2ZWQnKVxuXG4gICAgc29ja2V0Qi5zZW5kKEpTT04uc3RyaW5naWZ5KHtcbiAgICAgIHR5cGU6ICd1cGRhdGUnLFxuICAgICAgcG9zaXRpb246IHsgeDogNCwgeTogMCwgejogLTIgfSxcbiAgICAgIHlhdzogMC41LFxuICAgICAgcm9vbTogJ21hbGwtZ3JvdW5kJyxcbiAgICAgIGF2YXRhcjogeyB0eXBlOiAnZWxmJywgcHJpbWFyeTogMTIzLCBzZWNvbmRhcnk6IDQ1NiB9LFxuICAgIH0pKVxuICAgIGxldCB1cGRhdGU6IGFueSA9IG51bGxcbiAgICBmb3IgKGxldCBhdHRlbXB0ID0gMDsgYXR0ZW1wdCA8IDIwOyBhdHRlbXB0ICs9IDEpIHtcbiAgICAgIGNvbnN0IG1lc3NhZ2UgPSBhd2FpdCBuZXh0QSgpXG4gICAgICBpZiAobWVzc2FnZS50eXBlID09PSAndXBkYXRlJyAmJiBtZXNzYWdlLnBsYXllcj8udXNlcl9pZCA9PT0gd2VsY29tZUIuc2VsZi51c2VyX2lkKSB7XG4gICAgICAgIHVwZGF0ZSA9IG1lc3NhZ2VcbiAgICAgICAgYnJlYWtcbiAgICAgIH1cbiAgICB9XG4gICAgaWYgKCF1cGRhdGUpIHRocm93IG5ldyBFcnJvcignQm9iIHVwZGF0ZSB3YXMgbm90IG9ic2VydmVkJylcbiAgICBzb2NrZXRBLmNsb3NlKClcbiAgICBzb2NrZXRCLmNsb3NlKClcbiAgICByZXR1cm4geyB3ZWxjb21lQSwgd2VsY29tZUIsIGpvaW5lZCwgdXBkYXRlIH1cbiAgfSwgeyBnYXRld2F5OiBHQVRFV0FZLCB0b2tlbkE6IGEudG9rZW4sIHRva2VuQjogYi50b2tlbiB9KVxuXG4gIGV4cGVjdChyZXN1bHQud2VsY29tZUEudHlwZSkudG9CZSgnd2VsY29tZScpXG4gIGV4cGVjdChyZXN1bHQud2VsY29tZUEucGxheWVycy5tYXAoKHA6IGFueSkgPT4gcC51c2VyX2lkKSkubm90LnRvQ29udGFpbihyZXN1bHQud2VsY29tZUEuc2VsZi51c2VyX2lkKVxuICBleHBlY3QocmVzdWx0LndlbGNvbWVBLnBsYXllcnMuZXZlcnkoKHA6IGFueSkgPT4gcC51c2VyX2lkICYmICEoJ2VtYWlsJyBpbiBwKSkpLnRvQmUodHJ1ZSlcbiAgZXhwZWN0KHJlc3VsdC53ZWxjb21lQi5wbGF5ZXJzLm1hcCgocDogYW55KSA9PiBwLnVzZXJfaWQpKS50b0NvbnRhaW4ocmVzdWx0LndlbGNvbWVBLnNlbGYudXNlcl9pZClcbiAgZXhwZWN0KHJlc3VsdC5qb2luZWQudHlwZSkudG9CZSgnam9pbicpXG4gIGV4cGVjdChyZXN1bHQuam9pbmVkLnBsYXllci51c2VyX2lkKS50b0JlKHJlc3VsdC53ZWxjb21lQi5zZWxmLnVzZXJfaWQpXG4gIGV4cGVjdChyZXN1bHQuam9pbmVkLnBsYXllci5kaXNwbGF5X25hbWUpLnRvQmUoJ1ByZXNlbmNlIEJvYicpXG4gIGV4cGVjdChyZXN1bHQudXBkYXRlLnR5cGUpLnRvQmUoJ3VwZGF0ZScpXG4gIGV4cGVjdChyZXN1bHQudXBkYXRlLnBsYXllci5wb3NpdGlvbikudG9FcXVhbCh7IHg6IDQsIHk6IDAsIHo6IC0yIH0pXG4gIGV4cGVjdChyZXN1bHQudXBkYXRlLnBsYXllci5yb29tKS50b0JlKCdtYWxsLWdyb3VuZCcpXG4gIC8vIFNlcnZlci1yZXNvbHZlZCBmcm9tIEJvYidzIHNhdmVkIHByb2ZpbGUgKCMwMDAwN2IvIzAwMDFjOCBhcyBpbnRzKSxcbiAgLy8gY2FycnlpbmcgdGhlIGNhbm9uaWNhbCBhcHBlYXJhbmNlIHZlcnNpb24g4oCUIG5ldmVyIHRoZSByYXcgY2xpZW50IGNsYWltLlxuICBleHBlY3QocmVzdWx0LnVwZGF0ZS5wbGF5ZXIuYXZhdGFyKS50b01hdGNoT2JqZWN0KHsgdHlwZTogJ2VsZicsIHByaW1hcnk6IDEyMywgc2Vjb25kYXJ5OiA0NTYgfSlcbiAgZXhwZWN0KHR5cGVvZiByZXN1bHQudXBkYXRlLnBsYXllci5hdmF0YXIuYXBwZWFyYW5jZV92ZXJzaW9uKS50b0JlKCdzdHJpbmcnKVxuICBleHBlY3QocmVzdWx0LnVwZGF0ZS5wbGF5ZXIpLm5vdC50b0hhdmVQcm9wZXJ0eSgnZW1haWwnKVxuICBleHBlY3QocmVzdWx0LnVwZGF0ZS5wbGF5ZXIuYXZhdGFyKS5ub3QudG9IYXZlUHJvcGVydHkoJ2Z1bGxfYm9keV9pbWFnZScpXG59KVxuXG50ZXN0KCdwcmVzZW5jZSByZWplY3RzIGEgbWlzc2luZyBvciBwcml2YXRlIHNjb3BlJywgYXN5bmMgKHsgcGFnZSwgcmVxdWVzdCB9KSA9PiB7XG4gIGNvbnN0IGFjY291bnQgPSBhd2FpdCBjcmVhdGVBY2NvdW50KHJlcXVlc3QsICdQcmVzZW5jZSBTY29wZScpXG4gIGF3YWl0IHBhZ2UuZ290bygnLycpXG4gIGNvbnN0IGNsb3NlZCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKHsgZ2F0ZXdheSwgdG9rZW4gfSkgPT4ge1xuICAgIGNvbnN0IGJhc2UgPSBgJHtnYXRld2F5LnJlcGxhY2UoL15odHRwLywgJ3dzJyl9L2FwaS93b3JsZC9wcmVzZW5jZT90b2tlbj0ke2VuY29kZVVSSUNvbXBvbmVudCh0b2tlbil9YFxuICAgIGNvbnN0IGV4cGVjdENsb3NlID0gKHRhcmdldDogc3RyaW5nKSA9PiBuZXcgUHJvbWlzZTxudW1iZXI+KChyZXNvbHZlLCByZWplY3QpID0+IHtcbiAgICAgIGNvbnN0IHdzID0gbmV3IFdlYlNvY2tldCh0YXJnZXQpXG4gICAgICBjb25zdCB0aW1lciA9IHNldFRpbWVvdXQoKCkgPT4gcmVqZWN0KG5ldyBFcnJvcignc29ja2V0IHdhcyBub3QgY2xvc2VkJykpLCAxMDAwMClcbiAgICAgIHdzLm9uY2xvc2UgPSBldmVudCA9PiB7IGNsZWFyVGltZW91dCh0aW1lcik7IHJlc29sdmUoZXZlbnQuY29kZSkgfVxuICAgICAgd3Mub25lcnJvciA9ICgpID0+IHsgLyogY2xvc2UgZm9sbG93cyAqLyB9XG4gICAgfSlcbiAgICByZXR1cm4gW1xuICAgICAgYXdhaXQgZXhwZWN0Q2xvc2UoYmFzZSksXG4gICAgICBhd2FpdCBleHBlY3RDbG9zZShgJHtiYXNlfSZzY29wZT1wcml2YXRlLWhvbWVgKSxcbiAgICBdXG4gIH0sIHsgZ2F0ZXdheTogR0FURVdBWSwgdG9rZW46IGFjY291bnQudG9rZW4gfSlcblxuICAvLyBDbG9zaW5nIGJlZm9yZSB0aGUgV2ViU29ja2V0IHVwZ3JhZGUgY29tcGxldGVzIGlzIHN1cmZhY2VkIGFzIDEwMDYgYnkgYnJvd3NlcnMuXG4gIGV4cGVjdChjbG9zZWQpLnRvRXF1YWwoWzEwMDYsIDEwMDZdKVxufSlcblxudGVzdCgndHdvIHVzZXJzIGNvbXBsZXRlIGEgc2VydmVyLWF1dGhvcml0YXRpdmUgc2hhcmVkIGFjdGl2aXR5JywgYXN5bmMgKHsgcGFnZSwgcmVxdWVzdCB9KSA9PiB7XG4gIGNvbnN0IGEgPSBhd2FpdCBjcmVhdGVBY2NvdW50KHJlcXVlc3QsICdBY3Rpdml0eSBBbGljZScpXG4gIGNvbnN0IGIgPSBhd2FpdCBjcmVhdGVBY2NvdW50KHJlcXVlc3QsICdBY3Rpdml0eSBCb2InKVxuICBhd2FpdCBwYWdlLmdvdG8oJy8nKVxuXG4gIGNvbnN0IHJlc3VsdCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKHsgZ2F0ZXdheSwgdG9rZW5BLCB0b2tlbkIgfSkgPT4ge1xuICAgIGNvbnN0IHVybCA9ICh0b2tlbjogc3RyaW5nKSA9PlxuICAgICAgYCR7Z2F0ZXdheS5yZXBsYWNlKC9eaHR0cC8sICd3cycpfS9hcGkvd29ybGQvcHJlc2VuY2U/dG9rZW49JHtlbmNvZGVVUklDb21wb25lbnQodG9rZW4pfSZzY29wZT1tYWxsYFxuICAgIGNvbnN0IG9wZW4gPSAodGFyZ2V0OiBzdHJpbmcpID0+IG5ldyBQcm9taXNlPFdlYlNvY2tldD4oKHJlc29sdmUsIHJlamVjdCkgPT4ge1xuICAgICAgY29uc3Qgd3MgPSBuZXcgV2ViU29ja2V0KHRhcmdldClcbiAgICAgIGNvbnN0IHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiByZWplY3QobmV3IEVycm9yKCdzb2NrZXQgb3BlbiB0aW1lZCBvdXQnKSksIDEwMDAwKVxuICAgICAgd3Mub25vcGVuID0gKCkgPT4geyBjbGVhclRpbWVvdXQodGltZXIpOyByZXNvbHZlKHdzKSB9XG4gICAgICB3cy5vbmVycm9yID0gKCkgPT4geyBjbGVhclRpbWVvdXQodGltZXIpOyByZWplY3QobmV3IEVycm9yKCdzb2NrZXQgZmFpbGVkJykpIH1cbiAgICB9KVxuICAgIGNvbnN0IHdhdGNoID0gKHdzOiBXZWJTb2NrZXQpID0+IHtcbiAgICAgIGNvbnN0IHF1ZXVlOiBhbnlbXSA9IFtdXG4gICAgICBjb25zdCB3YWl0ZXJzOiBBcnJheTwodmFsdWU6IGFueSkgPT4gdm9pZD4gPSBbXVxuICAgICAgd3Mub25tZXNzYWdlID0gZXZlbnQgPT4ge1xuICAgICAgICBjb25zdCBtZXNzYWdlID0gSlNPTi5wYXJzZShTdHJpbmcoZXZlbnQuZGF0YSkpXG4gICAgICAgIGNvbnN0IHdhaXRlciA9IHdhaXRlcnMuc2hpZnQoKVxuICAgICAgICBpZiAod2FpdGVyKSB3YWl0ZXIobWVzc2FnZSlcbiAgICAgICAgZWxzZSBxdWV1ZS5wdXNoKG1lc3NhZ2UpXG4gICAgICB9XG4gICAgICByZXR1cm4gKCkgPT4gbmV3IFByb21pc2U8YW55PigocmVzb2x2ZSwgcmVqZWN0KSA9PiB7XG4gICAgICAgIGNvbnN0IHF1ZXVlZCA9IHF1ZXVlLnNoaWZ0KClcbiAgICAgICAgaWYgKHF1ZXVlZCkgeyByZXNvbHZlKHF1ZXVlZCk7IHJldHVybiB9XG4gICAgICAgIGNvbnN0IHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiByZWplY3QobmV3IEVycm9yKCdtZXNzYWdlIHRpbWVkIG91dCcpKSwgMTAwMDApXG4gICAgICAgIHdhaXRlcnMucHVzaCh2YWx1ZSA9PiB7IGNsZWFyVGltZW91dCh0aW1lcik7IHJlc29sdmUodmFsdWUpIH0pXG4gICAgICB9KVxuICAgIH1cbiAgICBjb25zdCB3YWl0Rm9yID0gYXN5bmMgKG5leHQ6ICgpID0+IFByb21pc2U8YW55PiwgcHJlZGljYXRlOiAobWVzc2FnZTogYW55KSA9PiBib29sZWFuKSA9PiB7XG4gICAgICBmb3IgKGxldCBhdHRlbXB0ID0gMDsgYXR0ZW1wdCA8IDMwOyBhdHRlbXB0ICs9IDEpIHtcbiAgICAgICAgY29uc3QgbWVzc2FnZSA9IGF3YWl0IG5leHQoKVxuICAgICAgICBpZiAocHJlZGljYXRlKG1lc3NhZ2UpKSByZXR1cm4gbWVzc2FnZVxuICAgICAgfVxuICAgICAgdGhyb3cgbmV3IEVycm9yKCdleHBlY3RlZCBtZXNzYWdlIHdhcyBub3Qgb2JzZXJ2ZWQnKVxuICAgIH1cblxuICAgIGNvbnN0IHNvY2tldEEgPSBhd2FpdCBvcGVuKHVybCh0b2tlbkEpKVxuICAgIGNvbnN0IG5leHRBID0gd2F0Y2goc29ja2V0QSlcbiAgICBjb25zdCB3ZWxjb21lQSA9IGF3YWl0IG5leHRBKClcbiAgICBzb2NrZXRBLnNlbmQoSlNPTi5zdHJpbmdpZnkoeyB0eXBlOiAndXBkYXRlJywgcG9zaXRpb246IHsgeDogMiwgeTogMCwgejogMiB9LCByb29tOiAnbWFsbC1ncm91bmQnIH0pKVxuXG4gICAgY29uc3Qgc29ja2V0QiA9IGF3YWl0IG9wZW4odXJsKHRva2VuQikpXG4gICAgY29uc3QgbmV4dEIgPSB3YXRjaChzb2NrZXRCKVxuICAgIGNvbnN0IHdlbGNvbWVCID0gYXdhaXQgbmV4dEIoKVxuICAgIHNvY2tldEIuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICd1cGRhdGUnLCBwb3NpdGlvbjogeyB4OiAzLCB5OiAwLCB6OiAyIH0sIHJvb206ICdtYWxsLWdyb3VuZCcgfSkpXG4gICAgYXdhaXQgd2FpdEZvcihuZXh0QSwgbWVzc2FnZSA9PiBtZXNzYWdlLnR5cGUgPT09ICdqb2luJyAmJiBtZXNzYWdlLnBsYXllcj8udXNlcl9pZCA9PT0gd2VsY29tZUIuc2VsZi51c2VyX2lkKVxuICAgIGF3YWl0IHdhaXRGb3IobmV4dEEsIG1lc3NhZ2UgPT4gbWVzc2FnZS50eXBlID09PSAndXBkYXRlJyAmJiBtZXNzYWdlLnBsYXllcj8udXNlcl9pZCA9PT0gd2VsY29tZUIuc2VsZi51c2VyX2lkKVxuXG4gICAgc29ja2V0QS5zZW5kKEpTT04uc3RyaW5naWZ5KHsgdHlwZTogJ2FjdGl2aXR5X3N0YXJ0JywgYWN0aXZpdHk6ICdkYW5jZV9jaXJjbGUnIH0pKVxuICAgIGNvbnN0IHN0YXJ0QSA9IGF3YWl0IHdhaXRGb3IobmV4dEEsIG1lc3NhZ2UgPT4gbWVzc2FnZS50eXBlID09PSAnYWN0aXZpdHknKVxuICAgIGNvbnN0IHN0YXJ0QiA9IGF3YWl0IHdhaXRGb3IobmV4dEIsIG1lc3NhZ2UgPT4gbWVzc2FnZS50eXBlID09PSAnYWN0aXZpdHknKVxuICAgIGNvbnN0IGFjdGl2aXR5SWQgPSBzdGFydEEuYWN0aXZpdHkuYWN0aXZpdHlfaWRcbiAgICBpZiAoc3RhcnRCLmFjdGl2aXR5LmFjdGl2aXR5X2lkICE9PSBhY3Rpdml0eUlkKSB0aHJvdyBuZXcgRXJyb3IoJ2FjdGl2aXR5IGlkcyBkaXZlcmdlZCcpXG5cbiAgICBzb2NrZXRCLnNlbmQoSlNPTi5zdHJpbmdpZnkoeyB0eXBlOiAnYWN0aXZpdHlfam9pbicsIGFjdGl2aXR5X2lkOiBhY3Rpdml0eUlkIH0pKVxuICAgIGNvbnN0IGpvaW5BID0gYXdhaXQgd2FpdEZvcihuZXh0QSwgbWVzc2FnZSA9PiBtZXNzYWdlLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbWVzc2FnZS5hY3Rpdml0eT8uc3RhdGUgPT09ICdhY3RpdmUnKVxuICAgIGNvbnN0IGpvaW5CID0gYXdhaXQgd2FpdEZvcihuZXh0QiwgbWVzc2FnZSA9PiBtZXNzYWdlLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbWVzc2FnZS5hY3Rpdml0eT8uc3RhdGUgPT09ICdhY3RpdmUnKVxuICAgIGlmIChqb2luQS5hY3Rpdml0eS5wYXJ0aWNpcGFudHMubGVuZ3RoICE9PSAyIHx8IGpvaW5CLmFjdGl2aXR5LnBhcnRpY2lwYW50cy5sZW5ndGggIT09IDIpIHtcbiAgICAgIHRocm93IG5ldyBFcnJvcignYWN0aXZpdHkgZGlkIG5vdCBhY2NlcHQgYm90aCBwYXJ0aWNpcGFudHMnKVxuICAgIH1cblxuICAgIHNvY2tldEEuc2VuZChKU09OLnN0cmluZ2lmeSh7IHR5cGU6ICdhY3Rpdml0eV9maW5pc2gnLCBhY3Rpdml0eV9pZDogYWN0aXZpdHlJZCB9KSlcbiAgICBjb25zdCBkb25lQSA9IGF3YWl0IHdhaXRGb3IobmV4dEEsIG1lc3NhZ2UgPT4gbWVzc2FnZS50eXBlID09PSAnYWN0aXZpdHknICYmIG1lc3NhZ2UuZXZlbnQgPT09ICdjb21wbGV0ZWQnKVxuICAgIGNvbnN0IGRvbmVCID0gYXdhaXQgd2FpdEZvcihuZXh0QiwgbWVzc2FnZSA9PiBtZXNzYWdlLnR5cGUgPT09ICdhY3Rpdml0eScgJiYgbWVzc2FnZS5ldmVudCA9PT0gJ2NvbXBsZXRlZCcpXG4gICAgc29ja2V0QS5jbG9zZSgpXG4gICAgc29ja2V0Qi5jbG9zZSgpXG4gICAgcmV0dXJuIHsgd2VsY29tZUEsIHdlbGNvbWVCLCBzdGFydEEsIHN0YXJ0Qiwgam9pbkEsIGpvaW5CLCBkb25lQSwgZG9uZUIgfVxuICB9LCB7IGdhdGV3YXk6IEdBVEVXQVksIHRva2VuQTogYS50b2tlbiwgdG9rZW5COiBiLnRva2VuIH0pXG5cbiAgZXhwZWN0KHJlc3VsdC5zdGFydEEuYWN0aXZpdHkua2luZCkudG9CZSgnZGFuY2VfY2lyY2xlJylcbiAgZXhwZWN0KHJlc3VsdC5zdGFydEEuYWN0aXZpdHkuc3RhdGUpLnRvQmUoJ2xvYmJ5JylcbiAgZXhwZWN0KHJlc3VsdC5qb2luQS5hY3Rpdml0eS5zdGF0ZSkudG9CZSgnYWN0aXZlJylcbiAgZXhwZWN0KHJlc3VsdC5qb2luQS5hY3Rpdml0eS5wYXJ0aWNpcGFudHMubWFwKChwOiBhbnkpID0+IHAudXNlcl9pZCkuc29ydCgpKS50b0VxdWFsKFxuICAgIFtyZXN1bHQud2VsY29tZUEuc2VsZi51c2VyX2lkLCByZXN1bHQud2VsY29tZUIuc2VsZi51c2VyX2lkXS5zb3J0KCksXG4gIClcbiAgZXhwZWN0KHJlc3VsdC5kb25lQS5hY3Rpdml0eS5zdGF0ZSkudG9CZSgnY29tcGxldGUnKVxuICBleHBlY3QocmVzdWx0LmRvbmVCLmFjdGl2aXR5LnN0YXRlKS50b0JlKCdjb21wbGV0ZScpXG4gIGV4cGVjdChyZXN1bHQuZG9uZUEuYWN0aXZpdHkuY29tcGxldGVkX2F0KS5ub3QudG9CZU51bGwoKVxuXG4gIGZvciAoY29uc3QgdG9rZW4gb2YgW2EudG9rZW4sIGIudG9rZW5dKSB7XG4gICAgY29uc3QgcmVjZW50ID0gYXdhaXQgcmVxdWVzdC5nZXQoYCR7R0FURVdBWX0vYXBpL3NvY2lhbC9hY3Rpdml0aWVzL3JlY2VudGAsIHtcbiAgICAgIGhlYWRlcnM6IHsgQXV0aG9yaXphdGlvbjogYEJlYXJlciAke3Rva2VufWAgfSxcbiAgICB9KVxuICAgIGV4cGVjdChyZWNlbnQub2soKSkudG9CZSh0cnVlKVxuICAgIGNvbnN0IHJlY29yZHMgPSAoYXdhaXQgcmVjZW50Lmpzb24oKSkuYWN0aXZpdGllc1xuICAgIGV4cGVjdChyZWNvcmRzKS50b0hhdmVMZW5ndGgoMSlcbiAgICBleHBlY3QocmVjb3Jkc1swXSkudG9NYXRjaE9iamVjdCh7IGFjdGl2aXR5X2lkOiByZXN1bHQuc3RhcnRBLmFjdGl2aXR5LmFjdGl2aXR5X2lkLCBraW5kOiAnZGFuY2VfY2lyY2xlJyB9KVxuICAgIGV4cGVjdChyZWNvcmRzWzBdLnBhcnRpY2lwYW50cykudG9IYXZlTGVuZ3RoKDIpXG4gIH1cbn0pXG4iXSwibWFwcGluZ3MiOiI7QUFBQSxTQUFTQSxNQUFNLEVBQUVDLElBQUksUUFBZ0Msa0JBQWtCOztBQUV2RTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0EsTUFBTUMsT0FBTyxJQUFBQyxxQkFBQSxHQUFHQyxPQUFPLENBQUNDLEdBQUcsQ0FBQ0MsV0FBVyxjQUFBSCxxQkFBQSxjQUFBQSxxQkFBQSxHQUFJLHVCQUF1QjtBQUVsRSxlQUFlSSxhQUFhQSxDQUFDQyxPQUEwQixFQUFFQyxJQUFZLEVBQTBDO0VBQUEsSUFBQUMsSUFBQSxFQUFBQyxhQUFBLEVBQUFDLFVBQUE7RUFDN0csTUFBTUMsS0FBSyxHQUFHLFlBQVlDLElBQUksQ0FBQ0MsR0FBRyxDQUFDLENBQUMsSUFBSUMsSUFBSSxDQUFDQyxNQUFNLENBQUMsQ0FBQyxDQUFDQyxRQUFRLENBQUMsRUFBRSxDQUFDLENBQUNDLEtBQUssQ0FBQyxDQUFDLEVBQUUsQ0FBQyxDQUFDLGNBQWM7RUFDNUYsTUFBTUMsR0FBRyxHQUFHLE1BQU1aLE9BQU8sQ0FBQ2EsSUFBSSxDQUFDLEdBQUduQixPQUFPLG9CQUFvQixFQUFFO0lBQzdEb0IsSUFBSSxFQUFFO01BQUVULEtBQUs7TUFBRVUsUUFBUSxFQUFFLGlCQUFpQjtNQUFFQyxTQUFTLEVBQUVmO0lBQUs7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