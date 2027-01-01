// End to end local flow against the real public app server plus the
// fake-vendor stubs: register 18+, sign in and out, home prices,
// checkout, signed webhook entitlement, chat gate, Challenge, Code Hub,
// Rewards, board fence. No real keys, calls or money.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../../public-app/server.mjs';
import { createClients, createWebhookProcessor } from '../liveproof.mjs';
import { startFakeVendors, fakeEnv, FAKE } from '../fake-vendors.mjs';

let fake, app, base, token, boardDir;
before(async () => {
  fake = await startFakeVendors();
  boardDir = mkdtempSync(join(tmpdir(), 'goat-e2e-board-'));
  writeFileSync(join(boardDir, 'codes.json'), JSON.stringify({ date: '2026-12-16', slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'XYZ789', legs: 2, combined_odds: 2.4 }] }));
  writeFileSync(join(boardDir, 'verdicts.json'), JSON.stringify({ date: '2026-12-16', verdicts: [{ eventId: 'e1', home: 'A', away: 'B', verdict: 'SELECTION', market: 'Home win', odds: 1.8, c_hat: 70, lb_ev: 0.1, rationale: 'form' }] }));
  app = createApp({ env: {}, boardDir });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${app.address().port}`;
});
after(async () => { app.close(); await fake.close(); });

const call = async (path, { method = 'GET', body, auth } = {}) => {
  const r = await fetch(base + path, { method, headers: { 'content-type': 'application/json', ...(auth ? { authorization: `Bearer ${auth}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(30000) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};

test('home and prices: decided tiers, delays, quotas served', async () => {
  const html = await (await fetch(base + '/', { signal: AbortSignal.timeout(30000) })).text();
  assert.ok(html.includes('18+'));
  const { body } = await call('/api/tiers');
  const byId = Object.fromEntries(body.tiers.map((t) => [t.id, t]));
  assert.deepEqual(byId.jjc.prices, [{ days: 1, naira: 200 }]);
  assert.deepEqual(byId['obong-owo'].prices, [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }]);
  assert.deepEqual(byId.odogwu.prices, [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }]);
  assert.equal(byId.jjc.chat.delayMs, 60000);
  assert.equal(byId['obong-owo'].chat.delayMs, 10000);
  assert.equal(byId.odogwu.chat.delayMs, 0);
  assert.equal(byId['free-trial'].chat.enabled, false);
});

test('register requires 18+, sign in and out with session invalidation', async () => {
  assert.equal((await call('/api/auth/register', { method: 'POST', body: { email: 'e2e@example.com', password: 'password123' } })).status, 422);
  // Test-change-reason: register without legalVersion so the legal
  // gate below is real. Accepting at register (f8aad41) made the
  // gate assertions unreachable and the suite red on main; the
  // accept step in this test is the path under test.
  const reg = await call('/api/auth/register', { method: 'POST', body: { email: 'e2e@example.com', password: 'password123', ageDeclared18: true } });
  assert.equal(reg.status, 201); token = reg.body.token;
  assert.equal((await call('/api/auth/me', { auth: token })).body.entitlement, null);
  // Legal gate first: chat and checkout refuse until Terms are accepted.
  const chatLegal = await call('/api/chat', { method: 'POST', auth: token, body: { message: 'hi' } });
  assert.equal(chatLegal.status, 403);
  assert.equal(chatLegal.body.error, 'legal_acceptance_required');
  const accept = await call('/api/auth/legal-accept', { method: 'POST', auth: token, body: { legalVersion: chatLegal.body.legalVersion } });
  assert.equal(accept.status, 200);
  assert.equal(accept.body.user.legalAccepted, true);
  // Chat before entitlement: billing gate keeps AI uncalled.
  const chatBefore = await call('/api/chat', { method: 'POST', auth: token, body: { message: 'hi' } });
  assert.equal(chatBefore.body.entitled, false); assert.equal(chatBefore.body.aiMode, 'not-called');
  const login = await call('/api/auth/login', { method: 'POST', body: { email: 'e2e@example.com', password: 'password123' } });
  assert.equal(login.status, 200);
  await call('/api/auth/logout', { method: 'POST', auth: login.body.token });
  assert.equal((await call('/api/auth/me', { auth: login.body.token })).status, 401);
});

test('checkout simulate then entitlement then chat gate opens', async () => {
  const co = await call('/api/payments/checkout', { method: 'POST', auth: token, body: { tier: 'odogwu', days: 7, provider: 'paystack' } });
  assert.equal(co.status, 201);
  assert.equal(co.body.checkout.amountMinor, 349900);
  assert.equal(co.body.entitlementGranted, false);
  assert.equal((await call('/api/payments/entitlement', { auth: token })).body.entitlement, null);
  // Same reference and amount through the fake Paystack shape, then the
  // signed provider webhook grants once in the live-proof processor.
  const clients = createClients({ env: fakeEnv(fake.base) });
  const reference = co.body.checkout.reference;
  await clients.paystack.initialize({ email: 'e2e@example.com', amountMinor: 349900, reference });
  const proc = createWebhookProcessor({
    checkouts: new Map([[reference, { userId: 'e2e', tier: 'odogwu', days: 7, amountMinor: 349900, currency: 'NGN' }]]),
    paystackSecret: FAKE.paystackSecret, bachsSecret: FAKE.bachsWebhookSecret,
  });
  const wh = fake.paystackWebhook(reference);
  assert.equal(proc.process('paystack', wh.raw, wh.headers['x-paystack-signature']).entitlementGranted, true);
  assert.equal(proc.process('paystack', wh.raw, wh.headers['x-paystack-signature']).deduped, true);
  // Local app path: labelled simulate-success stands in for that webhook.
  const sim = await call('/api/payments/simulate-success', { method: 'POST', body: { reference } });
  assert.equal(sim.body.entitlementGranted, true);
  assert.ok(sim.body.note.includes('No money moved'));
  const ent = await call('/api/payments/entitlement', { auth: token });
  assert.equal(ent.body.entitlement.tier, 'odogwu');
  const chat = await call('/api/chat', { method: 'POST', auth: token, body: { message: 'hi' } });
  assert.equal(chat.body.entitled, true); assert.equal(chat.body.gate.waitMs, 0);
  assert.notEqual(chat.body.aiMode, 'not-called');
});

test('challenge, code hub, rewards core flows', async () => {
  const cats = await call('/api/challenge/categories');
  assert.equal(cats.body.categories.length, 5);
  const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
  const sub = await call('/api/challenge/submit', { method: 'POST', auth: token, body: { tier: 'odogwu', legs: [{ eventId: 'e1', selection: 'Home win', odds: 5.5, kickoffAt }] } });
  assert.equal(sub.status, 201);
  const dup = await call('/api/challenge/submit', { method: 'POST', auth: token, body: { tier: 'odogwu', legs: [{ eventId: 'e2', selection: 'Away win', odds: 5.5, kickoffAt }] } });
  assert.equal(dup.status, 422);
  const board = await call('/api/challenge/leaderboard?period=day');
  assert.equal(board.body.period, 'day');
  assert.equal((await call('/api/code-hub', { method: 'POST', auth: token, body: { bookmaker: '', category: '3-odds', code: 'ABC123' } })).status, 422);
  const entry = await call('/api/code-hub', { method: 'POST', auth: token, body: { bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123', legs: 3, totalOdds: 3.1 } });
  assert.equal(entry.status, 201);
  assert.equal((await call('/api/code-hub/report', { method: 'POST', auth: token, body: { id: entry.body.entry.id } })).status, 200);
  assert.equal((await call('/api/rewards/earn', { method: 'POST', auth: token, body: { action: 'daily_checkin', idempotencyKey: 'e2e-k1' } })).status, 201);
  assert.equal((await call('/api/rewards/earn', { method: 'POST', auth: token, body: { action: 'betting', idempotencyKey: 'e2e-k2' } })).status, 422);
  assert.ok((await call('/api/rewards')).body.redeem.length > 0);
});

test('board feed wiring: paid entitlement sees codes, anonymous does not', async () => {
  const anon = await call('/api/board');
  assert.equal(anon.body.access, 'summary');
  assert.deepEqual(anon.body.slips, []); // Free Trial has no slips
  assert.equal(anon.body.freeTrialPick, null); // Test-change-reason: Peter's correction of 20 Dec 2026.
  assert.ok(!JSON.stringify(anon.body).includes('XYZ789'), 'anonymous board leaked a paid code');
  const paid = await call('/api/board', { auth: token });
  assert.equal(paid.body.access, 'full');
  // All 63 emitted rows serve paid: Featured 12 plus adopted 51.
  // steady_2 now displays as Double Pick, in contract order, so
  // find it by category instead of assuming it is the first row.
  assert.equal(paid.body.board51.length, 51);
  assert.equal(paid.body.board63.length, 63);
  const doublePick = paid.body.slips.find((s) => s.category === 'steady_2');
  assert.equal(doublePick.name, 'Double Pick');
  assert.equal(doublePick.code, 'XYZ789');
  assert.ok(doublePick.loadUrl.includes('XYZ789'));
});
