// fec2308c6622e269b68d2e678bcb9b0e8118580e
var _process$env$E2E_GATE;
import { expect, test } from '@playwright/test';
import { enterWorld, openSignedIn } from './helpers';
import { LANE_NPCS } from '../../src/game/world/npcSchedule';

/**
 * One resident, one continuous session: enter the living Lane, keep the
 * starter home, wear a saved look at the mirror, buy from the shop, open
 * the TryOn fitting room (honest preview wording, no fake photoreal claim),
 * open VELARIS jewellery, chat with Luna, present the look at Studio 12 and
 * collect the stars, talk to a scheduled neighbour, drive and park the
 * cruiser, then visit a city destination — without reloading or remounting
 * the world.
 */
const GATEWAY = (_process$env$E2E_GATE = process.env.E2E_GATEWAY) !== null && _process$env$E2E_GATE !== void 0 ? _process$env$E2E_GATE : 'http://127.0.0.1:8001';
const auth = token => ({
  Authorization: `Bearer ${token}`
});
async function register(request) {
  const email = `full-journey-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`;
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: {
      email,
      password: 'correct-horse-1',
      full_name: 'Full Journey'
    }
  });
  expect(res.status()).toBe(201);
  return (await res.json()).access_token;
}
const setPlayer = (page, x, z) => page.evaluate(([px, pz]) => {
  const player = globalThis.__oryPlayer;
  player.position.set(px, 0, pz);
  player.yaw = 0;
}, [x, z]);

/** Dev-only Lane clock scrubber (same hook game-slice-lane/pack3 use). */
const seekLane = (page, seconds) => page.evaluate(value => globalThis.__orySeekLane(value), seconds);
async function closeDrawer(page) {
  await page.locator('.ory-drawer header button[aria-label="Close"]').click();
  await expect(page.locator('.ory-drawer')).toBeHidden();
}
test.describe.configure({
  timeout: 240000
});
test('complete player journey: home, style, shop, fitting, jewellery and destination', async ({
  page,
  request
}) => {
  const token = await register(request);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await openSignedIn(page, token);
  await enterWorld(page);
  await expect(page.getByLabel('ORVYNE game menu')).toBeVisible();

  // Home Build: starter home renders, placements are undoable, and unsaved
  // edits survive closing the drawer.
  await page.getByRole('button', {
    name: /Home Build/
  }).first().click();
  await expect(page.locator('.ory-plan-svg')).toBeVisible({
    timeout: 20000
  });
  await expect(page.locator('.ory-drawer')).toContainText(/Your lot — \d+ Orvyne Lane/);
  // Undo/redo: placing a piece is one reversible step.
  await page.locator('.ory-plan-svg').click({
    position: {
      x: 20,
      y: 20
    }
  });
  const removePiece = page.getByRole('button', {
    name: 'Remove'
  });
  await expect(removePiece).toBeVisible();
  await page.getByRole('button', {
    name: 'Undo last edit'
  }).click();
  await expect(removePiece).toBeHidden();
  await page.getByRole('button', {
    name: 'Redo edit'
  }).click();
  await expect(removePiece).toBeVisible();
  // Edit recovery: closing without saving keeps the draft for the next open.
  await closeDrawer(page);
  await page.getByRole('button', {
    name: /Home Build/
  }).first().click();
  await expect(page.locator('.ory-drawer')).toContainText(/Unsaved edits from your last visit were restored/, {
    timeout: 20000
  });
  await page.getByRole('button', {
    name: 'Save home'
  }).click();
  await expect(page.locator('.ory-drawer')).toContainText(/Home saved/, {
    timeout: 20000
  });
  await closeDrawer(page);

  // Mirror: wear a starter look; the canonical outfit saves to the gateway.
  await setPlayer(page, -2.2, 8);
  await expect(page.locator('.ory-interact')).toContainText('mirror', {
    timeout: 20000
  });
  await page.keyboard.press('KeyE');
  const mirror = page.getByRole('complementary', {
    name: 'The mirror'
  });
  await expect(mirror).toContainText(/Choose the look/, {
    timeout: 15000
  });
  await mirror.getByRole('button', {
    name: /Warm Lane/
  }).click();
  await mirror.getByRole('button', {
    name: 'Wear this look'
  }).click();
  await expect(mirror).toBeHidden({
    timeout: 15000
  });
  await expect.poll(async () => {
    var _body$items$length, _body$items;
    const res = await request.get(`${GATEWAY}/api/identity/outfit`, {
      headers: auth(token)
    });
    const body = await res.json();
    return (_body$items$length = (_body$items = body.items) === null || _body$items === void 0 ? void 0 : _body$items.length) !== null && _body$items$length !== void 0 ? _body$items$length : 0;
  }, {
    timeout: 15000
  }).toBeGreaterThan(0);

  // Shop & inventory: buy a piece and see the server wallet/ownership.
  await page.getByRole('button', {
    name: 'Shop & Inventory'
  }).click();
  const shop = page.getByRole('complementary', {
    name: 'Shop & inventory'
  });
  await expect(shop).toBeVisible();
  const tee = shop.locator('article.ory-shop-card').filter({
    has: page.getByRole('heading', {
      name: 'Thread tee',
      exact: true
    })
  });
  await tee.getByRole('button', {
    name: 'Buy'
  }).click();
  await expect.poll(async () => {
    var _wallet$owned$mallDe;
    const res = await request.get(`${GATEWAY}/api/mall/wallet`, {
      headers: auth(token)
    });
    const wallet = (await res.json()).wallet;
    return (_wallet$owned$mallDe = wallet.owned['mall-denim-2']) !== null && _wallet$owned$mallDe !== void 0 ? _wallet$owned$mallDe : 0;
  }, {
    timeout: 20000
  }).toBe(1);
  await closeDrawer(page);

  // Fitting room: honest virtual fitting copy, previews never save.
  await page.getByRole('button', {
    name: 'Fitting Room'
  }).click();
  const fitting = page.getByRole('complementary', {
    name: 'Fitting room'
  });
  await expect(fitting).toBeVisible();
  await expect(fitting.locator('.ory-tryon-panel')).toContainText(/Virtual fitting \(TryOn\)/);
  await expect(fitting.locator('.ory-tryon-panel')).toContainText('previews never save');
  await closeDrawer(page);

  // VELARIS jewellery workshop opens inside the world.
  await page.getByRole('button', {
    name: 'Jewellery',
    exact: true
  }).click();
  const jewellery = page.getByRole('complementary', {
    name: 'Jewellery boutique'
  });
  await expect(jewellery).toBeVisible();
  await expect(jewellery).toContainText('Design workshop');
  await closeDrawer(page);

  // Luna: the companion answers in the drawer (provider mocked to its
  // documented contract so no live model is needed).
  await page.route('**/api/luna/chat', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      reply: 'Mock fixture: Luna answers inside the journey.',
      mode: 'mock',
      source: 'mock-fixture',
      intent: 'outfit-help',
      warnings: []
    })
  }));
  const lunaBox = page.getByLabel('Message Luna');
  if (!(await lunaBox.isVisible().catch(() => false))) {
    await page.getByRole('button', {
      name: 'Luna'
    }).first().click();
  }
  await lunaBox.fill('Anything to fix before Studio 12?');
  await page.getByRole('button', {
    name: 'Send'
  }).click();
  const lunaLog = page.getByLabel('Conversation with Luna');
  await expect(lunaLog).toContainText('Anything to fix before Studio 12?');
  await expect(lunaLog).toContainText('Mock fixture: Luna answers inside the journey.');
  await closeDrawer(page);

  // Mission: present the worn look at Studio 12 and collect the stars.
  await seekLane(page, 16); // 10:00
  await setPlayer(page, 0, -20);
  await expect(page.locator('.ory-interact')).toContainText(/Studio 12|Ines/, {
    timeout: 20000
  });
  await page.keyboard.press('KeyE');
  await expect(page.locator('.ory-drawer')).toContainText(/Warm neutrals/, {
    timeout: 15000
  });
  await page.getByRole('button', {
    name: /Show .* the look/
  }).click();
  await expect(page.locator('.ory-star-pop--on')).toHaveCount(3, {
    timeout: 30000
  });
  await page.waitForTimeout(1800);
  await closeDrawer(page);

  // NPC: talking to Mara is a real gateway conversation, so Luna's speech
  // line carries Mara's name. The Lane clock keeps running during the
  // earlier steps, so Mara may be anywhere on her route back to the café:
  // stand beside her current rig position each attempt instead of assuming
  // a fixed spot, and require the prompt to resolve to her.
  const maraIndex = LANE_NPCS.findIndex(npc => npc.id === 'mara');
  await expect.poll(async () => page.evaluate(async idx => {
    var _win$__oryScene, _win$__oryScene2, _maraAttempt, _document$querySelect, _document$querySelect2;
    const win = globalThis;
    const rig = (_win$__oryScene = win.__oryScene) === null || _win$__oryScene === void 0 || (_win$__oryScene = _win$__oryScene.getObjectByName('lane-npcs')) === null || _win$__oryScene === void 0 ? void 0 : _win$__oryScene.children[idx];
    if (!rig) return 'no-rig';
    // Stand 2.3 m from her (inside the 2.6 m talk radius) but try several
    // sides: café-seat prompts can outrank NPC talk, so one side can be
    // blocked by a chair.
    const car = (_win$__oryScene2 = win.__oryScene) === null || _win$__oryScene2 === void 0 ? void 0 : _win$__oryScene2.getObjectByName('player-car');
    const base = car ? Math.atan2(rig.position.z - car.position.z, rig.position.x - car.position.x) : Math.PI;
    const attempt = globalThis.__maraAttempt = ((_maraAttempt = globalThis.__maraAttempt) !== null && _maraAttempt !== void 0 ? _maraAttempt : 0) + 1;
    const angle = base + [0, Math.PI / 2, -Math.PI / 2, Math.PI][attempt % 4];
    win.__oryPlayer.position.set(rig.position.x + Math.cos(angle) * 2.3, 0, rig.position.z + Math.sin(angle) * 2.3);
    win.__oryPlayer.yaw = 0;
    await new Promise(resolve => {
      let frames = 0;
      const tick = () => ++frames >= 2 ? resolve() : requestAnimationFrame(tick);
      requestAnimationFrame(tick);
    });
    return (_document$querySelect = (_document$querySelect2 = document.querySelector('.ory-interact')) === null || _document$querySelect2 === void 0 ? void 0 : _document$querySelect2.textContent) !== null && _document$querySelect !== void 0 ? _document$querySelect : null;
  }, maraIndex), {
    timeout: 60000
  }).toBe('E · Talk to Mara');
  await page.keyboard.press('KeyE');
  await expect(page.locator('.ory-luna-speech p')).toContainText('Mara:', {
    timeout: 20000
  });

  // Vehicle: enter, drive and park; the server session must agree. Neighbours
  // outrank the car prompt, so circle the parked cruiser until a spot is clear.
  const interact = page.locator('.ory-interact');
  await expect.poll(async () => page.evaluate(async () => {
    var _win$__oryScene3, _carAttempt, _document$querySelect3, _document$querySelect4;
    const win = globalThis;
    const car = (_win$__oryScene3 = win.__oryScene) === null || _win$__oryScene3 === void 0 ? void 0 : _win$__oryScene3.getObjectByName('player-car');
    if (!car) return 'no-car';
    const attempt = globalThis.__carAttempt = ((_carAttempt = globalThis.__carAttempt) !== null && _carAttempt !== void 0 ? _carAttempt : 0) + 1;
    const angle = attempt % 8 * (Math.PI / 4);
    win.__oryPlayer.position.set(car.position.x + Math.cos(angle) * 2.6, 0, car.position.z + Math.sin(angle) * 2.6);
    win.__oryPlayer.yaw = 0;
    await new Promise(resolve => {
      let frames = 0;
      const tick = () => ++frames >= 2 ? resolve() : requestAnimationFrame(tick);
      requestAnimationFrame(tick);
    });
    return (_document$querySelect3 = (_document$querySelect4 = document.querySelector('.ory-interact')) === null || _document$querySelect4 === void 0 ? void 0 : _document$querySelect4.textContent) !== null && _document$querySelect3 !== void 0 ? _document$querySelect3 : null;
  }), {
    timeout: 30000
  }).toContain('Drive the car');
  await interact.click();
  await expect(interact).toContainText('Park the car', {
    timeout: 15000
  });
  const before = await page.evaluate(() => {
    const p = globalThis.__oryPlayer.position;
    return {
      x: p.x,
      z: p.z
    };
  });
  await page.keyboard.down('KeyW');
  await expect.poll(async () => {
    const p = await page.evaluate(() => {
      const pos = globalThis.__oryPlayer.position;
      return {
        x: pos.x,
        z: pos.z
      };
    });
    return Math.hypot(p.x - before.x, p.z - before.z);
  }, {
    timeout: 8000
  }).toBeGreaterThan(0.8);
  await page.keyboard.up('KeyW');
  await page.keyboard.press('KeyE');
  await expect(interact).not.toContainText('Park the car', {
    timeout: 15000
  });
  await expect.poll(async () => {
    var _await$res$json$sessi;
    const res = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, {
      headers: auth(token)
    });
    return (_await$res$json$sessi = (await res.json()).session) === null || _await$res$json$sessi === void 0 ? void 0 : _await$res$json$sessi.parked;
  }, {
    timeout: 10000
  }).toBe(true);

  // Visit a city destination through the Map drawer; world stays mounted.
  const nav = page.getByRole('navigation', {
    name: 'ORVYNE game menu'
  });
  await nav.getByRole('button', {
    name: 'Map'
  }).click();
  const row = page.locator('.ory-codex-item').filter({
    hasText: 'Luxury Shopping Avenue'
  });
  await expect(row).toHaveCount(1);
  await row.getByRole('button', {
    name: 'Visit'
  }).click();
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to Luxury Shopping Avenue', {
    timeout: 20000
  });
  await expect.poll(() => page.evaluate(() => {
    var _oryPlace;
    return (_oryPlace = globalThis.__oryPlace) !== null && _oryPlace !== void 0 ? _oryPlace : null;
  })).toBe('luxury-shopping-avenue');
  expect(errors, errors.join('\n')).toEqual([]);
});
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJleHBlY3QiLCJ0ZXN0IiwiZW50ZXJXb3JsZCIsIm9wZW5TaWduZWRJbiIsIkxBTkVfTlBDUyIsIkdBVEVXQVkiLCJfcHJvY2VzcyRlbnYkRTJFX0dBVEUiLCJwcm9jZXNzIiwiZW52IiwiRTJFX0dBVEVXQVkiLCJhdXRoIiwidG9rZW4iLCJBdXRob3JpemF0aW9uIiwicmVnaXN0ZXIiLCJyZXF1ZXN0IiwiZW1haWwiLCJEYXRlIiwibm93IiwiTWF0aCIsInJhbmRvbSIsInRvU3RyaW5nIiwic2xpY2UiLCJyZXMiLCJwb3N0IiwiZGF0YSIsInBhc3N3b3JkIiwiZnVsbF9uYW1lIiwic3RhdHVzIiwidG9CZSIsImpzb24iLCJhY2Nlc3NfdG9rZW4iLCJzZXRQbGF5ZXIiLCJwYWdlIiwieCIsInoiLCJldmFsdWF0ZSIsInB4IiwicHoiLCJwbGF5ZXIiLCJnbG9iYWxUaGlzIiwiX19vcnlQbGF5ZXIiLCJwb3NpdGlvbiIsInNldCIsInlhdyIsInNlZWtMYW5lIiwic2Vjb25kcyIsInZhbHVlIiwiX19vcnlTZWVrTGFuZSIsImNsb3NlRHJhd2VyIiwibG9jYXRvciIsImNsaWNrIiwidG9CZUhpZGRlbiIsImRlc2NyaWJlIiwiY29uZmlndXJlIiwidGltZW91dCIsImVycm9ycyIsIm9uIiwiZXJyb3IiLCJwdXNoIiwibWVzc2FnZSIsImdldEJ5TGFiZWwiLCJ0b0JlVmlzaWJsZSIsImdldEJ5Um9sZSIsIm5hbWUiLCJmaXJzdCIsInRvQ29udGFpblRleHQiLCJ5IiwicmVtb3ZlUGllY2UiLCJrZXlib2FyZCIsInByZXNzIiwibWlycm9yIiwicG9sbCIsIl9ib2R5JGl0ZW1zJGxlbmd0aCIsIl9ib2R5JGl0ZW1zIiwiZ2V0IiwiaGVhZGVycyIsImJvZHkiLCJpdGVtcyIsImxlbmd0aCIsInRvQmVHcmVhdGVyVGhhbiIsInNob3AiLCJ0ZWUiLCJmaWx0ZXIiLCJoYXMiLCJleGFjdCIsIl93YWxsZXQkb3duZWQkbWFsbERlIiwid2FsbGV0Iiwib3duZWQiLCJmaXR0aW5nIiwiamV3ZWxsZXJ5Iiwicm91dGUiLCJmdWxmaWxsIiwiY29udGVudFR5cGUiLCJKU09OIiwic3RyaW5naWZ5IiwicmVwbHkiLCJtb2RlIiwic291cmNlIiwiaW50ZW50Iiwid2FybmluZ3MiLCJsdW5hQm94IiwiaXNWaXNpYmxlIiwiY2F0Y2giLCJmaWxsIiwibHVuYUxvZyIsInRvSGF2ZUNvdW50Iiwid2FpdEZvclRpbWVvdXQiLCJtYXJhSW5kZXgiLCJmaW5kSW5kZXgiLCJucGMiLCJpZCIsImlkeCIsIl93aW4kX19vcnlTY2VuZSIsIl93aW4kX19vcnlTY2VuZTIiLCJfbWFyYUF0dGVtcHQiLCJfZG9jdW1lbnQkcXVlcnlTZWxlY3QiLCJfZG9jdW1lbnQkcXVlcnlTZWxlY3QyIiwid2luIiwicmlnIiwiX19vcnlTY2VuZSIsImdldE9iamVjdEJ5TmFtZSIsImNoaWxkcmVuIiwiY2FyIiwiYmFzZSIsImF0YW4yIiwiUEkiLCJhdHRlbXB0IiwiX19tYXJhQXR0ZW1wdCIsImFuZ2xlIiwiY29zIiwic2luIiwiUHJvbWlzZSIsInJlc29sdmUiLCJmcmFtZXMiLCJ0aWNrIiwicmVxdWVzdEFuaW1hdGlvbkZyYW1lIiwiZG9jdW1lbnQiLCJxdWVyeVNlbGVjdG9yIiwidGV4dENvbnRlbnQiLCJpbnRlcmFjdCIsIl93aW4kX19vcnlTY2VuZTMiLCJfY2FyQXR0ZW1wdCIsIl9kb2N1bWVudCRxdWVyeVNlbGVjdDMiLCJfZG9jdW1lbnQkcXVlcnlTZWxlY3Q0IiwiX19jYXJBdHRlbXB0IiwidG9Db250YWluIiwiYmVmb3JlIiwicCIsImRvd24iLCJwb3MiLCJoeXBvdCIsInVwIiwibm90IiwiX2F3YWl0JHJlcyRqc29uJHNlc3NpIiwic2Vzc2lvbiIsInBhcmtlZCIsIm5hdiIsInJvdyIsImhhc1RleHQiLCJfb3J5UGxhY2UiLCJfX29yeVBsYWNlIiwiam9pbiIsInRvRXF1YWwiXSwic291cmNlcyI6WyJjb21wbGV0ZS1wbGF5ZXItam91cm5leS5zcGVjLnRzIl0sInNvdXJjZXNDb250ZW50IjpbImltcG9ydCB7IGV4cGVjdCwgdGVzdCwgdHlwZSBBUElSZXF1ZXN0Q29udGV4dCwgdHlwZSBQYWdlIH0gZnJvbSAnQHBsYXl3cmlnaHQvdGVzdCdcbmltcG9ydCB7IGVudGVyV29ybGQsIG9wZW5TaWduZWRJbiB9IGZyb20gJy4vaGVscGVycydcbmltcG9ydCB7IExBTkVfTlBDUyB9IGZyb20gJy4uLy4uL3NyYy9nYW1lL3dvcmxkL25wY1NjaGVkdWxlJ1xuXG4vKipcbiAqIE9uZSByZXNpZGVudCwgb25lIGNvbnRpbnVvdXMgc2Vzc2lvbjogZW50ZXIgdGhlIGxpdmluZyBMYW5lLCBrZWVwIHRoZVxuICogc3RhcnRlciBob21lLCB3ZWFyIGEgc2F2ZWQgbG9vayBhdCB0aGUgbWlycm9yLCBidXkgZnJvbSB0aGUgc2hvcCwgb3BlblxuICogdGhlIFRyeU9uIGZpdHRpbmcgcm9vbSAoaG9uZXN0IHByZXZpZXcgd29yZGluZywgbm8gZmFrZSBwaG90b3JlYWwgY2xhaW0pLFxuICogb3BlbiBWRUxBUklTIGpld2VsbGVyeSwgY2hhdCB3aXRoIEx1bmEsIHByZXNlbnQgdGhlIGxvb2sgYXQgU3R1ZGlvIDEyIGFuZFxuICogY29sbGVjdCB0aGUgc3RhcnMsIHRhbGsgdG8gYSBzY2hlZHVsZWQgbmVpZ2hib3VyLCBkcml2ZSBhbmQgcGFyayB0aGVcbiAqIGNydWlzZXIsIHRoZW4gdmlzaXQgYSBjaXR5IGRlc3RpbmF0aW9uIOKAlCB3aXRob3V0IHJlbG9hZGluZyBvciByZW1vdW50aW5nXG4gKiB0aGUgd29ybGQuXG4gKi9cbmNvbnN0IEdBVEVXQVkgPSBwcm9jZXNzLmVudi5FMkVfR0FURVdBWSA/PyAnaHR0cDovLzEyNy4wLjAuMTo4MDAxJ1xuY29uc3QgYXV0aCA9ICh0b2tlbjogc3RyaW5nKSA9PiAoeyBBdXRob3JpemF0aW9uOiBgQmVhcmVyICR7dG9rZW59YCB9KVxuXG5pbnRlcmZhY2UgSG9va3Mge1xuICBfX29yeVBsYXllcjogeyBwb3NpdGlvbjogeyB4OiBudW1iZXI7IHk6IG51bWJlcjsgejogbnVtYmVyOyBzZXQ6ICh4OiBudW1iZXIsIHk6IG51bWJlciwgejogbnVtYmVyKSA9PiB2b2lkIH07IHlhdzogbnVtYmVyIH1cbiAgX19vcnlQbGFjZT86IHN0cmluZyB8IG51bGxcbn1cblxuYXN5bmMgZnVuY3Rpb24gcmVnaXN0ZXIocmVxdWVzdDogQVBJUmVxdWVzdENvbnRleHQpOiBQcm9taXNlPHN0cmluZz4ge1xuICBjb25zdCBlbWFpbCA9IGBmdWxsLWpvdXJuZXktJHtEYXRlLm5vdygpfS0ke01hdGgucmFuZG9tKCkudG9TdHJpbmcoMzYpLnNsaWNlKDIsIDgpfUBleGFtcGxlLnRlc3RgXG4gIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvYXV0aC9yZWdpc3RlcmAsIHtcbiAgICBkYXRhOiB7IGVtYWlsLCBwYXNzd29yZDogJ2NvcnJlY3QtaG9yc2UtMScsIGZ1bGxfbmFtZTogJ0Z1bGwgSm91cm5leScgfSxcbiAgfSlcbiAgZXhwZWN0KHJlcy5zdGF0dXMoKSkudG9CZSgyMDEpXG4gIHJldHVybiAoYXdhaXQgcmVzLmpzb24oKSkuYWNjZXNzX3Rva2VuIGFzIHN0cmluZ1xufVxuXG5jb25zdCBzZXRQbGF5ZXIgPSAocGFnZTogUGFnZSwgeDogbnVtYmVyLCB6OiBudW1iZXIpID0+IHBhZ2UuZXZhbHVhdGUoXG4gIChbcHgsIHB6XSkgPT4ge1xuICAgIGNvbnN0IHBsYXllciA9IChnbG9iYWxUaGlzIGFzIHVua25vd24gYXMgSG9va3MpLl9fb3J5UGxheWVyXG4gICAgcGxheWVyLnBvc2l0aW9uLnNldChweCwgMCwgcHopXG4gICAgcGxheWVyLnlhdyA9IDBcbiAgfSxcbiAgW3gsIHpdLFxuKVxuXG4vKiogRGV2LW9ubHkgTGFuZSBjbG9jayBzY3J1YmJlciAoc2FtZSBob29rIGdhbWUtc2xpY2UtbGFuZS9wYWNrMyB1c2UpLiAqL1xuY29uc3Qgc2Vla0xhbmUgPSAocGFnZTogUGFnZSwgc2Vjb25kczogbnVtYmVyKSA9PiBwYWdlLmV2YWx1YXRlKFxuICB2YWx1ZSA9PiAoZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHsgX19vcnlTZWVrTGFuZTogKHM6IG51bWJlcikgPT4gdm9pZCB9KS5fX29yeVNlZWtMYW5lKHZhbHVlKSxcbiAgc2Vjb25kcyxcbilcblxuYXN5bmMgZnVuY3Rpb24gY2xvc2VEcmF3ZXIocGFnZTogUGFnZSk6IFByb21pc2U8dm9pZD4ge1xuICBhd2FpdCBwYWdlLmxvY2F0b3IoJy5vcnktZHJhd2VyIGhlYWRlciBidXR0b25bYXJpYS1sYWJlbD1cIkNsb3NlXCJdJykuY2xpY2soKVxuICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LWRyYXdlcicpKS50b0JlSGlkZGVuKClcbn1cblxudGVzdC5kZXNjcmliZS5jb25maWd1cmUoeyB0aW1lb3V0OiAyNDBfMDAwIH0pXG5cbnRlc3QoJ2NvbXBsZXRlIHBsYXllciBqb3VybmV5OiBob21lLCBzdHlsZSwgc2hvcCwgZml0dGluZywgamV3ZWxsZXJ5IGFuZCBkZXN0aW5hdGlvbicsIGFzeW5jICh7IHBhZ2UsIHJlcXVlc3QgfSkgPT4ge1xuICBjb25zdCB0b2tlbiA9IGF3YWl0IHJlZ2lzdGVyKHJlcXVlc3QpXG4gIGNvbnN0IGVycm9yczogc3RyaW5nW10gPSBbXVxuICBwYWdlLm9uKCdwYWdlZXJyb3InLCBlcnJvciA9PiBlcnJvcnMucHVzaChlcnJvci5tZXNzYWdlKSlcblxuICBhd2FpdCBvcGVuU2lnbmVkSW4ocGFnZSwgdG9rZW4pXG4gIGF3YWl0IGVudGVyV29ybGQocGFnZSlcbiAgYXdhaXQgZXhwZWN0KHBhZ2UuZ2V0QnlMYWJlbCgnT1JWWU5FIGdhbWUgbWVudScpKS50b0JlVmlzaWJsZSgpXG5cbiAgLy8gSG9tZSBCdWlsZDogc3RhcnRlciBob21lIHJlbmRlcnMsIHBsYWNlbWVudHMgYXJlIHVuZG9hYmxlLCBhbmQgdW5zYXZlZFxuICAvLyBlZGl0cyBzdXJ2aXZlIGNsb3NpbmcgdGhlIGRyYXdlci5cbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogL0hvbWUgQnVpbGQvIH0pLmZpcnN0KCkuY2xpY2soKVxuICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LXBsYW4tc3ZnJykpLnRvQmVWaXNpYmxlKHsgdGltZW91dDogMjAwMDAgfSlcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1kcmF3ZXInKSkudG9Db250YWluVGV4dCgvWW91ciBsb3Qg4oCUIFxcZCsgT3J2eW5lIExhbmUvKVxuICAvLyBVbmRvL3JlZG86IHBsYWNpbmcgYSBwaWVjZSBpcyBvbmUgcmV2ZXJzaWJsZSBzdGVwLlxuICBhd2FpdCBwYWdlLmxvY2F0b3IoJy5vcnktcGxhbi1zdmcnKS5jbGljayh7IHBvc2l0aW9uOiB7IHg6IDIwLCB5OiAyMCB9IH0pXG4gIGNvbnN0IHJlbW92ZVBpZWNlID0gcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1JlbW92ZScgfSlcbiAgYXdhaXQgZXhwZWN0KHJlbW92ZVBpZWNlKS50b0JlVmlzaWJsZSgpXG4gIGF3YWl0IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdVbmRvIGxhc3QgZWRpdCcgfSkuY2xpY2soKVxuICBhd2FpdCBleHBlY3QocmVtb3ZlUGllY2UpLnRvQmVIaWRkZW4oKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnUmVkbyBlZGl0JyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdChyZW1vdmVQaWVjZSkudG9CZVZpc2libGUoKVxuICAvLyBFZGl0IHJlY292ZXJ5OiBjbG9zaW5nIHdpdGhvdXQgc2F2aW5nIGtlZXBzIHRoZSBkcmFmdCBmb3IgdGhlIG5leHQgb3Blbi5cbiAgYXdhaXQgY2xvc2VEcmF3ZXIocGFnZSlcbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogL0hvbWUgQnVpbGQvIH0pLmZpcnN0KCkuY2xpY2soKVxuICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LWRyYXdlcicpKS50b0NvbnRhaW5UZXh0KC9VbnNhdmVkIGVkaXRzIGZyb20geW91ciBsYXN0IHZpc2l0IHdlcmUgcmVzdG9yZWQvLCB7IHRpbWVvdXQ6IDIwMDAwIH0pXG4gIGF3YWl0IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdTYXZlIGhvbWUnIH0pLmNsaWNrKClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1kcmF3ZXInKSkudG9Db250YWluVGV4dCgvSG9tZSBzYXZlZC8sIHsgdGltZW91dDogMjAwMDAgfSlcbiAgYXdhaXQgY2xvc2VEcmF3ZXIocGFnZSlcblxuICAvLyBNaXJyb3I6IHdlYXIgYSBzdGFydGVyIGxvb2s7IHRoZSBjYW5vbmljYWwgb3V0Zml0IHNhdmVzIHRvIHRoZSBnYXRld2F5LlxuICBhd2FpdCBzZXRQbGF5ZXIocGFnZSwgLTIuMiwgOClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1pbnRlcmFjdCcpKS50b0NvbnRhaW5UZXh0KCdtaXJyb3InLCB7IHRpbWVvdXQ6IDIwMDAwIH0pXG4gIGF3YWl0IHBhZ2Uua2V5Ym9hcmQucHJlc3MoJ0tleUUnKVxuICBjb25zdCBtaXJyb3IgPSBwYWdlLmdldEJ5Um9sZSgnY29tcGxlbWVudGFyeScsIHsgbmFtZTogJ1RoZSBtaXJyb3InIH0pXG4gIGF3YWl0IGV4cGVjdChtaXJyb3IpLnRvQ29udGFpblRleHQoL0Nob29zZSB0aGUgbG9vay8sIHsgdGltZW91dDogMTUwMDAgfSlcbiAgYXdhaXQgbWlycm9yLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAvV2FybSBMYW5lLyB9KS5jbGljaygpXG4gIGF3YWl0IG1pcnJvci5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1dlYXIgdGhpcyBsb29rJyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdChtaXJyb3IpLnRvQmVIaWRkZW4oeyB0aW1lb3V0OiAxNTAwMCB9KVxuICBhd2FpdCBleHBlY3QucG9sbChhc3luYyAoKSA9PiB7XG4gICAgY29uc3QgcmVzID0gYXdhaXQgcmVxdWVzdC5nZXQoYCR7R0FURVdBWX0vYXBpL2lkZW50aXR5L291dGZpdGAsIHsgaGVhZGVyczogYXV0aCh0b2tlbikgfSlcbiAgICBjb25zdCBib2R5ID0gYXdhaXQgcmVzLmpzb24oKSBhcyB7IGl0ZW1zPzogdW5rbm93bltdIH1cbiAgICByZXR1cm4gYm9keS5pdGVtcz8ubGVuZ3RoID8/IDBcbiAgfSwgeyB0aW1lb3V0OiAxNTAwMCB9KS50b0JlR3JlYXRlclRoYW4oMClcblxuICAvLyBTaG9wICYgaW52ZW50b3J5OiBidXkgYSBwaWVjZSBhbmQgc2VlIHRoZSBzZXJ2ZXIgd2FsbGV0L293bmVyc2hpcC5cbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1Nob3AgJiBJbnZlbnRvcnknIH0pLmNsaWNrKClcbiAgY29uc3Qgc2hvcCA9IHBhZ2UuZ2V0QnlSb2xlKCdjb21wbGVtZW50YXJ5JywgeyBuYW1lOiAnU2hvcCAmIGludmVudG9yeScgfSlcbiAgYXdhaXQgZXhwZWN0KHNob3ApLnRvQmVWaXNpYmxlKClcbiAgY29uc3QgdGVlID0gc2hvcC5sb2NhdG9yKCdhcnRpY2xlLm9yeS1zaG9wLWNhcmQnKS5maWx0ZXIoeyBoYXM6IHBhZ2UuZ2V0QnlSb2xlKCdoZWFkaW5nJywgeyBuYW1lOiAnVGhyZWFkIHRlZScsIGV4YWN0OiB0cnVlIH0pIH0pXG4gIGF3YWl0IHRlZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0J1eScgfSkuY2xpY2soKVxuICBhd2FpdCBleHBlY3QucG9sbChhc3luYyAoKSA9PiB7XG4gICAgY29uc3QgcmVzID0gYXdhaXQgcmVxdWVzdC5nZXQoYCR7R0FURVdBWX0vYXBpL21hbGwvd2FsbGV0YCwgeyBoZWFkZXJzOiBhdXRoKHRva2VuKSB9KVxuICAgIGNvbnN0IHdhbGxldCA9IChhd2FpdCByZXMuanNvbigpKS53YWxsZXQgYXMgeyBvd25lZDogUmVjb3JkPHN0cmluZywgbnVtYmVyPiB9XG4gICAgcmV0dXJuIHdhbGxldC5vd25lZFsnbWFsbC1kZW5pbS0yJ10gPz8gMFxuICB9LCB7IHRpbWVvdXQ6IDIwMDAwIH0pLnRvQmUoMSlcbiAgYXdhaXQgY2xvc2VEcmF3ZXIocGFnZSlcblxuICAvLyBGaXR0aW5nIHJvb206IGhvbmVzdCB2aXJ0dWFsIGZpdHRpbmcgY29weSwgcHJldmlld3MgbmV2ZXIgc2F2ZS5cbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0ZpdHRpbmcgUm9vbScgfSkuY2xpY2soKVxuICBjb25zdCBmaXR0aW5nID0gcGFnZS5nZXRCeVJvbGUoJ2NvbXBsZW1lbnRhcnknLCB7IG5hbWU6ICdGaXR0aW5nIHJvb20nIH0pXG4gIGF3YWl0IGV4cGVjdChmaXR0aW5nKS50b0JlVmlzaWJsZSgpXG4gIGF3YWl0IGV4cGVjdChmaXR0aW5nLmxvY2F0b3IoJy5vcnktdHJ5b24tcGFuZWwnKSkudG9Db250YWluVGV4dCgvVmlydHVhbCBmaXR0aW5nIFxcKFRyeU9uXFwpLylcbiAgYXdhaXQgZXhwZWN0KGZpdHRpbmcubG9jYXRvcignLm9yeS10cnlvbi1wYW5lbCcpKS50b0NvbnRhaW5UZXh0KCdwcmV2aWV3cyBuZXZlciBzYXZlJylcbiAgYXdhaXQgY2xvc2VEcmF3ZXIocGFnZSlcblxuICAvLyBWRUxBUklTIGpld2VsbGVyeSB3b3Jrc2hvcCBvcGVucyBpbnNpZGUgdGhlIHdvcmxkLlxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnSmV3ZWxsZXJ5JywgZXhhY3Q6IHRydWUgfSkuY2xpY2soKVxuICBjb25zdCBqZXdlbGxlcnkgPSBwYWdlLmdldEJ5Um9sZSgnY29tcGxlbWVudGFyeScsIHsgbmFtZTogJ0pld2VsbGVyeSBib3V0aXF1ZScgfSlcbiAgYXdhaXQgZXhwZWN0KGpld2VsbGVyeSkudG9CZVZpc2libGUoKVxuICBhd2FpdCBleHBlY3QoamV3ZWxsZXJ5KS50b0NvbnRhaW5UZXh0KCdEZXNpZ24gd29ya3Nob3AnKVxuICBhd2FpdCBjbG9zZURyYXdlcihwYWdlKVxuXG4gIC8vIEx1bmE6IHRoZSBjb21wYW5pb24gYW5zd2VycyBpbiB0aGUgZHJhd2VyIChwcm92aWRlciBtb2NrZWQgdG8gaXRzXG4gIC8vIGRvY3VtZW50ZWQgY29udHJhY3Qgc28gbm8gbGl2ZSBtb2RlbCBpcyBuZWVkZWQpLlxuICBhd2FpdCBwYWdlLnJvdXRlKCcqKi9hcGkvbHVuYS9jaGF0Jywgcm91dGUgPT4gcm91dGUuZnVsZmlsbCh7XG4gICAgc3RhdHVzOiAyMDAsXG4gICAgY29udGVudFR5cGU6ICdhcHBsaWNhdGlvbi9qc29uJyxcbiAgICBib2R5OiBKU09OLnN0cmluZ2lmeSh7XG4gICAgICByZXBseTogJ01vY2sgZml4dHVyZTogTHVuYSBhbnN3ZXJzIGluc2lkZSB0aGUgam91cm5leS4nLFxuICAgICAgbW9kZTogJ21vY2snLFxuICAgICAgc291cmNlOiAnbW9jay1maXh0dXJlJyxcbiAgICAgIGludGVudDogJ291dGZpdC1oZWxwJyxcbiAgICAgIHdhcm5pbmdzOiBbXSxcbiAgICB9KSxcbiAgfSkpXG4gIGNvbnN0IGx1bmFCb3ggPSBwYWdlLmdldEJ5TGFiZWwoJ01lc3NhZ2UgTHVuYScpXG4gIGlmICghKGF3YWl0IGx1bmFCb3guaXNWaXNpYmxlKCkuY2F0Y2goKCkgPT4gZmFsc2UpKSkge1xuICAgIGF3YWl0IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdMdW5hJyB9KS5maXJzdCgpLmNsaWNrKClcbiAgfVxuICBhd2FpdCBsdW5hQm94LmZpbGwoJ0FueXRoaW5nIHRvIGZpeCBiZWZvcmUgU3R1ZGlvIDEyPycpXG4gIGF3YWl0IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdTZW5kJyB9KS5jbGljaygpXG4gIGNvbnN0IGx1bmFMb2cgPSBwYWdlLmdldEJ5TGFiZWwoJ0NvbnZlcnNhdGlvbiB3aXRoIEx1bmEnKVxuICBhd2FpdCBleHBlY3QobHVuYUxvZykudG9Db250YWluVGV4dCgnQW55dGhpbmcgdG8gZml4IGJlZm9yZSBTdHVkaW8gMTI/JylcbiAgYXdhaXQgZXhwZWN0KGx1bmFMb2cpLnRvQ29udGFpblRleHQoJ01vY2sgZml4dHVyZTogTHVuYSBhbnN3ZXJzIGluc2lkZSB0aGUgam91cm5leS4nKVxuICBhd2FpdCBjbG9zZURyYXdlcihwYWdlKVxuXG4gIC8vIE1pc3Npb246IHByZXNlbnQgdGhlIHdvcm4gbG9vayBhdCBTdHVkaW8gMTIgYW5kIGNvbGxlY3QgdGhlIHN0YXJzLlxuICBhd2FpdCBzZWVrTGFuZShwYWdlLCAxNikgLy8gMTA6MDBcbiAgYXdhaXQgc2V0UGxheWVyKHBhZ2UsIDAsIC0yMClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1pbnRlcmFjdCcpKS50b0NvbnRhaW5UZXh0KC9TdHVkaW8gMTJ8SW5lcy8sIHsgdGltZW91dDogMjAwMDAgfSlcbiAgYXdhaXQgcGFnZS5rZXlib2FyZC5wcmVzcygnS2V5RScpXG4gIGF3YWl0IGV4cGVjdChwYWdlLmxvY2F0b3IoJy5vcnktZHJhd2VyJykpLnRvQ29udGFpblRleHQoL1dhcm0gbmV1dHJhbHMvLCB7IHRpbWVvdXQ6IDE1MDAwIH0pXG4gIGF3YWl0IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6IC9TaG93IC4qIHRoZSBsb29rLyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdChwYWdlLmxvY2F0b3IoJy5vcnktc3Rhci1wb3AtLW9uJykpLnRvSGF2ZUNvdW50KDMsIHsgdGltZW91dDogMzAwMDAgfSlcbiAgYXdhaXQgcGFnZS53YWl0Rm9yVGltZW91dCgxODAwKVxuICBhd2FpdCBjbG9zZURyYXdlcihwYWdlKVxuXG4gIC8vIE5QQzogdGFsa2luZyB0byBNYXJhIGlzIGEgcmVhbCBnYXRld2F5IGNvbnZlcnNhdGlvbiwgc28gTHVuYSdzIHNwZWVjaFxuICAvLyBsaW5lIGNhcnJpZXMgTWFyYSdzIG5hbWUuIFRoZSBMYW5lIGNsb2NrIGtlZXBzIHJ1bm5pbmcgZHVyaW5nIHRoZVxuICAvLyBlYXJsaWVyIHN0ZXBzLCBzbyBNYXJhIG1heSBiZSBhbnl3aGVyZSBvbiBoZXIgcm91dGUgYmFjayB0byB0aGUgY2Fmw6k6XG4gIC8vIHN0YW5kIGJlc2lkZSBoZXIgY3VycmVudCByaWcgcG9zaXRpb24gZWFjaCBhdHRlbXB0IGluc3RlYWQgb2YgYXNzdW1pbmdcbiAgLy8gYSBmaXhlZCBzcG90LCBhbmQgcmVxdWlyZSB0aGUgcHJvbXB0IHRvIHJlc29sdmUgdG8gaGVyLlxuICBjb25zdCBtYXJhSW5kZXggPSBMQU5FX05QQ1MuZmluZEluZGV4KG5wYyA9PiBucGMuaWQgPT09ICdtYXJhJylcbiAgYXdhaXQgZXhwZWN0LnBvbGwoYXN5bmMgKCkgPT4gcGFnZS5ldmFsdWF0ZShhc3luYyAoaWR4OiBudW1iZXIpID0+IHtcbiAgICBjb25zdCB3aW4gPSBnbG9iYWxUaGlzIGFzIHVua25vd24gYXMge1xuICAgICAgX19vcnlQbGF5ZXI6IHsgcG9zaXRpb246IHsgc2V0OiAoeDogbnVtYmVyLCB5OiBudW1iZXIsIHo6IG51bWJlcikgPT4gdm9pZCB9OyB5YXc6IG51bWJlciB9XG4gICAgICBfX29yeVNjZW5lPzogeyBnZXRPYmplY3RCeU5hbWU6IChuYW1lOiBzdHJpbmcpID0+IHsgY2hpbGRyZW46IEFycmF5PHsgcG9zaXRpb246IHsgeDogbnVtYmVyOyB6OiBudW1iZXIgfSB9PiB9IHwgdW5kZWZpbmVkIH1cbiAgICB9XG4gICAgY29uc3QgcmlnID0gd2luLl9fb3J5U2NlbmU/LmdldE9iamVjdEJ5TmFtZSgnbGFuZS1ucGNzJyk/LmNoaWxkcmVuW2lkeF1cbiAgICBpZiAoIXJpZykgcmV0dXJuICduby1yaWcnXG4gICAgLy8gU3RhbmQgMi4zIG0gZnJvbSBoZXIgKGluc2lkZSB0aGUgMi42IG0gdGFsayByYWRpdXMpIGJ1dCB0cnkgc2V2ZXJhbFxuICAgIC8vIHNpZGVzOiBjYWbDqS1zZWF0IHByb21wdHMgY2FuIG91dHJhbmsgTlBDIHRhbGssIHNvIG9uZSBzaWRlIGNhbiBiZVxuICAgIC8vIGJsb2NrZWQgYnkgYSBjaGFpci5cbiAgICBjb25zdCBjYXIgPSB3aW4uX19vcnlTY2VuZT8uZ2V0T2JqZWN0QnlOYW1lKCdwbGF5ZXItY2FyJylcbiAgICBjb25zdCBiYXNlID0gY2FyXG4gICAgICA/IE1hdGguYXRhbjIocmlnLnBvc2l0aW9uLnogLSBjYXIucG9zaXRpb24ueiwgcmlnLnBvc2l0aW9uLnggLSBjYXIucG9zaXRpb24ueClcbiAgICAgIDogTWF0aC5QSVxuICAgIGNvbnN0IGF0dGVtcHQgPSAoKGdsb2JhbFRoaXMgYXMgYW55KS5fX21hcmFBdHRlbXB0ID0gKChnbG9iYWxUaGlzIGFzIGFueSkuX19tYXJhQXR0ZW1wdCA/PyAwKSArIDEpXG4gICAgY29uc3QgYW5nbGUgPSBiYXNlICsgWzAsIE1hdGguUEkgLyAyLCAtTWF0aC5QSSAvIDIsIE1hdGguUEldW2F0dGVtcHQgJSA0XVxuICAgIHdpbi5fX29yeVBsYXllci5wb3NpdGlvbi5zZXQocmlnLnBvc2l0aW9uLnggKyBNYXRoLmNvcyhhbmdsZSkgKiAyLjMsIDAsIHJpZy5wb3NpdGlvbi56ICsgTWF0aC5zaW4oYW5nbGUpICogMi4zKVxuICAgIHdpbi5fX29yeVBsYXllci55YXcgPSAwXG4gICAgYXdhaXQgbmV3IFByb21pc2U8dm9pZD4ocmVzb2x2ZSA9PiB7XG4gICAgICBsZXQgZnJhbWVzID0gMFxuICAgICAgY29uc3QgdGljayA9ICgpID0+ICgrK2ZyYW1lcyA+PSAyID8gcmVzb2x2ZSgpIDogcmVxdWVzdEFuaW1hdGlvbkZyYW1lKHRpY2spKVxuICAgICAgcmVxdWVzdEFuaW1hdGlvbkZyYW1lKHRpY2spXG4gICAgfSlcbiAgICByZXR1cm4gZG9jdW1lbnQucXVlcnlTZWxlY3RvcignLm9yeS1pbnRlcmFjdCcpPy50ZXh0Q29udGVudCA/PyBudWxsXG4gIH0sIG1hcmFJbmRleCksIHsgdGltZW91dDogNjAwMDAgfSkudG9CZSgnRSDCtyBUYWxrIHRvIE1hcmEnKVxuICBhd2FpdCBwYWdlLmtleWJvYXJkLnByZXNzKCdLZXlFJylcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1sdW5hLXNwZWVjaCBwJykpLnRvQ29udGFpblRleHQoJ01hcmE6JywgeyB0aW1lb3V0OiAyMDAwMCB9KVxuXG4gIC8vIFZlaGljbGU6IGVudGVyLCBkcml2ZSBhbmQgcGFyazsgdGhlIHNlcnZlciBzZXNzaW9uIG11c3QgYWdyZWUuIE5laWdoYm91cnNcbiAgLy8gb3V0cmFuayB0aGUgY2FyIHByb21wdCwgc28gY2lyY2xlIHRoZSBwYXJrZWQgY3J1aXNlciB1bnRpbCBhIHNwb3QgaXMgY2xlYXIuXG4gIGNvbnN0IGludGVyYWN0ID0gcGFnZS5sb2NhdG9yKCcub3J5LWludGVyYWN0JylcbiAgYXdhaXQgZXhwZWN0LnBvbGwoYXN5bmMgKCkgPT4gcGFnZS5ldmFsdWF0ZShhc3luYyAoKSA9PiB7XG4gICAgY29uc3Qgd2luID0gZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHtcbiAgICAgIF9fb3J5UGxheWVyOiB7IHBvc2l0aW9uOiB7IHNldDogKHg6IG51bWJlciwgeTogbnVtYmVyLCB6OiBudW1iZXIpID0+IHZvaWQgfTsgeWF3OiBudW1iZXIgfVxuICAgICAgX19vcnlTY2VuZT86IHsgZ2V0T2JqZWN0QnlOYW1lOiAobmFtZTogc3RyaW5nKSA9PiB7IHBvc2l0aW9uOiB7IHg6IG51bWJlcjsgejogbnVtYmVyIH0gfSB8IHVuZGVmaW5lZCB9XG4gICAgfVxuICAgIGNvbnN0IGNhciA9IHdpbi5fX29yeVNjZW5lPy5nZXRPYmplY3RCeU5hbWUoJ3BsYXllci1jYXInKVxuICAgIGlmICghY2FyKSByZXR1cm4gJ25vLWNhcidcbiAgICBjb25zdCBhdHRlbXB0ID0gKChnbG9iYWxUaGlzIGFzIGFueSkuX19jYXJBdHRlbXB0ID0gKChnbG9iYWxUaGlzIGFzIGFueSkuX19jYXJBdHRlbXB0ID8/IDApICsgMSlcbiAgICBjb25zdCBhbmdsZSA9IChhdHRlbXB0ICUgOCkgKiAoTWF0aC5QSSAvIDQpXG4gICAgd2luLl9fb3J5UGxheWVyLnBvc2l0aW9uLnNldChjYXIucG9zaXRpb24ueCArIE1hdGguY29zKGFuZ2xlKSAqIDIuNiwgMCwgY2FyLnBvc2l0aW9uLnogKyBNYXRoLnNpbihhbmdsZSkgKiAyLjYpXG4gICAgd2luLl9fb3J5UGxheWVyLnlhdyA9IDBcbiAgICBhd2FpdCBuZXcgUHJvbWlzZTx2b2lkPihyZXNvbHZlID0+IHtcbiAgICAgIGxldCBmcmFtZXMgPSAwXG4gICAgICBjb25zdCB0aWNrID0gKCkgPT4gKCsrZnJhbWVzID49IDIgPyByZXNvbHZlKCkgOiByZXF1ZXN0QW5pbWF0aW9uRnJhbWUodGljaykpXG4gICAgICByZXF1ZXN0QW5pbWF0aW9uRnJhbWUodGljaylcbiAgICB9KVxuICAgIHJldHVybiBkb2N1bWVudC5xdWVyeVNlbGVjdG9yKCcub3J5LWludGVyYWN0Jyk/LnRleHRDb250ZW50ID8/IG51bGxcbiAgfSksIHsgdGltZW91dDogMzAwMDAgfSkudG9Db250YWluKCdEcml2ZSB0aGUgY2FyJylcbiAgYXdhaXQgaW50ZXJhY3QuY2xpY2soKVxuICBhd2FpdCBleHBlY3QoaW50ZXJhY3QpLnRvQ29udGFpblRleHQoJ1BhcmsgdGhlIGNhcicsIHsgdGltZW91dDogMTUwMDAgfSlcbiAgY29uc3QgYmVmb3JlID0gYXdhaXQgcGFnZS5ldmFsdWF0ZSgoKSA9PiB7XG4gICAgY29uc3QgcCA9IChnbG9iYWxUaGlzIGFzIHVua25vd24gYXMgSG9va3MpLl9fb3J5UGxheWVyLnBvc2l0aW9uXG4gICAgcmV0dXJuIHsgeDogcC54LCB6OiBwLnogfVxuICB9KVxuICBhd2FpdCBwYWdlLmtleWJvYXJkLmRvd24oJ0tleVcnKVxuICBhd2FpdCBleHBlY3QucG9sbChhc3luYyAoKSA9PiB7XG4gICAgY29uc3QgcCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgICAgY29uc3QgcG9zID0gKGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyBIb29rcykuX19vcnlQbGF5ZXIucG9zaXRpb25cbiAgICAgIHJldHVybiB7IHg6IHBvcy54LCB6OiBwb3MueiB9XG4gICAgfSlcbiAgICByZXR1cm4gTWF0aC5oeXBvdChwLnggLSBiZWZvcmUueCwgcC56IC0gYmVmb3JlLnopXG4gIH0sIHsgdGltZW91dDogODAwMCB9KS50b0JlR3JlYXRlclRoYW4oMC44KVxuICBhd2FpdCBwYWdlLmtleWJvYXJkLnVwKCdLZXlXJylcbiAgYXdhaXQgcGFnZS5rZXlib2FyZC5wcmVzcygnS2V5RScpXG4gIGF3YWl0IGV4cGVjdChpbnRlcmFjdCkubm90LnRvQ29udGFpblRleHQoJ1BhcmsgdGhlIGNhcicsIHsgdGltZW91dDogMTUwMDAgfSlcbiAgYXdhaXQgZXhwZWN0LnBvbGwoYXN5bmMgKCkgPT4ge1xuICAgIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QuZ2V0KGAke0dBVEVXQVl9L2FwaS92ZWhpY2xlcy9wZXJzb25hbC1jcnVpc2VyL3Nlc3Npb25gLCB7IGhlYWRlcnM6IGF1dGgodG9rZW4pIH0pXG4gICAgcmV0dXJuIChhd2FpdCByZXMuanNvbigpKS5zZXNzaW9uPy5wYXJrZWRcbiAgfSwgeyB0aW1lb3V0OiAxMDAwMCB9KS50b0JlKHRydWUpXG5cbiAgLy8gVmlzaXQgYSBjaXR5IGRlc3RpbmF0aW9uIHRocm91Z2ggdGhlIE1hcCBkcmF3ZXI7IHdvcmxkIHN0YXlzIG1vdW50ZWQuXG4gIGNvbnN0IG5hdiA9IHBhZ2UuZ2V0QnlSb2xlKCduYXZpZ2F0aW9uJywgeyBuYW1lOiAnT1JWWU5FIGdhbWUgbWVudScgfSlcbiAgYXdhaXQgbmF2LmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnTWFwJyB9KS5jbGljaygpXG4gIGNvbnN0IHJvdyA9IHBhZ2UubG9jYXRvcignLm9yeS1jb2RleC1pdGVtJykuZmlsdGVyKHsgaGFzVGV4dDogJ0x1eHVyeSBTaG9wcGluZyBBdmVudWUnIH0pXG4gIGF3YWl0IGV4cGVjdChyb3cpLnRvSGF2ZUNvdW50KDEpXG4gIGF3YWl0IHJvdy5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1Zpc2l0JyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdChwYWdlLmxvY2F0b3IoJy5vcnktbHVuYS1zcGVlY2ggcCcpKS50b0NvbnRhaW5UZXh0KCdXZWxjb21lIHRvIEx1eHVyeSBTaG9wcGluZyBBdmVudWUnLCB7IHRpbWVvdXQ6IDIwMDAwIH0pXG4gIGF3YWl0IGV4cGVjdC5wb2xsKCgpID0+IHBhZ2UuZXZhbHVhdGUoXG4gICAgKCkgPT4gKGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyBIb29rcykuX19vcnlQbGFjZSA/PyBudWxsLFxuICApKS50b0JlKCdsdXh1cnktc2hvcHBpbmctYXZlbnVlJylcblxuICBleHBlY3QoZXJyb3JzLCBlcnJvcnMuam9pbignXFxuJykpLnRvRXF1YWwoW10pXG59KVxuIl0sIm1hcHBpbmdzIjoiO0FBQUEsU0FBU0EsTUFBTSxFQUFFQyxJQUFJLFFBQTJDLGtCQUFrQjtBQUNsRixTQUFTQyxVQUFVLEVBQUVDLFlBQVksUUFBUSxXQUFXO0FBQ3BELFNBQVNDLFNBQVMsUUFBUSxrQ0FBa0M7O0FBRTVEO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBLE1BQU1DLE9BQU8sSUFBQUMscUJBQUEsR0FBR0MsT0FBTyxDQUFDQyxHQUFHLENBQUNDLFdBQVcsY0FBQUgscUJBQUEsY0FBQUEscUJBQUEsR0FBSSx1QkFBdUI7QUFDbEUsTUFBTUksSUFBSSxHQUFJQyxLQUFhLEtBQU07RUFBRUMsYUFBYSxFQUFFLFVBQVVELEtBQUs7QUFBRyxDQUFDLENBQUM7QUFPdEUsZUFBZUUsUUFBUUEsQ0FBQ0MsT0FBMEIsRUFBbUI7RUFDbkUsTUFBTUMsS0FBSyxHQUFHLGdCQUFnQkMsSUFBSSxDQUFDQyxHQUFHLENBQUMsQ0FBQyxJQUFJQyxJQUFJLENBQUNDLE1BQU0sQ0FBQyxDQUFDLENBQUNDLFFBQVEsQ0FBQyxFQUFFLENBQUMsQ0FBQ0MsS0FBSyxDQUFDLENBQUMsRUFBRSxDQUFDLENBQUMsZUFBZTtFQUNqRyxNQUFNQyxHQUFHLEdBQUcsTUFBTVIsT0FBTyxDQUFDUyxJQUFJLENBQUMsR0FBR2xCLE9BQU8sb0JBQW9CLEVBQUU7SUFDN0RtQixJQUFJLEVBQUU7TUFBRVQsS0FBSztNQUFFVSxRQUFRLEVBQUUsaUJBQWlCO01BQUVDLFNBQVMsRUFBRTtJQUFlO0VBQ3hFLENBQUMsQ0FBQztFQUNGMUIsTUFBTSxDQUFDc0IsR0FBRyxDQUFDSyxNQUFNLENBQUMsQ0FBQyxDQUFDLENBQUNDLElBQUksQ0FBQyxHQUFHLENBQUM7RUFDOUIsT0FBTyxDQUFDLE1BQU1OLEdBQUcsQ0FBQ08sSUFBSSxDQUFDLENBQUMsRUFBRUMsWUFBWTtBQUN4QztBQUVBLE1BQU1DLFNBQVMsR0FBR0EsQ0FBQ0MsSUFBVSxFQUFFQyxDQUFTLEVBQUVDLENBQVMsS0FBS0YsSUFBSSxDQUFDRyxRQUFRLENBQ25FLENBQUMsQ0FBQ0MsRUFBRSxFQUFFQyxFQUFFLENBQUMsS0FBSztFQUNaLE1BQU1DLE1BQU0sR0FBSUMsVUFBVSxDQUFzQkMsV0FBVztFQUMzREYsTUFBTSxDQUFDRyxRQUFRLENBQUNDLEdBQUcsQ0FBQ04sRUFBRSxFQUFFLENBQUMsRUFBRUMsRUFBRSxDQUFDO0VBQzlCQyxNQUFNLENBQUNLLEdBQUcsR0FBRyxDQUFDO0FBQ2hCLENBQUMsRUFDRCxDQUFDVixDQUFDLEVBQUVDLENBQUMsQ0FDUCxDQUFDOztBQUVEO0FBQ0EsTUFBTVUsUUFBUSxHQUFHQSxDQUFDWixJQUFVLEVBQUVhLE9BQWUsS0FBS2IsSUFBSSxDQUFDRyxRQUFRLENBQzdEVyxLQUFLLElBQUtQLFVBQVUsQ0FBdURRLGFBQWEsQ0FBQ0QsS0FBSyxDQUFDLEVBQy9GRCxPQUNGLENBQUM7QUFFRCxlQUFlRyxXQUFXQSxDQUFDaEIsSUFBVSxFQUFpQjtFQUNwRCxNQUFNQSxJQUFJLENBQUNpQixPQUFPLENBQUMsK0NBQStDLENBQUMsQ0FBQ0MsS0FBSyxDQUFDLENBQUM7RUFDM0UsTUFBTWxELE1BQU0sQ0FBQ2dDLElBQUksQ0FBQ2lCLE9BQU8sQ0FBQyxhQUFhLENBQUMsQ0FBQyxDQUFDRSxVQUFVLENBQUMsQ0FBQztBQUN4RDtBQUVBbEQsSUFBSSxDQUFDbUQsUUFBUSxDQUFDQyxTQUFTLENBQUM7RUFBRUMsT0FBTyxFQUFFO0FBQVEsQ0FBQyxDQUFDO0FBRTdDckQsSUFBSSxDQUFDLGdGQUFnRixFQUFFLE9BQU87RUFBRStCLElBQUk7RUFBRWxCO0FBQVEsQ0FBQyxLQUFLO0VBQ2xILE1BQU1ILEtBQUssR0FBRyxNQUFNRSxRQUFRLENBQUNDLE9BQU8sQ0FBQztFQUNyQyxNQUFNeUMsTUFBZ0IsR0FBRyxFQUFFO0VBQzNCdkIsSUFBSSxDQUFDd0IsRUFBRSxDQUFDLFdBQVcsRUFBRUMsS0FBSyxJQUFJRixNQUFNLENBQUNHLElBQUksQ0FBQ0QsS0FBSyxDQUFDRSxPQUFPLENBQUMsQ0FBQztFQUV6RCxNQUFNeEQsWUFBWSxDQUFDNkIsSUFBSSxFQUFFckIsS0FBSyxDQUFDO0VBQy9CLE1BQU1ULFVBQVUsQ0FBQzhCLElBQUksQ0FBQztFQUN0QixNQUFNaEMsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDNEIsVUFBVSxDQUFDLGtCQUFrQixDQUFDLENBQUMsQ0FBQ0MsV0FBVyxDQUFDLENBQUM7O0VBRS9EO0VBQ0E7RUFDQSxNQUFNN0IsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLFFBQVEsRUFBRTtJQUFFQyxJQUFJLEVBQUU7RUFBYSxDQUFDLENBQUMsQ0FBQ0MsS0FBSyxDQUFDLENBQUMsQ0FBQ2QsS0FBSyxDQUFDLENBQUM7RUFDdEUsTUFBTWxELE1BQU0sQ0FBQ2dDLElBQUksQ0FBQ2lCLE9BQU8sQ0FBQyxlQUFlLENBQUMsQ0FBQyxDQUFDWSxXQUFXLENBQUM7SUFBRVAsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQzNFLE1BQU10RCxNQUFNLENBQUNnQyxJQUFJLENBQUNpQixPQUFPLENBQUMsYUFBYSxDQUFDLENBQUMsQ0FBQ2dCLGFBQWEsQ0FBQyw0QkFBNEIsQ0FBQztFQUNyRjtFQUNBLE1BQU1qQyxJQUFJLENBQUNpQixPQUFPLENBQUMsZUFBZSxDQUFDLENBQUNDLEtBQUssQ0FBQztJQUFFVCxRQUFRLEVBQUU7TUFBRVIsQ0FBQyxFQUFFLEVBQUU7TUFBRWlDLENBQUMsRUFBRTtJQUFHO0VBQUUsQ0FBQyxDQUFDO0VBQ3pFLE1BQU1DLFdBQVcsR0FBR25DLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQVMsQ0FBQyxDQUFDO0VBQ2hFLE1BQU0vRCxNQUFNLENBQUNtRSxXQUFXLENBQUMsQ0FBQ04sV0FBVyxDQUFDLENBQUM7RUFDdkMsTUFBTTdCLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQWlCLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUNsRSxNQUFNbEQsTUFBTSxDQUFDbUUsV0FBVyxDQUFDLENBQUNoQixVQUFVLENBQUMsQ0FBQztFQUN0QyxNQUFNbkIsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLFFBQVEsRUFBRTtJQUFFQyxJQUFJLEVBQUU7RUFBWSxDQUFDLENBQUMsQ0FBQ2IsS0FBSyxDQUFDLENBQUM7RUFDN0QsTUFBTWxELE1BQU0sQ0FBQ21FLFdBQVcsQ0FBQyxDQUFDTixXQUFXLENBQUMsQ0FBQztFQUN2QztFQUNBLE1BQU1iLFdBQVcsQ0FBQ2hCLElBQUksQ0FBQztFQUN2QixNQUFNQSxJQUFJLENBQUM4QixTQUFTLENBQUMsUUFBUSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFhLENBQUMsQ0FBQyxDQUFDQyxLQUFLLENBQUMsQ0FBQyxDQUFDZCxLQUFLLENBQUMsQ0FBQztFQUN0RSxNQUFNbEQsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDaUIsT0FBTyxDQUFDLGFBQWEsQ0FBQyxDQUFDLENBQUNnQixhQUFhLENBQUMsa0RBQWtELEVBQUU7SUFBRVgsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQy9ILE1BQU10QixJQUFJLENBQUM4QixTQUFTLENBQUMsUUFBUSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFZLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUM3RCxNQUFNbEQsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDaUIsT0FBTyxDQUFDLGFBQWEsQ0FBQyxDQUFDLENBQUNnQixhQUFhLENBQUMsWUFBWSxFQUFFO0lBQUVYLE9BQU8sRUFBRTtFQUFNLENBQUMsQ0FBQztFQUN6RixNQUFNTixXQUFXLENBQUNoQixJQUFJLENBQUM7O0VBRXZCO0VBQ0EsTUFBTUQsU0FBUyxDQUFDQyxJQUFJLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDO0VBQzlCLE1BQU1oQyxNQUFNLENBQUNnQyxJQUFJLENBQUNpQixPQUFPLENBQUMsZUFBZSxDQUFDLENBQUMsQ0FBQ2dCLGFBQWEsQ0FBQyxRQUFRLEVBQUU7SUFBRVgsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQ3ZGLE1BQU10QixJQUFJLENBQUNvQyxRQUFRLENBQUNDLEtBQUssQ0FBQyxNQUFNLENBQUM7RUFDakMsTUFBTUMsTUFBTSxHQUFHdEMsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLGVBQWUsRUFBRTtJQUFFQyxJQUFJLEVBQUU7RUFBYSxDQUFDLENBQUM7RUFDdEUsTUFBTS9ELE1BQU0sQ0FBQ3NFLE1BQU0sQ0FBQyxDQUFDTCxhQUFhLENBQUMsaUJBQWlCLEVBQUU7SUFBRVgsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQ3pFLE1BQU1nQixNQUFNLENBQUNSLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQVksQ0FBQyxDQUFDLENBQUNiLEtBQUssQ0FBQyxDQUFDO0VBQy9ELE1BQU1vQixNQUFNLENBQUNSLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQWlCLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUNwRSxNQUFNbEQsTUFBTSxDQUFDc0UsTUFBTSxDQUFDLENBQUNuQixVQUFVLENBQUM7SUFBRUcsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQ25ELE1BQU10RCxNQUFNLENBQUN1RSxJQUFJLENBQUMsWUFBWTtJQUFBLElBQUFDLGtCQUFBLEVBQUFDLFdBQUE7SUFDNUIsTUFBTW5ELEdBQUcsR0FBRyxNQUFNUixPQUFPLENBQUM0RCxHQUFHLENBQUMsR0FBR3JFLE9BQU8sc0JBQXNCLEVBQUU7TUFBRXNFLE9BQU8sRUFBRWpFLElBQUksQ0FBQ0MsS0FBSztJQUFFLENBQUMsQ0FBQztJQUN6RixNQUFNaUUsSUFBSSxHQUFHLE1BQU10RCxHQUFHLENBQUNPLElBQUksQ0FBQyxDQUEwQjtJQUN0RCxRQUFBMkMsa0JBQUEsSUFBQUMsV0FBQSxHQUFPRyxJQUFJLENBQUNDLEtBQUssY0FBQUosV0FBQSx1QkFBVkEsV0FBQSxDQUFZSyxNQUFNLGNBQUFOLGtCQUFBLGNBQUFBLGtCQUFBLEdBQUksQ0FBQztFQUNoQyxDQUFDLEVBQUU7SUFBRWxCLE9BQU8sRUFBRTtFQUFNLENBQUMsQ0FBQyxDQUFDeUIsZUFBZSxDQUFDLENBQUMsQ0FBQzs7RUFFekM7RUFDQSxNQUFNL0MsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLFFBQVEsRUFBRTtJQUFFQyxJQUFJLEVBQUU7RUFBbUIsQ0FBQyxDQUFDLENBQUNiLEtBQUssQ0FBQyxDQUFDO0VBQ3BFLE1BQU04QixJQUFJLEdBQUdoRCxJQUFJLENBQUM4QixTQUFTLENBQUMsZUFBZSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFtQixDQUFDLENBQUM7RUFDMUUsTUFBTS9ELE1BQU0sQ0FBQ2dGLElBQUksQ0FBQyxDQUFDbkIsV0FBVyxDQUFDLENBQUM7RUFDaEMsTUFBTW9CLEdBQUcsR0FBR0QsSUFBSSxDQUFDL0IsT0FBTyxDQUFDLHVCQUF1QixDQUFDLENBQUNpQyxNQUFNLENBQUM7SUFBRUMsR0FBRyxFQUFFbkQsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLFNBQVMsRUFBRTtNQUFFQyxJQUFJLEVBQUUsWUFBWTtNQUFFcUIsS0FBSyxFQUFFO0lBQUssQ0FBQztFQUFFLENBQUMsQ0FBQztFQUNqSSxNQUFNSCxHQUFHLENBQUNuQixTQUFTLENBQUMsUUFBUSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFNLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUN0RCxNQUFNbEQsTUFBTSxDQUFDdUUsSUFBSSxDQUFDLFlBQVk7SUFBQSxJQUFBYyxvQkFBQTtJQUM1QixNQUFNL0QsR0FBRyxHQUFHLE1BQU1SLE9BQU8sQ0FBQzRELEdBQUcsQ0FBQyxHQUFHckUsT0FBTyxrQkFBa0IsRUFBRTtNQUFFc0UsT0FBTyxFQUFFakUsSUFBSSxDQUFDQyxLQUFLO0lBQUUsQ0FBQyxDQUFDO0lBQ3JGLE1BQU0yRSxNQUFNLEdBQUcsQ0FBQyxNQUFNaEUsR0FBRyxDQUFDTyxJQUFJLENBQUMsQ0FBQyxFQUFFeUQsTUFBMkM7SUFDN0UsUUFBQUQsb0JBQUEsR0FBT0MsTUFBTSxDQUFDQyxLQUFLLENBQUMsY0FBYyxDQUFDLGNBQUFGLG9CQUFBLGNBQUFBLG9CQUFBLEdBQUksQ0FBQztFQUMxQyxDQUFDLEVBQUU7SUFBRS9CLE9BQU8sRUFBRTtFQUFNLENBQUMsQ0FBQyxDQUFDMUIsSUFBSSxDQUFDLENBQUMsQ0FBQztFQUM5QixNQUFNb0IsV0FBVyxDQUFDaEIsSUFBSSxDQUFDOztFQUV2QjtFQUNBLE1BQU1BLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQWUsQ0FBQyxDQUFDLENBQUNiLEtBQUssQ0FBQyxDQUFDO0VBQ2hFLE1BQU1zQyxPQUFPLEdBQUd4RCxJQUFJLENBQUM4QixTQUFTLENBQUMsZUFBZSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFlLENBQUMsQ0FBQztFQUN6RSxNQUFNL0QsTUFBTSxDQUFDd0YsT0FBTyxDQUFDLENBQUMzQixXQUFXLENBQUMsQ0FBQztFQUNuQyxNQUFNN0QsTUFBTSxDQUFDd0YsT0FBTyxDQUFDdkMsT0FBTyxDQUFDLGtCQUFrQixDQUFDLENBQUMsQ0FBQ2dCLGFBQWEsQ0FBQywyQkFBMkIsQ0FBQztFQUM1RixNQUFNakUsTUFBTSxDQUFDd0YsT0FBTyxDQUFDdkMsT0FBTyxDQUFDLGtCQUFrQixDQUFDLENBQUMsQ0FBQ2dCLGFBQWEsQ0FBQyxxQkFBcUIsQ0FBQztFQUN0RixNQUFNakIsV0FBVyxDQUFDaEIsSUFBSSxDQUFDOztFQUV2QjtFQUNBLE1BQU1BLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFLFdBQVc7SUFBRXFCLEtBQUssRUFBRTtFQUFLLENBQUMsQ0FBQyxDQUFDbEMsS0FBSyxDQUFDLENBQUM7RUFDMUUsTUFBTXVDLFNBQVMsR0FBR3pELElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxlQUFlLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQXFCLENBQUMsQ0FBQztFQUNqRixNQUFNL0QsTUFBTSxDQUFDeUYsU0FBUyxDQUFDLENBQUM1QixXQUFXLENBQUMsQ0FBQztFQUNyQyxNQUFNN0QsTUFBTSxDQUFDeUYsU0FBUyxDQUFDLENBQUN4QixhQUFhLENBQUMsaUJBQWlCLENBQUM7RUFDeEQsTUFBTWpCLFdBQVcsQ0FBQ2hCLElBQUksQ0FBQzs7RUFFdkI7RUFDQTtFQUNBLE1BQU1BLElBQUksQ0FBQzBELEtBQUssQ0FBQyxrQkFBa0IsRUFBRUEsS0FBSyxJQUFJQSxLQUFLLENBQUNDLE9BQU8sQ0FBQztJQUMxRGhFLE1BQU0sRUFBRSxHQUFHO0lBQ1hpRSxXQUFXLEVBQUUsa0JBQWtCO0lBQy9CaEIsSUFBSSxFQUFFaUIsSUFBSSxDQUFDQyxTQUFTLENBQUM7TUFDbkJDLEtBQUssRUFBRSxnREFBZ0Q7TUFDdkRDLElBQUksRUFBRSxNQUFNO01BQ1pDLE1BQU0sRUFBRSxjQUFjO01BQ3RCQyxNQUFNLEVBQUUsYUFBYTtNQUNyQkMsUUFBUSxFQUFFO0lBQ1osQ0FBQztFQUNILENBQUMsQ0FBQyxDQUFDO0VBQ0gsTUFBTUMsT0FBTyxHQUFHcEUsSUFBSSxDQUFDNEIsVUFBVSxDQUFDLGNBQWMsQ0FBQztFQUMvQyxJQUFJLEVBQUUsTUFBTXdDLE9BQU8sQ0FBQ0MsU0FBUyxDQUFDLENBQUMsQ0FBQ0MsS0FBSyxDQUFDLE1BQU0sS0FBSyxDQUFDLENBQUMsRUFBRTtJQUNuRCxNQUFNdEUsSUFBSSxDQUFDOEIsU0FBUyxDQUFDLFFBQVEsRUFBRTtNQUFFQyxJQUFJLEVBQUU7SUFBTyxDQUFDLENBQUMsQ0FBQ0MsS0FBSyxDQUFDLENBQUMsQ0FBQ2QsS0FBSyxDQUFDLENBQUM7RUFDbEU7RUFDQSxNQUFNa0QsT0FBTyxDQUFDRyxJQUFJLENBQUMsbUNBQW1DLENBQUM7RUFDdkQsTUFBTXZFLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQU8sQ0FBQyxDQUFDLENBQUNiLEtBQUssQ0FBQyxDQUFDO0VBQ3hELE1BQU1zRCxPQUFPLEdBQUd4RSxJQUFJLENBQUM0QixVQUFVLENBQUMsd0JBQXdCLENBQUM7RUFDekQsTUFBTTVELE1BQU0sQ0FBQ3dHLE9BQU8sQ0FBQyxDQUFDdkMsYUFBYSxDQUFDLG1DQUFtQyxDQUFDO0VBQ3hFLE1BQU1qRSxNQUFNLENBQUN3RyxPQUFPLENBQUMsQ0FBQ3ZDLGFBQWEsQ0FBQyxnREFBZ0QsQ0FBQztFQUNyRixNQUFNakIsV0FBVyxDQUFDaEIsSUFBSSxDQUFDOztFQUV2QjtFQUNBLE1BQU1ZLFFBQVEsQ0FBQ1osSUFBSSxFQUFFLEVBQUUsQ0FBQyxFQUFDO0VBQ3pCLE1BQU1ELFNBQVMsQ0FBQ0MsSUFBSSxFQUFFLENBQUMsRUFBRSxDQUFDLEVBQUUsQ0FBQztFQUM3QixNQUFNaEMsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDaUIsT0FBTyxDQUFDLGVBQWUsQ0FBQyxDQUFDLENBQUNnQixhQUFhLENBQUMsZ0JBQWdCLEVBQUU7SUFBRVgsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQy9GLE1BQU10QixJQUFJLENBQUNvQyxRQUFRLENBQUNDLEtBQUssQ0FBQyxNQUFNLENBQUM7RUFDakMsTUFBTXJFLE1BQU0sQ0FBQ2dDLElBQUksQ0FBQ2lCLE9BQU8sQ0FBQyxhQUFhLENBQUMsQ0FBQyxDQUFDZ0IsYUFBYSxDQUFDLGVBQWUsRUFBRTtJQUFFWCxPQUFPLEVBQUU7RUFBTSxDQUFDLENBQUM7RUFDNUYsTUFBTXRCLElBQUksQ0FBQzhCLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQW1CLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUNwRSxNQUFNbEQsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDaUIsT0FBTyxDQUFDLG1CQUFtQixDQUFDLENBQUMsQ0FBQ3dELFdBQVcsQ0FBQyxDQUFDLEVBQUU7SUFBRW5ELE9BQU8sRUFBRTtFQUFNLENBQUMsQ0FBQztFQUNsRixNQUFNdEIsSUFBSSxDQUFDMEUsY0FBYyxDQUFDLElBQUksQ0FBQztFQUMvQixNQUFNMUQsV0FBVyxDQUFDaEIsSUFBSSxDQUFDOztFQUV2QjtFQUNBO0VBQ0E7RUFDQTtFQUNBO0VBQ0EsTUFBTTJFLFNBQVMsR0FBR3ZHLFNBQVMsQ0FBQ3dHLFNBQVMsQ0FBQ0MsR0FBRyxJQUFJQSxHQUFHLENBQUNDLEVBQUUsS0FBSyxNQUFNLENBQUM7RUFDL0QsTUFBTTlHLE1BQU0sQ0FBQ3VFLElBQUksQ0FBQyxZQUFZdkMsSUFBSSxDQUFDRyxRQUFRLENBQUMsTUFBTzRFLEdBQVcsSUFBSztJQUFBLElBQUFDLGVBQUEsRUFBQUMsZ0JBQUEsRUFBQUMsWUFBQSxFQUFBQyxxQkFBQSxFQUFBQyxzQkFBQTtJQUNqRSxNQUFNQyxHQUFHLEdBQUc5RSxVQUdYO0lBQ0QsTUFBTStFLEdBQUcsSUFBQU4sZUFBQSxHQUFHSyxHQUFHLENBQUNFLFVBQVUsY0FBQVAsZUFBQSxnQkFBQUEsZUFBQSxHQUFkQSxlQUFBLENBQWdCUSxlQUFlLENBQUMsV0FBVyxDQUFDLGNBQUFSLGVBQUEsdUJBQTVDQSxlQUFBLENBQThDUyxRQUFRLENBQUNWLEdBQUcsQ0FBQztJQUN2RSxJQUFJLENBQUNPLEdBQUcsRUFBRSxPQUFPLFFBQVE7SUFDekI7SUFDQTtJQUNBO0lBQ0EsTUFBTUksR0FBRyxJQUFBVCxnQkFBQSxHQUFHSSxHQUFHLENBQUNFLFVBQVUsY0FBQU4sZ0JBQUEsdUJBQWRBLGdCQUFBLENBQWdCTyxlQUFlLENBQUMsWUFBWSxDQUFDO0lBQ3pELE1BQU1HLElBQUksR0FBR0QsR0FBRyxHQUNaeEcsSUFBSSxDQUFDMEcsS0FBSyxDQUFDTixHQUFHLENBQUM3RSxRQUFRLENBQUNQLENBQUMsR0FBR3dGLEdBQUcsQ0FBQ2pGLFFBQVEsQ0FBQ1AsQ0FBQyxFQUFFb0YsR0FBRyxDQUFDN0UsUUFBUSxDQUFDUixDQUFDLEdBQUd5RixHQUFHLENBQUNqRixRQUFRLENBQUNSLENBQUMsQ0FBQyxHQUM1RWYsSUFBSSxDQUFDMkcsRUFBRTtJQUNYLE1BQU1DLE9BQU8sR0FBS3ZGLFVBQVUsQ0FBU3dGLGFBQWEsR0FBRyxFQUFBYixZQUFBLEdBQUUzRSxVQUFVLENBQVN3RixhQUFhLGNBQUFiLFlBQUEsY0FBQUEsWUFBQSxHQUFJLENBQUMsSUFBSSxDQUFFO0lBQ2xHLE1BQU1jLEtBQUssR0FBR0wsSUFBSSxHQUFHLENBQUMsQ0FBQyxFQUFFekcsSUFBSSxDQUFDMkcsRUFBRSxHQUFHLENBQUMsRUFBRSxDQUFDM0csSUFBSSxDQUFDMkcsRUFBRSxHQUFHLENBQUMsRUFBRTNHLElBQUksQ0FBQzJHLEVBQUUsQ0FBQyxDQUFDQyxPQUFPLEdBQUcsQ0FBQyxDQUFDO0lBQ3pFVCxHQUFHLENBQUM3RSxXQUFXLENBQUNDLFFBQVEsQ0FBQ0MsR0FBRyxDQUFDNEUsR0FBRyxDQUFDN0UsUUFBUSxDQUFDUixDQUFDLEdBQUdmLElBQUksQ0FBQytHLEdBQUcsQ0FBQ0QsS0FBSyxDQUFDLEdBQUcsR0FBRyxFQUFFLENBQUMsRUFBRVYsR0FBRyxDQUFDN0UsUUFBUSxDQUFDUCxDQUFDLEdBQUdoQixJQUFJLENBQUNnSCxHQUFHLENBQUNGLEtBQUssQ0FBQyxHQUFHLEdBQUcsQ0FBQztJQUMvR1gsR0FBRyxDQUFDN0UsV0FBVyxDQUFDRyxHQUFHLEdBQUcsQ0FBQztJQUN2QixNQUFNLElBQUl3RixPQUFPLENBQU9DLE9BQU8sSUFBSTtNQUNqQyxJQUFJQyxNQUFNLEdBQUcsQ0FBQztNQUNkLE1BQU1DLElBQUksR0FBR0EsQ0FBQSxLQUFPLEVBQUVELE1BQU0sSUFBSSxDQUFDLEdBQUdELE9BQU8sQ0FBQyxDQUFDLEdBQUdHLHFCQUFxQixDQUFDRCxJQUFJLENBQUU7TUFDNUVDLHFCQUFxQixDQUFDRCxJQUFJLENBQUM7SUFDN0IsQ0FBQyxDQUFDO0lBQ0YsUUFBQW5CLHFCQUFBLElBQUFDLHNCQUFBLEdBQU9vQixRQUFRLENBQUNDLGFBQWEsQ0FBQyxlQUFlLENBQUMsY0FBQXJCLHNCQUFBLHVCQUF2Q0Esc0JBQUEsQ0FBeUNzQixXQUFXLGNBQUF2QixxQkFBQSxjQUFBQSxxQkFBQSxHQUFJLElBQUk7RUFDckUsQ0FBQyxFQUFFUixTQUFTLENBQUMsRUFBRTtJQUFFckQsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDLENBQUMxQixJQUFJLENBQUMsa0JBQWtCLENBQUM7RUFDM0QsTUFBTUksSUFBSSxDQUFDb0MsUUFBUSxDQUFDQyxLQUFLLENBQUMsTUFBTSxDQUFDO0VBQ2pDLE1BQU1yRSxNQUFNLENBQUNnQyxJQUFJLENBQUNpQixPQUFPLENBQUMsb0JBQW9CLENBQUMsQ0FBQyxDQUFDZ0IsYUFBYSxDQUFDLE9BQU8sRUFBRTtJQUFFWCxPQUFPLEVBQUU7RUFBTSxDQUFDLENBQUM7O0VBRTNGO0VBQ0E7RUFDQSxNQUFNcUYsUUFBUSxHQUFHM0csSUFBSSxDQUFDaUIsT0FBTyxDQUFDLGVBQWUsQ0FBQztFQUM5QyxNQUFNakQsTUFBTSxDQUFDdUUsSUFBSSxDQUFDLFlBQVl2QyxJQUFJLENBQUNHLFFBQVEsQ0FBQyxZQUFZO0lBQUEsSUFBQXlHLGdCQUFBLEVBQUFDLFdBQUEsRUFBQUMsc0JBQUEsRUFBQUMsc0JBQUE7SUFDdEQsTUFBTTFCLEdBQUcsR0FBRzlFLFVBR1g7SUFDRCxNQUFNbUYsR0FBRyxJQUFBa0IsZ0JBQUEsR0FBR3ZCLEdBQUcsQ0FBQ0UsVUFBVSxjQUFBcUIsZ0JBQUEsdUJBQWRBLGdCQUFBLENBQWdCcEIsZUFBZSxDQUFDLFlBQVksQ0FBQztJQUN6RCxJQUFJLENBQUNFLEdBQUcsRUFBRSxPQUFPLFFBQVE7SUFDekIsTUFBTUksT0FBTyxHQUFLdkYsVUFBVSxDQUFTeUcsWUFBWSxHQUFHLEVBQUFILFdBQUEsR0FBRXRHLFVBQVUsQ0FBU3lHLFlBQVksY0FBQUgsV0FBQSxjQUFBQSxXQUFBLEdBQUksQ0FBQyxJQUFJLENBQUU7SUFDaEcsTUFBTWIsS0FBSyxHQUFJRixPQUFPLEdBQUcsQ0FBQyxJQUFLNUcsSUFBSSxDQUFDMkcsRUFBRSxHQUFHLENBQUMsQ0FBQztJQUMzQ1IsR0FBRyxDQUFDN0UsV0FBVyxDQUFDQyxRQUFRLENBQUNDLEdBQUcsQ0FBQ2dGLEdBQUcsQ0FBQ2pGLFFBQVEsQ0FBQ1IsQ0FBQyxHQUFHZixJQUFJLENBQUMrRyxHQUFHLENBQUNELEtBQUssQ0FBQyxHQUFHLEdBQUcsRUFBRSxDQUFDLEVBQUVOLEdBQUcsQ0FBQ2pGLFFBQVEsQ0FBQ1AsQ0FBQyxHQUFHaEIsSUFBSSxDQUFDZ0gsR0FBRyxDQUFDRixLQUFLLENBQUMsR0FBRyxHQUFHLENBQUM7SUFDL0dYLEdBQUcsQ0FBQzdFLFdBQVcsQ0FBQ0csR0FBRyxHQUFHLENBQUM7SUFDdkIsTUFBTSxJQUFJd0YsT0FBTyxDQUFPQyxPQUFPLElBQUk7TUFDakMsSUFBSUMsTUFBTSxHQUFHLENBQUM7TUFDZCxNQUFNQyxJQUFJLEdBQUdBLENBQUEsS0FBTyxFQUFFRCxNQUFNLElBQUksQ0FBQyxHQUFHRCxPQUFPLENBQUMsQ0FBQyxHQUFHRyxxQkFBcUIsQ0FBQ0QsSUFBSSxDQUFFO01BQzVFQyxxQkFBcUIsQ0FBQ0QsSUFBSSxDQUFDO0lBQzdCLENBQUMsQ0FBQztJQUNGLFFBQUFRLHNCQUFBLElBQUFDLHNCQUFBLEdBQU9QLFFBQVEsQ0FBQ0MsYUFBYSxDQUFDLGVBQWUsQ0FBQyxjQUFBTSxzQkFBQSx1QkFBdkNBLHNCQUFBLENBQXlDTCxXQUFXLGNBQUFJLHNCQUFBLGNBQUFBLHNCQUFBLEdBQUksSUFBSTtFQUNyRSxDQUFDLENBQUMsRUFBRTtJQUFFeEYsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDLENBQUMyRixTQUFTLENBQUMsZUFBZSxDQUFDO0VBQ2xELE1BQU1OLFFBQVEsQ0FBQ3pGLEtBQUssQ0FBQyxDQUFDO0VBQ3RCLE1BQU1sRCxNQUFNLENBQUMySSxRQUFRLENBQUMsQ0FBQzFFLGFBQWEsQ0FBQyxjQUFjLEVBQUU7SUFBRVgsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDO0VBQ3hFLE1BQU00RixNQUFNLEdBQUcsTUFBTWxILElBQUksQ0FBQ0csUUFBUSxDQUFDLE1BQU07SUFDdkMsTUFBTWdILENBQUMsR0FBSTVHLFVBQVUsQ0FBc0JDLFdBQVcsQ0FBQ0MsUUFBUTtJQUMvRCxPQUFPO01BQUVSLENBQUMsRUFBRWtILENBQUMsQ0FBQ2xILENBQUM7TUFBRUMsQ0FBQyxFQUFFaUgsQ0FBQyxDQUFDakg7SUFBRSxDQUFDO0VBQzNCLENBQUMsQ0FBQztFQUNGLE1BQU1GLElBQUksQ0FBQ29DLFFBQVEsQ0FBQ2dGLElBQUksQ0FBQyxNQUFNLENBQUM7RUFDaEMsTUFBTXBKLE1BQU0sQ0FBQ3VFLElBQUksQ0FBQyxZQUFZO0lBQzVCLE1BQU00RSxDQUFDLEdBQUcsTUFBTW5ILElBQUksQ0FBQ0csUUFBUSxDQUFDLE1BQU07TUFDbEMsTUFBTWtILEdBQUcsR0FBSTlHLFVBQVUsQ0FBc0JDLFdBQVcsQ0FBQ0MsUUFBUTtNQUNqRSxPQUFPO1FBQUVSLENBQUMsRUFBRW9ILEdBQUcsQ0FBQ3BILENBQUM7UUFBRUMsQ0FBQyxFQUFFbUgsR0FBRyxDQUFDbkg7TUFBRSxDQUFDO0lBQy9CLENBQUMsQ0FBQztJQUNGLE9BQU9oQixJQUFJLENBQUNvSSxLQUFLLENBQUNILENBQUMsQ0FBQ2xILENBQUMsR0FBR2lILE1BQU0sQ0FBQ2pILENBQUMsRUFBRWtILENBQUMsQ0FBQ2pILENBQUMsR0FBR2dILE1BQU0sQ0FBQ2hILENBQUMsQ0FBQztFQUNuRCxDQUFDLEVBQUU7SUFBRW9CLE9BQU8sRUFBRTtFQUFLLENBQUMsQ0FBQyxDQUFDeUIsZUFBZSxDQUFDLEdBQUcsQ0FBQztFQUMxQyxNQUFNL0MsSUFBSSxDQUFDb0MsUUFBUSxDQUFDbUYsRUFBRSxDQUFDLE1BQU0sQ0FBQztFQUM5QixNQUFNdkgsSUFBSSxDQUFDb0MsUUFBUSxDQUFDQyxLQUFLLENBQUMsTUFBTSxDQUFDO0VBQ2pDLE1BQU1yRSxNQUFNLENBQUMySSxRQUFRLENBQUMsQ0FBQ2EsR0FBRyxDQUFDdkYsYUFBYSxDQUFDLGNBQWMsRUFBRTtJQUFFWCxPQUFPLEVBQUU7RUFBTSxDQUFDLENBQUM7RUFDNUUsTUFBTXRELE1BQU0sQ0FBQ3VFLElBQUksQ0FBQyxZQUFZO0lBQUEsSUFBQWtGLHFCQUFBO0lBQzVCLE1BQU1uSSxHQUFHLEdBQUcsTUFBTVIsT0FBTyxDQUFDNEQsR0FBRyxDQUFDLEdBQUdyRSxPQUFPLHdDQUF3QyxFQUFFO01BQUVzRSxPQUFPLEVBQUVqRSxJQUFJLENBQUNDLEtBQUs7SUFBRSxDQUFDLENBQUM7SUFDM0csUUFBQThJLHFCQUFBLEdBQU8sQ0FBQyxNQUFNbkksR0FBRyxDQUFDTyxJQUFJLENBQUMsQ0FBQyxFQUFFNkgsT0FBTyxjQUFBRCxxQkFBQSx1QkFBMUJBLHFCQUFBLENBQTRCRSxNQUFNO0VBQzNDLENBQUMsRUFBRTtJQUFFckcsT0FBTyxFQUFFO0VBQU0sQ0FBQyxDQUFDLENBQUMxQixJQUFJLENBQUMsSUFBSSxDQUFDOztFQUVqQztFQUNBLE1BQU1nSSxHQUFHLEdBQUc1SCxJQUFJLENBQUM4QixTQUFTLENBQUMsWUFBWSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFtQixDQUFDLENBQUM7RUFDdEUsTUFBTTZGLEdBQUcsQ0FBQzlGLFNBQVMsQ0FBQyxRQUFRLEVBQUU7SUFBRUMsSUFBSSxFQUFFO0VBQU0sQ0FBQyxDQUFDLENBQUNiLEtBQUssQ0FBQyxDQUFDO0VBQ3RELE1BQU0yRyxHQUFHLEdBQUc3SCxJQUFJLENBQUNpQixPQUFPLENBQUMsaUJBQWlCLENBQUMsQ0FBQ2lDLE1BQU0sQ0FBQztJQUFFNEUsT0FBTyxFQUFFO0VBQXlCLENBQUMsQ0FBQztFQUN6RixNQUFNOUosTUFBTSxDQUFDNkosR0FBRyxDQUFDLENBQUNwRCxXQUFXLENBQUMsQ0FBQyxDQUFDO0VBQ2hDLE1BQU1vRCxHQUFHLENBQUMvRixTQUFTLENBQUMsUUFBUSxFQUFFO0lBQUVDLElBQUksRUFBRTtFQUFRLENBQUMsQ0FBQyxDQUFDYixLQUFLLENBQUMsQ0FBQztFQUN4RCxNQUFNbEQsTUFBTSxDQUFDZ0MsSUFBSSxDQUFDaUIsT0FBTyxDQUFDLG9CQUFvQixDQUFDLENBQUMsQ0FBQ2dCLGFBQWEsQ0FBQyxtQ0FBbUMsRUFBRTtJQUFFWCxPQUFPLEVBQUU7RUFBTSxDQUFDLENBQUM7RUFDdkgsTUFBTXRELE1BQU0sQ0FBQ3VFLElBQUksQ0FBQyxNQUFNdkMsSUFBSSxDQUFDRyxRQUFRLENBQ25DO0lBQUEsSUFBQTRILFNBQUE7SUFBQSxRQUFBQSxTQUFBLEdBQU94SCxVQUFVLENBQXNCeUgsVUFBVSxjQUFBRCxTQUFBLGNBQUFBLFNBQUEsR0FBSSxJQUFJO0VBQUEsQ0FDM0QsQ0FBQyxDQUFDLENBQUNuSSxJQUFJLENBQUMsd0JBQXdCLENBQUM7RUFFakM1QixNQUFNLENBQUN1RCxNQUFNLEVBQUVBLE1BQU0sQ0FBQzBHLElBQUksQ0FBQyxJQUFJLENBQUMsQ0FBQyxDQUFDQyxPQUFPLENBQUMsRUFBRSxDQUFDO0FBQy9DLENBQUMsQ0FBQyIsImlnbm9yZUxpc3QiOltdfQ==