// Promise 8: one entitlement snapshot at both doors. A tier change
// made once must read back the same on the web door
// (GET /api/payments/entitlement), the Telegram bot door (/account)
// and the bot parity snapshot, with no relink and no second grant.
// Local only: money is the labelled simulate-success placeholder,
// no live keys, no network beyond loopback.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const post = (base, path, body, token, headers = {}) => fetch(base + path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
  body: JSON.stringify(body || {}),
});
const get = (base, path, token, headers = {}) => fetch(base + path, {
  headers: { ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
});

async function grantTier(base, token, tier, days = 7) {
  const co = await (await post(base, '/api/payments/checkout', { tier, days, provider: 'paystack' }, token)).json();
  assert.ok(co.ok, JSON.stringify(co));
  const sim = await (await post(base, '/api/payments/simulate-success', { reference: co.checkout.reference })).json();
  assert.equal(sim.entitlementGranted, true, JSON.stringify(sim));
}

test('promise 8: one tier change reads back at web, bot and parity doors', async () => {
  const t = Date.parse('2026-12-19T12:00:00Z'); // 13:00 WAT
  const server = createApp({ now: () => new Date(t), env: {}, boardDir: '/nonexistent' });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const svc = server.goat.chatTelegram;
  const tgId = 880019;
  try {
    const reg = await (await post(base, '/api/auth/register', {
      email: 'promise8@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft',
    })).json();
    assert.ok(reg.token, JSON.stringify(reg));

    // Link Telegram once, before any paid tier exists.
    const start = await (await post(base, '/api/telegram/link-start', {}, reg.token)).json();
    assert.match(start.linkCode, /^\d{6}$/, JSON.stringify(start));
    assert.match(
      await svc.handleTelegramText({ telegramUserId: tgId, handle: '@promise8', text: `/link ${start.linkCode}` }),
      /Linked/);

    const doors = async () => {
      const web = await (await get(base, '/api/payments/entitlement', reg.token)).json();
      const bot = await svc.handleTelegramText({ telegramUserId: tgId, handle: '@promise8', text: '/account' });
      const parityRes = await get(base, `/api/telegram/parity?telegramId=${tgId}`, null,
        { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' });
      assert.equal(parityRes.status, 200);
      const parity = await parityRes.json();
      return { web: web.entitlement, bot, parity: parity.subscription };
    };

    // Before the change: every door says no paid tier.
    let d = await doors();
    assert.equal(d.web, null);
    assert.match(d.bot, /plan Free Trial/);
    assert.equal(d.parity.tier, 'free-trial');
    assert.equal(d.parity.entitlement, null);

    // Change once, on the web checkout path. No relink after this.
    await grantTier(base, reg.token, 'odogwu');
    d = await doors();
    assert.equal(d.web.tier, 'odogwu');
    assert.match(d.bot, /plan Òdógwú/);
    assert.match(d.bot, /200 of 200 queries left/);
    assert.equal(d.parity.tier, 'odogwu');
    assert.equal(d.parity.entitlement.tier, 'odogwu');
    assert.equal(d.parity.entitlement.expiresAt, d.web.expiresAt);
    assert.equal(d.parity.meters.queries.limit, 200);

    // Change again, downwards. A stale stronger snapshot at either
    // door would fail here: both must drop to the new tier at once.
    await grantTier(base, reg.token, 'jjc', 1); // JJC sells 1 day only
    d = await doors();
    assert.equal(d.web.tier, 'jjc');
    assert.match(d.bot, /plan JJC/);
    assert.match(d.bot, /10 of 10 queries left/);
    assert.equal(d.parity.tier, 'jjc');
    assert.equal(d.parity.entitlement.tier, 'jjc');
    assert.equal(d.parity.entitlement.expiresAt, d.web.expiresAt);
    assert.equal(d.parity.meters.queries.limit, 10);

    // Isolation: another account and an unlinked Telegram id see
    // none of this entitlement.
    const other = await (await post(base, '/api/auth/register', {
      email: 'promise8-other@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft',
    })).json();
    assert.ok(other.token, JSON.stringify(other));
    const otherWeb = await (await get(base, '/api/payments/entitlement', other.token)).json();
    assert.equal(otherWeb.entitlement, null);
    assert.match(
      await svc.handleTelegramText({ telegramUserId: 880020, text: '/account' }),
      /not linked/i);
    const wrongParity = await get(base, '/api/telegram/parity?telegramId=880020', null,
      { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' });
    assert.equal(wrongParity.status, 404);
    const noSecret = await get(base, `/api/telegram/parity?telegramId=${tgId}`);
    assert.equal(noSecret.status, 401);
  } finally { server.close(); }
});
