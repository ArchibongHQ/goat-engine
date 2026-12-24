import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { createLocalDb, createLocalAuth, createLocalPayments, vendorStatus } from '../local-services.mjs';
import { PRICES } from '../server.mjs';

let server, base, token;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());
const post = async (path, body, headers = {}) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('vendor status reports slots, never values, placeholder when unconfigured', async () => {
  const { vendors } = await (await fetch(base + '/api/vendors')).json();
  assert.equal(vendors.auth.mode, 'local-placeholder');
  assert.ok(vendors.payments.slots.includes('PAYSTACK_SECRET_KEY'));
  assert.equal(vendorStatus({ CLERK_SECRET_KEY: 'x', NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'y', CLERK_WEBHOOK_SECRET: 'z' }).auth.mode, 'vendor');
  assert.ok(!JSON.stringify(vendors).includes('secret-value'));
});

test('auth register requires 18+, login works, wrong password fails, me gated', async () => {
  const noAge = await post('/api/auth/register', { email: 'a@b.co', password: 'password123' });
  assert.equal(noAge.status, 422);
  const reg = await post('/api/auth/register', { email: 'Beta@Example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(reg.status, 201); token = reg.body.token; assert.ok(token);
  const dup = await post('/api/auth/register', { email: 'beta@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(dup.status, 422);
  const bad = await post('/api/auth/login', { email: 'beta@example.com', password: 'wrong-password' });
  assert.equal(bad.status, 401);
  const meNo = await fetch(base + '/api/auth/me'); assert.equal(meNo.status, 401);
  const me = await (await fetch(base + '/api/auth/me', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(me.user.email, 'beta@example.com'); assert.equal(me.entitlement, null);
});

test('checkout needs auth, exact plan, webhook-only entitlement end to end', async () => {
  const noAuth = await post('/api/payments/checkout', { tier: 'odogwu', days: 30, provider: 'bachs' });
  assert.equal(noAuth.status, 401);
  // Test-change-reason: SEC-005 keeps Bachs staged off until its
  // webhook scheme is confirmed, on this route as well as billing.
  const bachs = await post('/api/payments/checkout', { tier: 'odogwu', days: 30, provider: 'bachs' }, { authorization: `Bearer ${token}` });
  assert.equal(bachs.status, 422);
  assert.equal(bachs.body.reason, 'bachs_staged_gated');
  const co = await post('/api/payments/checkout', { tier: 'odogwu', days: 30, provider: 'paystack' }, { authorization: `Bearer ${token}` });
  assert.equal(co.status, 201);
  assert.equal(co.body.checkout.amountMinor, 999900);
  assert.equal(co.body.entitlementGranted, false);
  const beforeEnt = await (await fetch(base + '/api/payments/entitlement', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(beforeEnt.entitlement, null);
  // Forged webhook fails closed.
  const forged = await post('/api/payments/webhook', { id: 'e1', type: 'charge.success', status: 'success', reference: co.body.checkout.reference, amountMinor: 999900 }, { 'x-local-signature': 'forged' });
  assert.equal(forged.status, 422);
  const sim = await post('/api/payments/simulate-success', { reference: co.body.checkout.reference });
  assert.equal(sim.status, 200); assert.equal(sim.body.entitlementGranted, true);
  const ent = await (await fetch(base + '/api/payments/entitlement', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(ent.entitlement.tier, 'odogwu');
  // Chat now uses entitled tier: instant, not the free-trial rejection.
  const chat = await post('/api/chat', { message: 'hi' }, { authorization: `Bearer ${token}` });
  assert.equal(chat.body.tier, 'odogwu'); assert.equal(chat.body.gate.waitMs, 0); assert.equal(chat.body.entitled, true);
});

test('jjc local rails only and once per 7 days', async () => {
  const db = createLocalDb(); const auth = createLocalAuth({ db });
  const reg = auth.register({ email: 'j@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  const pay = createLocalPayments({ db, prices: PRICES });
  assert.equal(pay.startCheckout({ userId: reg.user.id, tier: 'jjc', days: 1, provider: 'bachs' }).reason, 'jjc_local_rails_only');
  assert.equal(pay.startCheckout({ userId: reg.user.id, tier: 'jjc', days: 1, provider: 'paystack' }).ok, true);
  assert.equal(pay.startCheckout({ userId: reg.user.id, tier: 'jjc', days: 1, provider: 'paystack' }).reason, 'jjc_once_per_7_days');
  assert.equal(pay.confirmFromClient().entitlementGranted, false);
});

test('local database persists users and entitlements to file, passwords hashed', async () => {
  const path = join(mkdtempSync(join(tmpdir(), 'goat-db-')), 'db.json');
  const db = createLocalDb({ path });
  const auth = createLocalAuth({ db });
  const reg = auth.register({ email: 'p@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  const pay = createLocalPayments({ db, prices: PRICES });
  const co = pay.startCheckout({ userId: reg.user.id, tier: 'obong-owo', days: 7, provider: 'paystack' });
  assert.equal(pay.simulateProviderSuccess(co.checkout.reference).entitlementGranted, true);
  const raw = readFileSync(path, 'utf8');
  assert.ok(!raw.includes('password123'), 'no plaintext password');
  assert.ok(!raw.includes(reg.token), 'no plaintext session token');
  const db2 = createLocalDb({ path });
  assert.equal(db2.counts().users, 1);
  assert.equal(createLocalPayments({ db: db2, prices: PRICES }).entitlementFor(reg.user.id).tier, 'obong-owo');
  assert.equal(createLocalAuth({ db: db2 }).verify(reg.token).email, 'p@example.com');
});

test('health reports local development database counts', async () => {
  // Self-contained: register its own user instead of counting
  // on an earlier test in this file, so the count assertion
  // holds in any run order. A fresh connection avoids a stale
  // keep-alive socket resetting under load.
  const reg = await post('/api/auth/register', {
    email: `health-${Date.now()}@example.com`, password: 'password123',
    ageDeclared18: true, legalVersion: '2026-12-draft',
  });
  assert.equal(reg.status, 201);
  const h = await (await fetch(base + '/health', {
    headers: { connection: 'close' },
  })).json();
  assert.equal(h.mode, 'local-development');
  assert.equal(h.storageLabel, 'Local development only');
  assert.equal(h.money, false);
  assert.ok(h.counts.users >= 1);
});
