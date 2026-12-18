// 2844a2cce079fd8a1c89163ad5188218c2b42bb4
var _process$env$E2E_GATE, _process$env$E2E_WYA;
import { fileURLToPath } from 'node:url';
import { test, expect } from '@playwright/test';
import { enterWorld, enterWorldWithPlan, openSignedIn } from './helpers';

/**
 * Wardrobe (current shell): every garment in the user's WYA wardrobe is
 * listed in the Wardrobe drawer, wearing one updates the shared avatar,
 * and complete looks can be saved/worn/deleted from the drawer's Saved
 * looks section (gateway /api/integrate/looks). The pre-redesign model
 * (select garment → compose with fabric scan + generated jewellery in
 * the old BatissePage workspace) was replaced by direct wear + save the
 * worn look, so composition legs assert the current equivalents and say
 * so where they differ. Needs live WYA (9002, spawned by global-setup),
 * BATISSE (9001), gateway and frontend.
 */
const GATEWAY = (_process$env$E2E_GATE = process.env.E2E_GATEWAY) !== null && _process$env$E2E_GATE !== void 0 ? _process$env$E2E_GATE : 'http://127.0.0.1:8001';
const WYA = (_process$env$E2E_WYA = process.env.E2E_WYA) !== null && _process$env$E2E_WYA !== void 0 ? _process$env$E2E_WYA : 'http://127.0.0.1:9002';
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url));
const email = `wardrobe-${Date.now()}@example.com`;
const password = 'correct-horse-1';
const GARMENTS = [{
  name: 'White Tee',
  category: 'Tops',
  color: 'White',
  fabric: 'cotton'
}, {
  name: 'Blue Jeans',
  category: 'Bottoms',
  color: 'Blue',
  fabric: 'denim'
}, {
  name: 'Black Blazer',
  category: 'Outerwear',
  color: 'Black',
  fabric: 'wool'
}, {
  name: 'Red Dress',
  category: 'Dresses',
  color: 'Red',
  fabric: 'silk'
}, {
  name: 'White Sneakers',
  category: 'Shoes',
  color: 'White',
  fabric: 'leather'
}, {
  name: 'Tan Tote',
  category: 'Bags',
  color: 'Tan',
  fabric: 'leather'
}];
const STUB_GARMENT = {
  item_id: 'wya-tee',
  name: 'White Tee',
  category: 'Tops',
  color: 'White',
  fabric: 'cotton',
  brand: 'ORVYNE',
  image_url: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
  wear_count: 2,
  price: 25,
  sustainability_score: 8
};
const advanceFrames = async (page, frames = 30) => {
  await page.evaluate(total => new Promise(resolve => {
    let remaining = total;
    const step = () => {
      remaining -= 1;
      if (remaining <= 0) resolve();else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }), frames);
};
async function registerUser(request) {
  const user = `look-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`;
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: {
      email: user,
      password,
      full_name: 'Look Tester'
    }
  });
  expect(res.status()).toBe(201);
  return String((await res.json()).access_token);
}

/**
 * Stubbed complete-looks API (in-memory list) + stubbed wardrobe browse,
 * then enter the world and open the Wardrobe drawer. Routes must be
 * registered before navigation so the panel's first load sees them.
 */
async function openWardrobeStubbed(page, token, options = {}) {
  const looks = [];
  await page.route('**/api/integrate/looks', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      success: true,
      looks
    })
  }));
  await page.route('**/api/integrate/looks/*', async route => {
    var _route$request$url$sp;
    const lookId = decodeURIComponent((_route$request$url$sp = route.request().url().split('/').pop()) !== null && _route$request$url$sp !== void 0 ? _route$request$url$sp : '');
    const index = looks.findIndex(look => look.look_id === lookId);
    if (index >= 0) looks.splice(index, 1);
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        success: true,
        look_id: lookId
      })
    });
  });
  await page.route('**/api/integrate/save-look', async route => {
    var _options$onSave, _body$name, _body$garment_type, _body$rating;
    const body = route.request().postDataJSON();
    (_options$onSave = options.onSave) === null || _options$onSave === void 0 || _options$onSave.call(options, body);
    looks.push({
      look_id: `look-${looks.length + 1}`,
      name: String((_body$name = body === null || body === void 0 ? void 0 : body.name) !== null && _body$name !== void 0 ? _body$name : 'Look'),
      garment_type: String((_body$garment_type = body === null || body === void 0 ? void 0 : body.garment_type) !== null && _body$garment_type !== void 0 ? _body$garment_type : 'outfit'),
      items: Array.isArray(body === null || body === void 0 ? void 0 : body.items) ? body.items : [],
      rating: (_body$rating = body === null || body === void 0 ? void 0 : body.rating) !== null && _body$rating !== void 0 ? _body$rating : null,
      created_at: new Date().toISOString(),
      version: 1
    });
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        success: true
      })
    });
  });
  // WardrobePanel loads via GET /api/wardrobe (fashionApi.loadWardrobe);
  // sub-paths (wear/edit/delete) pass through to the real gateway.
  await page.route('**/api/wardrobe', route => {
    if (new URL(route.request().url()).pathname === '/api/wardrobe') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [STUB_GARMENT]
        })
      });
    }
    return route.continue();
  });
  await openSignedIn(page, token);
  await enterWorld(page);
  await page.getByRole('button', {
    name: 'Wardrobe'
  }).click();
  const panel = page.getByRole('complementary', {
    name: 'Wardrobe'
  });
  await expect(panel).toBeVisible();
  return {
    panel,
    looks
  };
}
test.describe.configure({
  mode: 'serial',
  timeout: 120000
});
let page;
let token = '';
let wyaAvailable = false;
const pageErrors = [];
test.beforeAll(async ({
  browser,
  request
}) => {
  // One ORVYNE account; the gateway links WYA with the same credentials.
  const reg = await request.post(`${GATEWAY}/api/auth/register`, {
    data: {
      email,
      password,
      full_name: 'Wardrobe Tester'
    }
  });
  expect(reg.status()).toBe(201);
  const body = await reg.json();
  token = body.access_token;
  wyaAvailable = body.services.wya === 'linked';
  if (!wyaAvailable) return;

  // The user's garments live in WYA (same login).
  const wya = await (await request.post(`${WYA}/api/auth/login`, {
    data: {
      email,
      password
    }
  })).json();
  for (const g of GARMENTS) {
    const r = await request.post(`${WYA}/api/wardrobe`, {
      headers: {
        Authorization: `Bearer ${wya.access_token}`
      },
      form: g
    });
    expect(r.ok()).toBe(true);
  }
  page = await browser.newPage();
  page.on('pageerror', e => pageErrors.push(e.message));
  await page.addInitScript(t => localStorage.setItem('orvyne_token', t), token);
});
test.afterAll(async () => {
  var _page;
  await ((_page = page) === null || _page === void 0 ? void 0 : _page.close());
});
test('home from a floor plan, then every WYA garment is in the wardrobe', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running');
  await page.goto('/');
  await enterWorldWithPlan(page, PLAN);
  await page.getByRole('button', {
    name: 'Wardrobe'
  }).click();
  const panel = page.getByRole('complementary', {
    name: 'Wardrobe'
  });
  await expect(panel).toBeVisible({
    timeout: 30000
  });
  for (const g of GARMENTS) await expect(panel.getByText(g.name).first()).toBeVisible();
  await page.screenshot({
    path: 'test-results/wardrobe-orbit.png'
  });
});
test('walk up to the wardrobe and look at it', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running');
  await page.locator('canvas').first().hover();
  await advanceFrames(page);
  await page.screenshot({
    path: 'test-results/wardrobe-walk.png'
  });
});
test('picking a garment shows it worn with its fabric from WYA', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running');
  const panel = page.getByRole('complementary', {
    name: 'Wardrobe'
  });
  await panel.getByRole('button', {
    name: 'Wear Blue Jeans'
  }).click();
  await expect(panel.getByText('Blue Jeans').first()).toBeVisible();
  await expect(panel).toContainText('denim');
});
test('wardrobe survives a reload and follows the room the user assigns', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running');
  await page.reload();
  await enterWorld(page);
  await page.getByRole('button', {
    name: 'Wardrobe'
  }).click();
  await expect(page.getByRole('complementary', {
    name: 'Wardrobe'
  })).toContainText('White Tee', {
    timeout: 30000
  });
  await page.getByRole('button', {
    name: 'Home Build'
  }).click();
  await page.getByLabel(/Function for/).first().selectOption('wardrobe');
  await page.getByRole('button', {
    name: 'Save home'
  }).click();
  await expect.poll(async () => {
    const r = await page.request.get(`${GATEWAY}/api/integrate/room-assignments`, {
      headers: {
        Authorization: `Bearer ${token}`
      }
    });
    return Object.values((await r.json()).assignments);
  }, {
    timeout: 20000
  }).toContain('wardrobe');
  await page.screenshot({
    path: 'test-results/wardrobe-living.png'
  });
});
test('no uncaught page errors', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running');
  expect(pageErrors).toEqual([]);
});
test.describe('complete look save and restore', () => {
  test('saves, lists, and restores a garment-only look', async ({
    browser,
    request
  }) => {
    const token = await registerUser(request);
    const context = await browser.newContext();
    const page = await context.newPage();
    const {
      panel
    } = await openWardrobeStubbed(page, token);
    const saved = panel.getByLabel('Saved looks');
    await expect(saved).toContainText('No saved looks yet');
    await panel.getByRole('button', {
      name: 'Wear White Tee'
    }).click();
    await saved.getByLabel('Look name').fill('Garment only');
    await saved.getByRole('button', {
      name: 'Save current look'
    }).click();
    const look = saved.getByRole('group', {
      name: 'Saved look Garment only'
    });
    await expect(look).toBeVisible();
    await expect(look).toContainText('Garment: White Tee');
    await look.getByRole('button', {
      name: 'Wear the Garment only look'
    }).click();
    await expect.poll(async () => {
      var _body$items;
      const res = await request.get(`${GATEWAY}/api/identity/outfit`, {
        headers: {
          Authorization: `Bearer ${token}`
        }
      });
      const body = await res.json();
      return ((_body$items = body.items) !== null && _body$items !== void 0 ? _body$items : []).some(item => item.item_id === 'wya-tee');
    }, {
      timeout: 15000
    }).toBe(true);
    await context.close();
  });
  test('deletes a saved look and keeps the list in sync', async ({
    browser,
    request
  }) => {
    const token = await registerUser(request);
    const context = await browser.newContext();
    const page = await context.newPage();
    const {
      panel
    } = await openWardrobeStubbed(page, token);
    const saved = panel.getByLabel('Saved looks');
    await panel.getByRole('button', {
      name: 'Wear White Tee'
    }).click();
    await saved.getByLabel('Look name').fill('Disposable look');
    await saved.getByRole('button', {
      name: 'Save current look'
    }).click();
    const look = saved.getByRole('group', {
      name: 'Saved look Disposable look'
    });
    await expect(look).toBeVisible();
    await look.getByRole('button', {
      name: 'Delete look Disposable look'
    }).click();
    await expect(look).toHaveCount(0);
    await expect(saved).toContainText('No saved looks yet');
    await context.close();
  });
  test('save controls stay disabled until a garment is worn', async ({
    browser,
    request
  }) => {
    const token = await registerUser(request);
    const context = await browser.newContext();
    const page = await context.newPage();
    const {
      panel
    } = await openWardrobeStubbed(page, token);
    const saved = panel.getByLabel('Saved looks');
    await expect(saved.getByLabel('Look name')).toBeDisabled();
    await expect(saved.getByRole('button', {
      name: 'Save current look'
    })).toBeDisabled();
    await expect(saved).toContainText('Select a garment to save a look.');
    await context.close();
  });
  test('lists the saved look again after a page reload', async ({
    browser,
    request
  }) => {
    const token = await registerUser(request);
    const context = await browser.newContext();
    const page = await context.newPage();
    const {
      panel,
      looks
    } = await openWardrobeStubbed(page, token);
    await panel.getByRole('button', {
      name: 'Wear White Tee'
    }).click();
    const saved = panel.getByLabel('Saved looks');
    await saved.getByLabel('Look name').fill('Reload look');
    await saved.getByRole('button', {
      name: 'Save current look'
    }).click();
    await expect(saved.getByRole('group', {
      name: 'Saved look Reload look'
    })).toBeVisible();
    await page.reload();
    await enterWorld(page);
    await page.getByRole('button', {
      name: 'Wardrobe'
    }).click();
    await expect(page.getByRole('complementary', {
      name: 'Wardrobe'
    })).toContainText('White Tee', {
      timeout: 15000
    });
    await expect(page.getByLabel('Saved looks')).toContainText('Reload look');
    expect(looks).toHaveLength(1);
    // Current save contract: worn pieces persist as avatar_outfit items
    // (the pre-redesign composer wrote wya_garment/fabric_scan kinds).
    expect(looks[0].items.map(item => item.kind)).toEqual(['avatar_outfit']);
    await context.close();
  });
  test('saves optional components and never stores a raw GLB', async ({
    browser,
    request
  }) => {
    var _savedBody;
    const token = await registerUser(request);
    // Seed a worn look with a jewellery piece via the identity outfit API:
    // the current save flow persists the worn look as-is.
    const seeded = await request.put(`${GATEWAY}/api/identity/outfit`, {
      headers: {
        Authorization: `Bearer ${token}`
      },
      data: {
        items: [{
          slot: 'top',
          source: 'wya',
          item_id: 'tee',
          name: 'White Tee',
          category: 'Tops',
          color: '#ffffff',
          fabric: 'cotton',
          metadata: {}
        }, {
          slot: 'ring',
          source: 'velaris',
          item_id: 'velaris:ring:gold:diamond:round',
          name: 'diamond ring',
          category: 'ring',
          color: '#e8eef2',
          metadata: {
            metal: 'gold',
            gemstone: 'diamond'
          }
        }]
      }
    });
    expect(seeded.ok()).toBe(true);
    const context = await browser.newContext();
    const page = await context.newPage();
    let savedBody = null;
    const {
      panel
    } = await openWardrobeStubbed(page, token, {
      onSave: body => {
        savedBody = body;
      }
    });
    const saved = panel.getByLabel('Saved looks');
    await saved.getByLabel('Look name').fill('Full look');
    await saved.getByRole('button', {
      name: 'Save current look'
    }).click();
    const look = saved.getByRole('group', {
      name: 'Saved look Full look'
    });
    await expect(look).toBeVisible();
    await expect(look).toContainText('Garment: White Tee');
    expect((_savedBody = savedBody) === null || _savedBody === void 0 || (_savedBody = _savedBody.items) === null || _savedBody === void 0 ? void 0 : _savedBody.map(item => item.slot)).toEqual(expect.arrayContaining(['top', 'ring']));
    expect(JSON.stringify(savedBody)).not.toContain('data:model/');
    await context.close();
  });
  test('reports failed mesh generation honestly', async ({
    browser,
    request
  }) => {
    const token = await registerUser(request);
    const context = await browser.newContext();
    const page = await context.newPage();
    await openWardrobeStubbed(page, token);
    await page.route('**/api/velaris/mesh', route => route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({
        detail: 'VELARIS unavailable'
      })
    }));
    await page.getByRole('button', {
      name: 'Jewellery'
    }).click();
    const panel = page.getByRole('complementary', {
      name: 'Jewellery boutique'
    });
    await expect(panel).toBeVisible();
    await panel.getByRole('button', {
      name: 'Generate 3D piece'
    }).click();
    await expect(panel.getByRole('alert')).toContainText('VELARIS unavailable');
    await context.close();
  });
});
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJmaWxlVVJMVG9QYXRoIiwidGVzdCIsImV4cGVjdCIsImVudGVyV29ybGQiLCJlbnRlcldvcmxkV2l0aFBsYW4iLCJvcGVuU2lnbmVkSW4iLCJHQVRFV0FZIiwiX3Byb2Nlc3MkZW52JEUyRV9HQVRFIiwicHJvY2VzcyIsImVudiIsIkUyRV9HQVRFV0FZIiwiV1lBIiwiX3Byb2Nlc3MkZW52JEUyRV9XWUEiLCJFMkVfV1lBIiwiUExBTiIsIlVSTCIsImltcG9ydCIsIm1ldGEiLCJ1cmwiLCJlbWFpbCIsIkRhdGUiLCJub3ciLCJwYXNzd29yZCIsIkdBUk1FTlRTIiwibmFtZSIsImNhdGVnb3J5IiwiY29sb3IiLCJmYWJyaWMiLCJTVFVCX0dBUk1FTlQiLCJpdGVtX2lkIiwiYnJhbmQiLCJpbWFnZV91cmwiLCJ3ZWFyX2NvdW50IiwicHJpY2UiLCJzdXN0YWluYWJpbGl0eV9zY29yZSIsImFkdmFuY2VGcmFtZXMiLCJwYWdlIiwiZnJhbWVzIiwiZXZhbHVhdGUiLCJ0b3RhbCIsIlByb21pc2UiLCJyZXNvbHZlIiwicmVtYWluaW5nIiwic3RlcCIsInJlcXVlc3RBbmltYXRpb25GcmFtZSIsInJlZ2lzdGVyVXNlciIsInJlcXVlc3QiLCJ1c2VyIiwiTWF0aCIsInJhbmRvbSIsInRvU3RyaW5nIiwic2xpY2UiLCJyZXMiLCJwb3N0IiwiZGF0YSIsImZ1bGxfbmFtZSIsInN0YXR1cyIsInRvQmUiLCJTdHJpbmciLCJqc29uIiwiYWNjZXNzX3Rva2VuIiwib3BlbldhcmRyb2JlU3R1YmJlZCIsInRva2VuIiwib3B0aW9ucyIsImxvb2tzIiwicm91dGUiLCJmdWxmaWxsIiwiY29udGVudFR5cGUiLCJib2R5IiwiSlNPTiIsInN0cmluZ2lmeSIsInN1Y2Nlc3MiLCJfcm91dGUkcmVxdWVzdCR1cmwkc3AiLCJsb29rSWQiLCJkZWNvZGVVUklDb21wb25lbnQiLCJzcGxpdCIsInBvcCIsImluZGV4IiwiZmluZEluZGV4IiwibG9vayIsImxvb2tfaWQiLCJzcGxpY2UiLCJfb3B0aW9ucyRvblNhdmUiLCJfYm9keSRuYW1lIiwiX2JvZHkkZ2FybWVudF90eXBlIiwiX2JvZHkkcmF0aW5nIiwicG9zdERhdGFKU09OIiwib25TYXZlIiwiY2FsbCIsInB1c2giLCJsZW5ndGgiLCJnYXJtZW50X3R5cGUiLCJpdGVtcyIsIkFycmF5IiwiaXNBcnJheSIsInJhdGluZyIsImNyZWF0ZWRfYXQiLCJ0b0lTT1N0cmluZyIsInZlcnNpb24iLCJwYXRobmFtZSIsImNvbnRpbnVlIiwiZ2V0QnlSb2xlIiwiY2xpY2siLCJwYW5lbCIsInRvQmVWaXNpYmxlIiwiZGVzY3JpYmUiLCJjb25maWd1cmUiLCJtb2RlIiwidGltZW91dCIsInd5YUF2YWlsYWJsZSIsInBhZ2VFcnJvcnMiLCJiZWZvcmVBbGwiLCJicm93c2VyIiwicmVnIiwic2VydmljZXMiLCJ3eWEiLCJnIiwiciIsImhlYWRlcnMiLCJBdXRob3JpemF0aW9uIiwiZm9ybSIsIm9rIiwibmV3UGFnZSIsIm9uIiwiZSIsIm1lc3NhZ2UiLCJhZGRJbml0U2NyaXB0IiwidCIsImxvY2FsU3RvcmFnZSIsInNldEl0ZW0iLCJhZnRlckFsbCIsIl9wYWdlIiwiY2xvc2UiLCJza2lwIiwiZ290byIsImdldEJ5VGV4dCIsImZpcnN0Iiwic2NyZWVuc2hvdCIsInBhdGgiLCJsb2NhdG9yIiwiaG92ZXIiLCJ0b0NvbnRhaW5UZXh0IiwicmVsb2FkIiwiZ2V0QnlMYWJlbCIsInNlbGVjdE9wdGlvbiIsInBvbGwiLCJnZXQiLCJPYmplY3QiLCJ2YWx1ZXMiLCJhc3NpZ25tZW50cyIsInRvQ29udGFpbiIsInRvRXF1YWwiLCJjb250ZXh0IiwibmV3Q29udGV4dCIsInNhdmVkIiwiZmlsbCIsIl9ib2R5JGl0ZW1zIiwic29tZSIsIml0ZW0iLCJ0b0hhdmVDb3VudCIsInRvQmVEaXNhYmxlZCIsInRvSGF2ZUxlbmd0aCIsIm1hcCIsImtpbmQiLCJfc2F2ZWRCb2R5Iiwic2VlZGVkIiwicHV0Iiwic2xvdCIsInNvdXJjZSIsIm1ldGFkYXRhIiwibWV0YWwiLCJnZW1zdG9uZSIsInNhdmVkQm9keSIsImFycmF5Q29udGFpbmluZyIsIm5vdCIsImRldGFpbCJdLCJzb3VyY2VzIjpbIndhcmRyb2JlLWhhbmdlcnMuc3BlYy50cyJdLCJzb3VyY2VzQ29udGVudCI6WyJpbXBvcnQgeyBmaWxlVVJMVG9QYXRoIH0gZnJvbSAnbm9kZTp1cmwnXG5pbXBvcnQgeyB0ZXN0LCBleHBlY3QsIHR5cGUgQVBJUmVxdWVzdENvbnRleHQsIHR5cGUgUGFnZSB9IGZyb20gJ0BwbGF5d3JpZ2h0L3Rlc3QnXG5pbXBvcnQgeyBlbnRlcldvcmxkLCBlbnRlcldvcmxkV2l0aFBsYW4sIG9wZW5TaWduZWRJbiB9IGZyb20gJy4vaGVscGVycydcblxuLyoqXG4gKiBXYXJkcm9iZSAoY3VycmVudCBzaGVsbCk6IGV2ZXJ5IGdhcm1lbnQgaW4gdGhlIHVzZXIncyBXWUEgd2FyZHJvYmUgaXNcbiAqIGxpc3RlZCBpbiB0aGUgV2FyZHJvYmUgZHJhd2VyLCB3ZWFyaW5nIG9uZSB1cGRhdGVzIHRoZSBzaGFyZWQgYXZhdGFyLFxuICogYW5kIGNvbXBsZXRlIGxvb2tzIGNhbiBiZSBzYXZlZC93b3JuL2RlbGV0ZWQgZnJvbSB0aGUgZHJhd2VyJ3MgU2F2ZWRcbiAqIGxvb2tzIHNlY3Rpb24gKGdhdGV3YXkgL2FwaS9pbnRlZ3JhdGUvbG9va3MpLiBUaGUgcHJlLXJlZGVzaWduIG1vZGVsXG4gKiAoc2VsZWN0IGdhcm1lbnQg4oaSIGNvbXBvc2Ugd2l0aCBmYWJyaWMgc2NhbiArIGdlbmVyYXRlZCBqZXdlbGxlcnkgaW5cbiAqIHRoZSBvbGQgQmF0aXNzZVBhZ2Ugd29ya3NwYWNlKSB3YXMgcmVwbGFjZWQgYnkgZGlyZWN0IHdlYXIgKyBzYXZlIHRoZVxuICogd29ybiBsb29rLCBzbyBjb21wb3NpdGlvbiBsZWdzIGFzc2VydCB0aGUgY3VycmVudCBlcXVpdmFsZW50cyBhbmQgc2F5XG4gKiBzbyB3aGVyZSB0aGV5IGRpZmZlci4gTmVlZHMgbGl2ZSBXWUEgKDkwMDIsIHNwYXduZWQgYnkgZ2xvYmFsLXNldHVwKSxcbiAqIEJBVElTU0UgKDkwMDEpLCBnYXRld2F5IGFuZCBmcm9udGVuZC5cbiAqL1xuY29uc3QgR0FURVdBWSA9IHByb2Nlc3MuZW52LkUyRV9HQVRFV0FZID8/ICdodHRwOi8vMTI3LjAuMC4xOjgwMDEnXG5jb25zdCBXWUEgPSBwcm9jZXNzLmVudi5FMkVfV1lBID8/ICdodHRwOi8vMTI3LjAuMC4xOjkwMDInXG5jb25zdCBQTEFOID0gZmlsZVVSTFRvUGF0aChuZXcgVVJMKCcuL2ZpeHR1cmVzL3BsYW4ucG5nJywgaW1wb3J0Lm1ldGEudXJsKSlcbmNvbnN0IGVtYWlsID0gYHdhcmRyb2JlLSR7RGF0ZS5ub3coKX1AZXhhbXBsZS5jb21gXG5jb25zdCBwYXNzd29yZCA9ICdjb3JyZWN0LWhvcnNlLTEnXG5cbmNvbnN0IEdBUk1FTlRTID0gW1xuICB7IG5hbWU6ICdXaGl0ZSBUZWUnLCBjYXRlZ29yeTogJ1RvcHMnLCBjb2xvcjogJ1doaXRlJywgZmFicmljOiAnY290dG9uJyB9LFxuICB7IG5hbWU6ICdCbHVlIEplYW5zJywgY2F0ZWdvcnk6ICdCb3R0b21zJywgY29sb3I6ICdCbHVlJywgZmFicmljOiAnZGVuaW0nIH0sXG4gIHsgbmFtZTogJ0JsYWNrIEJsYXplcicsIGNhdGVnb3J5OiAnT3V0ZXJ3ZWFyJywgY29sb3I6ICdCbGFjaycsIGZhYnJpYzogJ3dvb2wnIH0sXG4gIHsgbmFtZTogJ1JlZCBEcmVzcycsIGNhdGVnb3J5OiAnRHJlc3NlcycsIGNvbG9yOiAnUmVkJywgZmFicmljOiAnc2lsaycgfSxcbiAgeyBuYW1lOiAnV2hpdGUgU25lYWtlcnMnLCBjYXRlZ29yeTogJ1Nob2VzJywgY29sb3I6ICdXaGl0ZScsIGZhYnJpYzogJ2xlYXRoZXInIH0sXG4gIHsgbmFtZTogJ1RhbiBUb3RlJywgY2F0ZWdvcnk6ICdCYWdzJywgY29sb3I6ICdUYW4nLCBmYWJyaWM6ICdsZWF0aGVyJyB9LFxuXVxuXG5jb25zdCBTVFVCX0dBUk1FTlQgPSB7XG4gIGl0ZW1faWQ6ICd3eWEtdGVlJywgbmFtZTogJ1doaXRlIFRlZScsIGNhdGVnb3J5OiAnVG9wcycsIGNvbG9yOiAnV2hpdGUnLCBmYWJyaWM6ICdjb3R0b24nLFxuICBicmFuZDogJ09SVllORScsIGltYWdlX3VybDogJ2RhdGE6aW1hZ2UvZ2lmO2Jhc2U2NCxSMGxHT0RsaEFRQUJBQUFBQUN3PScsIHdlYXJfY291bnQ6IDIsXG4gIHByaWNlOiAyNSwgc3VzdGFpbmFiaWxpdHlfc2NvcmU6IDgsXG59XG5jb25zdCBhZHZhbmNlRnJhbWVzID0gYXN5bmMgKHBhZ2U6IFBhZ2UsIGZyYW1lcyA9IDMwKSA9PiB7XG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKHRvdGFsKSA9PiBuZXcgUHJvbWlzZTx2b2lkPigocmVzb2x2ZSkgPT4ge1xuICAgIGxldCByZW1haW5pbmcgPSB0b3RhbFxuICAgIGNvbnN0IHN0ZXAgPSAoKSA9PiB7XG4gICAgICByZW1haW5pbmcgLT0gMVxuICAgICAgaWYgKHJlbWFpbmluZyA8PSAwKSByZXNvbHZlKClcbiAgICAgIGVsc2UgcmVxdWVzdEFuaW1hdGlvbkZyYW1lKHN0ZXApXG4gICAgfVxuICAgIHJlcXVlc3RBbmltYXRpb25GcmFtZShzdGVwKVxuICB9KSwgZnJhbWVzKVxufVxuXG5hc3luYyBmdW5jdGlvbiByZWdpc3RlclVzZXIocmVxdWVzdDogQVBJUmVxdWVzdENvbnRleHQpIHtcbiAgY29uc3QgdXNlciA9IGBsb29rLSR7RGF0ZS5ub3coKX0tJHtNYXRoLnJhbmRvbSgpLnRvU3RyaW5nKDM2KS5zbGljZSgyKX1AZXhhbXBsZS5jb21gXG4gIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QucG9zdChgJHtHQVRFV0FZfS9hcGkvYXV0aC9yZWdpc3RlcmAsIHtcbiAgICBkYXRhOiB7IGVtYWlsOiB1c2VyLCBwYXNzd29yZCwgZnVsbF9uYW1lOiAnTG9vayBUZXN0ZXInIH0sXG4gIH0pXG4gIGV4cGVjdChyZXMuc3RhdHVzKCkpLnRvQmUoMjAxKVxuICByZXR1cm4gU3RyaW5nKChhd2FpdCByZXMuanNvbigpKS5hY2Nlc3NfdG9rZW4pXG59XG5cbi8qKlxuICogU3R1YmJlZCBjb21wbGV0ZS1sb29rcyBBUEkgKGluLW1lbW9yeSBsaXN0KSArIHN0dWJiZWQgd2FyZHJvYmUgYnJvd3NlLFxuICogdGhlbiBlbnRlciB0aGUgd29ybGQgYW5kIG9wZW4gdGhlIFdhcmRyb2JlIGRyYXdlci4gUm91dGVzIG11c3QgYmVcbiAqIHJlZ2lzdGVyZWQgYmVmb3JlIG5hdmlnYXRpb24gc28gdGhlIHBhbmVsJ3MgZmlyc3QgbG9hZCBzZWVzIHRoZW0uXG4gKi9cbmFzeW5jIGZ1bmN0aW9uIG9wZW5XYXJkcm9iZVN0dWJiZWQoXG4gIHBhZ2U6IFBhZ2UsXG4gIHRva2VuOiBzdHJpbmcsXG4gIG9wdGlvbnM6IHsgb25TYXZlPzogKGJvZHk6IGFueSkgPT4gdm9pZCB9ID0ge30sXG4pIHtcbiAgY29uc3QgbG9va3M6IGFueVtdID0gW11cbiAgYXdhaXQgcGFnZS5yb3V0ZSgnKiovYXBpL2ludGVncmF0ZS9sb29rcycsIHJvdXRlID0+IHJvdXRlLmZ1bGZpbGwoe1xuICAgIHN0YXR1czogMjAwLCBjb250ZW50VHlwZTogJ2FwcGxpY2F0aW9uL2pzb24nLCBib2R5OiBKU09OLnN0cmluZ2lmeSh7IHN1Y2Nlc3M6IHRydWUsIGxvb2tzIH0pLFxuICB9KSlcbiAgYXdhaXQgcGFnZS5yb3V0ZSgnKiovYXBpL2ludGVncmF0ZS9sb29rcy8qJywgYXN5bmMgcm91dGUgPT4ge1xuICAgIGNvbnN0IGxvb2tJZCA9IGRlY29kZVVSSUNvbXBvbmVudChyb3V0ZS5yZXF1ZXN0KCkudXJsKCkuc3BsaXQoJy8nKS5wb3AoKSA/PyAnJylcbiAgICBjb25zdCBpbmRleCA9IGxvb2tzLmZpbmRJbmRleChsb29rID0+IGxvb2subG9va19pZCA9PT0gbG9va0lkKVxuICAgIGlmIChpbmRleCA+PSAwKSBsb29rcy5zcGxpY2UoaW5kZXgsIDEpXG4gICAgYXdhaXQgcm91dGUuZnVsZmlsbCh7XG4gICAgICBzdGF0dXM6IDIwMCwgY29udGVudFR5cGU6ICdhcHBsaWNhdGlvbi9qc29uJywgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBzdWNjZXNzOiB0cnVlLCBsb29rX2lkOiBsb29rSWQgfSksXG4gICAgfSlcbiAgfSlcbiAgYXdhaXQgcGFnZS5yb3V0ZSgnKiovYXBpL2ludGVncmF0ZS9zYXZlLWxvb2snLCBhc3luYyByb3V0ZSA9PiB7XG4gICAgY29uc3QgYm9keSA9IHJvdXRlLnJlcXVlc3QoKS5wb3N0RGF0YUpTT04oKVxuICAgIG9wdGlvbnMub25TYXZlPy4oYm9keSlcbiAgICBsb29rcy5wdXNoKHtcbiAgICAgIGxvb2tfaWQ6IGBsb29rLSR7bG9va3MubGVuZ3RoICsgMX1gLFxuICAgICAgbmFtZTogU3RyaW5nKGJvZHk/Lm5hbWUgPz8gJ0xvb2snKSxcbiAgICAgIGdhcm1lbnRfdHlwZTogU3RyaW5nKGJvZHk/Lmdhcm1lbnRfdHlwZSA/PyAnb3V0Zml0JyksXG4gICAgICBpdGVtczogQXJyYXkuaXNBcnJheShib2R5Py5pdGVtcykgPyBib2R5Lml0ZW1zIDogW10sXG4gICAgICByYXRpbmc6IGJvZHk/LnJhdGluZyA/PyBudWxsLFxuICAgICAgY3JlYXRlZF9hdDogbmV3IERhdGUoKS50b0lTT1N0cmluZygpLFxuICAgICAgdmVyc2lvbjogMSxcbiAgICB9KVxuICAgIGF3YWl0IHJvdXRlLmZ1bGZpbGwoe1xuICAgICAgc3RhdHVzOiAyMDAsIGNvbnRlbnRUeXBlOiAnYXBwbGljYXRpb24vanNvbicsIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgc3VjY2VzczogdHJ1ZSB9KSxcbiAgICB9KVxuICB9KVxuICAvLyBXYXJkcm9iZVBhbmVsIGxvYWRzIHZpYSBHRVQgL2FwaS93YXJkcm9iZSAoZmFzaGlvbkFwaS5sb2FkV2FyZHJvYmUpO1xuICAvLyBzdWItcGF0aHMgKHdlYXIvZWRpdC9kZWxldGUpIHBhc3MgdGhyb3VnaCB0byB0aGUgcmVhbCBnYXRld2F5LlxuICBhd2FpdCBwYWdlLnJvdXRlKCcqKi9hcGkvd2FyZHJvYmUnLCByb3V0ZSA9PiB7XG4gICAgaWYgKG5ldyBVUkwocm91dGUucmVxdWVzdCgpLnVybCgpKS5wYXRobmFtZSA9PT0gJy9hcGkvd2FyZHJvYmUnKSB7XG4gICAgICByZXR1cm4gcm91dGUuZnVsZmlsbCh7XG4gICAgICAgIHN0YXR1czogMjAwLCBjb250ZW50VHlwZTogJ2FwcGxpY2F0aW9uL2pzb24nLCBib2R5OiBKU09OLnN0cmluZ2lmeSh7IGl0ZW1zOiBbU1RVQl9HQVJNRU5UXSB9KSxcbiAgICAgIH0pXG4gICAgfVxuICAgIHJldHVybiByb3V0ZS5jb250aW51ZSgpXG4gIH0pXG4gIGF3YWl0IG9wZW5TaWduZWRJbihwYWdlLCB0b2tlbilcbiAgYXdhaXQgZW50ZXJXb3JsZChwYWdlKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pLmNsaWNrKClcbiAgY29uc3QgcGFuZWwgPSBwYWdlLmdldEJ5Um9sZSgnY29tcGxlbWVudGFyeScsIHsgbmFtZTogJ1dhcmRyb2JlJyB9KVxuICBhd2FpdCBleHBlY3QocGFuZWwpLnRvQmVWaXNpYmxlKClcbiAgcmV0dXJuIHsgcGFuZWwsIGxvb2tzIH1cbn1cblxudGVzdC5kZXNjcmliZS5jb25maWd1cmUoeyBtb2RlOiAnc2VyaWFsJywgdGltZW91dDogMTIwXzAwMCB9KVxuXG5sZXQgcGFnZTogUGFnZVxubGV0IHRva2VuID0gJydcbmxldCB3eWFBdmFpbGFibGUgPSBmYWxzZVxuY29uc3QgcGFnZUVycm9yczogc3RyaW5nW10gPSBbXVxuXG50ZXN0LmJlZm9yZUFsbChhc3luYyAoeyBicm93c2VyLCByZXF1ZXN0IH0pID0+IHtcbiAgLy8gT25lIE9SVllORSBhY2NvdW50OyB0aGUgZ2F0ZXdheSBsaW5rcyBXWUEgd2l0aCB0aGUgc2FtZSBjcmVkZW50aWFscy5cbiAgY29uc3QgcmVnID0gYXdhaXQgcmVxdWVzdC5wb3N0KGAke0dBVEVXQVl9L2FwaS9hdXRoL3JlZ2lzdGVyYCwgeyBkYXRhOiB7IGVtYWlsLCBwYXNzd29yZCwgZnVsbF9uYW1lOiAnV2FyZHJvYmUgVGVzdGVyJyB9IH0pXG4gIGV4cGVjdChyZWcuc3RhdHVzKCkpLnRvQmUoMjAxKVxuICBjb25zdCBib2R5ID0gYXdhaXQgcmVnLmpzb24oKVxuICB0b2tlbiA9IGJvZHkuYWNjZXNzX3Rva2VuXG4gIHd5YUF2YWlsYWJsZSA9IGJvZHkuc2VydmljZXMud3lhID09PSAnbGlua2VkJ1xuICBpZiAoIXd5YUF2YWlsYWJsZSkgcmV0dXJuXG5cbiAgLy8gVGhlIHVzZXIncyBnYXJtZW50cyBsaXZlIGluIFdZQSAoc2FtZSBsb2dpbikuXG4gIGNvbnN0IHd5YSA9IGF3YWl0IChhd2FpdCByZXF1ZXN0LnBvc3QoYCR7V1lBfS9hcGkvYXV0aC9sb2dpbmAsIHsgZGF0YTogeyBlbWFpbCwgcGFzc3dvcmQgfSB9KSkuanNvbigpXG4gIGZvciAoY29uc3QgZyBvZiBHQVJNRU5UUykge1xuICAgIGNvbnN0IHIgPSBhd2FpdCByZXF1ZXN0LnBvc3QoYCR7V1lBfS9hcGkvd2FyZHJvYmVgLCB7IGhlYWRlcnM6IHsgQXV0aG9yaXphdGlvbjogYEJlYXJlciAke3d5YS5hY2Nlc3NfdG9rZW59YCB9LCBmb3JtOiBnIH0pXG4gICAgZXhwZWN0KHIub2soKSkudG9CZSh0cnVlKVxuICB9XG5cbiAgcGFnZSA9IGF3YWl0IGJyb3dzZXIubmV3UGFnZSgpXG4gIHBhZ2Uub24oJ3BhZ2VlcnJvcicsIGUgPT4gcGFnZUVycm9ycy5wdXNoKGUubWVzc2FnZSkpXG4gIGF3YWl0IHBhZ2UuYWRkSW5pdFNjcmlwdCgodDogc3RyaW5nKSA9PiBsb2NhbFN0b3JhZ2Uuc2V0SXRlbSgnb3J2eW5lX3Rva2VuJywgdCksIHRva2VuKVxufSlcbnRlc3QuYWZ0ZXJBbGwoYXN5bmMgKCkgPT4ge1xuICBhd2FpdCBwYWdlPy5jbG9zZSgpXG59KVxuXG50ZXN0KCdob21lIGZyb20gYSBmbG9vciBwbGFuLCB0aGVuIGV2ZXJ5IFdZQSBnYXJtZW50IGlzIGluIHRoZSB3YXJkcm9iZScsIGFzeW5jICgpID0+IHtcbiAgdGVzdC5za2lwKCF3eWFBdmFpbGFibGUsICdXWUEgc2VydmljZSBpcyBub3QgcnVubmluZycpXG4gIGF3YWl0IHBhZ2UuZ290bygnLycpXG4gIGF3YWl0IGVudGVyV29ybGRXaXRoUGxhbihwYWdlLCBQTEFOKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pLmNsaWNrKClcbiAgY29uc3QgcGFuZWwgPSBwYWdlLmdldEJ5Um9sZSgnY29tcGxlbWVudGFyeScsIHsgbmFtZTogJ1dhcmRyb2JlJyB9KVxuICBhd2FpdCBleHBlY3QocGFuZWwpLnRvQmVWaXNpYmxlKHsgdGltZW91dDogMzAwMDAgfSlcbiAgZm9yIChjb25zdCBnIG9mIEdBUk1FTlRTKSBhd2FpdCBleHBlY3QocGFuZWwuZ2V0QnlUZXh0KGcubmFtZSkuZmlyc3QoKSkudG9CZVZpc2libGUoKVxuICBhd2FpdCBwYWdlLnNjcmVlbnNob3QoeyBwYXRoOiAndGVzdC1yZXN1bHRzL3dhcmRyb2JlLW9yYml0LnBuZycgfSlcbn0pXG5cbnRlc3QoJ3dhbGsgdXAgdG8gdGhlIHdhcmRyb2JlIGFuZCBsb29rIGF0IGl0JywgYXN5bmMgKCkgPT4ge1xuICB0ZXN0LnNraXAoIXd5YUF2YWlsYWJsZSwgJ1dZQSBzZXJ2aWNlIGlzIG5vdCBydW5uaW5nJylcbiAgYXdhaXQgcGFnZS5sb2NhdG9yKCdjYW52YXMnKS5maXJzdCgpLmhvdmVyKClcbiAgYXdhaXQgYWR2YW5jZUZyYW1lcyhwYWdlKVxuICBhd2FpdCBwYWdlLnNjcmVlbnNob3QoeyBwYXRoOiAndGVzdC1yZXN1bHRzL3dhcmRyb2JlLXdhbGsucG5nJyB9KVxufSlcblxudGVzdCgncGlja2luZyBhIGdhcm1lbnQgc2hvd3MgaXQgd29ybiB3aXRoIGl0cyBmYWJyaWMgZnJvbSBXWUEnLCBhc3luYyAoKSA9PiB7XG4gIHRlc3Quc2tpcCghd3lhQXZhaWxhYmxlLCAnV1lBIHNlcnZpY2UgaXMgbm90IHJ1bm5pbmcnKVxuICBjb25zdCBwYW5lbCA9IHBhZ2UuZ2V0QnlSb2xlKCdjb21wbGVtZW50YXJ5JywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pXG4gIGF3YWl0IHBhbmVsLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2VhciBCbHVlIEplYW5zJyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdChwYW5lbC5nZXRCeVRleHQoJ0JsdWUgSmVhbnMnKS5maXJzdCgpKS50b0JlVmlzaWJsZSgpXG4gIGF3YWl0IGV4cGVjdChwYW5lbCkudG9Db250YWluVGV4dCgnZGVuaW0nKVxufSlcblxudGVzdCgnd2FyZHJvYmUgc3Vydml2ZXMgYSByZWxvYWQgYW5kIGZvbGxvd3MgdGhlIHJvb20gdGhlIHVzZXIgYXNzaWducycsIGFzeW5jICgpID0+IHtcbiAgdGVzdC5za2lwKCF3eWFBdmFpbGFibGUsICdXWUEgc2VydmljZSBpcyBub3QgcnVubmluZycpXG4gIGF3YWl0IHBhZ2UucmVsb2FkKClcbiAgYXdhaXQgZW50ZXJXb3JsZChwYWdlKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pLmNsaWNrKClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UuZ2V0QnlSb2xlKCdjb21wbGVtZW50YXJ5JywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pKS50b0NvbnRhaW5UZXh0KCdXaGl0ZSBUZWUnLCB7IHRpbWVvdXQ6IDMwMDAwIH0pXG5cbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0hvbWUgQnVpbGQnIH0pLmNsaWNrKClcbiAgYXdhaXQgcGFnZS5nZXRCeUxhYmVsKC9GdW5jdGlvbiBmb3IvKS5maXJzdCgpLnNlbGVjdE9wdGlvbignd2FyZHJvYmUnKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnU2F2ZSBob21lJyB9KS5jbGljaygpXG4gIGF3YWl0IGV4cGVjdC5wb2xsKGFzeW5jICgpID0+IHtcbiAgICBjb25zdCByID0gYXdhaXQgcGFnZS5yZXF1ZXN0LmdldChgJHtHQVRFV0FZfS9hcGkvaW50ZWdyYXRlL3Jvb20tYXNzaWdubWVudHNgLCB7IGhlYWRlcnM6IHsgQXV0aG9yaXphdGlvbjogYEJlYXJlciAke3Rva2VufWAgfSB9KVxuICAgIHJldHVybiBPYmplY3QudmFsdWVzKChhd2FpdCByLmpzb24oKSkuYXNzaWdubWVudHMpXG4gIH0sIHsgdGltZW91dDogMjAwMDAgfSkudG9Db250YWluKCd3YXJkcm9iZScpXG4gIGF3YWl0IHBhZ2Uuc2NyZWVuc2hvdCh7IHBhdGg6ICd0ZXN0LXJlc3VsdHMvd2FyZHJvYmUtbGl2aW5nLnBuZycgfSlcbn0pXG5cbnRlc3QoJ25vIHVuY2F1Z2h0IHBhZ2UgZXJyb3JzJywgYXN5bmMgKCkgPT4ge1xuICB0ZXN0LnNraXAoIXd5YUF2YWlsYWJsZSwgJ1dZQSBzZXJ2aWNlIGlzIG5vdCBydW5uaW5nJylcbiAgZXhwZWN0KHBhZ2VFcnJvcnMpLnRvRXF1YWwoW10pXG59KVxuXG50ZXN0LmRlc2NyaWJlKCdjb21wbGV0ZSBsb29rIHNhdmUgYW5kIHJlc3RvcmUnLCAoKSA9PiB7XG4gIHRlc3QoJ3NhdmVzLCBsaXN0cywgYW5kIHJlc3RvcmVzIGEgZ2FybWVudC1vbmx5IGxvb2snLCBhc3luYyAoeyBicm93c2VyLCByZXF1ZXN0IH0pID0+IHtcbiAgICBjb25zdCB0b2tlbiA9IGF3YWl0IHJlZ2lzdGVyVXNlcihyZXF1ZXN0KVxuICAgIGNvbnN0IGNvbnRleHQgPSBhd2FpdCBicm93c2VyLm5ld0NvbnRleHQoKVxuICAgIGNvbnN0IHBhZ2UgPSBhd2FpdCBjb250ZXh0Lm5ld1BhZ2UoKVxuICAgIGNvbnN0IHsgcGFuZWwgfSA9IGF3YWl0IG9wZW5XYXJkcm9iZVN0dWJiZWQocGFnZSwgdG9rZW4pXG5cbiAgICBjb25zdCBzYXZlZCA9IHBhbmVsLmdldEJ5TGFiZWwoJ1NhdmVkIGxvb2tzJylcbiAgICBhd2FpdCBleHBlY3Qoc2F2ZWQpLnRvQ29udGFpblRleHQoJ05vIHNhdmVkIGxvb2tzIHlldCcpXG4gICAgYXdhaXQgcGFuZWwuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdXZWFyIFdoaXRlIFRlZScgfSkuY2xpY2soKVxuICAgIGF3YWl0IHNhdmVkLmdldEJ5TGFiZWwoJ0xvb2sgbmFtZScpLmZpbGwoJ0dhcm1lbnQgb25seScpXG4gICAgYXdhaXQgc2F2ZWQuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdTYXZlIGN1cnJlbnQgbG9vaycgfSkuY2xpY2soKVxuXG4gICAgY29uc3QgbG9vayA9IHNhdmVkLmdldEJ5Um9sZSgnZ3JvdXAnLCB7IG5hbWU6ICdTYXZlZCBsb29rIEdhcm1lbnQgb25seScgfSlcbiAgICBhd2FpdCBleHBlY3QobG9vaykudG9CZVZpc2libGUoKVxuICAgIGF3YWl0IGV4cGVjdChsb29rKS50b0NvbnRhaW5UZXh0KCdHYXJtZW50OiBXaGl0ZSBUZWUnKVxuICAgIGF3YWl0IGxvb2suZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdXZWFyIHRoZSBHYXJtZW50IG9ubHkgbG9vaycgfSkuY2xpY2soKVxuICAgIGF3YWl0IGV4cGVjdC5wb2xsKGFzeW5jICgpID0+IHtcbiAgICAgIGNvbnN0IHJlcyA9IGF3YWl0IHJlcXVlc3QuZ2V0KGAke0dBVEVXQVl9L2FwaS9pZGVudGl0eS9vdXRmaXRgLCB7IGhlYWRlcnM6IHsgQXV0aG9yaXphdGlvbjogYEJlYXJlciAke3Rva2VufWAgfSB9KVxuICAgICAgY29uc3QgYm9keSA9IGF3YWl0IHJlcy5qc29uKClcbiAgICAgIHJldHVybiAoYm9keS5pdGVtcyA/PyBbXSkuc29tZSgoaXRlbTogYW55KSA9PiBpdGVtLml0ZW1faWQgPT09ICd3eWEtdGVlJylcbiAgICB9LCB7IHRpbWVvdXQ6IDE1MDAwIH0pLnRvQmUodHJ1ZSlcbiAgICBhd2FpdCBjb250ZXh0LmNsb3NlKClcbiAgfSlcblxuICB0ZXN0KCdkZWxldGVzIGEgc2F2ZWQgbG9vayBhbmQga2VlcHMgdGhlIGxpc3QgaW4gc3luYycsIGFzeW5jICh7IGJyb3dzZXIsIHJlcXVlc3QgfSkgPT4ge1xuICAgIGNvbnN0IHRva2VuID0gYXdhaXQgcmVnaXN0ZXJVc2VyKHJlcXVlc3QpXG4gICAgY29uc3QgY29udGV4dCA9IGF3YWl0IGJyb3dzZXIubmV3Q29udGV4dCgpXG4gICAgY29uc3QgcGFnZSA9IGF3YWl0IGNvbnRleHQubmV3UGFnZSgpXG4gICAgY29uc3QgeyBwYW5lbCB9ID0gYXdhaXQgb3BlbldhcmRyb2JlU3R1YmJlZChwYWdlLCB0b2tlbilcblxuICAgIGNvbnN0IHNhdmVkID0gcGFuZWwuZ2V0QnlMYWJlbCgnU2F2ZWQgbG9va3MnKVxuICAgIGF3YWl0IHBhbmVsLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2VhciBXaGl0ZSBUZWUnIH0pLmNsaWNrKClcbiAgICBhd2FpdCBzYXZlZC5nZXRCeUxhYmVsKCdMb29rIG5hbWUnKS5maWxsKCdEaXNwb3NhYmxlIGxvb2snKVxuICAgIGF3YWl0IHNhdmVkLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnU2F2ZSBjdXJyZW50IGxvb2snIH0pLmNsaWNrKClcbiAgICBjb25zdCBsb29rID0gc2F2ZWQuZ2V0QnlSb2xlKCdncm91cCcsIHsgbmFtZTogJ1NhdmVkIGxvb2sgRGlzcG9zYWJsZSBsb29rJyB9KVxuICAgIGF3YWl0IGV4cGVjdChsb29rKS50b0JlVmlzaWJsZSgpXG4gICAgYXdhaXQgbG9vay5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0RlbGV0ZSBsb29rIERpc3Bvc2FibGUgbG9vaycgfSkuY2xpY2soKVxuICAgIGF3YWl0IGV4cGVjdChsb29rKS50b0hhdmVDb3VudCgwKVxuICAgIGF3YWl0IGV4cGVjdChzYXZlZCkudG9Db250YWluVGV4dCgnTm8gc2F2ZWQgbG9va3MgeWV0JylcbiAgICBhd2FpdCBjb250ZXh0LmNsb3NlKClcbiAgfSlcblxuICB0ZXN0KCdzYXZlIGNvbnRyb2xzIHN0YXkgZGlzYWJsZWQgdW50aWwgYSBnYXJtZW50IGlzIHdvcm4nLCBhc3luYyAoeyBicm93c2VyLCByZXF1ZXN0IH0pID0+IHtcbiAgICBjb25zdCB0b2tlbiA9IGF3YWl0IHJlZ2lzdGVyVXNlcihyZXF1ZXN0KVxuICAgIGNvbnN0IGNvbnRleHQgPSBhd2FpdCBicm93c2VyLm5ld0NvbnRleHQoKVxuICAgIGNvbnN0IHBhZ2UgPSBhd2FpdCBjb250ZXh0Lm5ld1BhZ2UoKVxuICAgIGNvbnN0IHsgcGFuZWwgfSA9IGF3YWl0IG9wZW5XYXJkcm9iZVN0dWJiZWQocGFnZSwgdG9rZW4pXG5cbiAgICBjb25zdCBzYXZlZCA9IHBhbmVsLmdldEJ5TGFiZWwoJ1NhdmVkIGxvb2tzJylcbiAgICBhd2FpdCBleHBlY3Qoc2F2ZWQuZ2V0QnlMYWJlbCgnTG9vayBuYW1lJykpLnRvQmVEaXNhYmxlZCgpXG4gICAgYXdhaXQgZXhwZWN0KHNhdmVkLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnU2F2ZSBjdXJyZW50IGxvb2snIH0pKS50b0JlRGlzYWJsZWQoKVxuICAgIGF3YWl0IGV4cGVjdChzYXZlZCkudG9Db250YWluVGV4dCgnU2VsZWN0IGEgZ2FybWVudCB0byBzYXZlIGEgbG9vay4nKVxuICAgIGF3YWl0IGNvbnRleHQuY2xvc2UoKVxuICB9KVxuXG4gIHRlc3QoJ2xpc3RzIHRoZSBzYXZlZCBsb29rIGFnYWluIGFmdGVyIGEgcGFnZSByZWxvYWQnLCBhc3luYyAoeyBicm93c2VyLCByZXF1ZXN0IH0pID0+IHtcbiAgICBjb25zdCB0b2tlbiA9IGF3YWl0IHJlZ2lzdGVyVXNlcihyZXF1ZXN0KVxuICAgIGNvbnN0IGNvbnRleHQgPSBhd2FpdCBicm93c2VyLm5ld0NvbnRleHQoKVxuICAgIGNvbnN0IHBhZ2UgPSBhd2FpdCBjb250ZXh0Lm5ld1BhZ2UoKVxuICAgIGNvbnN0IHsgcGFuZWwsIGxvb2tzIH0gPSBhd2FpdCBvcGVuV2FyZHJvYmVTdHViYmVkKHBhZ2UsIHRva2VuKVxuXG4gICAgYXdhaXQgcGFuZWwuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdXZWFyIFdoaXRlIFRlZScgfSkuY2xpY2soKVxuICAgIGNvbnN0IHNhdmVkID0gcGFuZWwuZ2V0QnlMYWJlbCgnU2F2ZWQgbG9va3MnKVxuICAgIGF3YWl0IHNhdmVkLmdldEJ5TGFiZWwoJ0xvb2sgbmFtZScpLmZpbGwoJ1JlbG9hZCBsb29rJylcbiAgICBhd2FpdCBzYXZlZC5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1NhdmUgY3VycmVudCBsb29rJyB9KS5jbGljaygpXG4gICAgYXdhaXQgZXhwZWN0KHNhdmVkLmdldEJ5Um9sZSgnZ3JvdXAnLCB7IG5hbWU6ICdTYXZlZCBsb29rIFJlbG9hZCBsb29rJyB9KSkudG9CZVZpc2libGUoKVxuXG4gICAgYXdhaXQgcGFnZS5yZWxvYWQoKVxuICAgIGF3YWl0IGVudGVyV29ybGQocGFnZSlcbiAgICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnV2FyZHJvYmUnIH0pLmNsaWNrKClcbiAgICBhd2FpdCBleHBlY3QocGFnZS5nZXRCeVJvbGUoJ2NvbXBsZW1lbnRhcnknLCB7IG5hbWU6ICdXYXJkcm9iZScgfSkpLnRvQ29udGFpblRleHQoJ1doaXRlIFRlZScsIHsgdGltZW91dDogMTUwMDAgfSlcbiAgICBhd2FpdCBleHBlY3QocGFnZS5nZXRCeUxhYmVsKCdTYXZlZCBsb29rcycpKS50b0NvbnRhaW5UZXh0KCdSZWxvYWQgbG9vaycpXG4gICAgZXhwZWN0KGxvb2tzKS50b0hhdmVMZW5ndGgoMSlcbiAgICAvLyBDdXJyZW50IHNhdmUgY29udHJhY3Q6IHdvcm4gcGllY2VzIHBlcnNpc3QgYXMgYXZhdGFyX291dGZpdCBpdGVtc1xuICAgIC8vICh0aGUgcHJlLXJlZGVzaWduIGNvbXBvc2VyIHdyb3RlIHd5YV9nYXJtZW50L2ZhYnJpY19zY2FuIGtpbmRzKS5cbiAgICBleHBlY3QobG9va3NbMF0uaXRlbXMubWFwKChpdGVtOiBhbnkpID0+IGl0ZW0ua2luZCkpLnRvRXF1YWwoWydhdmF0YXJfb3V0Zml0J10pXG4gICAgYXdhaXQgY29udGV4dC5jbG9zZSgpXG4gIH0pXG5cbiAgdGVzdCgnc2F2ZXMgb3B0aW9uYWwgY29tcG9uZW50cyBhbmQgbmV2ZXIgc3RvcmVzIGEgcmF3IEdMQicsIGFzeW5jICh7IGJyb3dzZXIsIHJlcXVlc3QgfSkgPT4ge1xuICAgIGNvbnN0IHRva2VuID0gYXdhaXQgcmVnaXN0ZXJVc2VyKHJlcXVlc3QpXG4gICAgLy8gU2VlZCBhIHdvcm4gbG9vayB3aXRoIGEgamV3ZWxsZXJ5IHBpZWNlIHZpYSB0aGUgaWRlbnRpdHkgb3V0Zml0IEFQSTpcbiAgICAvLyB0aGUgY3VycmVudCBzYXZlIGZsb3cgcGVyc2lzdHMgdGhlIHdvcm4gbG9vayBhcy1pcy5cbiAgICBjb25zdCBzZWVkZWQgPSBhd2FpdCByZXF1ZXN0LnB1dChgJHtHQVRFV0FZfS9hcGkvaWRlbnRpdHkvb3V0Zml0YCwge1xuICAgICAgaGVhZGVyczogeyBBdXRob3JpemF0aW9uOiBgQmVhcmVyICR7dG9rZW59YCB9LFxuICAgICAgZGF0YToge1xuICAgICAgICBpdGVtczogW1xuICAgICAgICAgIHsgc2xvdDogJ3RvcCcsIHNvdXJjZTogJ3d5YScsIGl0ZW1faWQ6ICd0ZWUnLCBuYW1lOiAnV2hpdGUgVGVlJywgY2F0ZWdvcnk6ICdUb3BzJywgY29sb3I6ICcjZmZmZmZmJywgZmFicmljOiAnY290dG9uJywgbWV0YWRhdGE6IHt9IH0sXG4gICAgICAgICAgeyBzbG90OiAncmluZycsIHNvdXJjZTogJ3ZlbGFyaXMnLCBpdGVtX2lkOiAndmVsYXJpczpyaW5nOmdvbGQ6ZGlhbW9uZDpyb3VuZCcsIG5hbWU6ICdkaWFtb25kIHJpbmcnLCBjYXRlZ29yeTogJ3JpbmcnLCBjb2xvcjogJyNlOGVlZjInLCBtZXRhZGF0YTogeyBtZXRhbDogJ2dvbGQnLCBnZW1zdG9uZTogJ2RpYW1vbmQnIH0gfSxcbiAgICAgICAgXSxcbiAgICAgIH0sXG4gICAgfSlcbiAgICBleHBlY3Qoc2VlZGVkLm9rKCkpLnRvQmUodHJ1ZSlcbiAgICBjb25zdCBjb250ZXh0ID0gYXdhaXQgYnJvd3Nlci5uZXdDb250ZXh0KClcbiAgICBjb25zdCBwYWdlID0gYXdhaXQgY29udGV4dC5uZXdQYWdlKClcbiAgICBsZXQgc2F2ZWRCb2R5OiBhbnkgPSBudWxsXG4gICAgY29uc3QgeyBwYW5lbCB9ID0gYXdhaXQgb3BlbldhcmRyb2JlU3R1YmJlZChwYWdlLCB0b2tlbiwgeyBvblNhdmU6IGJvZHkgPT4geyBzYXZlZEJvZHkgPSBib2R5IH0gfSlcblxuICAgIGNvbnN0IHNhdmVkID0gcGFuZWwuZ2V0QnlMYWJlbCgnU2F2ZWQgbG9va3MnKVxuICAgIGF3YWl0IHNhdmVkLmdldEJ5TGFiZWwoJ0xvb2sgbmFtZScpLmZpbGwoJ0Z1bGwgbG9vaycpXG4gICAgYXdhaXQgc2F2ZWQuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdTYXZlIGN1cnJlbnQgbG9vaycgfSkuY2xpY2soKVxuXG4gICAgY29uc3QgbG9vayA9IHNhdmVkLmdldEJ5Um9sZSgnZ3JvdXAnLCB7IG5hbWU6ICdTYXZlZCBsb29rIEZ1bGwgbG9vaycgfSlcbiAgICBhd2FpdCBleHBlY3QobG9vaykudG9CZVZpc2libGUoKVxuICAgIGF3YWl0IGV4cGVjdChsb29rKS50b0NvbnRhaW5UZXh0KCdHYXJtZW50OiBXaGl0ZSBUZWUnKVxuICAgIGV4cGVjdChzYXZlZEJvZHk/Lml0ZW1zPy5tYXAoKGl0ZW06IGFueSkgPT4gaXRlbS5zbG90KSkudG9FcXVhbChleHBlY3QuYXJyYXlDb250YWluaW5nKFsndG9wJywgJ3JpbmcnXSkpXG4gICAgZXhwZWN0KEpTT04uc3RyaW5naWZ5KHNhdmVkQm9keSkpLm5vdC50b0NvbnRhaW4oJ2RhdGE6bW9kZWwvJylcbiAgICBhd2FpdCBjb250ZXh0LmNsb3NlKClcbiAgfSlcblxuICB0ZXN0KCdyZXBvcnRzIGZhaWxlZCBtZXNoIGdlbmVyYXRpb24gaG9uZXN0bHknLCBhc3luYyAoeyBicm93c2VyLCByZXF1ZXN0IH0pID0+IHtcbiAgICBjb25zdCB0b2tlbiA9IGF3YWl0IHJlZ2lzdGVyVXNlcihyZXF1ZXN0KVxuICAgIGNvbnN0IGNvbnRleHQgPSBhd2FpdCBicm93c2VyLm5ld0NvbnRleHQoKVxuICAgIGNvbnN0IHBhZ2UgPSBhd2FpdCBjb250ZXh0Lm5ld1BhZ2UoKVxuICAgIGF3YWl0IG9wZW5XYXJkcm9iZVN0dWJiZWQocGFnZSwgdG9rZW4pXG5cbiAgICBhd2FpdCBwYWdlLnJvdXRlKCcqKi9hcGkvdmVsYXJpcy9tZXNoJywgcm91dGUgPT4gcm91dGUuZnVsZmlsbCh7XG4gICAgICBzdGF0dXM6IDUwMywgY29udGVudFR5cGU6ICdhcHBsaWNhdGlvbi9qc29uJywgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBkZXRhaWw6ICdWRUxBUklTIHVuYXZhaWxhYmxlJyB9KSxcbiAgICB9KSlcbiAgICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnSmV3ZWxsZXJ5JyB9KS5jbGljaygpXG4gICAgY29uc3QgcGFuZWwgPSBwYWdlLmdldEJ5Um9sZSgnY29tcGxlbWVudGFyeScsIHsgbmFtZTogJ0pld2VsbGVyeSBib3V0aXF1ZScgfSlcbiAgICBhd2FpdCBleHBlY3QocGFuZWwpLnRvQmVWaXNpYmxlKClcbiAgICBhd2FpdCBwYW5lbC5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0dlbmVyYXRlIDNEIHBpZWNlJyB9KS5jbGljaygpXG4gICAgYXdhaXQgZXhwZWN0KHBhbmVsLmdldEJ5Um9sZSgnYWxlcnQnKSkudG9Db250YWluVGV4dCgnVkVMQVJJUyB1bmF2YWlsYWJsZScpXG4gICAgYXdhaXQgY29udGV4dC5jbG9zZSgpXG4gIH0pXG59KVxuIl0sIm1hcHBpbmdzIjoiO0FBQUEsU0FBU0EsYUFBYSxRQUFRLFVBQVU7QUFDeEMsU0FBU0MsSUFBSSxFQUFFQyxNQUFNLFFBQTJDLGtCQUFrQjtBQUNsRixTQUFTQyxVQUFVLEVBQUVDLGtCQUFrQixFQUFFQyxZQUFZLFFBQVEsV0FBVzs7QUFFeEU7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNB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