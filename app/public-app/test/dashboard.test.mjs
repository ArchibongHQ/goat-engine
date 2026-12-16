import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { nextLagosMidnight, lagosDayKey } from '../dashboard.mjs';

async function withServer(fn) {
  const server = createApp({ now: () => new Date('2026-12-15T12:00:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}
const post = (base, path, body, token) => fetch(base + path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
  body: JSON.stringify(body || {}),
});
async function register(base, email) {
  const r = await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(r.status, 201);
  return (await r.json()).token;
}

test('dashboard requires auth and shows profile, meters, help, real board, honest states', async () => {
  await withServer(async (base) => {
    assert.equal((await fetch(base + '/api/dashboard')).status, 401);
    const token = await register(base, 'dash@example.com');
    const r = await fetch(base + '/api/dashboard', { headers: { authorization: `Bearer ${token}` } });
    assert.equal(r.status, 200);
    const d = await r.json();
    assert.equal(d.profile.email, 'dash@example.com');
    assert.equal(d.subscription.tier, 'free-trial');
    assert.equal(d.subscription.meters.queries.limit, 0);
    assert.match(d.subscription.meters.queries.resetsAt, /T23:00:00\.000Z$/);
    assert.ok(Array.isArray(d.slips));
    assert.ok(d.slips.every((s) => !s.code), 'free trial never sees slip codes');
    assert.equal(d.feelingLucky.available, false);
    assert.ok(d.help.routes.length >= 2);
  });
});

test('entitled tier drives meters and chat usage counts', async () => {
  await withServer(async (base) => {
    const token = await register(base, 'paid@example.com');
    const co = await (await post(base, '/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' }, token)).json();
    await post(base, '/api/payments/simulate-success', { reference: co.checkout.reference });
    await post(base, '/api/chat', { message: 'hello' }, token);
    const d = await (await fetch(base + '/api/dashboard', { headers: { authorization: `Bearer ${token}` } })).json();
    assert.equal(d.subscription.tier, 'odogwu');
    assert.equal(d.subscription.meters.queries.used, 1);
    assert.equal(d.subscription.meters.queries.limit, 200);
    assert.equal(d.history.checkouts.length, 1);
  });
});

test('settings, export, pause and delete work and revoke sessions', async () => {
  await withServer(async (base) => {
    const token = await register(base, 'settings@example.com');
    const saved = await (await post(base, '/api/dashboard/settings', { displayName: 'Peter', notifications: false, dailySpendLimitNaira: 5000 }, token)).json();
    assert.equal(saved.ok, true);
    assert.equal(saved.settings.dailySpendLimitNaira, 5000);
    const bad = await post(base, '/api/dashboard/settings', { dailySpendLimitNaira: -1 }, token);
    assert.equal(bad.status, 422);
    const exported = await (await fetch(base + '/api/dashboard/export', { headers: { authorization: `Bearer ${token}` } })).json();
    assert.equal(exported.user.email, 'settings@example.com');
    assert.equal(exported.user.password, undefined);
    const paused = await (await post(base, '/api/dashboard/pause', {}, token)).json();
    assert.equal(paused.paused, true);
    assert.equal((await fetch(base + '/api/dashboard', { headers: { authorization: `Bearer ${token}` } })).status, 401);
    const login = await post(base, '/api/auth/login', { email: 'settings@example.com', password: 'password123' });
    assert.equal(login.status, 401);
  });
});

test('self-exclude and delete account', async () => {
  await withServer(async (base) => {
    const t1 = await register(base, 'exclude@example.com');
    assert.equal((await (await post(base, '/api/dashboard/self-exclude', {}, t1)).json()).selfExcluded, true);
    const t2 = await register(base, 'delete@example.com');
    const del = await fetch(base + '/api/dashboard/account', { method: 'DELETE', headers: { authorization: `Bearer ${t2}` } });
    assert.equal((await del.json()).deleted, true);
    assert.equal((await fetch(base + '/api/dashboard', { headers: { authorization: `Bearer ${t2}` } })).status, 401);
  });
});

test('lagos day helpers', () => {
  assert.equal(lagosDayKey(Date.parse('2026-12-15T12:00:00Z')), '2026-12-15');
  assert.equal(nextLagosMidnight(Date.parse('2026-12-15T12:00:00Z')), '2026-12-15T23:00:00.000Z');
});

test('dashboard page section is served', async () => {
  await withServer(async (base) => {
    const html = await (await fetch(base + '/dashboard')).text();
    assert.match(html, /My Dashboard/);
    assert.match(html, /Responsible betting/);
    assert.equal(html.includes('—'), false);
  });
});
