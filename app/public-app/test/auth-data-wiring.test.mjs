import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { createLocalDb, createLocalAuth, LEGAL_VERSION } from '../local-services.mjs';
import { createVendorClients } from '../vendors.mjs';
import { createDashboard } from '../dashboard.mjs';

async function withServer(fn, start = '2026-12-16T12:00:00Z') {
  let clock = new Date(start).getTime();
  const server = createApp({ now: () => new Date(clock), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token, headers = {} } = {}) => {
    const r = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try { await fn(call, (ms) => { clock += ms; }); } finally { server.close(); }
}
const register = (call, email, extra = {}) =>
  call('/api/auth/register', { method: 'POST', body: { email, password: 'password123', ageDeclared18: true, ...extra } });

test('login lockout: 5 failures lock 30 minutes, correct password refused while locked', async () => {
  await withServer(async (call, advance) => {
    await register(call, 'lock@example.com');
    for (let i = 0; i < 5; i++) {
      const r = await call('/api/auth/login', { method: 'POST', body: { email: 'lock@example.com', password: 'wrong-password' } });
      assert.equal(r.status, 401);
    }
    const locked = await call('/api/auth/login', { method: 'POST', body: { email: 'lock@example.com', password: 'password123' } });
    assert.equal(locked.status, 423);
    assert.equal(locked.body.reason, 'login_locked');
    advance(31 * 60_000);
    const ok = await call('/api/auth/login', { method: 'POST', body: { email: 'lock@example.com', password: 'password123' } });
    assert.equal(ok.status, 200);
  });
});

test('session idle 30m and absolute 12h expiry, activity does not extend absolute', () => {
  let now = 1_800_000_000_000;
  const db = createLocalDb({});
  const auth = createLocalAuth({ db, now: () => now });
  const reg = auth.register({ email: 'idle@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  now += 29 * 60_000; assert.ok(auth.verify(reg.token));
  now += 31 * 60_000; assert.equal(auth.verify(reg.token), null);
  const login = auth.login({ email: 'idle@example.com', password: 'password123' });
  for (let i = 0; i < 24; i++) { now += 29 * 60_000; auth.verify(login.token); }
  now += 29 * 60_000;
  assert.equal(auth.verify(login.token), null);
});

test('legal gate: dashboard blocked until current legal version accepted, export still allowed', async () => {
  await withServer(async (call) => {
    const reg = await register(call, 'legal@example.com');
    const token = reg.body.token;
    assert.equal(reg.body.user.legalAccepted, false);
    const blocked = await call('/api/dashboard', { token });
    assert.equal(blocked.status, 403);
    assert.equal(blocked.body.error, 'legal_acceptance_required');
    assert.equal(blocked.body.legalVersion, LEGAL_VERSION);
    assert.equal((await call('/api/dashboard/export', { token })).status, 200);
    const wrong = await call('/api/auth/legal-accept', { method: 'POST', token, body: { legalVersion: '1999-01' } });
    assert.equal(wrong.status, 422);
    const ok = await call('/api/auth/legal-accept', { method: 'POST', token, body: { legalVersion: LEGAL_VERSION } });
    assert.equal(ok.status, 200);
    assert.equal((await call('/api/dashboard', { token })).status, 200);
  });
});

test('settings validation, role escalation refused, cross-user isolation', async () => {
  await withServer(async (call) => {
    const a = (await register(call, 'a@example.com', { legalVersion: LEGAL_VERSION })).body.token;
    const b = (await register(call, 'b@example.com', { legalVersion: LEGAL_VERSION })).body.token;
    const saved = await call('/api/dashboard/settings', { method: 'POST', token: a,
      body: { country: 'NG', defaultBookmaker: 'SportyBet', language: 'en', notifications: false } });
    assert.equal(saved.status, 200);
    assert.equal(saved.body.settings.country, 'NG');
    assert.equal((await call('/api/dashboard/settings', { method: 'POST', token: a, body: { role: 'admin' } })).status, 422);
    assert.equal((await call('/api/dashboard/settings', { method: 'POST', token: a, body: { country: 'Nigeria' } })).status, 422);
    assert.equal((await call('/api/dashboard/settings', { method: 'POST', token: a, body: { thinkingDepth: 'deep' } })).body.reason, 'top_tier_only');
    const dashB = await call('/api/dashboard', { token: b });
    assert.notEqual(dashB.body.settings.country, 'NG');
    assert.equal(dashB.body.profile.telegram.linked, false);
    assert.equal(dashB.body.profile.emailConfirmed, false);
  });
});

// Test-change-reason: SEC-014. The legacy redeem route bound a
// caller-supplied Telegram identifier with no ownership proof, so
// both legacy routes now refuse and the bot code flow is the one
// link path.
test('telegram link routes: legacy redeem retired, bot code flow binds', async () => {
  await withServer(async (call) => {
    const a = (await register(call, 'tg-a@example.com', { legalVersion: LEGAL_VERSION })).body.token;
    const issued = await call('/api/auth/telegram/link-token', { method: 'POST', token: a, body: {} });
    assert.equal(issued.status, 410);
    const redeemed = await call('/api/auth/telegram/redeem', { method: 'POST', body: { token: 'x', telegramId: '424242' } });
    assert.equal(redeemed.status, 410);
    assert.equal(redeemed.body.error, 'telegram_link_flow_moved');
    const start = await call('/api/telegram/link-start', { method: 'POST', token: a, body: {} });
    assert.equal(start.status, 200, JSON.stringify(start.body));
    const hook = await call('/api/telegram/webhook', { method: 'POST',
      headers: { 'x-telegram-bot-api-secret-token': 'local-placeholder-webhook-secret' },
      body: { update_id: 77001, message: { message_id: 1, text: `/link ${start.body.linkCode}`,
        from: { id: 424242, username: 'tga' }, chat: { id: 424242, type: 'private' } } } });
    assert.equal(hook.status, 200, JSON.stringify(hook.body));
    const me = await call('/api/auth/me', { token: (await call('/api/auth/login', { method: 'POST', body: { email: 'tg-a@example.com', password: 'password123' } })).body.token });
    assert.equal(me.body.user.telegramLinked, true);
  });
});

test('export own data only without secrets; delete erases rows, anonymises audit, DSR recorded', async () => {
  await withServer(async (call) => {
    const a = (await register(call, 'del-a@example.com', { legalVersion: LEGAL_VERSION })).body;
    const b = (await register(call, 'del-b@example.com', { legalVersion: LEGAL_VERSION })).body;
    await call('/api/payments/checkout', { method: 'POST', token: a.token, body: { tier: 'jjc', days: 1, provider: 'paystack' } });
    const exp = await call('/api/dashboard/export', { token: a.token });
    assert.equal(exp.body.user.email, 'del-a@example.com');
    assert.equal(exp.body.checkouts.length, 1);
    assert.ok(!JSON.stringify(exp.body).includes('password'));
    assert.ok(!JSON.stringify(exp.body).includes(b.user.id));
    await call('/api/dashboard/self-exclude', { method: 'POST', token: a.token, body: {} });
    const loginAgain = await call('/api/auth/login', { method: 'POST', body: { email: 'del-a@example.com', password: 'password123' } });
    assert.equal(loginAgain.status, 401);
    const del = await call('/api/dashboard/account', { method: 'DELETE', token: b.token });
    assert.equal(del.body.deleted, true);
    assert.equal(del.body.dsr.kind, 'delete');
    assert.ok(Date.parse(del.body.dsr.dueAt) > Date.now());
    // Test-change-reason: SEC-015 names the provider step honestly
    // instead of claiming a queued placeholder deletion.
    assert.deepEqual(del.body.vendorDeletion, ['clerk:provider_step_required', 'neon:canonical_store_migration']);
    assert.ok(del.body.receipt.reference);
    assert.ok(del.body.receipt.retained.length >= 3);
    assert.equal((await call('/api/auth/me', { token: b.token })).status, 401);
    assert.equal((await call('/api/auth/login', { method: 'POST', body: { email: 'del-b@example.com', password: 'password123' } })).status, 401);
  });
});

test('excluded email cannot re-register after delete, hash kept not address', () => {
  const db = createLocalDb({});
  const auth = createLocalAuth({ db, now: () => 1_800_000_000_000 });
  const dashboard = createDashboard({ db, payments: { entitlementFor: () => null }, now: () => 1_800_000_000_000 });
  const reg = auth.register({ email: 'gone@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  db.data.users[0].excluded = true;
  assert.equal(dashboard.deleteAccount(reg.user.id).deleted, true);
  assert.equal(db.data.users.length, 0);
  assert.equal(db.data.exclusionHashes.length, 1);
  assert.ok(!JSON.stringify(db.data.exclusionHashes).includes('gone@example.com'));
  assert.equal(auth.register({ email: 'gone@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }).reason, 'account_excluded');
});

test('vendor adapters: Clerk JWT unconfigured, database placeholder, zero network', async () => {
  let calls = 0;
  const v = createVendorClients({ env: {}, fetchImpl: async () => { calls++; throw new Error('net'); } });
  assert.deepEqual(await v.auth.clerkVerifyJwt('a.b.c'), { ok: false, reason: 'clerk_not_configured' });
  // Test-change-reason: blocker 2 boundary fix. The RLS batch shape
  // assertion moved to app/db/tests/neon-client.test.mjs, since the
  // web layer no longer imports db modules; here only the injected
  // seam default is asserted.
  const rls = await v.database.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT 1', params: [] }] });
  assert.equal(rls.mode, 'local-placeholder');
  assert.equal(calls, 0);
});
